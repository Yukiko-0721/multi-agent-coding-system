# 更新日志

说明：
- 以后每次修改代码时，都在这个文件追加一条记录。
- 建议按日期、范围、变更内容、验证结果四部分描述。

## 2026-05-15

### 本次范围
- 重写 `server/llm/prompts.py` 中的 `Coder / Safety / Architect` 提示词。
- 新增仓库根目录更新日志文件 `CHANGELOG.md`。
- 为协议专家智能体补充独立提示词。
- 改造 `protocol_expert`，让协议专家实际使用提示词生成建议内容。
- 扩展协议专家覆盖范围到车载以太网、SOME/IP、UDS。
- 扩展 SafetyAgent，使其适配新增协议专家能力。
- 调整 `client.py`，将真实模型调用方式改为通过 `OpenAI(api_key, base_url)` 的兼容接口流式调用。
- 支持在 UI 中随时切换默认模型，并为不同智能体配置不同 API。
- 修正 SafetyAgent / 静态规则逻辑，减少明显误报并提升日志可信度。
- 增强 Coder 在 LIN / UDS 场景下的输入组织方式，降低真实 LLM 下的 failed 概率。
- 将项目中的 MISRA C 版本表述更新为 MISRA C:2025。
- 扩展配置体系与 UI，支持为不同智能体配置不同的 API Key、Base URL 和模型。
- 修正协议专家提示词与解析器不匹配的问题，并避免 UDS 误命中 SOME/IP。
- 统一日志与输出产物路径为项目根目录绝对路径。

