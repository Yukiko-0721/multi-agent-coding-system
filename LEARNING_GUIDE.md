# V-Pilot 项目 Python 学习指南

> 面向：大二学生，只学过 Python 基础语法，想用这个项目系统提升 Python 能力。

---

## 1. 学这个项目能练到什么？

通过这个项目，你可以在真实代码里练习这些 Python 能力：

- **模块与包**：`import`、包结构、相对/绝对导入。
- **函数与类**：参数、返回值、类的属性和方法、继承。
- **数据结构**：`dict`、`list`、自定义类（像轻量级结构体）。
- **控制流程**：`if` / `while` / `for`、状态机模式。
- **错误处理**：`try` / `except`。
- **与外部世界交互**：
  - 调用 Web API（在 LLM 客户端中）。
  - 写一个简单的 Web 服务（FastAPI）。

你暂时**不需要**完全理解：Docker、VS Code 插件、前端 TypeScript，这些可以以后再看。

---

## 2. 建议的学习顺序（只看 Python 部分）

建议你严格按照下面顺序来，每一步都配合“读 + 跑 + 改一点点”的方式。

### Step 0：准备环境

在 PowerShell 中：

```powershell
conda activate python12
cd C:\Users\lihua\Desktop\1
```

确认能运行：

```powershell
cd tests
python test_workflow.py
```

如果能正常输出一堆日志并结束，说明 Python 环境没问题。

---

### Step 1：从最简单的脚本开始 —— `demo.py`

打开 `demo.py`，重点留意：

- `if __name__ == "__main__":` 这一行开始的代码。
- 如何用 `input()` 读取你的选择。
- 如何创建 `Orchestrator` 对象并调用它的 `run()` 方法。

你可以做的练习：

1. 在 `demo.py` 里加几行打印：

   ```python
   print("你选择了模式:", mode)
   ```

   然后重新运行：
   ```powershell
   cd C:\Users\lihua\Desktop\1
   python demo.py
   ```
2. 把提示语改成你喜欢的风格，比如改成中文菜单，更熟悉 `print`、字符串拼接等。

**练到的语法点**：

- `if __name__ == "__main__"` 的作用。
- `input()`、`print()`。
- 函数调用：`orchestrator.run(... )`。

---

### Step 2：看“数据结构”是怎么设计的 —— `server/core/state.py`

这个文件是学习 Python 类和枚举的好地方。

重点看：

- `class WorkflowStatus(Enum):`：这是枚举类型，用来表示几个有限的状态，比如 `DRAFTING`、`REVIEWING`、`FINISHED`。
- `class State:`：这是一个“状态”类，保存了一次工作流里所有重要信息。

你可以做的练习：

1. 找出 `State` 类的 `__init__` 方法，看看初始化了哪些属性：
   - `user_requirement`
   - `language`
   - `source_code`
   - `iteration_count`
   - ……
2. 在 `__init__` 最后加一行打印：
   ```python
   print("[State] 初始化, 需求:", user_requirement)
   ```

   再跑一遍 `python demo.py`，观察输出。

**练到的语法点**：

- `class` 定义。
- 构造函数 `__init__` 的参数和 `self.xxx` 属性。
- `Enum` 的用法：`WorkflowStatus.DRAFTING`。

---

### Step 3：学“面向对象 + if 流程” —— `server/core/orchestrator.py`

`Orchestrator` 就像一个“导演”，告诉 Coder / Safety / Architect 什么时候上场。

你要重点看：

- `class Orchestrator:` 的 `__init__` 和 `run()` 方法。
- 在 `run()` 里的 `while` 循环：
  ```python
  while not state.is_finished():
      if state.status == WorkflowStatus.DRAFTING:
          ...
      elif state.status == WorkflowStatus.REVIEWING:
          ...
      elif state.status == WorkflowStatus.DECIDING:
          ...
  ```

练习：

1. 用纸或笔记软件画出一个简单的状态图：
   - DRAFTING → REVIEWING → DECIDING → FINISHED / FAILED
2. 在每个分支里加一行：
   ```python
   print("[Orchestrator] 当前状态:", state.status)
   ```

   再跑 `python demo.py`，对照你的状态图看变化。

**练到的语法点**：

- 类中方法的定义与调用。
- `while` 循环 + `if/elif` 流程控制。
- 如何把一个“流程图”翻译成代码。

---

### Step 4：理解“继承和多态” —— `server/agents/base.py` + 三个 Agent

