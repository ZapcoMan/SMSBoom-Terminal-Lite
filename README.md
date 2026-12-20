# SMSBoom-Terminal-Lite

<div align="center">

<a href="https://www.python.org/"><img src="https://img.shields.io/badge/Python-3.10%2B-blue" alt="Python 3.10+"></a>
<a href="https://pypi.org/project/requests/"><img src="https://img.shields.io/badge/requests-2.34.2-brightgreen" alt="requests 2.34.2"></a>
<a href="#-接口配置"><img src="https://img.shields.io/badge/Interfaces-9-orange" alt="Interfaces 9"></a>
<a href="#-接口配置"><img src="https://img.shields.io/badge/Structure-8%2F9%20valid-green" alt="Structure 8/9 valid"></a>
<a href="LICENSE"><img src="https://img.shields.io/badge/License-GPL--3.0-yellow" alt="License GPL-3.0"></a>

**基于 Python 的短信验证码轰炸（二次开发版）**

[快速开始](#-快速开始) • [接口配置](#-接口配置) • [健康缓存与调度](#-健康缓存与调度) • [常见问题](#-常见问题)
</div>

---

## 📋 项目简介

SMSBoom-Terminal-Lite 是一个单文件、配置驱动的 Python 终端工具：读取 `interfaces_complete.json` 中的第三方短信接口配置，在终端中交互式输入目标手机号后循环调度并发送请求，同时通过健康缓存动态调整各接口的调用权重。

本项目由上游仓库 [MallocPointer/SMSBoom-Terminal](https://github.com/MallocPointer/SMSBoom-Terminal) 二次开发而来，沿用其配置外置与终端交互思路，并重构为面向对象架构、增加健康调度、业务级成功判定与凭据环境变量机制。完整来源说明见 [🙏 致谢与上游](#-致谢与上游)。

> ⚠️ **免责声明**：本工具仅用于学习交流与授权范围内的安全测试，请确保使用符合当地法律法规，任何滥用行为导致的后果由使用者自行承担。

> 📚 **原 README 多余内容去向**：原说明书中较长的架构、配置字段、运行示例、注意事项、防护建议、完整 FAQ 与路线图已拆分到 `docs/` 目录：
> - [docs/ARCHITECTURE.md](docs/ARCHITECTURE.md) — 代码架构、核心组件、健康评级与调度算法、请求判定、错误处理与异常分类、Clash 代理集成、重试与日志
> - [docs/CONFIGURATION.md](docs/CONFIGURATION.md) — 接口配置字段、全局 `settings`、占位符、凭据与环境变量、结构校验规则、配置加载校验与错误提示
> - [docs/USAGE.md](docs/USAGE.md) — 运行示例、注意事项、防护建议、完整 FAQ、错误排查、开发路线图

### ✨ 核心特性

- 🎯 **完全配置驱动**：9 个接口全部外置到 `interfaces_complete.json`，改接口无需改代码
- 🏗️ **面向对象架构**：接口、管理器、健康管理器、进度追踪、UI、引擎职责分离
- 🧠 **健康感知调度**：按最近 20 次结果滑动评级，A×3 / B×1.5 / C×0.5 / D 跳过；连续失败 3 次降级观察
- ✅ **业务级成功判定**：HTTP 状态码 + 响应体业务码/失败文案综合判定，不再把"HTTP 200 但业务失败"计为成功
- 🔐 **凭据集中管理**：Cookie / Token / 签名统一走 `${SMSBOOM_*}` 环境变量，真实值放 `.env` 随仓库提供
- ⚙️ **全局参数可配**：超时、重试、请求间隔、轮次间隔、日志级别、TLS 校验、Clash 代理均在 `settings` 中配置
- 🛡️ **安全默认值**：TLS 证书校验默认开启、手机号严格校验并脱敏展示、缺失环境变量的接口直接跳过
- 🧯 **分类错误处理**：请求异常按超时/连接/TLS/代理/DNS/URL 等分类决定是否重试并给出建议；配置字段校验、缓存容错、日志脱敏与不可写回退
- 🌐 **可选 Clash 代理**：`settings.clash.enabled=true` 后所有请求经本地 Clash HTTP 代理发出；自动探测 Selector 策略组并按 `switch_interval` 后台切换节点，Clash 不可用时回退直连并给出提示
- 📝 **路径无关**：配置、缓存、日志、`.env` 均按脚本所在目录解析，可从任意工作目录启动

### 🛠️ 技术栈

| 分类 | 技术 |
|------|------|
| **运行环境** | Python 3.10+（`requests 2.34.2`、`urllib3 2.8.1` 要求 `>=3.10`） |
| **HTTP 请求** | requests 2.34.2、urllib3 2.8.1 |
| **终端界面** | colorama 0.4.6（终端彩色输出；进度条与清屏由脚本自身实现） |
| **配置** | JSON（接口配置 + 健康缓存）、`.env`（环境变量） |
| **日志** | 标准库 `logging`，输出到 `smsboom.log`（不可写时回退 stderr）；手机号与常见凭据参数自动脱敏 |
| **许可证** | GNU General Public License v3.0 |

---

## 🚀 快速开始

### ⚡ 方式一：直接运行（推荐，3 步启动）

```bash
# 1. 安装依赖
python -m pip install -r requirements.txt

# 2. 确认 .env 存在（仓库已自带并填好当前唯一变量，克隆后无需额外配置）
# 3. 启动程序
python SMSBoom_Refactored.py
```

✅ 接口配置、健康缓存、凭据均已随仓库提供，无需数据库或额外服务
✅ 启动后按提示输入 11 位手机号并确认即可

---

### 💻 方式二：手动部署（开发模式）

#### 前置要求

- Python 3.10+
- pip（随 Python 安装）
- 能访问第三方接口的网络环境

#### 1. 创建并激活虚拟环境（可选但推荐）

```bash
python -m venv .venv

# Windows
.venv\Scripts\activate

# Linux / macOS
source .venv/bin/activate
```

#### 2. 安装依赖

```bash
pip install -r requirements.txt
```

#### 3. 检查 `.env`

```bash
# 当前仅需 1 个变量：SMSBOOM_I08_REFERER_OPENID
# 仓库中的 .env 已填好真实值；如需重建可参考 .env.example
```

#### 4. 启动程序

```bash
python SMSBoom_Refactored.py
```

✅ 确认手机号后、开始请求前会执行接口结构校验（本地静态检查，不发网络请求）
✅ 所有数据文件路径基于脚本目录，可在任意工作目录执行

---

### 使用流程

1. **启动程序** — 显示 Logo 与免责声明；若 `settings.clash.enabled=true`，同时探测 Clash 代理端口与控制 API 并显示状态（不可用时黄色警告并回退直连）
2. **输入手机号** — 11 位大陆手机号（`^1[3-9]\d{9}$`），输入 `q` 退出
3. **确认操作** — 以脱敏形式（如 `138****8000`）二次确认
4. **结构校验** — 确认手机号后、开始请求前，以本地静态检查标记结构无效/缺少环境变量的接口并写入健康缓存
5. **按 Enter 开始** — 每轮按健康权重生成任务并随机打乱顺序
6. **实时进度** — 显示成功/失败统计；每轮结束后倒计时进入下一轮
7. **中断** — 按 `Ctrl+C` 退出并保存健康缓存

---

## 📁 项目结构

```
SMSBoom-Terminal-Lite/
├── 📄 README.md                    # 项目说明（本文件）
├── 📄 SMSBoom_Refactored.py        # 主程序（1510 行，单文件）
├── 📄 interfaces_complete.json     # 接口配置（9 个接口 + settings + statistics）
├── 📄 interface_health_cache.json  # 接口健康缓存（运行后自动更新）
├── 📄 requirements.txt             # Python 依赖清单
├── 📄 .env                         # 真实凭据（随仓库提交，启动时自动加载）
├── 📄 .env.example                 # 环境变量模板（仅变量名）
├── 📄 smsboom.log                  # 运行日志（自动生成，已被 .gitignore 忽略）
├── 📄 LICENSE                      # GPL-3.0 许可证
├── 📄 .gitignore                   # Git 忽略配置
├── 📂 docs/                        # 从原 README 拆分出的详细文档
│   ├── 📄 ARCHITECTURE.md          # 代码架构与调度算法
│   ├── 📄 CONFIGURATION.md         # 接口配置与全局参数
│   └── 📄 USAGE.md                 # 运行示例、注意事项、FAQ、路线图
├── 📂 .venv/                       # 虚拟环境（可选，已忽略）
├── 📂 __pycache__/                 # Python 字节码缓存（已忽略）
└── 📂 .idea/                       # IDE 配置（已忽略）
```

> 所有数据文件（配置、缓存、日志、`.env`）均相对于脚本所在目录解析，可在任意工作目录下启动。

---

## 🧪 验证说明

项目目前**没有自动化单元测试套件**，采用以下方式验证当前代码与配置：

| 验证项 | 验证方式 | 当前结果 |
|--------|----------|----------|
| 语法检查 | `python -m py_compile SMSBoom_Refactored.py` | ✅ 通过 |
| 接口结构校验 | 确认手机号后、开始请求前的结构校验（本地静态检查，不发网络请求） | ✅ 8 / 9 通过（`request_url9` 无 `{phone}` 占位） |
| 首轮调度任务 | 结构校验后调用 `InterfaceManager.get_weighted_tasks()` | ✅ 24 个任务（8 个有效接口 × A 级权重 3） |
| 健康缓存 | `interface_health_cache.json` | 9 条接口均有记录（最近写入 `2026-12-20 08:21:06`）；`request_url9` 仍是旧的 A 级有效记录，下次开始前结构校验会将其改为无效并跳过 |
| 业务判定 / 重试 / TLS / 占位符 | 开发期桩响应测试（`requests` 替换为假响应） | ✅ 已覆盖验证，仓库未保留测试脚本 |
| 错误处理 | 异常分类、配置字段校验、缓存容错、发送重试的本地验证 | ✅ 全部通过（分类结果、重试次数与回退行为符合预期） |
| Clash 代理 | 假 Clash 控制 API + 代理端口桩（策略组探测、手动/自动节点切换、不可用回退直连、`proxies` 参数传递、配置校验） | ✅ 全部通过 |

**快速自检：**

```bash
python -m py_compile SMSBoom_Refactored.py   # 语法检查
python SMSBoom_Refactored.py                 # 启动后可见结构校验汇总与健康报告
```

📖 详细说明：[docs/ARCHITECTURE.md](docs/ARCHITECTURE.md) | [docs/USAGE.md](docs/USAGE.md)

---

## 📖 接口配置

接口配置位于 `interfaces_complete.json`，当前共 **9 个接口**，其中 **8 个结构有效**、**1 个不参与调度**。完整的字段说明、占位符与结构校验规则见 [docs/CONFIGURATION.md](docs/CONFIGURATION.md)。

### 接口清单

| 接口 | 方法 | 主机 | 请求体 | 结构校验 | 说明 |
|------|------|------|--------|----------|------|
| `短信8` | POST | `www.zzsbzswfwzx.cn` | JSON | ✅ | Referer 引用 `${SMSBOOM_I08_REFERER_OPENID}` |
| `短信9` | POST | `ggxy.guaguaiot.com` | JSON | ✅ | 无凭据 |
| `request_url9` | GET | `rt.taihulidian.com` | 空对象 `{}` | ❌ | URL 残留 `phone=' + phone + '`，无 `{phone}` 占位，不调度 |
| `send_icharge_sms` | POST | `icharge.huajiecloud.com` | 表单 | ✅ | 无凭据 |
| `send_yangfedu_sms` | POST | `sw.yangfedu.com` | 无（号码在 URL 路径） | ✅ | 无凭据 |
| `send_request3` | GET | `www.tanwan.com` | 无（号码在 URL 查询参数） | ✅ | 无凭据 |
| `send_request4` | GET | `hpm.api.ihuopiao.com` | 无（号码在 URL 查询参数） | ✅ | 无凭据 |
| `send_request8` | GET | `mhos.jiankang51.cn` | 无（号码在 URL 查询参数） | ✅ | 无凭据 |
| `send_request10` | GET | `fd.cmdjh.com` | 无（号码在 URL 查询参数） | ✅ | 无凭据 |

### 成功判定规则

一次请求按以下规则判定：

1. HTTP 状态码必须为 `200`、`201` 或 `204`，否则直接判失败；
2. 响应体能解析为 JSON 对象时，做保守业务判定：不含明确的业务失败信号（`success/ok/result/state` 为 `false`、`code/status/errcode/errCode/ret/retcode/resultCode` 为非 `0/1/200` 的整数或数字字符串或 `fail/false/error`、`msg/message/errmsg/errMsg/tip` 含失败类文案）才判成功；
3. 响应体不是 JSON，或 JSON 不是对象（数组、字符串等）时，按 HTTP 状态判成功。

除 `200/201/204` 外的状态码、连接异常（重试耗尽）或业务失败均记为失败。详细规则见 [docs/ARCHITECTURE.md](docs/ARCHITECTURE.md#请求成功判定逻辑)。

---

## ⚙️ 全局配置

`interfaces_complete.json` 的 `settings` 字段控制全局运行参数：

| 字段 | 当前值 | 说明 |
|------|--------|------|
| `default_timeout` | 5 | 接口未单独指定时的超时秒数（正整数） |
| `max_retries` | 3 | 可重试类异常（超时、连接被拒绝/重置/一般连接失败）的重试次数；TLS/代理/DNS/重定向/URL 错误不重试 |
| `delay_between_requests` | 0.05 | 每个任务执行后的间隔秒数（无效时警告并回退 0.05） |
| `delay_between_cycles` | 5 | 每轮结束后的倒计时秒数（无效时警告并回退 5） |
| `enable_logging` | true | 保留字段（当前代码未读取，日志始终启用；文件不可写时回退终端） |
| `log_level` | INFO | 日志级别：DEBUG / INFO / WARNING / ERROR / CRITICAL；无效值警告并保持 INFO |
| `verify_tls` | true | 全局 TLS 证书校验开关（布尔值） |
| `clash` | 对象（enabled=false） | 可选 Clash 代理配置，字段见下方「Clash 代理（可选）」 |

**凭据配置**：接口中仅使用 `${SMSBOOM_I08_REFERER_OPENID}` 一个变量，`.env` 与 `.env.example` 均只保留该变量；程序启动时自动加载脚本同目录 `.env`，且不覆盖已存在的系统环境变量。详细说明见 [docs/CONFIGURATION.md](docs/CONFIGURATION.md#凭据与环境变量)。

### 🌐 Clash 代理（可选）

项目默认直连。将 `interfaces_complete.json` 中 `settings.clash.enabled` 设为 `true` 后，每个请求都会附加 Clash 本地 HTTP 代理：

| 字段 | 默认值 | 说明 |
|------|--------|------|
| `enabled` | `false` | 是否启用 Clash 代理；`false` 时全部直连 |
| `api_url` | `http://127.0.0.1:9090` | Clash 外部控制 API 地址（`external-controller`） |
| `secret` | 空字符串 | 控制 API 的 Bearer 密钥；支持 `${VAR}` 环境变量占位 |
| `proxy_host` | `127.0.0.1` | Clash HTTP 代理监听地址 |
| `proxy_port` | `7899` | Clash HTTP 代理端口（需与 Clash 配置一致） |
| `auto_switch` | `true` | 是否由后台线程定时切换节点 |
| `switch_interval` | `30` | 自动切换间隔（秒，`>=1`） |
| `group` | 空字符串 | 策略组名；留空自动探测（优先 `Proxy`/`PROXY`/`全局`/`GLOBAL`，否则首个 `Selector` 组） |

- 启用时先检测 `proxy_host:proxy_port` 是否可连接；不可连接则输出警告并**回退直连**，不会让全部请求因本地代理未启动而失败。
- 控制 API 不可用或没有可用策略组/节点时，仍按固定节点走代理，只是不自动切换。
- 自动切换在开始执行后由后台线程按 `switch_interval` 切到下一个节点，`Ctrl+C` 或退出时停止线程。
- 非法 `settings.clash` 字段会在配置加载阶段被拒绝并提示具体字段；详细规则见 [docs/CONFIGURATION.md](docs/CONFIGURATION.md#clash-代理settingsclash)。

---

## 🔐 安全机制

- **凭据不写入接口 JSON**：Cookie / Token / 签名以 `${SMSBOOM_*}` 占位，真实值集中在 `.env`；缺失变量的接口在结构校验阶段直接跳过
- **TLS 证书校验默认开启**：`settings.verify_tls=true`，单接口可显式覆盖；不再全局 `verify=False`
- **严格输入校验**：手机号必须匹配 `^1[3-9]\d{9}$`；确认与终端展示使用脱敏格式（`138****8000`）
- **不信任 HTTP 200**：叠加响应体业务码与失败文案判定，避免把业务失败计为成功
- **路径与工作目录解耦**：配置、缓存、日志、`.env` 全部相对脚本目录解析，避免从其他目录启动时静默回退
- **配置异常可回退**：加载前做字段级校验（名称唯一、URL、方法、类型、数值范围与布尔开关），失败按 `[JSON 格式错误]`/`[编码错误]`/`[文件读取错误]`/`[字段校验错误]` 记录，终端显示警告并回退默认禁用测试接口
- **异常隔离**：单个接口请求构建失败、未预期请求异常或响应失败只影响该接口本次请求，不中断主循环
- **日志脱敏与回退**：`smsboom.log` 仅写脚本同目录并被 `.gitignore` 忽略，不入版本库；日志掩码手机号与 `token/openid/key/secret/password/sessionid/authorization` 参数，不记录响应正文；日志文件不可写时回退 stderr 并提示
- **健康缓存容错**：读取时损坏记录分类警告并尽量跳过保留有效条目；写入先写 `.tmp` 再原子替换，失败按权限/写入/序列化分类记录
- **Clash 代理隔离**：访问本地 Clash 控制 API 的会话关闭 `trust_env`，避免继承 `HTTP_PROXY`/`HTTPS_PROXY` 造成二次代理或回环；`secret` 不写入日志
- **凭据提醒**：`.env` 含真实第三方凭据并随仓库提交，请仅在可信/私有仓库使用；如外泄请到对应平台重置/轮换

---

## 🧯 错误处理与提示

程序对配置、请求、响应、缓存、日志及程序级异常分类记录，日志带 `[类别]` 标记与处理建议：

| 场景 | 日志标记 / 分类 | 处理行为 |
|------|-----------------|----------|
| 配置加载 | `[JSON 格式错误]` `[编码错误]` `[文件读取错误]` `[字段校验错误]` | 指出行列号或具体接口与字段，回退默认禁用测试接口并在启动界面警告 |
| 可重试请求异常 | `[连接超时]` `[读取超时]` `[请求超时]` `[连接被拒绝]` `[连接被重置]` `[连接失败]` | 等待 `min(0.5×尝试序号, 2.0)` 秒后重试，总计最多 `retries + 1` 次尝试 |
| 不可重试请求异常 | `[TLS/SSL 错误]` `[代理连接失败]` `[域名解析失败]` `[重定向过多]` `[URL 配置错误]` `[请求异常]` | 只尝试一次，日志给出对应排查建议 |
| 响应异常 | `[响应异常]`（附 HTTP 状态或业务字段原因） | 不重试，本次请求计失败，不输出响应正文 |
| Clash 代理 | 启动界面状态行 + 日志 | 端口不可用回退直连；控制 API/策略组异常提示按固定节点运行；节点切换失败仅记警告不中断主循环 |
| 缓存读写 | `[权限不足]` `[文件写入错误]` `[序列化错误]` 等 | 读取容错跳过无效条目；写入 `.tmp` 后原子替换，失败不中断主循环 |
| 程序级异常 | `EOFError` / `OSError` / 其他 `Exception` | 分类提示；未知异常记录完整堆栈并提示查看 `smsboom.log` |

📖 详细分类表与提示见 [docs/ARCHITECTURE.md](docs/ARCHITECTURE.md#错误处理与异常分类) 与 [docs/USAGE.md](docs/USAGE.md#常见问题)。

---

## 🧠 健康缓存与调度

确认手机号后的开始前结构校验与每轮请求结果共同决定接口的健康等级，等级再决定动态权重与每轮调度次数：

| 健康等级 | 判定条件（最近 20 次窗口成功率） | 动态权重 | 每轮次数（`weight=1`） |
|----------|----------------------------------|----------|------------------------|
| A | ≥ 70% | 3.0 | 3 次 |
| B | ≥ 40% | 1.5 | 2 次 |
| C | ≥ 15%，或 A/B 级连续失败 3 次后观察 | 0.5 | 1 次 |
| D | < 15%，或结构校验无效 | 0.0 | **0 次（跳过）** |

- 每轮次数：`max(1, round(weight × dynamic_weight))`，任务顺序每轮 `random.shuffle` 打乱
- 评级采用最近 20 次结果滑动窗口，连续失败 3 次时 A/B 级降为 C 观察；无窗口数据时退回累计成功率
- 每轮结束后先写 `interface_health_cache.json.tmp` 再用 `os.replace()` 原子替换（含 `success_count`、`fail_count`、`grade`、`structurally_valid`、`consecutive_fails`、`dynamic_weight`、`recent_results` 等）；读取时对编码/IO/格式错误分类警告，单条损坏记录跳过、保留其余条目
- 当前缓存含 9 条接口记录；其中 `request_url9` 仍是旧的 A 级记录，下次确认手机号后的开始前结构校验会将其标记为无效（D 级）并跳过

📖 算法与缓存字段详解：[docs/ARCHITECTURE.md](docs/ARCHITECTURE.md#健康评级与调度算法)

---

## ❓ 常见问题

### 1. 接口以后失效了怎么办？（最重要）

> **这是本项目最重要的一条 FAQ：接口无法长期维护，失效是正常现象，请自行寻找并添加可用接口。**

本项目是作者基于上游仓库进行的**二次开发**，目前仅保留了实测仍可用的少数接口。作者**没有能力持续维护这些第三方接口**——它们随时可能下线、改版、更换鉴权或签名方式、增加动态参数或开始拒绝请求。随着时间推移，接口失效是**正常现象**，并不代表程序本身损坏。

- 若运行中发现接口大量失败、被跳过或不再返回成功，请理解这是接口侧变化导致的，作者无法保证任何接口长期有效，也不会持续修复或恢复失效接口
- 欢迎并建议使用者**自行寻找新的可用接口**，然后按本文档「如何添加接口、禁用接口或调整频率」（见下方第 5 条）与 [docs/CONFIGURATION.md](docs/CONFIGURATION.md) 的字段说明，编辑 `interfaces_complete.json` 添加接口
- 若新接口需要 Cookie / Token / 签名等凭据，在接口配置中用 `${SMSBOOM_*}` 占位，并在 `.env` 中补充对应变量（同时登记到 `.env.example`）
- 添加后直接运行主程序，根据接口健康报告与 `smsboom.log` 确认接口是否真正可用（结构校验通过不等于接口有效）

### 2. 为什么只有 8 个接口在运行？

`request_url9` 的 URL 中残留 JS 片段 `phone=' + phone + '`，没有 `{phone}` 占位符；开始执行前的结构校验（本地静态检查）会判定其无效并按 D 级跳过。其余 8 个接口结构有效且均为 A 级，每轮各调度 3 次，共 24 个任务。若要启用它，需要把 URL 修正为含 `{phone}` 的形式。

### 3. 为什么 `.env` 里只有 1 个变量？

接口精简到 9 条后，只有「短信8」的 Referer 引用了 `${SMSBOOM_I08_REFERER_OPENID}`，其余 8 个接口不需要环境变量。原先为旧接口外置的 47 个变量中，46 个已随接口移除而清理。

### 4. 提示缺少依赖或接口全部被跳过？

先执行 `pip install -r requirements.txt`（建议在虚拟环境中）；若接口被跳过，查看开始前结构校验的汇总与同目录 `smsboom.log` 中的"接口结构校验未通过"原因，并确认 `.env` 中 `SMSBOOM_I08_REFERER_OPENID` 非空。

### 5. 如何添加接口、禁用接口或调整频率？

- 添加：在 `interfaces_complete.json` 的 `interfaces` 中按格式追加；需要凭据时写 `${SMSBOOM_*}` 并在 `.env` 补充变量
- 禁用：将对应接口的 `enabled` 设为 `false`
- 调频：修改接口的 `weight`（实际次数再乘以健康动态权重）

### 6. 为什么接口数量从原来的几十个缩减到只剩 9 个？

**因为原接口绝大部分已经失效。** 上游及旧版配置中的几十个接口，经过实际请求验证，许多已出现：目标接口下线或改版、鉴权/签名/参数格式变更、需要新的动态 token、返回业务失败或直接超时拒绝等情况，继续保留只会产生大量失败请求、拉低健康评级并干扰调度。

因此当前项目只保留实测**仍能有效请求的少数接口**：

- `interfaces_complete.json` 与 `interface_health_cache.json` 同步精简为当前 9 条接口（其中 `request_url9` 结构无效，实际调度其余 8 条）
- `.env` / `.env.example` 随之只保留「短信8」实际需要的 1 个变量 `SMSBOOM_I08_REFERER_OPENID`
- 其余数十个失效接口不再从旧配置或 Git 历史中恢复；若某个接口后续恢复可用，可按第 5 条的方式重新添加，或自行寻找新接口加入

更多 FAQ、运行示例、注意事项与防护建议见 [docs/USAGE.md](docs/USAGE.md#常见问题)。

---

## 🤝 贡献指南

1. Fork 本仓库
2. 创建特性分支：`git checkout -b feature/AmazingFeature`
3. 提交更改：`git commit -m 'Add some AmazingFeature'`
4. 推送分支：`git push origin feature/AmazingFeature`
5. 提交 Pull Request

欢迎提交 Bug 修复、文档改进、新功能与有效接口配置（新增凭据请同步登记到 `.env.example`）。

---

## 📄 许可证

本项目基于 **GNU General Public License v3.0** 发布，详见 [LICENSE](LICENSE)。

本项目仅供学习交流与授权范围内的安全测试使用，请遵守当地法律法规。

---

## 🙏 致谢与上游

本项目是对上游仓库的**二次开发**，上游地址在代码中明确保留：

- **上游仓库**：[MallocPointer/SMSBoom-Terminal](https://github.com/MallocPointer/SMSBoom-Terminal)
- **代码出处**：`SMSBoom_Refactored.py` 第 1261 行免责声明文本 —— `感谢上一个项目的作者：https://github.com/MallocPointer/SMSBoom-Terminal`
- **二次开发内容**：面向对象重构、配置驱动接口、结构校验与健康调度、业务级成功判定、请求重试与 TLS 校验、凭据环境变量化、路径无关化、接口与文档精简、可选 Clash 代理（策略组探测与节点自动切换）

在此向上游项目的作者 **[MallocPointer](https://github.com/MallocPointer)** 及所有贡献者致以诚挚的敬意与感谢！没有上游项目的探索与开源，就没有本项目的二次开发基础。

- **当前仓库**：<https://github.com/ZapcoMan/SMSBoom-Terminal-Lite>

---

## 📞 联系方式

- **问题反馈**：请通过当前仓库 <https://github.com/ZapcoMan/SMSBoom-Terminal-Lite/issues> 提交 Issue
- **上游项目**：<https://github.com/MallocPointer/SMSBoom-Terminal>

---

*最后更新时间：2026-12-20*

*最新更新：融合可选 Clash 代理支持（`settings.clash` 开关、策略组自动探测、后台定时切换节点、不可用回退直连、请求代理参数传递与配置校验），并同步更新 README 与 `docs/` 文档*
