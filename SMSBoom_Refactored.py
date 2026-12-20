"""
SMSBoom-Terminal-Lite 重构版 - 抽象化设计
采用面向对象和配置驱动的设计模式
"""

import json
import logging
import os
import random
import re
import socket
import sys
import threading
import time
from dataclasses import dataclass, field
from enum import Enum
from pathlib import Path
from typing import Dict, List, Optional, Set, Tuple
from urllib.parse import quote

import requests
import urllib3
from colorama import Fore, Style, init

# 初始化
init(autoreset=True)
urllib3.disable_warnings(urllib3.exceptions.InsecureRequestWarning)

# 所有数据文件都相对于脚本所在目录解析，避免受启动时工作目录影响
BASE_DIR = Path(__file__).resolve().parent
CONFIG_FILE = BASE_DIR / 'interfaces_complete.json'
HEALTH_CACHE_FILE = BASE_DIR / 'interface_health_cache.json'
LOG_FILE = BASE_DIR / 'smsboom.log'
ENV_FILE = BASE_DIR / '.env'

ENV_PATTERN = re.compile(r'\$\{([A-Za-z_][A-Za-z0-9_]*)\}')
RECENT_WINDOW = 20  # 健康评级只看最近 N 次结果
LOG_FILE_ERROR: Optional[str] = None

# Clash 代理默认配置（settings.clash）
DEFAULT_CLASH_SETTINGS: Dict = {
    'enabled': False,
    'api_url': 'http://127.0.0.1:9090',
    'secret': '',
    'proxy_host': '127.0.0.1',
    'proxy_port': 7899,
    'auto_switch': True,
    'switch_interval': 30,
    'group': '',
}


def configure_logging():
    """配置日志：优先写文件；日志文件不可写时回退到 stderr 并给出提示"""
    global LOG_FILE_ERROR
    try:
        handler: logging.Handler = logging.FileHandler(LOG_FILE, encoding='utf-8')
    except OSError as e:
        LOG_FILE_ERROR = f"{type(e).__name__}: {e}"
        handler = logging.StreamHandler(sys.stderr)
    logging.basicConfig(
        level=logging.INFO,
        format='%(asctime)s - %(levelname)s - %(message)s',
        handlers=[handler]
    )


configure_logging()
logger = logging.getLogger(__name__)
if LOG_FILE_ERROR:
    logger.warning(f"无法写入日志文件 {LOG_FILE}（{LOG_FILE_ERROR}），日志已回退到标准错误输出")


def load_env_file(path: Path = ENV_FILE):
    """加载同目录 .env 文件（KEY=VALUE），不覆盖已存在的系统环境变量"""
    if not path.is_file():
        return
    try:
        for raw in path.read_text(encoding='utf-8').splitlines():
            line = raw.strip()
            if not line or line.startswith('#') or '=' not in line:
                continue
            key, _, value = line.partition('=')
            key = key.strip()
            value = value.strip().strip('"').strip("'")
            if key and key not in os.environ:
                os.environ[key] = value
    except (OSError, UnicodeError) as e:
        logger.warning(f"加载 .env 失败[{type(e).__name__}]: {e}；将在缺少环境变量的情况下继续")


def expand_env(value: str, missing: Optional[Set[str]] = None) -> str:
    """展开 ${VAR} 环境变量；缺失时返回空串并记入 missing"""
    def _replace(match: re.Match) -> str:
        name = match.group(1)
        env_value = os.environ.get(name)
        if env_value is None:
            if missing is not None:
                missing.add(name)
            return ''
        return env_value

    return ENV_PATTERN.sub(_replace, value)


load_env_file()


def normalize_clash_settings(raw) -> Dict:
    """校验并补全 settings.clash 配置；缺省字段使用默认值，配置不合法时抛出 ValueError"""
    if raw is None:
        return dict(DEFAULT_CLASH_SETTINGS)
    if not isinstance(raw, dict):
        raise ValueError("settings.clash 必须是对象")

    cfg = dict(DEFAULT_CLASH_SETTINGS)
    cfg.update(raw)

    if not isinstance(cfg['enabled'], bool):
        raise ValueError(f"settings.clash.enabled 必须是 true/false: {cfg['enabled']!r}")

    api_url = cfg['api_url']
    if not isinstance(api_url, str) or not api_url.strip().startswith(('http://', 'https://')):
        raise ValueError(f"settings.clash.api_url 必须以 http:// 或 https:// 开头: {api_url!r}")
    cfg['api_url'] = api_url.strip().rstrip('/')

    if not isinstance(cfg['secret'], str):
        raise ValueError("settings.clash.secret 必须是字符串（可为空）")

    proxy_host = cfg['proxy_host']
    if not isinstance(proxy_host, str) or not proxy_host.strip():
        raise ValueError(f"settings.clash.proxy_host 必须是非空字符串: {proxy_host!r}")
    cfg['proxy_host'] = proxy_host.strip()

    proxy_port = cfg['proxy_port']
    if isinstance(proxy_port, bool) or not isinstance(proxy_port, int) or not 1 <= proxy_port <= 65535:
        raise ValueError(f"settings.clash.proxy_port 必须是 1-65535 的整数: {proxy_port!r}")

    if not isinstance(cfg['auto_switch'], bool):
        raise ValueError(f"settings.clash.auto_switch 必须是 true/false: {cfg['auto_switch']!r}")

    switch_interval = cfg['switch_interval']
    if isinstance(switch_interval, bool) or not isinstance(switch_interval, int) or switch_interval < 1:
        raise ValueError(f"settings.clash.switch_interval 必须是 >=1 的整数（秒）: {switch_interval!r}")

    group = cfg['group']
    if group is None:
        group = ''
    if not isinstance(group, str):
        raise ValueError(f"settings.clash.group 必须是字符串（空串表示自动探测）: {group!r}")
    cfg['group'] = group.strip()

    return cfg


class RequestMethod(Enum):
    """HTTP请求方法枚举"""
    GET = "GET"
    POST = "POST"
    PUT = "PUT"
    DELETE = "DELETE"


class ContentType(Enum):
    """内容类型枚举"""
    JSON = "application/json"
    FORM = "application/x-www-form-urlencoded"
    TEXT = "text/plain"


_PHONE_TEXT_PATTERN = re.compile(r'(?<!\d)(1[3-9]\d)\d{4}(\d{4})(?!\d)')
_SENSITIVE_PARAM_PATTERN = re.compile(
    r'(?i)(token|openid|key|secret|password|sessionid|authorization)=([^&\s"\']+)'
)


def mask_sensitive_text(text: str, limit: int = 200) -> str:
    """日志脱敏：掩码手机号与常见凭据参数，并限制长度"""
    masked = _PHONE_TEXT_PATTERN.sub(r'\1****\2', text)
    masked = _SENSITIVE_PARAM_PATTERN.sub(r'\1=***', masked)
    return masked[:limit] + ('...' if len(masked) > limit else '')


