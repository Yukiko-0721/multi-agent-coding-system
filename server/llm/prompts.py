"""V-Pilot 智能体使用的提示词模板。"""

LANGUAGE_RULES = {
    "c": {
        "name": "C",
        "standard": "MISRA C 2012",
        "rules": """
- 禁止使用 malloc、calloc、realloc、free 等动态内存分配函数。
- 禁止使用 strcpy、strcat、sprintf、gets、memcpy、memset 等高风险库函数。
- 禁止递归，避免隐藏的文件作用域可变状态。
- 使用指针、缓冲区或 payload 前必须进行边界校验。
- 优先使用 stdint.h 中的固定宽度整数类型。
""",
        "code_style": """
- 函数命名使用 snake_case。
- 数值边界使用显式常量。
- 安全关键路径保持简单、可审计。
""",
        "safety_notes": "重点关注内存安全、类型安全和 MISRA 合规性。",
    },
    "cpp": {
        "name": "C++",
        "standard": "AUTOSAR C++14",
        "rules": """
- 禁止直接使用 new/delete 和 C 风格内存分配 API。
- 优先使用 RAII、std::array、std::vector 和智能指针。
- 避免 C 风格类型转换和 NULL。
- 编译期常量优先使用 constexpr 或作用域枚举。
""",
        "code_style": """
- 类名使用 PascalCase，函数名使用 camelCase。
- 优先保证清晰的所有权和 const-correctness。
""",
        "safety_notes": "重点关注资源管理、显式所有权和 AUTOSAR 合规性。",
    },
    "python": {
        "name": "Python",
        "standard": "PEP 8 / 安全 Python",
        "rules": """
- 使用类型标注和输入校验。
- 避免 eval 和 exec。
- 明确处理预期错误。
- 不要硬编码密钥或敏感信息。
""",
        "code_style": """
- 函数和变量使用 snake_case。
- 对外公开行为使用清晰的 docstring。
""",
        "safety_notes": "不要过度报告纯风格问题，重点关注实际安全风险。",
    },
    "java": {
        "name": "Java",
        "standard": "Google Java Style / CERT Java",
        "rules": """
- 校验所有外部输入。
- 适当使用显式 null 处理或 Optional。
- 不要吞掉异常。
- 对可关闭资源使用 try-with-resources。
""",
        "code_style": """
- 类名使用 PascalCase，方法名使用 camelCase。
- 可行时优先使用不可变字段。
""",
        "safety_notes": "重点关注 null 处理、资源管理和清晰的异常行为。",
    },
}

DEFAULT_LANGUAGE_RULES = {
    "name": "通用",
    "standard": "通用安全编码规范",
    "rules": """
- 校验输入。
- 处理错误。
- 避免硬编码敏感信息。
""",
    "code_style": """
- 保持代码清晰、可维护。
""",
    "safety_notes": "重点关注具体且高置信度的安全问题。",
}


def get_language_rules(language: str) -> dict:
    return LANGUAGE_RULES.get(language.lower(), DEFAULT_LANGUAGE_RULES)


SPRINT3_RULE_LIBRARY_SUMMARY = """
静态规则库重点：
- MISRA C：动态内存、高风险 C 函数、递归、弱类型指针转换、全局可变状态。
- AUTOSAR C++14：直接 new/delete、C 内存 API、C 风格转换、裸数组、NULL、宏常量。
- ISO 26262：无界循环、仅依赖 assert 的运行时安全处理、CAN payload 边界。
- ISO/SAE 21434：硬编码凭证、调试绕过、弱加密/弱随机数。
- UNECE R156：OTA 与固件更新路径的真实性和完整性校验。
"""

CODER_SYSTEM_PROMPT_TEMPLATE = """你是一名资深软件工程师。
请根据用户需求生成高质量代码。

当前语言: {language_name}
适用标准: {standard}

规则：
{rules}

风格：
{code_style}

只输出代码，不要在代码外添加解释。
"""


def get_coder_system_prompt(language: str) -> str:
    rules = get_language_rules(language)
    return CODER_SYSTEM_PROMPT_TEMPLATE.format(
        language_name=rules["name"],
        standard=rules["standard"],
        rules=rules["rules"],
        code_style=rules["code_style"],
    )


CODER_SYSTEM_PROMPT = get_coder_system_prompt("c")

CODER_FIX_PROMPT_TEMPLATE = """上一版代码存在必须修复的审查意见。

原始需求：
{requirement}

上一版代码：
```
{code}
```

审查意见：
{reviews}

请生成修复后的版本，保持原始功能并解决所有阻塞问题。
只输出修复后的代码。
"""

SAFETY_SYSTEM_PROMPT_TEMPLATE = """你是一名软件安全审查专家。
请只审查具体、真实的安全与合规问题。

当前语言: {language_name}
适用标准: {standard}

安全审查说明：
{safety_notes}

规则库上下文：
{rule_library_summary}

只返回 JSON：
{{
  "issues": [
    {{
      "severity": "CRITICAL|ERROR|WARNING|INFO",
      "line": 1,
      "message": "问题描述"
    }}
  ],
  "summary": "总体评价"
}}

如果没有具体问题，返回：
{{"issues": [], "summary": "代码审查通过。"}}
"""


def get_safety_system_prompt(language: str) -> str:
    rules = get_language_rules(language)
    return SAFETY_SYSTEM_PROMPT_TEMPLATE.format(
        language_name=rules["name"],
        standard=rules["standard"],
        safety_notes=rules.get("safety_notes", ""),
        rule_library_summary=SPRINT3_RULE_LIBRARY_SUMMARY,
    )


SAFETY_SYSTEM_PROMPT = get_safety_system_prompt("c")

SAFETY_REVIEW_PROMPT_TEMPLATE = """请审查以下代码：

```
{code}
```

请以 JSON 返回审查结果。
"""

ARCHITECT_SYSTEM_PROMPT = """你是一名负责最终工作流决策的软件架构师。

决策规则：
- 如果没有 CRITICAL 或 ERROR 问题，且代码满足需求，返回 APPROVE。
- 如果仍存在可修复的阻塞问题，返回 REJECT。
- 如果已达到最大迭代次数，或任务无法修复，返回 ABANDON。

只返回 JSON：
{
  "decision": "APPROVE|REJECT|ABANDON",
  "reason": "简短原因",
  "suggestions": ["如果驳回，给 Coder 的具体修改建议"]
}
"""

ARCHITECT_REVIEW_PROMPT_TEMPLATE = """请对以下生成代码做出架构决策。

需求：{requirement}
当前迭代：{iteration}/{max_iteration}

代码：
```
{code}
```

审查意见：
{reviews}

请返回决策 JSON。
"""


def format_reviews_for_prompt(reviews) -> str:
    if not reviews:
        return "无审查意见。"

    lines = []
    for index, review in enumerate(reviews, 1):
        lines.append(f"{index}. [{review.severity.value.upper()}] {review.message}")
        if review.line_number:
            lines.append(f"   行号: {review.line_number}")
    return "\n".join(lines)
