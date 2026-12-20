# 代码架构说明

本文档汇集原 README 中关于代码结构、核心组件与调度算法的详细内容。项目入口为 `SMSBoom_Refactored.py`（单文件，909 行）。

## 核心组件

采用面向对象设计，主要包含 6 个核心类（`SMSInterface`、`InterfaceHealthManager`、`InterfaceManager`、`ProgressTracker`、`UIController`、`SMSBoomEngine`），以及 3 个枚举（`RequestMethod`、`ContentType`、`InterfaceGrade`）与 1 个数据类（`HealthStatus`）：

### 1. SMSInterface - 短信接口配置类

- 封装单个短信接口的完整配置
- 支持 GET/POST/PUT/DELETE 多种请求方法、URL 参数（`params`）与请求体模板
- 内置 `{phone}` 占位符替换机制与 `${VAR}` 环境变量展开（先展开环境变量，再替换 `{phone}`）
- 自动处理 JSON（含 `""{{...}}""` 历史格式归一化）、表单与纯文本三种内容类型
- 自动合并 URL 路径中的重复斜杠、剔除手写的 `Content-Length`
- 支持连接/超时类错误重试（`retries`）与 TLS 校验开关（`verify_tls`，默认开启）
- `build_request()` 生成请求参数；`send()` 发起请求并调用 `_evaluate_response()` 判定成功

### 2. InterfaceHealthManager - 健康管理器

- 在用户确认手机号后、开始发送请求前执行接口**结构校验**（方法名为 `run_health_probe`，但只做 URL/模板/占位符/环境变量的本地静态检查，不发任何网络请求，不是联网探活）
- 记录每次请求结果，按**最近 20 次滑动窗口**计算成功率并评级
- 动态权重：A=3.0、B=1.5、C=0.5、D=0.0；D 级权重为 0，直接跳过不调度
- 连续失败达到 3 次时，A/B 级降级为 C 观察
- 每轮结束后持久化到 `interface_health_cache.json`

### 3. InterfaceManager - 接口管理器

- 从脚本同目录的 `interfaces_complete.json` 加载接口与 `settings`
- 解析失败时记录错误并回退到默认禁用测试接口，不再静默产生空列表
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
- 管理循环执行逻辑，读取 `settings` 中的延迟/日志级别/TLS 配置
- 异常处理和优雅退出（`Ctrl+C` 中断时保存健康缓存）

## 设计优势

- ✅ **配置与代码分离** - 修改接口无需改动代码
- ✅ **高内聚低耦合** - 每个类职责单一明确
- ✅ **类型安全** - 使用 Python 类型提示和数据类
- ✅ **组件独立** - 各类职责单一，便于分别验证（当前仓库未附自动化单元测试）
- ✅ **可扩展性强** - 轻松添加新接口或功能模块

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

仅对 `requests.RequestException`（连接失败、超时等）重试：首次请求之外最多再重试 `retries` 次（总计最多 `retries + 1` 次尝试）；重试间隔为 `min(0.5 × 尝试序号, 2.0)` 秒。HTTP 响应（包括非 `200/201/204` 状态和业务失败）不会触发重试。

## 日志

- 日志文件固定为脚本同目录的 `smsboom.log`，由 `.gitignore` 的 `*.log` 忽略
- 默认只写文件，不输出到控制台，避免干扰进度条
- `settings.log_level` 在引擎初始化时应用到 logger 与 handler