def classify_request_exception(exc: requests.RequestException) -> Tuple[str, bool, str]:
    """将 requests 异常分类为 (类别, 是否值得重试, 处理建议)"""
    if isinstance(exc, requests.exceptions.SSLError):
        return ("TLS/SSL 错误", False,
                "检查系统时间、代理或目标站点证书；确认站点可信后再考虑将接口 verify_tls 设为 false")
    if isinstance(exc, requests.exceptions.ProxyError):
        return ("代理连接失败", False,
                "检查系统/环境变量代理配置；若启用了 Clash 代理，请确认 Clash 已运行且 settings.clash.proxy_port 正确")
    if isinstance(exc, requests.exceptions.ConnectTimeout):
        return ("连接超时", True, "检查网络与目标站点连通性，或适当增大接口 timeout")
    if isinstance(exc, requests.exceptions.ReadTimeout):
        return ("读取超时", True, "目标响应较慢，可适当增大接口 timeout 后重试")
    if isinstance(exc, requests.exceptions.Timeout):
        return ("请求超时", True, "检查网络稳定性，或适当增大接口 timeout")
    if isinstance(exc, requests.exceptions.TooManyRedirects):
        return ("重定向过多", False, "检查接口 URL 是否失效或被重定向到验证页面")
    if isinstance(exc, (requests.exceptions.InvalidURL, requests.exceptions.MissingSchema,
                        requests.exceptions.InvalidSchema, requests.exceptions.URLRequired)):
        return ("URL 配置错误", False, "检查接口 url 是否以 http:// 或 https:// 开头且格式正确")
    if isinstance(exc, requests.exceptions.ConnectionError):
        raw = str(exc).lower()
        if any(marker in raw for marker in (
                'nameresolutionerror', 'failed to resolve', 'getaddrinfo',
                'name or service not known', 'nodename nor servname')):
            return ("域名解析失败", False, "检查接口域名拼写、DNS 设置或网络连接")
        if any(marker in raw for marker in ('certificate', 'ssl')):
            return ("TLS/SSL 错误", False, "检查系统时间、代理或站点证书配置")
        if 'refused' in raw:
            return ("连接被拒绝", True, "确认目标接口服务可用，或稍后重试")
        if any(marker in raw for marker in ('reset', 'aborted', 'broken pipe', 'remote end closed')):
            return ("连接被重置", True, "目标服务主动断开连接，可能是风控或临时故障，可稍后重试")
        return ("连接失败", True, "检查网络、代理或目标服务是否可用")
    return ("请求异常", False, f"查看日志中的异常类型 {type(exc).__name__} 并检查接口配置")


class ClashAPI:
    """Clash 外部控制 API 客户端（用于探测策略组、节点与切换节点）"""

    def __init__(self, base_api: str, secret: str = '', timeout: float = 5.0):
        self.base_api = base_api.rstrip('/')
        self.headers = {'Authorization': f'Bearer {secret}'} if secret else {}
        self.timeout = timeout
        # 本地控制 API 不应经过系统代理环境变量，避免被 HTTP_PROXY/HTTPS_PROXY 二次代理
        self._session = requests.Session()
        self._session.trust_env = False

    def close(self):
        self._session.close()

    def get_proxies(self) -> Dict:
        """获取 Clash 全部代理/策略组信息"""
        resp = self._session.get(
            f"{self.base_api}/proxies",
            headers=self.headers,
            timeout=self.timeout,
            verify=False,
        )
        resp.raise_for_status()
        data = resp.json()
        proxies = data.get('proxies') if isinstance(data, dict) else None
        if not isinstance(proxies, dict):
            raise ValueError("Clash API 返回数据缺少 proxies 对象")
        return proxies

    def switch_proxy(self, group_name: str, proxy_name: str):
        """切换指定策略组的当前节点"""
        resp = self._session.put(
            f"{self.base_api}/proxies/{quote(group_name, safe='')}",
            headers=self.headers,
            json={'name': proxy_name},
            timeout=self.timeout,
            verify=False,
        )
        resp.raise_for_status()

    @staticmethod
    def auto_detect_group(proxies: Dict) -> Optional[str]:
        """自动探测可用策略组：优先常见名称，其次第一个 Selector 类型组"""
        for name in ('Proxy', 'PROXY', '全局', 'GLOBAL'):
            info = proxies.get(name)
            if isinstance(info, dict) and info.get('type') == 'Selector':
                return name
        for name, info in proxies.items():
            if isinstance(info, dict) and info.get('type') == 'Selector':
                return name
        return None


class ClashProxyService:
    """Clash 代理服务：提供 requests 兼容代理字典，并可按间隔自动切换节点"""

    def __init__(self, config: Optional[Dict] = None):
        cfg = normalize_clash_settings(config)
        self.api_url: str = cfg['api_url']
        self.secret: str = expand_env(cfg['secret'])
        self.proxy_host: str = cfg['proxy_host']
        self.proxy_port: int = cfg['proxy_port']
        self.auto_switch: bool = cfg['auto_switch']
        self.switch_interval: int = cfg['switch_interval']
        self.group_name: Optional[str] = cfg['group'] or None
        self.nodes: List[str] = []
        self.current_node: Optional[str] = None
        self.api_ok: bool = False
        self.proxy_ok: bool = False
        self.last_error: Optional[str] = None
        self._api: Optional[ClashAPI] = None
        self._stop_event = threading.Event()
        self._thread: Optional[threading.Thread] = None
        self._lock = threading.Lock()

    def _check_proxy_port(self) -> bool:
        """检测本地 Clash 代理端口是否可连接"""
        try:
            with socket.create_connection((self.proxy_host, self.proxy_port), timeout=1.5):
                return True
        except OSError:
            return False

    def initialize(self) -> Tuple[bool, str]:
        """探测代理端口与 Clash 控制 API；返回 (代理是否可用, 说明)"""
        self.last_error = None
        self.api_ok = False
        self.proxy_ok = self._check_proxy_port()
        if not self.proxy_ok:
            self.last_error = f"代理端口 {self.proxy_host}:{self.proxy_port} 不可连接（Clash 是否已启动并开启 HTTP 代理端口？）"
            logger.warning(f"Clash 代理不可用: {self.last_error}")
            return False, self.last_error

        self._api = ClashAPI(self.api_url, self.secret)
        try:
            proxies = self._api.get_proxies()
        except (requests.RequestException, ValueError) as e:
            self.api_ok = False
            self.last_error = f"控制 API {self.api_url} 不可用（{mask_sensitive_text(str(e))}）"
            message = (
                f"代理端口 {self.proxy_host}:{self.proxy_port} 可用，但{self.last_error}，"
                "无法自动探测/切换节点，本次按固定节点运行"
            )
            logger.warning(f"Clash {message}")
            return True, message

        self.api_ok = True
        if not self.group_name:
            self.group_name = ClashAPI.auto_detect_group(proxies)

        group_info = proxies.get(self.group_name) if self.group_name else None
        if not isinstance(group_info, dict):
            group_hint = self.group_name or '（未探测到 Selector 策略组）'
            message = (
                f"代理端口 {self.proxy_host}:{self.proxy_port} 可用，但未找到策略组 {group_hint}，"
                "自动切换不可用，本次按固定节点运行"
            )
            self.last_error = message
            logger.warning(f"Clash {message}")
            return True, message

        self.nodes = [n for n in group_info.get('all', []) if isinstance(n, str)]
        now = group_info.get('now')
        self.current_node = now if isinstance(now, str) else None
        message = (
            f"代理端口 {self.proxy_host}:{self.proxy_port}｜策略组: {self.group_name}｜"
            f"节点数: {len(self.nodes)}｜当前节点: {self.current_node or '未知'}"
        )
        logger.info(f"Clash 代理初始化成功: {message}")
        return True, message

    def get_proxy(self) -> Optional[Dict[str, str]]:
        """返回 requests 兼容的 proxies 字典；代理不可用时返回 None（直连）"""
        if not self.proxy_ok:
            return None
        host = f"[{self.proxy_host}]" if ':' in self.proxy_host and not self.proxy_host.startswith('[') else self.proxy_host
        proxy_url = f"http://{host}:{self.proxy_port}"
        return {'http': proxy_url, 'https': proxy_url}

    def switch_node(self, node_name: Optional[str] = None) -> bool:
        """切换到指定节点；不传 node_name 时切换到列表中的下一个节点"""
        with self._lock:
            if not self._api or not self.api_ok or not self.group_name or not self.nodes:
                logger.warning("Clash 节点切换跳过[不可用]: 控制 API 未连接或无可用策略组/节点")
                return False
            if node_name is not None:
                if node_name not in self.nodes:
                    logger.warning(f"Clash 节点切换失败[节点不存在]: {node_name}")
                    return False
                target = node_name
            else:
                if self.current_node in self.nodes:
                    target = self.nodes[(self.nodes.index(self.current_node) + 1) % len(self.nodes)]
                else:
                    target = self.nodes[0]
            try:
                self._api.switch_proxy(self.group_name, target)
            except (requests.RequestException, ValueError) as e:
                logger.warning(
                    f"Clash 节点切换失败[{type(e).__name__}]: {mask_sensitive_text(str(e))}"
                )
                return False
            self.current_node = target
            logger.info(f"Clash 节点已切换: {target}（策略组 {self.group_name}）")
            return True

    def start(self) -> bool:
        """启动后台自动切换线程；未开启自动切换或无节点时返回 False"""
        if not self.proxy_ok or not self.auto_switch or not self.api_ok:
            return False
        if not self.group_name or not self.nodes:
            return False
        if self._thread and self._thread.is_alive():
            return True
        self._stop_event.clear()
        self._thread = threading.Thread(target=self._auto_switch_loop, name='clash-auto-switch', daemon=True)
        self._thread.start()
        logger.info(
            f"Clash 自动切换已启动（策略组: {self.group_name}，节点数: {len(self.nodes)}，"
            f"间隔: {self.switch_interval} 秒）"
        )
        return True

    def stop(self):
        """停止自动切换线程并释放控制 API 连接（幂等）"""
        self._stop_event.set()
        thread = self._thread
        if thread and thread.is_alive():
            thread.join(timeout=5)
        self._thread = None
        if self._api:
            self._api.close()

    def _auto_switch_loop(self):
        while not self._stop_event.wait(self.switch_interval):
            self.switch_node()

    def describe(self) -> str:
        """生成当前代理状态摘要"""
        auto = '开启' if (self.auto_switch and self.api_ok and self.nodes) else '关闭'
        return (
            f"http://{self.proxy_host}:{self.proxy_port}｜策略组: {self.group_name or '未探测'}｜"
            f"节点: {self.current_node or '未知'}｜自动切换: {auto}"
        )


