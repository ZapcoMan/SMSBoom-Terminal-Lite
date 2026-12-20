# 代码架构说明

本文档汇集原 README 中关于代码结构、核心组件、调度算法、错误处理与 Clash 代理集成的详细内容。项目入口为 `SMSBoom_Refactored.py`（单文件，1510 行）。

## 核心组件

采用面向对象设计，主要包含 8 个核心类（`SMSInterface`、`InterfaceHealthManager`、`InterfaceManager`、`ProgressTracker`、`UIController`、`SMSBoomEngine`、`ClashAPI`、`ClashProxyService`），以及 3 个枚举（`RequestMethod`、`ContentType`、`InterfaceGrade`）与 1 个数据类（`HealthStatus`）：

### 1. SMSInterface - 短信接口配置类

- 封装单个短信接口的完整配置
- 支持 GET/POST/PUT/DELETE 多种请求方法、URL 参数（`params`）与请求体模板
- 内置 `{phone}` 占位符替换机制与 `${VAR}` 环境变量展开（先展开环境变量，再替换 `{phone}`）
- 自动处理 JSON（含 `""{{...}}""` 历史格式归一化）、表单与纯文本三种内容类型
- 自动合并 URL 路径中的重复斜杠、剔除手写的 `Content-Length`
- 支持按异常类型决定是否重试（`retries`）与 TLS 校验开关（`verify_tls`，默认开启）
- `build_request()` 生成请求参数；`send(phone, proxies=None)` 发起请求并通过 `_evaluate_response_detail()` 返回判定结果与失败原因，`_evaluate_response()` 保留为布尔包装；`proxies` 非空时附加到请求配置中（经 Clash 代理），并在失败日志标注 `（Clash 代理）`

### 2. InterfaceHealthManager - 健康管理器

- 在用户确认手机号后、开始发送请求前执行接口**结构校验**（方法名为 `run_health_probe`，但只做 URL/模板/占位符/环境变量的本地静态检查，不发任何网络请求，不是联网探活）
- 记录每次请求结果，按**最近 20 次滑动窗口**计算成功率并评级
- 动态权重：A=3.0、B=1.5、C=0.5、D=0.0；D 级权重为 0，直接跳过不调度
- 连续失败达到 3 次时，A/B 级降级为 C 观察
- 每轮结束后原子写入 `interface_health_cache.json`；加载时区分编码/IO/JSON/字段错误，单条损坏记录跳过而不影响其余条目

### 3. InterfaceManager - 接口管理器

- 从脚本同目录的 `interfaces_complete.json` 加载接口与 `settings`
- 加载前做字段级校验（名称唯一、URL、方法、内容类型、headers/params 类型、timeout、weight、retries、布尔开关及 settings 数值范围），错误信息带具体接口名/序号与字段名
- 加载失败时按 JSON 格式/编码/文件读取/字段校验分类记录日志，保存 `load_error` 并在终端显示警告，回退到默认禁用测试接口
- 管理接口的启用/禁用状态，提供动态添加/禁用接口的 API
- 支持权重调度（每个接口的 `weight` 与健康动态权重相乘）

### 4. ProgressTracker - 进度追踪器

- 实时计算成功率和失败率
- 原地更新进度条（不换行）
- 彩色显示（绿色成功/红色失败）

### 5. UIController - 界面控制器

- Logo 和免责声明显示
- 打字机效果输出
- 手机号格式验证（`^1[3-9]\d{9}$`）
- 操作确认机制（脱敏展示号码）
- 跨平台清屏功能

### 6. SMSBoomEngine - 主引擎（协调器）

- 整合所有组件
- 控制程序主流程
- 管理循环执行逻辑，读取 `settings` 中的延迟/日志级别/TLS 配置；延迟或 `log_level` 无效时记录警告并回退默认值
- 初始化 Clash 代理（`_init_clash_proxy()`）：未启用或不可用时回退直连；启动界面显示代理状态；用户按 Enter 后启动自动切换线程，每个任务把当前 `proxies` 传入 `task.send()`
- 启动时在终端提示配置加载警告、日志回退状态与 Clash 代理状态
- 分类处理程序级异常：`Ctrl+C`（保存健康缓存）、`EOFError`（无输入退出）、`OSError`（系统/文件错误）、其他 `Exception`（记录堆栈并显示异常类型与日志位置）；`finally` 中停止 Clash 自动切换线程
- 启动界面显示状态行（目标号码、循环次数、代理模式：Clash/直连）

