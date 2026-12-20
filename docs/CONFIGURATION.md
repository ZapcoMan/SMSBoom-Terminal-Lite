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
| `name` | string | ✅ | 接口名称（用于日志和显示，需唯一） |
| `url` | string | ✅ | 请求 URL，支持 `{phone}` 与 `${VAR}` 占位符 |
| `method` | string | ❌ | HTTP 方法：GET/POST/PUT/DELETE（默认 POST） |
| `headers` | object | ❌ | 请求头字典（凭据值写 `${SMSBOOM_...}`） |
| `params` | object | ❌ | URL 查询参数字典，值支持 `{phone}` / `${VAR}` |
| `data_template` | string | ❌ | 请求体模板，支持 `{phone}` 占位符 |
| `content_type` | string | ❌ | 内容类型：`application/json`、`application/x-www-form-urlencoded` 或 `text/plain` |
| `timeout` | integer | ❌ | 超时时间（秒），默认取 `settings.default_timeout` |
| `enabled` | boolean | ❌ | 是否启用该接口，默认 `true` |
| `weight` | integer | ❌ | 权重（每轮基础调用次数），默认 1 |
| `retries` | integer | ❌ | 连接类错误重试次数，默认取 `settings.max_retries` |
| `verify_tls` | boolean | ❌ | 是否校验 TLS 证书，默认取 `settings.verify_tls`（`true`） |

## 全局运行参数（`settings`）

`interfaces_complete.json` 当前的 `settings`：

| 字段 | 当前值 | 说明 |
|------|--------|------|
| `default_timeout` | 5 | 接口未单独指定时的超时秒数 |
| `max_retries` | 3 | 连接/超时类异常的重试次数 |
| `delay_between_requests` | 0.05 | 每个任务之间的间隔秒数 |
| `delay_between_cycles` | 5 | 每轮结束后的倒计时秒数 |
| `enable_logging` | true | 保留字段，当前代码未读取；日志始终写入 `smsboom.log` |
| `log_level` | `INFO` | 日志级别：DEBUG/INFO/WARNING/ERROR/CRITICAL |
| `verify_tls` | true | 全局 TLS 校验证书开关 |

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
- 程序启动时读取脚本同目录的 `.env`（`KEY=VALUE`，忽略空行与 `#` 注释），**不覆盖已存在的系统环境变量**。
- 当前精简后的 9 个接口中，只有「短信8」引用 `${SMSBOOM_I08_REFERER_OPENID}`，因此 `.env` 与 `.env.example` 都只保留这 1 个变量；`.env` 内已填好真实值并随仓库提交，克隆后可直接运行。
- 早期版本曾外置 47 个凭据变量；接口精简后其余 46 个变量已从 `.env` / `.env.example` 中删除。
- 若某个接口引用的变量缺失，结构校验阶段会标记"缺少环境变量"并跳过，不会发出带空凭据的半截请求。
- `.env` 含真实第三方凭据，请仅在可信/私有仓库中传播；如凭据外泄，请到对应平台重置/轮换。

## 健康缓存字段

`interface_health_cache.json` 保存运行期间的健康状态，结构与含义见 [ARCHITECTURE.md](ARCHITECTURE.md#健康缓存结构)。