@dataclass
class SMSInterface:
    """短信接口配置类"""
    name: str                          # 接口名称
    url: str                          # 请求URL
    method: RequestMethod = RequestMethod.POST  # 请求方法
    headers: Dict[str, str] = field(default_factory=dict)  # 请求头
    params: Dict[str, str] = field(default_factory=dict)   # URL参数
    data_template: Optional[str] = None  # 数据模板（支持{phone}占位符）
    content_type: ContentType = ContentType.JSON  # 内容类型
    timeout: int = 5                  # 超时时间
    enabled: bool = True              # 是否启用
    weight: int = 1                   # 权重（调用次数）
    retries: int = 0                  # 连接类错误重试次数
    verify_tls: bool = True           # 是否校验 TLS 证书

    def missing_env_vars(self) -> List[str]:
        """返回配置中引用但当前环境缺失的环境变量名"""
        missing: Set[str] = set()
        for text in (self.url, json.dumps(self.headers, ensure_ascii=False),
                     json.dumps(self.params, ensure_ascii=False), self.data_template or ''):
            expand_env(text, missing)
        return sorted(name for name in missing if not os.environ.get(name))

    @staticmethod
    def _normalize_json_template(tmpl: str) -> str:
        """将各种 JSON 模板格式归一化为可解析的 JSON 字符串"""
        s = tmpl.strip()
        # 1. ""{{...}}""  →  {...}   (双引号包裹 + 双花括号转义)
        if s.startswith('""') and s.endswith('""') and len(s) >= 4:
            s = s[2:-2].replace('{{', '{').replace('}}', '}')
        # 2. {{...}}  →  {...}        (仅双花括号转义)
        elif s.startswith('{{') and s.endswith('}}') and len(s) >= 4:
            s = s.replace('{{', '{').replace('}}', '}')
        return s

    @staticmethod
    def _normalize_url(url: str) -> str:
        """合并路径部分重复的斜杠（保留 scheme://）"""
        if '://' not in url:
            return url
        scheme, rest = url.split('://', 1)
        if '/' not in rest:
            return url
        host, path = rest.split('/', 1)
        path = re.sub(r'/{2,}', '/', path.lstrip('/'))
        return f"{scheme}://{host}/{path}" if path else f"{scheme}://{host}"

    def build_request(self, phone: str) -> Dict:
        """构建请求参数"""
        url = self._normalize_url(expand_env(self.url))
        # 展开环境变量后再替换 {phone}，避免其他花括号触发 KeyError
        if '{phone}' in url:
            try:
                url = url.format(phone=phone)
            except (KeyError, ValueError):
                url = url.replace('{phone}', phone)

        headers = {k: expand_env(str(v)) for k, v in self.headers.items()}
        # 由 requests 根据实际请求体自动计算，手动传入会与实际长度不一致
        for auto_header in ('Content-Length', 'content-length'):
            headers.pop(auto_header, None)

        request_config = {
            'url': url,
            'headers': headers,
            'timeout': self.timeout,
            'verify': self.verify_tls,
        }

        # 处理URL参数
        if self.params:
            params = {}
            for k, v in self.params.items():
                value = expand_env(str(v))
                params[k] = value.replace('{phone}', phone) if '{phone}' in value else value
            request_config['params'] = params

        # 处理请求体
        if self.data_template:
            data_str = expand_env(self.data_template).replace('{phone}', phone)

            if self.content_type == ContentType.JSON:
                normalized = self._normalize_json_template(data_str)
                try:
                    request_config['json'] = json.loads(normalized)
                except json.JSONDecodeError:
                    # 回退：尝试解析原始替换结果
                    try:
                        request_config['json'] = json.loads(data_str)
                    except json.JSONDecodeError as e:
                        logger.warning(
                            f"{self.name} 数据模板解析失败[模板错误]（不重试）: "
                            f"{mask_sensitive_text(str(e))}；将按原始文本发送，请检查 data_template / content_type"
                        )
                        request_config['data'] = data_str
            else:
                request_config['data'] = data_str

        return request_config

    def send(self, phone: str, proxies: Optional[Dict[str, str]] = None) -> bool:
        """发送短信请求；proxies 为 requests 代理字典（如 Clash），None 表示直连；
        超时/连接类异常按 retries 重试，其余异常分类记录"""
        attempts = self.retries + 1
        via = '（Clash 代理）' if proxies else ''
        for attempt in range(attempts):
            try:
                config = self.build_request(phone)
                if proxies:
                    config['proxies'] = proxies
            except (KeyError, TypeError, ValueError, AttributeError) as e:
                detail = mask_sensitive_text(f"{type(e).__name__}: {e}")
                logger.error(
                    f"{self.name} 请求构建失败[配置错误]（不重试）: {detail}；"
                    "请检查该接口的 url/headers/params/data_template/content_type 配置"
                )
                return False

            method_func = getattr(requests, self.method.value.lower(), None)
            if method_func is None:
                logger.error(f"{self.name} 请求失败[方法配置错误]: 不支持的 HTTP 方法 {self.method.value}")
                return False

            try:
                response = method_func(**config)
            except requests.RequestException as e:
                category, retryable, hint = classify_request_exception(e)
                detail = mask_sensitive_text(f"{type(e).__name__}: {e}")
                if retryable and attempt < self.retries:
                    wait = min(0.5 * (attempt + 1), 2.0)
                    logger.warning(
                        f"{self.name} 请求异常[{category}]{via}（第 {attempt + 1}/{attempts} 次尝试）: "
                        f"{detail}；{wait:.1f}s 后重试；建议: {hint}"
                    )
                    time.sleep(wait)
                    continue
                retry_note = '' if retryable else '，不重试'
                logger.error(
                    f"{self.name} 请求失败[{category}]{via}（已尝试 {attempt + 1}/{attempts} 次{retry_note}）: "
                    f"{detail}；建议: {hint}"
                )
                return False
            except Exception as e:
                detail = mask_sensitive_text(f"{type(e).__name__}: {e}")
                logger.error(f"{self.name} 请求失败[未预期异常]{via}（不重试）: {detail}")
                return False

            success, reason = self._evaluate_response_detail(response)
            if success:
                logger.debug(f"{self.name}: HTTP {response.status_code} -> 成功{via}")
                return True
            logger.warning(
                f"{self.name} 请求失败[响应异常]{via}（不重试）: HTTP {response.status_code}，{reason}"
            )
            return False

        return False

    @classmethod
    def _evaluate_response_detail(cls, response) -> Tuple[bool, str]:
        """返回 (是否成功, 原因说明)；不输出响应正文，避免泄露信息"""
        status = response.status_code
        if status not in (200, 201, 204):
            return False, f"HTTP 状态码 {status} 不在允许范围 200/201/204"
        try:
            body = response.json()
        except ValueError:
            return True, "非 JSON 响应，按 HTTP 状态判成功"
        return cls._evaluate_business_detail(body)

    @classmethod
    def _evaluate_response(cls, response) -> bool:
        """HTTP 状态 + 响应体业务码综合判定是否成功"""
        return cls._evaluate_response_detail(response)[0]

    @staticmethod
    def _evaluate_business_detail(body) -> Tuple[bool, str]:
        """保守的业务成功判定，返回 (是否成功, 失败原因)"""
        if not isinstance(body, dict):
            return True, "非对象 JSON，按 HTTP 状态判成功"
        for key in ('success', 'ok', 'result', 'state'):
            value = body.get(key)
            if isinstance(value, bool) and value is False:
                return False, f"业务字段 {key}=false"
        for key in ('code', 'status', 'errcode', 'errCode', 'ret', 'retcode', 'resultCode'):
            if key not in body:
                continue
            value = body[key]
            if isinstance(value, bool):
                if value is False:
                    return False, f"业务字段 {key}=false"
            elif isinstance(value, int):
                if value not in (0, 1, 200):
                    return False, f"业务字段 {key}={value} 不在 0/1/200 内"
            elif isinstance(value, str):
                text = value.strip().lower()
                if text in ('', '0', '1', '200', 'ok', 'success', 'true'):
                    continue
                if re.fullmatch(r'-?\d+', text):
                    if int(text) not in (0, 1, 200):
                        return False, f"业务字段 {key}={text} 不在 0/1/200 内"
                elif text in ('fail', 'false', 'error'):
                    return False, f"业务字段 {key}={text}"
        for key in ('msg', 'message', 'errmsg', 'errMsg', 'tip'):
            msg = body.get(key)
            if not isinstance(msg, str):
                continue
            lowered = msg.lower()
            failed = any(word in msg for word in ('失败', '错误', '异常', '频繁', '限制', '非法', '无效')) or \
                any(word in lowered for word in ('fail', 'error', 'invalid', 'limit', 'frequent', 'denied'))
            if failed and '成功' not in msg and 'success' not in lowered:
                return False, f"业务提示字段 {key} 含失败文案"
        return True, "业务判定通过"

    @staticmethod
    def _is_business_success(body) -> bool:
        """保守的业务成功判定：仅在响应体给出明确失败信号时判为失败"""
        return SMSInterface._evaluate_business_detail(body)[0]


