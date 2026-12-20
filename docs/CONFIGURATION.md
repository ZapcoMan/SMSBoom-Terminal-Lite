# 配置说明

本文档汇集原 README 中关于接口配置字段、全局参数、凭据与调度权重的详细说明。当前仓库的 `interfaces_complete.json` 已精简为 9 个接口，`total_interfaces` 为 9。

## 接口配置文件

所有短信接口配置在 `interfaces_complete.json` 中，顶层字段如下：

| 字段 | 当前值 | 说明 |
|------|--------|------|
| `version` | `"2.0"` | 配置版本 |
| `description` | 文本 | 配置说明 |
| `last_updated` | `"2026-12-20"` | 配置更新日期 |
| `total_interfaces` | `9` | 接口条目数 |
| `statistics` | 对象 | 配置附带的说明性统计，程序运行时不读取；当前值为中文命名接口 2、request_url 1、send_sms 2、send_request 4、启用且结构有效 8、其中待配置环境变量 1、已禁用(结构无效) 1。其中"待配置环境变量""已禁用(结构无效)"为历史统计口径，与当前 9 条接口 `enabled` 均为 `true`、唯一环境变量已配置的实际情况不完全一致，实际调度以运行前的结构校验结果为准 |
| `settings` | 对象 | 全局运行参数，见下文 |
| `interfaces` | 数组 | 接口条目列表 |

接口条目示例（为简洁仅保留部分请求头；实际 `短信8` 配置的 `headers` 字段更多，凭据以 `${VAR}` 占位）：

```json
{
  "name": "短信8",
  "url": "https://www.zzsbzswfwzx.cn/zzby/ServerCommand/%E5%8F%91%E9%80%81%E7%9F%AD%E4%BF%A1",
  "method": "POST",
  "headers": {
    "Content-Type": "application/json",
    "Referer": "https://www.zzsbzswfwzx.cn/zzby/denglu?openid=${SMSBOOM_I08_REFERER_OPENID}"
  },
  "data_template": "\"\"{{\"Phone\":\"{phone}\"}}\"\"",
  "content_type": "application/json",
  "timeout": 5,
  "enabled": true,
  "weight": 1
}
```

### 配置项说明

| 字段 | 类型 | 必填 | 说明 |
|------|------|------|------|
| `name` | string | ✅ | 接口名称（用于日志和显示，非空且需唯一，重复会导致加载失败） |
| `url` | string | ✅ | 请求 URL，非空，支持 `{phone}` 与 `${VAR}` 占位符 |
| `method` | string | ❌ | HTTP 方法：GET/POST/PUT/DELETE（忽略大小写，默认 POST） |
| `headers` | object | ❌ | 请求头字典，值支持 `${VAR}` 展开（凭据值写 `${SMSBOOM_...}`） |
| `params` | object | ❌ | URL 查询参数字典，值支持 `{phone}` / `${VAR}` |
| `data_template` | string | ❌ | 请求体模板，支持 `{phone}` / `${VAR}` 占位符；须为字符串或 null |
| `content_type` | string | ❌ | 内容类型：`application/json`、`application/x-www-form-urlencoded` 或 `text/plain` |
| `timeout` | integer | ❌ | 正整数超时时间（秒），默认取 `settings.default_timeout` |
| `enabled` | boolean | ❌ | 是否启用该接口（必须为 `true`/`false`），默认 `true` |
| `weight` | integer | ❌ | 权重（每轮基础调用次数），须为 `>=1` 的整数，默认 1 |
| `retries` | integer | ❌ | 可重试类异常（超时、连接拒绝/重置/一般连接失败）的重试次数，须为 `>=0` 的整数，默认取 `settings.max_retries`；TLS/代理/域名解析/重定向/URL 配置等错误不重试 |
| `verify_tls` | boolean | ❌ | 是否校验 TLS 证书（必须为 `true`/`false`），默认取 `settings.verify_tls`（`true`） |

### 配置加载校验与错误提示

`InterfaceManager.load_from_config()` 会先校验配置文件结构再加载；校验失败时不会带着坏配置运行，而是记录日志、在启动界面显示黄色警告并回退到默认禁用测试接口：

| 日志分类 | 触发情形 | 提示内容 |
|----------|----------|----------|
| `[JSON 格式错误]` | 配置文件不是合法 JSON | 给出第几行第几列与解析错误信息 |
| `[编码错误]` | 文件不是 UTF-8 编码 | 提示文件编码错误 |
| `[文件读取错误]` | 文件缺失、权限不足或 IO 异常 | 提示异常类型与路径 |
| `[字段校验错误]` | `settings` 或接口字段类型/取值不合法、`name` 重复、接口不是对象等 | 指出第几个接口/接口名与具体字段，例如 `接口「短信8」的 weight 必须是 >=1 的整数: 0`、`第 2 个接口 name 重复: 短信8` |