1. 先看 `server/agents/base.py`：

   - `class Agent(ABC):`：这是一个抽象基类（`ABC`）。
   - 方法：
     - `__init__(self, name, use_llm)`：所有智能体都有名字和 `use_llm` 标志。
     - `@abstractmethod def process(self, state)`: 子类必须实现这个方法。
     - `def log(self, message)`: 打印统一格式的日志。
2. 再看具体的子类：

   - `server/agents/coder.py` 中：
     ```python
     class CoderAgent(Agent):
         def process(self, state):
             ...
     ```
   - 这就是“继承”：Coder 继承了 Agent，并实现了自己的 `process`。

练习：

1. 在 `CoderAgent.process()` 最开始加一句：
   ```python
   self.log("开始工作，当前迭代:" + str(state.iteration_count))
   ```
2. 类比自己写一个最小例子：
   ```python
   class Animal:
       def say(self):
           print("...")

   class Dog(Animal):
       def say(self):
           print("wang")
   ```

**练到的语法点**：

- 继承（`class Child(Parent)`）。
- 抽象方法的概念（虽然你暂时不用自己写 `ABC`，但能读懂）。
- `super().__init__()` 的用法。

---

### Step 5：看一点“与外部服务交互” —— `server/llm/client.py`

这里你可以学到：

- 如何把配置（API key、base URL、model）做成一个 `LLMConfig` 类。
- 如何封装一个统一的方法 `chat(messages)` 来调用 LLM。

建议：

1. 先只看类和函数的签名，不深究 HTTP 请求的细节：
   - `class LLMConfig:`
   - `class LLMClient:`
   - `create_llm_client(use_mock=False)`
2. 看 `LLMConfig.from_env()` 如何用 `os.getenv()` 读环境变量。

**练到的语法点**：

- `@dataclass`（如果有用到）。
- 静态方法 / 类方法（看函数前面的装饰器）。
- `os.getenv()` 读环境变量。

---

## 3. 只练 Python，不看 TypeScript 也没问题

整个项目里，真正跟 Python 语法学习有关的就是 `server/` 和 `tests/` 这两个目录：

- `server/` 是后端和业务逻辑。
- `tests/` 是如何写简单的测试来验证逻辑。

`extension/` 下是 TypeScript 写的 VS Code 插件，目前可以先**完全忽略**，等你对 Python 这部分比较熟悉以后再看也不迟。

---

## 4. 建议做的三个小练习

### 练习 A：给 State 增加一个简单字段

1. 在 `State.__init__` 里新增：
   ```python
   self.notes = ""
   ```
2. 在 `demo.py` 里，在调用 `orchestrator.run` 之后打印：
   ```python
   print("备注:", state.notes)
   ```
3. 再在某个 Agent（比如 Coder）里给 `state.notes` 赋值：
   ```python
   state.notes = "Coder 已经处理过一次"
   ```

通过这个练习掌握“添加属性 + 在不同文件里使用这个属性”。

---

### 练习 B：修改危险函数列表

在 `server/agents/safety.py`：

```python
self.dangerous_patterns = {
    "malloc": (...),
    "free": (...),
    "strcpy": (...),
    # 在这里加一条
    "strcat": (ReviewSeverity.ERROR, "strcat 可能导致缓冲区溢出")
}
```

然后运行：

```powershell
cd tests
python test_workflow.py
```

观察日志中是否出现你新增的提示。

---

### 练习 C：修改提示词文本（当成字符串练习）

在 `server/llm/prompts.py` 中找到 `CODER_SYSTEM_PROMPT`，尝试：

- 把其中一条规则改写成你自己的语言；
- 或者在“输出格式”里加一句说明，比如：
  > 4. 不要生成 main 函数
  >

虽然你暂时不深入 LLM 细节，但这能让你练习跨文件修改字符串常量。

---

## 5. 如果你卡住了，可以这样求助

当你在某一步不理解时，可以告诉我：

- 你正在看的文件名，比如：`server/core/state.py`；
- 你不理解的那几行代码；
- 你希望搞清楚的是“这行在干什么”，还是“我能不能把它改成 XXX”。

我可以：

- 用**纯 Python 语法**的角度给你解释；
- 或者单独写一个很小的例子，让你在新文件里跑一跑。

---

> 建议：每天花一点时间，**只专注一个小文件**，配合少量修改和运行；比起一口气通读所有代码，这样更容易真正掌握 Python 语法和项目结构。祝你学得开心，有问题随时问我。