class InterfaceGrade(Enum):
    """接口等级枚举"""
    A = "A"  # 优秀: 成功率 >= 70%
    B = "B"  # 良好: 成功率 >= 40%
    C = "C"  # 一般: 成功率 >= 15%
    D = "D"  # 差: 成功率 < 15%


@dataclass
class HealthStatus:
    """接口健康状态"""
    name: str
    success_count: int = 0
    fail_count: int = 0
    structurally_valid: bool = True   # 结构是否有效
    last_success: bool = False        # 最近一次是否成功
    consecutive_fails: int = 0        # 连续失败次数
    grade: InterfaceGrade = InterfaceGrade.B
    dynamic_weight: float = 1.0       # 动态权重乘数
    recent_results: List[bool] = field(default_factory=list)  # 最近结果窗口

    @property
    def total_count(self) -> int:
        return self.success_count + self.fail_count

    @property
    def recent_success_rate(self) -> float:
        if not self.recent_results:
            return 0.0
        return sum(1 for r in self.recent_results if r) / len(self.recent_results) * 100

    @property
    def success_rate(self) -> float:
        """评级/展示用成功率：优先取最近窗口，无窗口数据时退回累计值"""
        if self.recent_results:
            return self.recent_success_rate
        return (self.success_count / self.total_count * 100) if self.total_count > 0 else 0.0


