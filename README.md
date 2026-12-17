# V-Pilot - 多智能体 AI 编程助手

<p align="center">
  <img src="https://img.shields.io/badge/Python-3.13-blue.svg" alt="Python">
  <img src="https://img.shields.io/badge/FastAPI-0.104+-green.svg" alt="FastAPI">
  <img src="https://img.shields.io/badge/TypeScript-5.0+-blue.svg" alt="TypeScript">
  <img src="https://img.shields.io/badge/License-MIT-yellow.svg" alt="License">
</p>

## 📖 项目简介

V-Pilot 是一个基于多智能体协作的 AI 编程助手，通过 **Coder**、**Safety Officer** 和 **Architect** 三个智能体的迭代协作，自动生成高质量、符合行业规范的代码。

### ✨ 核心特性

- 🤖 **多智能体协作**：Coder 生成代码 → Safety 审查安全 → Architect 决策优化
- 🔄 **自动迭代优化**：最多 5 轮迭代，直到代码通过安全审查
- 🌐 **多语言支持**：C (MISRA C)、C++ (AUTOSAR)、Python (PEP 8)、Java (Google Style)
- 📝 **完整日志记录**：每次迭代过程记录到 Markdown 文件
- 💾 **代码自动保存**：生成的代码自动保存到 output 目录
- 🔌 **VS Code 插件**：可视化交互界面（开发中）

---

## 🏗️ 系统架构

```
┌─────────────────────────────────────────────────────────────┐
│                        Orchestrator                          │
│                       (工作流调度器)                          │
├─────────────────────────────────────────────────────────────┤
│                                                              │
│   ┌──────────┐    ┌──────────────┐    ┌───────────────┐    │
│   │  Coder   │───▶│ Safety Officer│───▶│   Architect   │    │
│   │ (代码生成)│◀───│  (安全审查)   │◀───│  (架构决策)   │    │
│   └──────────┘    └──────────────┘    └───────────────┘    │
│                                                              │
├─────────────────────────────────────────────────────────────┤
│                      LLM Client                              │
│            (支持 OpenAI / DeepSeek / Claude)                 │
└─────────────────────────────────────────────────────────────┘
```

### 智能体职责

| 智能体 | 职责 | 输出 |
|--------|------|------|
| **Coder** | 根据需求生成代码，整合审查意见进行修改 | 源代码 |
| **Safety Officer** | 检查代码安全性、规范性，提出改进建议 | 审查意见列表 |
| **Architect** | 评估代码质量，决定是否继续迭代 | 继续/完成决策 |

### 工作流程

```mermaid
graph LR
    A[用户需求] --> B[Coder 生成代码]
    B --> C[Safety 审查]
    C --> D[Architect 决策]
    D -->|CONTINUE| B
    D -->|DONE| E[输出代码]
```

---

## 🚀 快速开始

### 环境要求

- Python 3.13（当前适配并验证的版本，对应 conda 环境 `v-pilot`；依赖版本见 `server/requirements.txt`，测试依赖见 `server/requirements-dev.txt`）
- Node.js 16+ (VS Code 插件开发，可选)

### 1. 安装依赖

```bash
cd server
pip install -r requirements.txt
```

### 2. 配置 API Key

创建 `.env` 文件：

```bash
# .env 文件
LLM_API_KEY=your-api-key
LLM_BASE_URL=https://api.siliconflow.cn/v1
LLM_MODEL=deepseek-ai/DeepSeek-V2.5
```

**支持的 LLM 服务商：**

| 服务商 | BASE_URL | 推荐模型 |
|--------|----------|----------|
| OpenAI | `https://api.openai.com/v1` | gpt-4, gpt-3.5-turbo |
| DeepSeek | `https://api.deepseek.com/v1` | deepseek-chat |
| SiliconFlow | `https://api.siliconflow.cn/v1` | deepseek-ai/DeepSeek-V2.5 |

### 3. 运行演示

```bash
python demo.py
```

交互式菜单会引导你：
1. 选择编程语言（C/C++/Python/Java）
2. 选择示例需求或输入自定义需求
3. 观看多智能体协作过程
4. 查看生成的代码和日志

---

## 📋 使用示例

### 命令行演示

```
🚀 V-Pilot - 多智能体编程助手
✅ 已检测到 API Key
✅ 已选择: Python

📋 可用的演示案例:
1. 数据验证类
2. 异步HTTP客户端
3. 自定义需求

请选择 (0-3): 1

============================================================
                🚀 开始多智能体协作
需求: 写一个使用 Pydantic 的数据验证类
语言: python
============================================================

🔄 迭代 1/5
📝 [Coder] 正在生成代码...
✅ [Coder] 代码生成完成 (85行)
🔍 [Safety] 正在审查代码安全性...
✅ [Safety] 审查完成，发现 0 个问题
🏗️ [Architect] 正在评估代码质量...
✅ [Architect] 评估完成: DONE

============================================================
                ✅ 工作流完成
------------------------------------------------------------
最终状态: finished
迭代次数: 1/5
代码行数: 85
💾 代码已保存到: output\code_20251202_230321.py
📝 日志已保存到: log\workflow_20251202_230321.md
============================================================
```

### Python API 调用

