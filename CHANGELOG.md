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

### 验证结果
- 已运行 `pytest -q`
- 结果：`19 passed, 3 skipped`
- 协议专家接入提示词后再次运行 `pytest -q`
- 结果：`20 passed, 3 skipped`