class InterfaceHealthManager:
    """接口健康管理器 - 探活、评级、动态调度、持久化"""

    GRADE_WEIGHTS = {
        InterfaceGrade.A: 3.0,
        InterfaceGrade.B: 1.5,
        InterfaceGrade.C: 0.5,
        InterfaceGrade.D: 0.0,   # D 级自动禁用
    }
    CONSECUTIVE_FAIL_LIMIT = 3   # 连续失败达到该次数时降级观察

    GRADE_COLORS = {
        InterfaceGrade.A: Fore.GREEN,
        InterfaceGrade.B: Fore.CYAN,
        InterfaceGrade.C: Fore.YELLOW,
        InterfaceGrade.D: Fore.RED,
    }

    def __init__(self):
        self.health_data: Dict[str, HealthStatus] = {}
        self._load_cache()

    # ---------- 持久化 ----------

    def _load_cache(self):
        """从缓存文件加载健康数据；异常分类记录并尽量保留有效条目"""
        cache_path = Path(HEALTH_CACHE_FILE)
        if not cache_path.exists():
            logger.info("未找到健康缓存，将使用初始状态")
            return
        try:
            raw_text = cache_path.read_text(encoding='utf-8')
        except UnicodeDecodeError as e:
            logger.warning(f"健康缓存编码错误[编码错误]: {e}，将忽略旧缓存并重新建立")
            self.health_data = {}
            return
        except OSError as e:
            logger.warning(
                f"读取健康缓存失败[{type(e).__name__}]: {mask_sensitive_text(str(e))}，将重新建立"
            )
            self.health_data = {}
            return

        try:
            data = json.loads(raw_text)
        except json.JSONDecodeError as e:
            logger.warning(
                f"健康缓存 JSON 格式错误[格式错误]（第 {e.lineno} 行第 {e.colno} 列）: "
                f"{e.msg}，将忽略旧缓存并重新建立"
            )
            self.health_data = {}
            return

        interfaces = data.get('interfaces') if isinstance(data, dict) else None
        if not isinstance(interfaces, dict):
            logger.warning("健康缓存结构无效[字段错误]: 缺少 interfaces 对象，将忽略旧缓存并重新建立")
            self.health_data = {}
            return

        skipped = 0
        for name, info in interfaces.items():
            if not isinstance(info, dict):
                logger.warning(f"健康缓存条目「{name}」数据无效[字段错误]: 不是对象，已跳过")
                skipped += 1
                continue
            try:
                status = HealthStatus(
                    name=name,
                    success_count=int(info.get('success_count', 0)),
                    fail_count=int(info.get('fail_count', 0)),
                    structurally_valid=bool(info.get('structurally_valid', True)),
                    last_success=bool(info.get('last_success', False)),
                    consecutive_fails=int(info.get('consecutive_fails', 0)),
                    recent_results=[bool(x) for x in info.get('recent_results', [])][-RECENT_WINDOW:],
                )
            except (TypeError, ValueError) as e:
                logger.warning(f"健康缓存条目「{name}」数据无效[字段错误]: {e}，已跳过")
                skipped += 1
                continue
            # 缓存文件只作为参考，启动校验会重新计算 structurally_valid 与等级
            self._recalculate_grade(status)
            self.health_data[name] = status
        suffix = f"，跳过 {skipped} 条无效记录" if skipped else ""
        logger.info(f"从缓存加载了 {len(self.health_data)} 个接口的健康数据{suffix}")

    def save_cache(self):
        """原子写入健康数据到缓存文件，并分类记录失败原因"""
        data = {
            'last_updated': time.strftime('%Y-%m-%d %H:%M:%S'),
            'total_interfaces': len(self.health_data),
            'interfaces': {}
        }
        for name, status in self.health_data.items():
            data['interfaces'][name] = {
                'success_count': status.success_count,
                'fail_count': status.fail_count,
                'success_rate': round(status.success_rate, 1),
                'grade': status.grade.value,
                'structurally_valid': status.structurally_valid,
                'last_success': status.last_success,
                'consecutive_fails': status.consecutive_fails,
                'dynamic_weight': round(status.dynamic_weight, 2),
                'recent_results': status.recent_results,
            }
        tmp_path = HEALTH_CACHE_FILE.parent / (HEALTH_CACHE_FILE.name + '.tmp')
        try:
            with open(tmp_path, 'w', encoding='utf-8') as f:
                json.dump(data, f, ensure_ascii=False, indent=2)
            os.replace(tmp_path, HEALTH_CACHE_FILE)
            logger.info(f"健康数据已保存到 {HEALTH_CACHE_FILE}")
        except PermissionError as e:
            logger.error(f"保存健康缓存失败[权限不足]: {tmp_path} - {e}")
        except OSError as e:
            logger.error(f"保存健康缓存失败[文件写入错误]: {tmp_path} - {type(e).__name__}: {e}")
        except (TypeError, ValueError) as e:
            logger.error(f"保存健康缓存失败[序列化错误]: {type(e).__name__}: {e}")
        finally:
            try:
                if tmp_path.exists():
                    tmp_path.unlink()
            except OSError:
                pass

    # ---------- 评级 ----------

    def _get_or_create(self, name: str) -> HealthStatus:
        """获取或创建接口健康状态"""
        if name not in self.health_data:
            self.health_data[name] = HealthStatus(name=name)
        return self.health_data[name]

    @staticmethod
    def _recalculate_grade(status: HealthStatus):
        """根据最近成功率重新计算等级和动态权重"""
        if not status.structurally_valid:
            status.grade = InterfaceGrade.D
            status.dynamic_weight = 0.0
            return
        if status.total_count == 0 and not status.recent_results:
            status.grade = InterfaceGrade.B
            status.dynamic_weight = InterfaceHealthManager.GRADE_WEIGHTS[InterfaceGrade.B]
            return
        rate = status.recent_success_rate if status.recent_results else status.success_rate
        if rate >= 70:
            status.grade = InterfaceGrade.A
        elif rate >= 40:
            status.grade = InterfaceGrade.B
        elif rate >= 15:
            status.grade = InterfaceGrade.C
        else:
            status.grade = InterfaceGrade.D
        # 连续失败达到阈值时降级观察，避免历史成功率掩盖当前不可用
        if status.consecutive_fails >= InterfaceHealthManager.CONSECUTIVE_FAIL_LIMIT and \
                status.grade in (InterfaceGrade.A, InterfaceGrade.B):
            status.grade = InterfaceGrade.C
        status.dynamic_weight = InterfaceHealthManager.GRADE_WEIGHTS[status.grade]

    # ---------- 智能权重 ----------

    def get_smart_weighted_tasks(self, interfaces: List[SMSInterface]) -> List[SMSInterface]:
        """获取智能权重任务列表（结合配置权重和健康权重）"""
        tasks = []
        for iface in interfaces:
            if not iface.enabled:
                continue
            status = self._get_or_create(iface.name)
            # 结构无效或动态权重为 0（D 级）的接口不参与调度
            if not status.structurally_valid or status.dynamic_weight <= 0:
                continue
            # 计算有效权重: 配置权重 * 动态健康权重
            effective_weight = max(1, int(round(iface.weight * status.dynamic_weight)))
            tasks.extend([iface] * effective_weight)
        return tasks

    # ---------- 探活 ----------

    @staticmethod
    def _check_interface_structure(iface: SMSInterface) -> Tuple[bool, str]:
        """检查接口结构有效性（不发网络请求）"""
        # 0. 环境变量检查（凭据/模板中引用了未配置的 ${VAR}）
        missing = iface.missing_env_vars()
        if missing:
            return False, f"缺少环境变量: {', '.join(missing[:3])}" + (" 等" if len(missing) > 3 else "")

        # 1. URL 检查
        if not iface.url or not iface.url.startswith(('http://', 'https://')):
            return False, "URL无效"

        has_phone_url = '{phone}' in iface.url
        has_phone_params = any('{phone}' in str(v) for v in iface.params.values())
        tmpl = (iface.data_template or '').strip()

        # 2. 数据模板检查
        if tmpl:
            if iface.content_type == ContentType.JSON:
                normalized = SMSInterface._normalize_json_template(tmpl)
                test_data = normalized.replace('{phone}', '13800138000')
                try:
                    json.loads(test_data)
                except json.JSONDecodeError:
                    return False, f"JSON模板无效: {tmpl[:40]}"
            elif iface.content_type == ContentType.FORM:
                if len(tmpl) <= 1 or tmpl in ('{', ',', '{phone}'):
                    return False, f"表单模板无效: {tmpl[:40]}"
            else:
                if len(tmpl) <= 1:
                    return False, "数据模板内容不足"

            # 模板既不带 {phone}，URL/参数也没带，目标号码不会发出去
            if not (has_phone_url or has_phone_params or '{phone}' in tmpl):
                return False, "模板与URL均未包含 {phone} 占位符"
        else:
            # 3. 无模板的 GET 请求，URL 或参数里应包含 phone 占位符
            if not (has_phone_url or has_phone_params):
                return False, "无数据模板且URL无phone参数"

        return True, "OK"

    def run_health_probe(self, interfaces: List[SMSInterface]) -> Dict[str, bool]:
        """接口结构校验（本地静态检查，不发网络请求）"""
        enabled = [iface for iface in interfaces if iface.enabled]
        total = len(enabled)
        if total == 0:
            print(f"\n{Fore.YELLOW}⚠️  没有启用的接口，跳过结构校验{Style.RESET_ALL}\n")
            return {}

        passed, failed = 0, 0
        for iface in enabled:
            try:
                valid, msg = self._check_interface_structure(iface)
            except (AttributeError, TypeError, ValueError, KeyError) as e:
                valid = False
                msg = f"结构校验异常: {type(e).__name__}: {mask_sensitive_text(str(e))}"
            status = self._get_or_create(iface.name)
            status.structurally_valid = valid
            if not valid:
                logger.warning(f"接口结构校验未通过[{iface.name}]: {msg}")
            self._recalculate_grade(status)
            if valid:
                passed += 1
            else:
                failed += 1

        # 仅输出汇总结果
        print(f"\n{Fore.CYAN}{'─'*50}")
        print(f"{Fore.YELLOW}🔍 接口结构校验{Style.RESET_ALL}  "
              f"{Fore.GREEN}✓ 可用: {passed}{Style.RESET_ALL}  "
              f"{Fore.RED}✗ 无效: {failed}{Style.RESET_ALL}  "
              f"({(passed/total*100):.1f}%)")
        print()

        self.save_cache()
        return {iface.name: self._get_or_create(iface.name).structurally_valid for iface in enabled}

    # ---------- 运行时记录 ----------

    def record_result(self, iface_name: str, success: bool):
        """记录单次请求结果"""
        status = self._get_or_create(iface_name)
        if success:
            status.success_count += 1
            status.consecutive_fails = 0
            status.last_success = True
        else:
            status.fail_count += 1
            status.consecutive_fails += 1
            status.last_success = False
        status.recent_results.append(bool(success))
        if len(status.recent_results) > RECENT_WINDOW:
            status.recent_results = status.recent_results[-RECENT_WINDOW:]
        self._recalculate_grade(status)

    def update_after_round(self, results: List[Tuple[str, bool]]):
        """每轮结束后批量更新并持久化"""
        for name, success in results:
            self.record_result(name, success)
        self.save_cache()

    # ---------- 报告 ----------

    def print_health_report(self):
        """打印接口健康报告"""
        if not self.health_data:
            print(f"{Fore.YELLOW}暂无健康数据{Style.RESET_ALL}")
            return

        grade_counts = {g: 0 for g in InterfaceGrade}
        for status in self.health_data.values():
            grade_counts[status.grade] += 1

        print(f"\n{Fore.CYAN}{'─'*50}")
        print(f"{Fore.YELLOW}📊 接口健康报告{Style.RESET_ALL}")
        print(f"{Fore.CYAN}{'─'*50}")
        for grade in InterfaceGrade:
            count = grade_counts[grade]
            color = self.GRADE_COLORS[grade]
            print(f"  {color}[{grade.value}]{Style.RESET_ALL} {count} 个")

        # 按成功率排序展示，过滤掉无效且无调用记录的接口
        sorted_items = sorted(self.health_data.values(), key=lambda s: s.success_rate, reverse=True)
        display_items = [s for s in sorted_items if s.structurally_valid or s.total_count > 0]
        if not display_items:
            print(f"\n  {Fore.YELLOW}暂无有效接口数据{Style.RESET_ALL}")
            return
        print(f"\n  {'接口名称':<25} {'等级':^5} {'成功率':^8} {'成功/总数'}")
        for status in display_items:
            color = self.GRADE_COLORS.get(status.grade, Fore.WHITE)
            print(f"  {status.name:<25} {color}[{status.grade.value}]{Style.RESET_ALL} "
                  f"{status.success_rate:>5.1f}%   "
                  f"{status.success_count}/{status.total_count}")
        print()


