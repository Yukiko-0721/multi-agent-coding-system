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

### 验证结果
- 已运行 `pytest -q`
- 结果：`36 passed, 3 skipped`
- 再次运行 `pytest -q`
- 结果：`38 passed, 3 skipped`