```python
from server.core.orchestrator import Orchestrator

# 创建调度器
orchestrator = Orchestrator()

# 运行工作流
state = orchestrator.run(
    requirement="写一个安全的字符串处理函数",
    language="c"  # 可选: c, cpp, python, java
)

# 获取生成的代码
print(state.source_code)
print(f"迭代次数: {state.iteration_count}")
print(f"代码已保存到: {state.output_file}")
```

### HTTP API

启动服务：
```bash
cd server
uvicorn app:app --reload --port 8000
```

调用接口：
```bash
curl -X POST http://localhost:8000/api/generate \
  -H "Content-Type: application/json" \
  -d '{"code": "写一个 CAN 消息发送函数", "language": "c"}'
```

---

## 📁 项目结构

```
v-pilot/
├── demo.py                 # 交互式演示脚本
├── .env                    # 环境变量配置（需自行创建）
│
├── server/                 # Python 后端
│   ├── app.py             # FastAPI 服务入口
│   ├── requirements.txt   # Python 依赖
│   │
│   ├── core/              # 核心模块
│   │   ├── state.py       # 工作流状态机
│   │   ├── orchestrator.py # 智能体调度器
│   │   └── logger.py      # 日志记录器
│   │
│   ├── agents/            # 智能体实现
│   │   ├── base.py        # 基类
│   │   ├── coder.py       # 代码生成智能体
│   │   ├── safety.py      # 安全审查智能体
│   │   └── architect.py   # 架构决策智能体
│   │
│   └── llm/               # LLM 集成
│       ├── client.py      # API 客户端
│       └── prompts.py     # Prompt 模板
│
├── extension/              # VS Code 插件
│   ├── src/
│   │   └── extension.ts   # 插件入口
│   ├── package.json
│   └── tsconfig.json
│
├── output/                 # 生成的代码文件
│   └── code_*.py/c/cpp/java
│
├── log/                    # 工作流日志
│   └── workflow_*.md
│
└── tests/                  # 测试文件
    ├── test_workflow.py   # 工作流测试
    └── test_llm.py        # LLM 集成测试
```

---

## 🌐 支持的编程语言

| 语言 | 规范标准 | 示例用例 |
|------|----------|----------|
| **C** | MISRA C 2012 | CAN 消息处理、安全字符串操作 |
| **C++** | AUTOSAR C++14 | 智能指针、RAII 模式 |
| **Python** | PEP 8 | Pydantic 验证、异步编程 |
| **Java** | Google Style | Builder 模式、线程池 |

---

## 🔧 配置说明

### 环境变量

| 变量名 | 必填 | 说明 | 示例 |
|--------|------|------|------|
| `LLM_API_KEY` | ✅ | API 密钥 | `sk-xxx` |
| `LLM_BASE_URL` | ❌ | API 地址 | `https://api.openai.com/v1` |
| `LLM_MODEL` | ❌ | 模型名称 | `gpt-4` |

### 迭代参数

在 `orchestrator.py` 中可调整：

```python
MAX_ITERATIONS = 5  # 最大迭代次数
```

### Sprint 3 规则库

`server/rules/` 提供确定性的汽车行业标准静态规则检查，Safety Agent 会先运行规则库，再调用 LLM 做语义审查。

当前覆盖重点：
- MISRA C：动态内存、危险库函数、递归、弱类型指针转换、文件作用域可变状态。
- AUTOSAR C++14：直接 `new/delete`、C 内存 API、C 风格转换、C 风格数组、`NULL`、宏常量。
- ISO 26262：安全循环超时/看门狗/deadline、防御式运行时检查、CAN payload 边界验证。
- ISO/SAE 21434：硬编码密钥、认证绕过/调试后门、弱加密和不安全随机数。
- UNECE R156：OTA/固件更新的真实性和完整性校验。

---

## 📊 输出文件

### 代码文件 (output/)

生成的代码自动保存，命名格式：`code_YYYYMMDD_HHMMSS.{ext}`

### 日志文件 (log/)

Markdown 格式的完整工作流记录，包含：
- 需求描述
- 每轮迭代的代码
- Safety 审查意见
- Architect 决策理由
- 最终代码

---

## 🧪 测试

```bash
# 运行工作流测试
cd tests
python test_workflow.py

# 运行 LLM 集成测试（需要 API Key）
python test_llm.py
```

---

## 🗺️ 开发路线图

- [x] **Sprint 0**: 基础架构（FastAPI + VS Code 插件脚手架）
- [x] **Sprint 1**: Mock 多智能体流程
- [x] **Sprint 2**: 接入真实 LLM
- [x] **Sprint 2.5**: 多语言支持 + 日志记录
- [x] **Sprint 3**: 增强 MISRA/AUTOSAR 规则库
- [ ] **Sprint 4**: CAN/LIN 协议专家智能体
- [ ] **Sprint 5**: VS Code 插件完善

---

## 🤝 贡献指南

1. Fork 本仓库
2. 创建特性分支 (`git checkout -b feature/amazing-feature`)
3. 提交更改 (`git commit -m 'Add amazing feature'`)
4. 推送到分支 (`git push origin feature/amazing-feature`)
5. 提交 Pull Request

---

## 📄 许可证

MIT License - 详见 [LICENSE](LICENSE) 文件

---

## 📞 联系方式

如有问题或建议，欢迎提交 Issue 或 PR！

---

<p align="center">
  Made with ❤️ by V-Pilot Team
</p>