class InterfaceManager:
    """接口管理器 - 统一管理所有短信接口"""

    def __init__(self, health_manager: Optional['InterfaceHealthManager'] = None):
        self.interfaces: List[SMSInterface] = []
        self.settings: Dict = {}
        self.health_manager = health_manager
        self.load_error: Optional[str] = None
        self._load_interfaces()

    def _load_interfaces(self):
        """加载外部接口配置；按异常类别记录原因，失败时回退到默认禁用测试接口"""
        config_path = Path(CONFIG_FILE)
        self.load_error = None
        if not config_path.exists():
            self.load_error = f"未找到配置文件 {config_path}"
            logger.warning(f"{self.load_error}，使用默认禁用测试接口")
            self._load_default_interfaces()
            return
        try:
            self.load_from_config(CONFIG_FILE)
        except json.JSONDecodeError as e:
            self.interfaces.clear()
            self.load_error = f"JSON 格式错误（第 {e.lineno} 行第 {e.colno} 列）: {e.msg}"
            logger.error(f"加载 {config_path.name} 失败[JSON 格式错误]: {self.load_error}")
        except UnicodeDecodeError as e:
            self.interfaces.clear()
            self.load_error = f"文件编码错误（需 UTF-8）: {e}"
            logger.error(f"加载 {config_path.name} 失败[编码错误]: {self.load_error}")
        except OSError as e:
            self.interfaces.clear()
            self.load_error = f"文件读取失败（{type(e).__name__}）: {e}"
            logger.error(f"加载 {config_path.name} 失败[文件读取错误]: {self.load_error}")
        except (KeyError, TypeError, ValueError) as e:
            self.interfaces.clear()
            self.load_error = str(e)
            logger.error(f"加载 {config_path.name} 失败[字段校验错误]: {self.load_error}")
        else:
            logger.info(f"✅ 从 {config_path.name} 加载了 {len(self.interfaces)} 个接口")
            return
        logger.warning("接口配置加载失败，已回退到默认禁用测试接口")
        self._load_default_interfaces()

    def _load_default_interfaces(self):
        """加载默认的最小接口集（仅用于测试）"""
        self.interfaces.append(SMSInterface(
            name="测试接口1",
            url="https://httpbin.org/post",
            headers={"Content-Type": "application/json"},
            data_template='{"phone":"{phone}"}',
            enabled=False  # 默认禁用，需要用户配置真实接口
        ))

    def get_enabled_interfaces(self) -> List[SMSInterface]:
        """获取所有启用的接口"""
        return [iface for iface in self.interfaces if iface.enabled]

    def get_weighted_tasks(self) -> List[SMSInterface]:
        """获取带权重的任务列表（智能调度优先）"""
        if self.health_manager:
            return self.health_manager.get_smart_weighted_tasks(self.interfaces)
        tasks = []
        for iface in self.get_enabled_interfaces():
            tasks.extend([iface] * iface.weight)
        return tasks

    def add_interface(self, interface: SMSInterface):
        """动态添加接口"""
        self.interfaces.append(interface)
        logger.info(f"添加接口: {interface.name}")

    def disable_interface(self, name: str):
        """禁用指定接口"""
        for iface in self.interfaces:
            if iface.name == name:
                iface.enabled = False
                logger.info(f"禁用接口: {name}")
                break

    def load_from_config(self, config_file: str):
        """从配置文件加载接口与运行参数；校验失败时抛出带具体位置/字段的 ValueError/JSONDecodeError/OSError"""
        with open(config_file, 'r', encoding='utf-8') as f:
            config = json.load(f)
        if not isinstance(config, dict):
            raise ValueError("配置根节点必须是 JSON 对象")
        if 'interfaces' not in config:
            raise ValueError("缺少 interfaces 列表")
        if not isinstance(config['interfaces'], list):
            raise ValueError("interfaces 必须是数组")

        settings_raw = config.get('settings')
        settings = {} if settings_raw is None else settings_raw
        if not isinstance(settings, dict):
            raise ValueError("settings 必须是对象")
        settings = dict(settings)
        settings['clash'] = normalize_clash_settings(settings.get('clash'))

        raw_timeout = settings.get('default_timeout', 5)
        if isinstance(raw_timeout, bool) or not isinstance(raw_timeout, int) or raw_timeout <= 0:
            raise ValueError(f"settings.default_timeout 必须是正整数: {raw_timeout!r}")
        raw_retries = settings.get('max_retries', 0)
        if isinstance(raw_retries, bool) or not isinstance(raw_retries, int) or raw_retries < 0:
            raise ValueError(f"settings.max_retries 必须是 >=0 的整数: {raw_retries!r}")
        default_timeout = raw_timeout
        default_retries = raw_retries
        raw_verify_tls = settings.get('verify_tls', True)
        if not isinstance(raw_verify_tls, bool):
            raise ValueError(f"settings.verify_tls 必须是 true/false: {raw_verify_tls!r}")
        default_verify_tls = raw_verify_tls

        loaded: List[SMSInterface] = []
        seen_names: Set[str] = set()
        for idx, iface_config in enumerate(config['interfaces'], start=1):
            if not isinstance(iface_config, dict):
                raise ValueError(f"第 {idx} 个接口配置必须是对象")
            name = iface_config.get('name')
            if not isinstance(name, str) or not name.strip():
                raise ValueError(f"第 {idx} 个接口缺少有效的 name（需为非空字符串）")
            name = name.strip()
            if name in seen_names:
                raise ValueError(f"第 {idx} 个接口 name 重复: {name}")
            seen_names.add(name)

            url = iface_config.get('url')
            if not isinstance(url, str) or not url.strip():
                raise ValueError(f"接口「{name}」缺少有效的 url（需为非空字符串）")

            headers = iface_config.get('headers')
            if headers is None:
                headers = {}
            if not isinstance(headers, dict):
                raise ValueError(f"接口「{name}」的 headers 必须是对象")
            params = iface_config.get('params')
            if params is None:
                params = {}
            if not isinstance(params, dict):
                raise ValueError(f"接口「{name}」的 params 必须是对象")

            raw_method = iface_config.get('method', 'POST')
            try:
                method = RequestMethod(str(raw_method).upper())
            except ValueError as e:
                raise ValueError(
                    f"接口「{name}」的 method 无效: {raw_method!r}（支持 GET/POST/PUT/DELETE）"
                ) from e

            raw_content_type = iface_config.get('content_type', 'application/json')
            try:
                content_type = ContentType(raw_content_type)
            except ValueError as e:
                raise ValueError(
                    f"接口「{name}」的 content_type 无效: {raw_content_type!r}"
                    "（支持 application/json、application/x-www-form-urlencoded、text/plain）"
                ) from e

            data_template = iface_config.get('data_template')
            if data_template is not None and not isinstance(data_template, str):
                raise ValueError(f"接口「{name}」的 data_template 必须是字符串或 null")

            raw_iface_timeout = iface_config.get('timeout', default_timeout)
            if isinstance(raw_iface_timeout, bool) or not isinstance(raw_iface_timeout, int) or raw_iface_timeout <= 0:
                raise ValueError(f"接口「{name}」的 timeout 必须是正整数: {raw_iface_timeout!r}")

            raw_enabled = iface_config.get('enabled', True)
            if not isinstance(raw_enabled, bool):
                raise ValueError(f"接口「{name}」的 enabled 必须是 true/false: {raw_enabled!r}")

            raw_weight = iface_config.get('weight', 1)
            if isinstance(raw_weight, bool) or not isinstance(raw_weight, int) or raw_weight < 1:
                raise ValueError(f"接口「{name}」的 weight 必须是 >=1 的整数: {raw_weight!r}")

            raw_iface_retries = iface_config.get('retries', default_retries)
            if isinstance(raw_iface_retries, bool) or not isinstance(raw_iface_retries, int) or raw_iface_retries < 0:
                raise ValueError(f"接口「{name}」的 retries 必须是 >=0 的整数: {raw_iface_retries!r}")

            raw_iface_verify = iface_config.get('verify_tls', default_verify_tls)
            if not isinstance(raw_iface_verify, bool):
                raise ValueError(f"接口「{name}」的 verify_tls 必须是 true/false: {raw_iface_verify!r}")

            loaded.append(SMSInterface(
                name=name,
                url=url.strip(),
                method=method,
                headers=headers,
                params=params,
                data_template=data_template,
                content_type=content_type,
                timeout=raw_iface_timeout,
                enabled=raw_enabled,
                weight=raw_weight,
                retries=raw_iface_retries,
                verify_tls=raw_iface_verify,
            ))

        if not loaded:
            raise ValueError("interfaces 列表为空")
        self.settings = settings
        self.interfaces.extend(loaded)