## 设计优势

- ✅ **配置与代码分离** - 修改接口无需改动代码
- ✅ **高内聚低耦合** - 每个类职责单一明确
- ✅ **类型安全** - 使用 Python 类型提示和数据类
- ✅ **组件独立** - 各类职责单一，便于分别验证（当前仓库未附自动化单元测试）
- ✅ **可扩展性强** - 轻松添加新接口或功能模块

## Clash 代理集成

### 7. ClashAPI - 控制 API 客户端

- 通过关闭 `trust_env` 的 `requests.Session` 访问 Clash 外部控制 API（默认 `http://127.0.0.1:9090`），避免继承系统代理环境变量
- `get_proxies()` 获取全部代理/策略组；`switch_proxy(group, node)` 调用 `PUT /proxies/{group}` 切换节点；`auto_detect_group()` 优先 `Proxy`/`PROXY`/`全局`/`GLOBAL`，否则第一个 `Selector` 组
- 配置了 `secret` 时附加 `Authorization: Bearer <secret>` 头；`secret` 支持 `${VAR}` 展开

### 8. ClashProxyService - 代理服务

- 配置经 `normalize_clash_settings()` 校验并补全默认值；`initialize()` 先探测 `proxy_host:proxy_port` 端口，再探测控制 API、策略组、节点列表与当前节点
- 端口不可连接：返回不可用并回退直连；控制 API 不可用或无可用策略组：仍保留代理端口按固定节点发送，仅禁用自动切换并记录警告
- `get_proxy()` 返回 `{'http': 'http://host:port', 'https': 'http://host:port'}`；`start()/stop()` 管理后台自动切换线程（`Event.wait(switch_interval)`），`switch_node(node=None)` 可手动切换节点
- 自动切换线程名为 `clash-auto-switch`（daemon），退出时 `stop()` 设置事件、等待线程结束并关闭控制 API 会话

### 请求流程

1. `SMSBoomEngine.__init__()` 中 `_init_clash_proxy()` 读取 `settings.clash`：未启用保持直连；启用则创建 `ClashProxyService` 并探测，失败时记录 `_clash_error` 供启动界面提示
2. 启动界面显示 Clash 状态（已启用/不可用回退直连）；用户按 Enter 开始后，如满足 `auto_switch`、控制 API 可用且节点非空则启动自动切换线程
3. 主循环每个任务调用 `clash_service.get_proxy()`，以 `task.send(phone, proxies=proxies)` 传给 `requests`；未启用/不可用则为 `None` 直连
4. `start()` 的 `finally` 中调用 `clash_service.stop()`，确保 `Ctrl+C`、无可用任务或异常退出时都会停止线程

## 错误处理与异常分类

程序把错误分为配置加载、请求发送、响应判定、健康缓存读写、日志与程序级异常几类，日志统一采用 `[类别]` 标记并给出处理建议；日志中的手机号与常见凭据参数会脱敏。

### 配置加载与字段校验

`InterfaceManager.load_from_config()` 在加载 `interfaces_complete.json` 时校验：

- 根节点为对象，且 `interfaces` 为数组、`settings` 为对象；
- `settings.default_timeout` 为正整数、`max_retries` 为 `>=0` 整数、`verify_tls` 为布尔；`settings.clash` 为对象，`enabled`/`auto_switch` 为布尔、`api_url` 以 `http(s)://` 开头、`secret`/`proxy_host`/`group` 为字符串、`proxy_port` 为 1-65535 整数、`switch_interval` 为 `>=1` 整数；
- 接口 `name` 非空且不重复、`url` 非空字符串、`headers`/`params` 为对象（缺省按空对象）、`method` 为 GET/POST/PUT/DELETE（忽略大小写）、`content_type` 为支持的三种之一、`data_template` 为字符串或 null；
- 接口 `timeout` 为正整数（缺省取 settings）、`enabled`/`verify_tls` 为布尔、`weight` 为 `>=1` 整数、`retries` 为 `>=0` 整数。

加载错误分类：

| 日志标记 | 触发情形 | 处理与提示 |
|----------|----------|------------|
| `[JSON 格式错误]` | 配置文件不是合法 JSON | 记录行列号与原因，回退默认禁用测试接口，终端显示警告 |
| `[编码错误]` | 文件不是 UTF-8 | 同上 |
| `[文件读取错误]` | 文件缺失/权限/IO 错误 | 同上 |
| `[字段校验错误]` | 上述字段约束不满足 | 日志与终端提示带具体接口序号/名称与字段名 |