### 变更内容
- 将 `Coder` 提示词改为“需求优先 + 阻塞问题优先 + 最小改动修复”的结构。
- 将 `Safety` 提示词改为“高置信度、少重复、只报可证据支持问题”的结构，并强化 JSON 输出约束。
- 将 `Architect` 提示词改为“需求满足度 + 阻塞问题 + 继续迭代价值”的裁决结构。
- 统一三类提示词的角色边界、输出契约和返工优先级描述。
- 新增 `PROTOCOL_EXPERT_SYSTEM_PROMPT` 和 `PROTOCOL_EXPERT_CONTEXT_TEMPLATE`，把协议专家的职责明确为“协议识别 + 生成约束 + 验收清单 + 结构化检查项”。
- 改造 `server/agents/protocol_expert.py`，在识别到协议后优先尝试调用协议专家提示词生成建议块，失败时回退到本地确定性模板。
- 扩展 `MockLLMClient`，为协议专家提示词提供可预测的测试响应。
- 新增 `Automotive Ethernet / SOME/IP / UDS` 三类协议专家模板，包括关键词、生成约束、审查清单与结构化检查项。
- 扩展 `SafetyAgent` 的协议阻塞判定逻辑，使其能够对车载以太网、SOME/IP、UDS 的高严重度检查项执行确定性阻塞判断。
- 将 `LLMClient.chat()` 改为使用 `OpenAI(api_key=..., base_url=...)` + `chat.completions.create(..., stream=True)` 方式调用，并聚合 `delta.content` 与 `delta.reasoning_content`。
- 扩展本地设置结构、后端接口和前端页面，支持默认配置与各智能体独立配置并行存在。
- 修正递归检测规则的误报风险，避免普通函数体中的嵌套调用被误判为递归。
- 去掉 SafetyAgent 中重复调用 LLM 的逻辑，并在 LLM 审查结果入库前与静态规则结果做基础去重。
- 为 `Coder` 增加首轮生成专用提示结构，将协议阻塞项从长上下文中拆分成显式“必须实现/必须校验”清单。
- 为 `Coder` 的返工提示增加“当前审查问题 + 协议阻塞项 + 架构建议 + 补充上下文”的分块输入组织方式。
- 将提示词中的 C 语言适用标准从 `MISRA C 2012` 更新为 `MISRA C:2025`。
- 将静态规则对象中的 MISRA C 标准标注更新为 `MISRA C:2025`，便于后续对外展示与报告统一口径。
- 扩展 `settings.py / app.py / base.py / orchestrator.py / UI`，支持默认配置与 `Coder / Safety / Architect / Protocol Expert` 按智能体独立配置模型和接口地址。
- 强化协议专家提示词，要求严格返回合法 JSON。
- 收紧 SOME/IP 关键词，避免仅因 `service id` 等泛化词误命中。
- 扩展协议专家解析器，支持从 ```json 代码块与别名键中提取协议建议。
- 修改 `WorkflowLogger`，将 `log/` 与 `output/` 固定写入项目根目录下的绝对路径，避免因启动目录不同导致文件“找不到”。

### 验证结果
- 已运行 `pytest -q`
- 结果：`19 passed, 3 skipped`
- 协议专家接入提示词后再次运行 `pytest -q`
- 结果：`20 passed, 3 skipped`

## 2026-05-18

### 本次范围
- 修正 SafetyAgent / 规则逻辑中的明显误报，提升工作日志可信度。
- 继续收敛 SafetyAgent 中“未初始化变量”“缓冲区越界”类 LLM 误报。
- 将协议规则、静态规则、LLM 审查三种来源彻底分离，分别记录、分别展示、分别控制优先级。

### 变更内容
- 定位到 `MISRA-C:17.2` 递归检测规则存在明显误报。
- 原因是旧正则会把 `else if (...) {` 这类控制分支误识别成函数定义，进而把普通 `if (` 语句误判为“递归调用”。
- 已修正 `server/rules/compliance.py` 中的 `_c_recursion_check()`，仅匹配真正的函数定义，不再把 `if / else if / for / while / switch` 识别为函数。
- 补充测试用例，验证普通函数中的条件分支和嵌套调用不会再触发递归误报。
- 对指定日志对应的最终输出文件重新执行规则检查，原先日志中的 4 条 `MISRA-C:17.2` 错误已全部消失。
- 在 `SafetyAgent` 中增加疑似误报过滤逻辑：
  - 已显式初始化的变量，不再被 LLM 误报为“可能未初始化”
  - 已存在 `response / response_len` 空指针与长度保护时，不再被 LLM 粗粒度误报为缓冲区越界
- 新增针对上述两类误报的测试用例，防止后续回归。
- 在 `State` 中新增 `protocol_reviews / static_reviews / llm_reviews` 三类分离容器，同时保留 `reviews` 作为当前总视图。
- 在 `SafetyAgent` 中按来源分别写入协议规则问题、静态规则问题和 LLM 审查问题。
- 当协议规则或静态规则中已存在高置信阻塞项时，LLM 审查仅允许补充 `WARNING/INFO`，不再新增低可信 `ERROR/CRITICAL`。
- 更新 `logger / API`，支持按来源分别展示三类审查意见，避免将不同可信度的问题混在一起。

### 验证结果
- 已运行 `pytest -q`
- 结果：`36 passed, 3 skipped`
- 再次运行 `pytest -q`
- 结果：`38 passed, 3 skipped`

## 2026-06-09

### 本次范围
- 修复协议专家模块高危问题：LLM 返回的 `structured_findings` 之前只写入 context，**没有进入 `state.protocol_findings`**，导致提示词投入物无法触发 Safety 协议阻塞判定。
- 收紧协议识别判定：把关键词拆成 strong / weak / negative 三层，避免 "service id"、"eventgroup" 等弱判别词单独误命中 SOME/IP。
- 协议判定复用 `rules.compliance.strip_comments_and_strings`，避免注释/字符串中的关键字让协议检查误判已实现。
- 提示词 severity 契约与状态机对齐（允许 `critical`），并补同义词/变体词（`sub_function` / `subfunction` / `sub-function`、`seed` / `challenge`、`fail_count` / `lockout` / `is_locked` 等）。
- 清理 `CanLinProtocolExpertAgent` 旧别名，统一使用 `VehicleProtocolExpertAgent`。
- 补充 9 个回归测试覆盖上述修复。

### 变更内容
- `server/agents/protocol_expert.py`：
  - `ProtocolProfile` 数据类增加 `strong_keywords` / `weak_keywords` / `negative_keywords` 字段。
  - `detect_protocols` 改用强判别词 + 负向词两层判定；新增 `_keyword_in` 支持连字符/下划线/空格的变体匹配。
  - `_parse_llm_guidance_response` 改返回 `(context_block, findings)` 元组，把 `structured_findings` 解析为 `ProtocolFinding` 列表返回。
  - `_generate_guidance_with_llm` 接收返回的 findings 列表，调用 `state.add_protocol_finding`。
  - 新增 `_coerce_severity` 工具方法，映射 `critical/error/warning/info` 到 `ReviewSeverity`。
  - 删除 `CanLinProtocolExpertAgent` 别名。
- `server/agents/safety.py`：
  - 新增 `_protocol_check_satisfied` 私有方法，集中协议判定逻辑。
  - 协议判定前先调用 `strip_comments_and_strings` 去掉注释和字符串，避免关键字误判。
  - 补同义词与变体词（`sub_function` / `subfunction` / `sub-function`、`seed` / `challenge`、`key` / `response`、`fail_count` / `lockout` / `is_locked` 等）。
  - 修复 `SOMEIP-LENGTH-BOUNDS` 过度宽容（要求 `message_length` / `header_length` / `someip` 至少一项）。
- `server/llm/prompts.py`：
  - `PROTOCOL_EXPERT_SYSTEM_PROMPT` 中 severity 取值扩为 `critical | error | warning | info`，与 `ReviewSeverity` 对齐。
- `server/rules/compliance.py`：
  - 暴露公共别名 `strip_comments_and_strings`，供 `safety.py` 复用。
- `server/rules/__init__.py`：导出新别名。
- `server/agents/__init__.py` 与 `server/core/orchestrator.py`：使用正式名字 `VehicleProtocolExpertAgent`。
- `tests/test_protocol_expert.py`：增加 8 个回归测试（误命中抑制、负向词、变体词、弱判别词、LLM finding 注入、严重度映射、check_id 去重、非法 JSON 回退、注释剥离）。
- `tests/test_rules.py`：保留原有 20 个测试，全部通过。

### 验证结果
- 在 `conda env v-pilot` (Python 3.14.4) 下：
  - `pytest tests/test_protocol_expert.py tests/test_rules.py -v` → `37 passed`
  - `pytest tests/ -q --ignore=tests/test_api.py` → `50 passed, 2 skipped`
  - `pytest tests/ -q` → `53 passed, 2 skipped, 1 failed`（唯一失败 `test_api.py::test_generate_endpoint_accepts_agent_specific_configs` 与本次修复无关，预先就因 LLM key 缺失导致 500）

## 2026-12-17

### 本次范围
- 将 V-Pilot 适配到 Python 3.13：新建 conda 环境 `v-pilot`（Python 3.13.18），更新依赖版本并完成验证；原 Python 3.14.4 环境重命名为 `v-pilot-py314` 保留备查。

### 变更内容
- `server/requirements.txt` 更新为支持 Python 3.13 的版本组合：
  - `fastapi==0.128.0`、`uvicorn==0.40.0`、`pydantic==2.13.4`、`python-multipart==0.0.22`、`httpx==0.28.1`、`openai==2.30.0`（原为 fastapi 0.104.1 / uvicorn 0.24.0 / pydantic 2.5.0 / python-multipart 0.0.6 / httpx 0.24.1 / openai>=1.0.0）。
- 新增 `server/requirements-dev.txt`：`-r requirements.txt` + `pytest==9.0.3`。
- `README.md`：Python 版本徽章与“环境要求”更新为 Python 3.13（说明 conda 环境 `v-pilot` 与依赖/测试依赖文件）。
- `LEARNING_GUIDE.md`：Step 0 激活命令由 `conda activate python12` 改为 `conda activate v-pilot`。
- 项目代码未发现 Python 3.13 移除模块（PEP 594 等）或语法不兼容，业务代码未改动。

### 验证结果
- 在 `conda env v-pilot` (Python 3.13.18) 下：
  - `python -m compileall -q server tests scripts demo.py` → 退出码 0
  - `cd server && python -c "import app"` → 成功，`/health`、`/api/generate`、`/api/settings` 路由正常注册
  - `pytest -q` → `53 passed, 2 skipped, 1 failed`（唯一失败 `test_api.py::test_generate_endpoint_accepts_agent_specific_configs` 与 Python 3.13 无关：3.14 基线同样失败，测试用假 key 请求 `https://coder.example.com/v1` 报 Connection error 返回 500）
  - `uvicorn app:app --host 127.0.0.1 --port 8123` 实启动后：`GET /health` 200、`GET /api/settings` 200、`GET /ui` 200（uvicorn 访问日志）

## 2026-12-17（CARLA 攻击模拟脚手架）

### 本次范围
- 新增独立仿真包 `carla_sim/`：控制器脚本契约、Mock / CARLA 1.0 双后端、虚拟 CAN/LIN 总线、虚拟 SOME/IP+UDS 服务层、四类攻击插件、统一指标与运行产物（`runs/<run_id>/summary.json`、`samples.jsonl`）。
- V-Pilot 增加 `python-carla` 语言：提示词规则与别名、Coder 代码块围栏、AST 静态契约检查 `CARLA-CONTRACT-001`~`007`、日志扩展名映射、UI 语言选项。
- 新增 HTTP 接口 `GET /api/carla/scenarios`、`POST /api/carla/run`；新增 `carla_sim/requirements.txt`（`carla==1.0`，仅真实后端需要）。

### 变更内容
- 新增 `carla_sim/` 包及其 `scenarios/`（7 个场景 JSON）、`examples/reference_controller.py`、`README.md`。
- 新增 `server/rules/carla_contract.py`，并在 `server/rules/compliance.py` 中路由 `python-carla` / `carla` / `carla-python`。
- 修改 `server/llm/prompts.py`、`server/agents/coder.py`、`server/core/logger.py`、`server/ui/index.html`、`server/app.py`、`.gitignore`。
- 新增测试 `tests/test_carla_contract.py`（13 项）、`tests/test_carla_sim.py`（66 项）、`tests/test_carla_api.py`（9 项），共 88 项新增用例。

### 验证结果
- 在 `conda env v-pilot` (Python 3.13.18) 下：
  - `python -m compileall -q server tests carla_sim` → 退出码 0
  - `pytest -q` → `141 passed, 2 skipped, 1 failed`（唯一失败 `tests/test_api.py::test_generate_endpoint_accepts_agent_specific_configs` 为预先存在；88 项新增测试全部通过）
  - 真实 CARLA 1.0 后端未验证：本机无 CARLA 服务端；Mock 结果 `backend="mock"`，不作为真实 CARLA 运行证据


## 2026-12-18（真实 CARLA 1.0 部署联调、参考控制器修复与数据化展示）

### 本次范围
- 部署官方 CARLA 1.0 服务端（`Town10HD_Opt`，离屏低画质），完成原有 7 个场景的真实后端联调（各 400 tick、退出码 0）。
- 修复参考控制器在真实 CARLA 弯道上的航向估计问题。
- 生成 7 场景数据化展示报告与截图，并完成结题验收书填写。

### 变更内容
- 新增主机侧部署与运行工具（位于 `E:\carla-host` 工作区）：`start_carla_server.ps1`、`stop_carla_server.ps1`、`check_carla_server.ps1`、`run_scenarios_carla.ps1`、`tools/probe_carla.py`、`tools/build_data_report.py`、`tools/data_report_template.html`。
- `carla_sim/examples/reference_controller.py`：改为由相邻 GNSS 位移估计车头朝向（拒绝不合理跳变），采用前方 10 m 纯跟踪，并按转向/速度收油限速，修复真实弯道过度转向冲出车道的问题。
- 新增数据展示产物：`data_report/index.html`、`charts/*.png`、`series/*.csv`、`metrics_summary.csv`、`report_data.json` 及说明 `DATA_DEMO_GUIDE.md`、`SCREENSHOT_GUIDE.md`、`SERVER_REPORT.md`。
- 更新结题验收书 `acceptance/大学生创新训练项目结题验收书_智能网联汽车漏洞验证分析.docx` 及 PDF 预览。

### 验证结果
- 真实 CARLA 1.0（`Town10HD_Opt`，155 个出生点）运行 7 个场景各 400 tick、退出码 0；修复后 baseline 无偏离、无碰撞。
- 参考控制器修复提交记录：carla 相关 88 项测试通过。

## 2026-12-19（车云通信安全场景：TLS 降级、应用层重放、OTA 固件替换）

### 本次范围
- 新增虚拟车云通信层 `carla_sim/cloud_layer.py`，模拟 TLS 会话协商/降级、应用层远程命令重放、OTA 固件验签与替换。
- 新增三个攻击插件：`tls_downgrade`、`app_replay`、`ota_firmware_replace`，均支持 `hardened` 开关用于对比脆弱/加固实现。
- 新增三个场景 JSON：`tls_downgrade.json`、`app_replay.json`、`ota_firmware_replace.json`；场景总数由 7 个增加到 10 个。

### 变更内容
- `carla_sim/cloud_layer.py`：实现 TLS1.3 → TLS1.0/RC4 降级、合法远程命令捕获与重放检测、OTA 签名校验与固件版本记录，并维护 `stats` 与 `events`。
- `carla_sim/attacks/`：新增 `tls_downgrade.py`、`app_replay.py`、`ota_firmware.py`，并在 `attacks/__init__.py` 注册；`AttackContext` 新增 `cloud_layer`。
- `carla_sim/config.py`：新增 `cloud_layer` 配置节与校验；三个新攻击要求 `cloud_layer.enabled=true`。
- `carla_sim/runner.py`：创建并注入 `CloudServiceLayer`；`summary.metrics` 增加 `tls_downgraded`、`tls_rejected`、`replay_accepted`、`replay_rejected`、`ota_firmware_accepted`、`ota_firmware_rejected`，启用时附带 `summary.cloud` 详情。
- 更新 `carla_sim/README.md`、`CHANGELOG.md`，并在批量运行脚本默认场景列表中加入三个新场景。
- 测试新增 9 项（云层单测 3 项、场景集成 3 项、API 场景运行 3 项），并更新场景/接口列表断言。

### 验证结果
- `pytest tests/test_carla_sim.py tests/test_carla_contract.py tests/test_carla_api.py -q` → `97 passed`
- `pytest -q` → `150 passed, 2 skipped, 1 failed`（唯一失败 `test_api.py::test_generate_endpoint_accepts_agent_specific_configs` 为既有问题，依赖外部 LLM 密钥）
- 真实 CARLA 1.0（Town10HD_Opt，离屏）运行三个新场景，各 400 tick、退出码 0：
  - `carla10_tls_downgrade`：8 次降级握手成功，最终 TLS1.0 / TLS_RSA_WITH_RC4_128_SHA；
  - `carla10_app_replay`：合法 UnlockDoor 命令重放 15 次，15 次被脆弱层接受；
  - `carla10_ota_firmware_replace`：签名无效替换固件提交 8 次，8 次被脆弱 OTA 接受，`active_firmware=attacker-1.0.0`。
  - 三个场景车辆均保持车道（最大横向偏差 1.641 m，未越 1.75 m 阈值），攻击判定为协议/服务层成功。


## 2026-12-19（后台管理与演示 GUI）

### 本次范围
- 新增独立 Web 管理台 `carla_admin`（FastAPI 后端 + 原生 HTML/CSS/JS 前端），用于场景管理、仿真运行、运行记录查看与演示。
- 新增管理台启动脚本 `start_admin_gui.ps1`、使用指南 `ADMIN_GUI_GUIDE.md`、HTTP 冒烟脚本 `tools/verify_admin_gui.py` 与 Chrome 交互验证脚本 `tools/admin_ui_check.mjs`。
- 新增管理台接口测试 `tests/test_carla_admin.py`（7 项）。

### 变更内容
- `carla_admin/app.py`：提供总览、场景列表/详情/校验保存、CARLA 服务端状态探测与启停、单场景/批量异步运行队列、任务日志与取消、运行记录与样本查询；托管 `/static`、`/data-report`、`/screenshots`。
- `carla_admin/static/`：深色四页签管理台（总览、场景管理、运行记录、数据报告）；场景搜索/筛选/多选/JSON 编辑校验；底部任务 Dock 展示进度、日志并支持取消；运行详情用 Canvas 绘制速度与横向偏差曲线（含攻击活跃区间与 1.75 m 阈值线），展示攻击结果和车云状态。
- 任务队列采用单 worker 串行执行，避免真实 CARLA 同步模式并发连接冲突。
- 新增 `carla_admin/README.md` 与 `ADMIN_GUI_GUIDE.md` 使用说明。

### 验证结果
- `pytest tests/test_carla_admin.py -q` → `7 passed`
- `pytest tests/test_carla_sim.py tests/test_carla_contract.py tests/test_carla_api.py tests/test_carla_admin.py -q` → `104 passed`
- `pytest -q` → `157 passed, 2 skipped, 1 failed`（唯一失败 `test_api.py::test_generate_endpoint_accepts_agent_specific_configs` 为既有问题，依赖外部 LLM 密钥）
- 管理台实测（`http://127.0.0.1:8765/`）：10 个场景校验有效；CARLA 1.0 状态探测成功（`Carla/Maps/Town10HD_Opt`，版本 1.0）；通过 HTTP 提交 baseline mock 任务完成（400 个样本点）；Chrome 无头交互验证四个页签、搜索筛选、运行/编辑弹窗、运行详情曲线与数据报告 iframe 均通过，浏览器控制台无错误。
- 截图产物：`E:\carla-host\screenshots\admin_gui_overview.png`、`admin_gui_scenarios.png`、`admin_gui_scenarios_edit.png`、`admin_gui_runs.png`、`admin_gui_report.png`。