class ProgressTracker:
    """进度追踪器"""

    def __init__(self, total: int):
        self.total = total
        self.current = 0
        self.success = 0
        self.failed = 0
        self.progress_width = 30

    def update(self, success: bool):
        """更新进度"""
        self.current += 1
        if success:
            self.success += 1
        else:
            self.failed += 1

    def display(self):
        """显示进度条 - 原地更新不换行"""
        percent = int((self.current / self.total) * 100) if self.total > 0 else 0
        progress = int((self.current / self.total) * self.progress_width) if self.total > 0 else 0

        bar = f"{Fore.GREEN}{'█' * progress}{Fore.RED}{'░' * (self.progress_width - progress)}{Style.RESET_ALL}"

        # 使用 \r 回到行首，\033[K 清除到行尾的内容，避免残留字符
        sys.stdout.write(f"\r\033[K{Fore.CYAN}[{bar}] {percent}% | "
                        f"成功: {Fore.GREEN}{self.success}{Style.RESET_ALL} | "
                        f"失败: {Fore.RED}{self.failed}{Style.RESET_ALL} | "
                        f"任务: {self.current}/{self.total}")
        sys.stdout.flush()

    def reset(self):
        """重置进度"""
        self.current = 0
        self.success = 0
        self.failed = 0


class UIController:
    """用户界面控制器"""

    PHONE_PATTERN = re.compile(r'^1[3-9]\d{9}$')

    @staticmethod
    def print_logo():
        """打印Logo"""
        logo = f"""
{Fore.BLUE}+-----------------------------------+
{Fore.CYAN}|     SMSBoom Terminal Lite v2.3    |
{Fore.BLUE}+-----------------------------------+
{Fore.YELLOW}      抽象化重构版 - 更安全高效
{Style.RESET_ALL}
"""
        print(logo)

    @staticmethod
    def show_disclaimer():
        """显示免责声明"""
        text = (
            "⚠️  免责声明：本工具仅用于学习交流和安全测试\n"
            "请确保使用符合当地法律法规\n"
            "任何滥用行为导致的后果由使用者自行承担\n"
            "感谢上一个项目的作者：https://github.com/MallocPointer/SMSBoom-Terminal"
        )
        print(f"\n{Fore.RED}{Style.BRIGHT}{text}{Style.RESET_ALL}\n")

    @staticmethod
    def clear_screen():
        """清屏"""
        os.system('cls' if os.name == 'nt' else 'clear')

    @staticmethod
    def mask_phone(phone: str) -> str:
        """手机号脱敏显示"""
        if len(phone) < 7:
            return '****'
        return f"{phone[:3]}****{phone[7:]}"

    @staticmethod
    def get_phone_input() -> Optional[str]:
        """获取手机号输入"""
        while True:
            phone = input(f"{Fore.CYAN}请输入目标手机号 (输入q退出): {Style.RESET_ALL}").strip()

            if phone.lower() == 'q':
                return None

            if UIController.PHONE_PATTERN.fullmatch(phone):
                return phone

            print(f"{Fore.RED}✗ 请输入11位有效手机号（1开头，第二位为3-9）{Style.RESET_ALL}")

    @staticmethod
    def confirm_action(target: str) -> bool:
        """确认操作"""
        confirm = input(f"{Fore.YELLOW}即将开始操作，目标: {target}\n确认执行？(y/n): {Style.RESET_ALL}")
        return confirm.strip().lower() == 'y'