顶层还要求根节点为对象、`interfaces` 为数组且非空、`settings` 为对象；`settings` 的 `default_timeout` 须为正整数、`max_retries` 须为 `>=0` 整数、`verify_tls` 须为布尔，`settings.clash` 的字段校验见下文「Clash 代理（`settings.clash`）」。详细日志与异常分类见 [ARCHITECTURE.md](ARCHITECTURE.md#错误处理与异常分类)。

## 全局运行参数（`settings`）

`interfaces_complete.json` 当前的 `settings`：

| 字段 | 当前值 | 说明 |
|------|--------|------|
| `default_timeout` | 5 | 接口未单独指定时的超时秒数；加载时校验为正整数 |
| `max_retries` | 3 | 可重试类异常（见「配置项说明」中的 `retries`）的重试次数；加载时校验为 `>=0` 整数 |
| `delay_between_requests` | 0.05 | 每个任务执行后的间隔秒数；类型无效时记录警告并回退 0.05 |
| `delay_between_cycles` | 5 | 每轮结束后的倒计时秒数；类型无效时记录警告并回退 5 |
| `enable_logging` | true | 保留字段，当前代码未读取；日志始终启用，优先写入 `smsboom.log`，不可写时回退终端 stderr |
| `log_level` | `INFO` | 日志级别：DEBUG/INFO/WARNING/ERROR/CRITICAL；无效值记录警告并保持默认 INFO |
| `verify_tls` | true | 全局 TLS 校验证书开关；加载时校验为布尔值 |
| `clash` | 对象（`enabled=false`） | 可选 Clash 代理配置，加载时按字段校验类型与范围，详见下一节 |

## Clash 代理（`settings.clash`）

项目默认直连；将 `settings.clash.enabled` 设为 `true` 后，`SMSInterface.send()` 会给每个请求附加 `proxies`，经 Clash 本地 HTTP 代理发出。字段如下：

| 字段 | 当前值/默认值 | 说明 |
|------|---------------|------|
| `enabled` | false | 是否启用 Clash 代理；加载时校验为布尔。`false` 时不创建代理服务，全部请求直连 |
| `api_url` | `http://127.0.0.1:9090` | Clash 外部控制 API（`external-controller`），须以 `http://` 或 `https://` 开头 |
| `secret` | 空字符串 | 控制 API 的 Bearer 密钥；支持 `${VAR}` 占位（从系统环境变量或同目录 `.env` 展开）；为空则不发送 Authorization 头 |
| `proxy_host` | `127.0.0.1` | Clash HTTP 代理监听地址（非空字符串） |
| `proxy_port` | `7899` | Clash HTTP 代理端口（1-65535 整数，需与 Clash 配置的 `mixed-port`/`port` 一致） |
| `auto_switch` | true | 是否启动后台线程定时切换节点（布尔） |
| `switch_interval` | 30 | 自动切换间隔秒数（`>=1` 整数）；到时间后切换到策略组节点列表的下一个节点 |
| `group` | `""` | 策略组名；空串表示自动探测（优先 `Proxy`/`PROXY`/`全局`/`GLOBAL` 中的 `Selector` 组，否则第一个 `Selector` 组） |

配置示例（位于 `interfaces_complete.json` 的 `settings` 中）：

```json
"clash": {
  "enabled": true,
  "api_url": "http://127.0.0.1:9090",
  "secret": "",
  "proxy_host": "127.0.0.1",
  "proxy_port": 7899,
  "auto_switch": true,
  "switch_interval": 30,
  "group": ""
}
```

行为说明：

- **启动探测**：`SMSBoomEngine` 初始化时检测 `proxy_host:proxy_port` 端口连通性；不可连接则记录警告、启动界面显示黄色提示并**回退直连**，不会因 Clash 未启动导致全部请求失败。
- **控制 API 异常**：端口可连接但控制 API 不可用，或未找到 `Selector` 策略组/节点列表为空时，仍使用固定代理端口发送请求，但禁用自动切换并在界面/日志提示。
- **自动切换**：用户按 Enter 开始执行后，若 `auto_switch=true`、控制 API 可用且节点非空，后台线程每 `switch_interval` 秒调用 `PUT /proxies/{group}` 切换到下一个节点；切换失败只记警告不中断主循环；退出或 `Ctrl+C` 时停止线程。
- **请求关联**：`SMSInterface.send(phone, proxies=...)` 会把代理字典传给 `requests`，失败日志标注 `（Clash 代理）`；代理连接失败归类为 `代理连接失败`（不重试）。
- **API 访问隔离**：调用本地控制 API 的会话关闭 `trust_env`，不会继承 `HTTP_PROXY`/`HTTPS_PROXY` 环境变量。
- **配置校验**：`settings.clash` 必须为对象，字段类型/范围不合法时在加载阶段抛出 `[字段校验错误]`（携带具体字段名），例如 `settings.clash.proxy_port 必须是 1-65535 的整数`。

## 占位符使用

- **URL 中的占位符**：`https://api.example.com/send?phone={phone}`
- **请求体中的占位符**：`{"mobile": "{phone}"}`
- **URL 参数中的占位符**：`params` 的值中同样支持 `{phone}`
- **凭据占位符**：请求头/URL/模板中的 `${SMSBOOM_I08_REFERER_OPENID}` 会从环境变量或同目录 `.env` 读取

处理顺序为：先展开 `${VAR}` 环境变量，再替换 `{phone}`。若接口在 URL、`params` 和 `data_template` 中都没有 `{phone}`，结构校验会判定无效并跳过，不会发出请求。

## 结构校验规则

在用户确认手机号后、开始请求前会执行一次本地静态检查（方法名 `run_health_probe`，不发网络请求，不是联网探活），判定项包括：

- URL 非空且以 `http://` 或 `https://` 开头（不校验主机名、连通性或接口是否真的可用）；
- `data_template` 非空时按 `content_type` 检查：
  - `application/json`：归一化模板并将 `{phone}` 替换为测试号码后，能否被 `json.loads` 解析为合法 JSON；
  - `application/x-www-form-urlencoded`：内容长度需大于 1，且不能是 `{`、`,`、`{phone}` 等明显无效值；
  - `text/plain`：内容长度需大于 1；
  - 同时要求 URL、`params`、模板中至少一处包含 `{phone}`（模板为空时则要求 URL 或 `params` 含 `{phone}`）；
- 配置中引用的 `${VAR}` 环境变量是否全部存在（从系统环境或同目录 `.env` 展开）。

校验结果写回 `interface_health_cache.json` 的 `structurally_valid`；未通过的接口记录为 D 级、权重 0，不参与调度。通过结构校验只代表配置格式正确，接口是否真的可用仍需实际请求后由健康统计体现。

## 禁用接口

如果某个接口失效，只需在配置文件中设置：

```json
{
  "name": "失效接口",
  "enabled": false
}
```

当前 `interfaces_complete.json` 中 9 条接口的 `enabled` 均为 `true`，但 `request_url9` 的 URL 残留 JS 片段 `phone=' + phone + '` 而不是 `{phone}`，结构校验不通过，因此实际每轮只调度其余 8 个接口。

## 调整调用频率

通过 `weight` 参数控制每个接口的基础调用次数，实际每轮次数为 `max(1, round(weight × 健康动态权重))`：

```json
{
  "name": "高频接口",
  "weight": 3
}
```

| 健康等级 | 动态权重 | 每轮次数（`weight=1` 时） |
|----------|----------|---------------------------|
| A（成功率 ≥ 70%） | 3.0 | 3 次 |
| B（成功率 ≥ 40%） | 1.5 | 2 次 |
| C（成功率 ≥ 15%） | 0.5 | 1 次 |
| D（成功率 < 15% 或结构无效） | 0.0 | **0 次（跳过）** |

## 凭据与环境变量

- 接口配置中不保存明文 Cookie/Token/签名，统一写成 `${SMSBOOM_Ixx_*}` 占位。
- 程序启动时读取脚本同目录的 `.env`（`KEY=VALUE`，忽略空行与 `#` 注释），**不覆盖已存在的系统环境变量**；读取失败（IO 或编码错误）会记录警告并继续。
- 当前精简后的 9 个接口中，只有「短信8」引用 `${SMSBOOM_I08_REFERER_OPENID}`，因此 `.env` 与 `.env.example` 都只保留这 1 个变量；`.env` 内已填好真实值并随仓库提交，克隆后可直接运行。
- 早期版本曾外置 47 个凭据变量；接口精简后其余 46 个变量已从 `.env` / `.env.example` 中删除。
- 若某个接口引用的变量缺失，结构校验阶段会标记"缺少环境变量"并跳过，不会发出带空凭据的半截请求。
- `.env` 含真实第三方凭据，请仅在可信/私有仓库中传播；如凭据外泄，请到对应平台重置/轮换。

## 健康缓存字段

`interface_health_cache.json` 保存运行期间的健康状态，结构与含义见 [ARCHITECTURE.md](ARCHITECTURE.md#健康缓存结构)。

容错行为：读取时若出现编码/IO/JSON 格式/顶层结构错误，会记录对应分类警告并忽略旧缓存重新建立；单条记录字段无效时只跳过该条并汇总数量，其余记录继续加载。写入采用“先写 `.tmp` 再 `os.replace()` 原子替换”，失败时按 `[权限不足]`、`[文件写入错误]`、`[序列化错误]` 记录错误，不中断主循环。