### 请求异常分类与重试

`classify_request_exception()` 对 `requests.RequestException` 分类，`send()` 依据分类决定是否重试：

| 异常类别（日志标记） | 典型异常 | 是否重试 | 提示方向 |
|----------------------|----------|----------|----------|
| `连接超时` / `读取超时` / `请求超时` | `ConnectTimeout`、`ReadTimeout`、`Timeout` | ✅ | 检查网络或增大接口 `timeout` |
| `连接被拒绝` | `ConnectionError` 含 refused | ✅ | 确认目标服务是否可用 |
| `连接被重置` | `ConnectionError` 含 reset/aborted/broken pipe/remote closed | ✅ | 可能被风控或临时断开，可稍后重试 |
| `连接失败` | 其他 `ConnectionError` | ✅ | 检查网络、代理或目标服务 |
| `TLS/SSL 错误` | `SSLError` 或含 ssl/certificate 的连接错误 | ❌ | 检查系统时间/代理/证书，确认站点可信后再考虑关闭 `verify_tls` |
| `代理连接失败` | `ProxyError` | ❌ | 检查系统/环境变量代理配置；启用 Clash 时确认 Clash 已运行、`proxy_port` 与控制 API 配置正确 |
| `域名解析失败` | `ConnectionError` 含 DNS 解析失败特征 | ❌ | 检查域名、DNS 或网络 |
| `重定向过多` | `TooManyRedirects` | ❌ | 检查 URL 是否失效或跳转验证页 |
| `URL 配置错误` | `InvalidURL`/`MissingSchema`/`InvalidSchema`/`URLRequired` | ❌ | 检查 `url` 格式 |
| `请求异常` | 其他 `RequestException` | ❌ | 查看日志中的异常类型并检查接口配置 |

- 可重试类别在剩余次数内按 `min(0.5 × 已尝试序号, 2.0)` 秒等待后重试，日志格式含 `[类别]（第 x/y 次尝试）` 与建议；总计最多 `retries + 1` 次尝试。
- 不可重试类别只尝试一次，日志标注“不重试”。
- 请求构建异常会被 `send()` 捕获并记为 `[配置错误]`（如占位符、模板或字段类型问题），不重试、不中断其他接口。
- HTTP 响应（包括非 `200/201/204` 或业务失败）不触发重试；日志记为 `[响应异常]`。
- 任何未预期的请求阶段异常会记为 `[未预期异常]` 并仅使该接口本次请求失败。

### 响应判定提示

`_evaluate_response_detail()` 返回 `(是否成功, 原因)`，失败时日志只记录不敏感的失败依据，不输出响应正文：

- 状态码不在 `200/201/204` → `HTTP 状态码 X 不在允许范围 200/201/204`
- 业务字段明确失败 → `业务字段 code=... 不在 0/1/200 内`、`业务字段 success=false` 等
- 提示字段含失败词 → `业务提示字段 msg 含失败文案`

### 健康缓存读写

- **读取**：区分文件不存在（使用初始状态）、编码错误、IO 错误、JSON 格式错误（带行列号）、顶层结构无效；以上导致忽略旧缓存并重新建立。单条记录字段异常只跳过该条并汇总数量，其余记录继续加载。
- **写入**：先写 `interface_health_cache.json.tmp`，成功后用 `os.replace()` 原子替换，最后清理残留临时文件；失败分类为 `[权限不足]`、`[文件写入错误]`、`[序列化错误]`，只记录错误不中断主循环。

### 日志与程序级提示

- 日志文件 `smsboom.log` 无法创建/写入时回退到标准错误输出，并在启动界面显示警告。
- 日志中的手机号与 `token/openid/key/secret/password/sessionid/authorization` 查询参数会掩码为 `***`，单条异常信息最多保留 200 字符。
- `.env` 读取失败（IO/编码）记录警告并继续，缺失环境变量的接口在结构校验阶段跳过。
- 结构校验阶段单个接口出现异常时记为 `结构校验异常`，不会导致整个校验中断。
- 主引擎按 `KeyboardInterrupt`、`EOFError`、`OSError`、`Exception` 分别处理；未知异常使用 `logger.exception` 记录完整堆栈，终端只展示异常类型与“详情见 smsboom.log”。

## 健康评级与调度算法