class SMSBoomEngine:
    """短信轰炸引擎 - 核心业务逻辑"""

    def __init__(self):
        self.health_manager = InterfaceHealthManager()
        self.interface_manager = InterfaceManager(health_manager=self.health_manager)
        self.ui = UIController()
        self.settings = self.interface_manager.settings
        self.is_running = False
        self.clash_service: Optional[ClashProxyService] = None
        self._clash_error: Optional[str] = None
        self._apply_log_level()
        self._init_clash_proxy()

    def _init_clash_proxy(self):
        """按 settings.clash 初始化 Clash 代理；未启用或不可用时保持直连（此时不启动自动切换线程）"""
        try:
            cfg = normalize_clash_settings(self.settings.get('clash'))
        except ValueError as e:
            self._clash_error = f"settings.clash 配置无效: {e}"
            logger.warning(f"{self._clash_error}，已保持直连")
            return

        if not cfg['enabled']:
            logger.info("Clash 代理未启用，所有请求将直连")
            return

        service = ClashProxyService(cfg)
        ok, message = service.initialize()
        if not ok:
            self.clash_service = None
            self._clash_error = message
            logger.warning(f"Clash 代理启用失败，已回退直连: {message}")
            return

        self.clash_service = service
        logger.info(f"Clash 代理已就绪: {message}")

    def _apply_log_level(self):
        """应用配置中的日志级别；无效值记录警告并保持默认 INFO"""
        raw_level = self.settings.get('log_level', 'INFO')
        level = str(raw_level).upper()
        if level in {'DEBUG', 'INFO', 'WARNING', 'ERROR', 'CRITICAL'}:
            logger.setLevel(level)
            for handler in logger.handlers:
                handler.setLevel(level)
        else:
            logger.warning(
                f"settings.log_level 无效[{raw_level!r}]，保持默认 INFO"
                "（可选 DEBUG/INFO/WARNING/ERROR/CRITICAL）"
            )

    def start(self):
        """启动程序"""
        try:
            self.ui.clear_screen()
            self.ui.print_logo()
            self.ui.show_disclaimer()
            if self.interface_manager.load_error:
                print(f"{Fore.YELLOW}⚠️  接口配置加载警告: {self.interface_manager.load_error}{Style.RESET_ALL}")
                print(f"{Fore.YELLOW}   已回退到默认禁用测试接口，当前无法发送请求；请检查 interfaces_complete.json 与 smsboom.log{Style.RESET_ALL}")
            if LOG_FILE_ERROR:
                print(f"{Fore.YELLOW}⚠️  日志文件不可写，日志已改输出到终端: {LOG_FILE_ERROR}{Style.RESET_ALL}")
            if self.clash_service:
                print(f"{Fore.GREEN}🌐 Clash 代理已启用: {self.clash_service.describe()}{Style.RESET_ALL}")
            elif self._clash_error:
                print(f"{Fore.YELLOW}⚠️  Clash 代理不可用，已回退直连: {self._clash_error}{Style.RESET_ALL}")

            # 获取手机号
            phone = self.ui.get_phone_input()
            if not phone:
                print(f"{Fore.YELLOW}程序已退出{Style.RESET_ALL}")
                return

            # 确认操作（脱敏展示）
            if not self.ui.confirm_action(UIController.mask_phone(phone)):
                print(f"{Fore.RED}操作已取消{Style.RESET_ALL}")
                return

            # 开始执行
            self._execute_campaign(phone)

        except KeyboardInterrupt:
            self.health_manager.save_cache()
            print(f"\n\n{Fore.RED}⚠️  程序被用户中断（健康数据已保存）{Style.RESET_ALL}")
        except EOFError:
            logger.warning("输入流已结束（EOF），程序退出")
            print(f"\n{Fore.YELLOW}⚠️  未检测到输入（输入流已结束），程序退出{Style.RESET_ALL}")
        except OSError as e:
            logger.exception(f"程序系统错误[{type(e).__name__}]: {e}")
            print(f"{Fore.RED}✗ 系统错误[{type(e).__name__}]: {e}（详情见 smsboom.log）{Style.RESET_ALL}")
        except Exception as e:
            logger.exception(f"程序异常[{type(e).__name__}]: {e}")
            print(f"{Fore.RED}✗ 程序错误[{type(e).__name__}]: {e}\n详情见 smsboom.log{Style.RESET_ALL}")
        finally:
            if self.clash_service:
                self.clash_service.stop()

    def _execute_campaign(self, phone: str):
        """执行短信发送活动"""
        cycle_count = 1
        try:
            request_delay = max(0.0, float(self.settings.get('delay_between_requests', 0.05)))
        except (TypeError, ValueError):
            request_delay = 0.05
            logger.warning("settings.delay_between_requests 无效（需为数字），已回退默认 0.05 秒")
        try:
            cycle_delay = max(0, int(self.settings.get('delay_between_cycles', 5)))
        except (TypeError, ValueError):
            cycle_delay = 5
            logger.warning("settings.delay_between_cycles 无效（需为整数），已回退默认 5 秒")

        # 启动前运行接口结构校验
        self.health_manager.run_health_probe(self.interface_manager.interfaces)
        input(f"{Fore.CYAN}按 Enter 开始执行...{Style.RESET_ALL}")

        if self.clash_service and self.clash_service.start():
            print(
                f"{Fore.GREEN}🔁 Clash 节点自动切换已启动（每 {self.clash_service.switch_interval} 秒切换一次）"
                f"{Style.RESET_ALL}"
            )

        while True:
            self.ui.clear_screen()
            self.ui.print_logo()

            # 显示状态
            print(f"{Fore.CYAN}{'='*50}")
            print(f"{Fore.MAGENTA}📱 目标号码: {UIController.mask_phone(phone)}")
            print(f"{Fore.MAGENTA}🔄 循环次数: {cycle_count}")
            if self.clash_service:
                node = self.clash_service.current_node or '未知'
                print(f"{Fore.MAGENTA}🌐 代理模式: Clash（当前节点: {node}）")
                logger.debug(f"第 {cycle_count} 轮 Clash 当前节点: {node}")
            else:
                print(f"{Fore.MAGENTA}🌐 代理模式: 直连")
            print(f"{Fore.CYAN}{'='*50}{Style.RESET_ALL}\n")

            # 获取智能调度任务列表
            tasks = self.interface_manager.get_weighted_tasks()
            random.shuffle(tasks)

            if not tasks:
                print(f"{Fore.RED}⚠️  没有可用的接口任务！请检查接口配置和健康状态{Style.RESET_ALL}")
                input(f"{Fore.YELLOW}按 Enter 退出...{Style.RESET_ALL}")
                return

            # 创建进度追踪器
            tracker = ProgressTracker(len(tasks))
            round_results: List[Tuple[str, bool]] = []

            start_time = time.time()

            # 执行任务
            for task in tasks:
                proxies = self.clash_service.get_proxy() if self.clash_service else None
                success = task.send(phone, proxies=proxies)
                tracker.update(success)
                tracker.display()
                round_results.append((task.name, success))

                # 小延迟避免过快请求（来自配置 settings.delay_between_requests）
                if request_delay:
                    time.sleep(request_delay)

            # 本轮完成
            elapsed = time.time() - start_time
            success_rate = (tracker.success / tracker.total * 100) if tracker.total else 0.0
            print(f"\n\n{Fore.CYAN}✓ 本轮完成")
            print(f"{Fore.CYAN}⏱️  耗时: {Fore.YELLOW}{elapsed:.2f}秒")
            print(f"{Fore.CYAN}📊 成功率: {Fore.GREEN}{success_rate:.1f}%")

            # 更新健康数据并打印报告
            self.health_manager.update_after_round(round_results)
            self.health_manager.print_health_report()

            print(f"{Fore.CYAN}即将开始下一轮...{Style.RESET_ALL}")

            # 倒计时（来自配置 settings.delay_between_cycles）
            for i in range(cycle_delay, 0, -1):
                sys.stdout.write(f"\r{Fore.YELLOW}⏳ 等待: {i}秒{Style.RESET_ALL} ")
                sys.stdout.flush()
                time.sleep(1)

            cycle_count += 1

    def add_custom_interface(self, config: Dict):
        """添加自定义接口（字段与配置文件保持一致）"""
        interface = SMSInterface(
            name=config['name'],
            url=config['url'],
            method=RequestMethod(config.get('method', 'POST')),
            headers=config.get('headers') or {},
            params=config.get('params') or {},
            data_template=config.get('data_template'),
            content_type=ContentType(config.get('content_type', 'application/json')),
            timeout=int(config.get('timeout', 5)),
            enabled=bool(config.get('enabled', True)),
            weight=int(config.get('weight', 1)),
            retries=max(0, int(config.get('retries', 0))),
            verify_tls=bool(config.get('verify_tls', True)),
        )
        self.interface_manager.add_interface(interface)


def main():
    """主函数"""
    engine = SMSBoomEngine()
    engine.start()


if __name__ == "__main__":
    main()