### 等级与动态权重

| 健康等级 | 判定条件（最近 20 次窗口成功率） | 动态权重 `dynamic_weight` | 每轮次数（`weight=1` 时） |
|----------|----------------------------------|---------------------------|---------------------------|
| A | ≥ 70% | 3.0 | 3 次 |
| B | ≥ 40% | 1.5 | 2 次 |
| C | ≥ 15%，或 A/B 级连续失败 3 次后观察 | 0.5 | 1 次 |
| D | < 15%，或结构校验无效 | 0.0 | **0 次（跳过）** |

补充规则：

- 结构无效的接口固定为 D 级、权重 0，不参与调度；首次运行尚无记录的接口初始为 B 级。
- 评级优先使用最近 20 次 `recent_results` 窗口；还没有窗口数据时退回累计成功率 `success_count / (success_count + fail_count)`。
- 实际每轮任务次数：`max(1, round(iface.weight × dynamic_weight))`，再由 `random.shuffle` 打乱顺序。

### 健康缓存结构

`interface_health_cache.json` 顶层字段：

| 字段 | 说明 |
|------|------|
| `last_updated` | 最近一次写入时间 |
| `total_interfaces` | 缓存中的接口条目数 |
| `interfaces` | 以接口名为键的健康状态对象 |

单个接口的缓存字段：

| 字段 | 类型 | 说明 |
|------|------|------|
| `success_count` / `fail_count` | int | 生命周期累计成功 / 失败次数 |
| `success_rate` | float | 当前展示用成功率（优先窗口值） |
| `grade` | string | `A` / `B` / `C` / `D` |
| `structurally_valid` | bool | 结构校验是否通过 |
| `last_success` | bool | 最近一次请求是否成功 |
| `consecutive_fails` | int | 连续失败次数 |
| `dynamic_weight` | float | 动态健康权重 |
| `recent_results` | bool[] | 最近 20 次结果窗口 |

## 请求成功判定逻辑

`SMSInterface._evaluate_response()` 采用“HTTP 状态 + 业务信号”双重判定：

1. HTTP 状态码必须为 `200`、`201` 或 `204`，否则判失败；
2. 响应体不是 JSON（`ValueError`）时，按 HTTP 状态判成功；
3. 响应体是 JSON 对象时，按保守规则检测明确失败信号，命中任一项即判失败：
   - `success`/`ok`/`result`/`state` 为布尔 `false`；
   - `code`/`status`/`errcode`/`errCode`/`ret`/`retcode`/`resultCode`：布尔 `false`、不在 `{0, 1, 200}` 内的整数或纯数字字符串、或字符串 `fail`/`false`/`error`；字符串 `ok`/`success`/`true`（不区分大小写）视为通过，其他非数字字符串不据此判失败；
   - `msg`/`message`/`errmsg`/`errMsg`/`tip` 包含"失败/错误/异常/频繁/限制/非法/无效"或英文 `fail`/`error`/`invalid`/`limit`/`frequent`/`denied`，且同一文本不含"成功"或 `success`。
4. 非字典 JSON（数组、字符串等）直接判成功；JSON 对象不含上述失败信号时也判成功。

## 重试机制

仅对分类为可重试的 `requests.RequestException`（连接/读取/请求超时、连接被拒绝/重置/一般连接失败）重试，规则见上文「请求异常分类与重试」表：首次请求之外最多再重试 `retries` 次（总计最多 `retries + 1` 次尝试），重试间隔为 `min(0.5 × 尝试序号, 2.0)` 秒；TLS/代理/域名解析/重定向/URL 配置等错误不重试。HTTP 响应（包括非 `200/201/204` 状态和业务失败）不会触发重试。

## 日志

- 日志文件固定为脚本同目录的 `smsboom.log`，由 `.gitignore` 的 `*.log` 忽略
- 默认只写文件，不输出到控制台，避免干扰进度条；日志文件无法写入时回退到 stderr 并在启动时提示
- 日志包含错误分类标记、尝试次数与处理建议；程序级未知异常通过 `logger.exception` 记录堆栈
- 日志对手机号与常见凭据参数做掩码，响应判定失败不记录响应正文
- `settings.log_level` 在引擎初始化时应用到 logger 与 handler；无效值记录警告并保持默认 `INFO`
- `delay_between_requests` / `delay_between_cycles` 类型无效时记录警告并回退默认值（0.05 秒 / 5 秒）
