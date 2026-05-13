"""汽车软件安全与合规静态检查。

这里的规则只覆盖高信号、容易确定性识别的问题。它们不能替代认证级静态分析器，
但可以在 LLM 审查前为工作流提供稳定的护栏。
"""
import re
from dataclasses import dataclass
from typing import Callable, Iterable, List, Optional

from core.state import ReviewSeverity


@dataclass(frozen=True)
class ComplianceIssue:
    rule_id: str
    severity: ReviewSeverity
    message: str
    line_number: Optional[int] = None


@dataclass(frozen=True)
class ComplianceRule:
    rule_id: str
    standard: str
    severity: ReviewSeverity
    description: str
    checker: Callable[[str], Iterable[ComplianceIssue]]


def run_compliance_checks(code: str, language: str) -> List[ComplianceIssue]:
    """按语言运行静态合规检查。"""

    normalized = language.lower()
    if normalized in {"c", "h"}:
        rules = C_RULES
    elif normalized in {"cpp", "c++", "cc", "cxx", "hpp"}:
        rules = CPP_RULES
    else:
        return []

    issues: List[ComplianceIssue] = []
    for rule in rules:
        issues.extend(rule.checker(code))
    return issues


def _line_number(code: str, start_index: int) -> int:
    return code.count("\n", 0, start_index) + 1


def _strip_comments_and_strings(code: str) -> str:
    """移除注释和字符串内容，同时保留行号位置。"""

    result = []
    i = 0
    in_block_comment = False
    in_line_comment = False
    in_string: Optional[str] = None

    while i < len(code):
        char = code[i]
        nxt = code[i + 1] if i + 1 < len(code) else ""

        if in_line_comment:
            if char == "\n":
                in_line_comment = False
                result.append(char)
            else:
                result.append(" ")
            i += 1
            continue

        if in_block_comment:
            if char == "*" and nxt == "/":
                result.extend("  ")
                in_block_comment = False
                i += 2
            else:
                result.append("\n" if char == "\n" else " ")
                i += 1
            continue

        if in_string:
            if char == "\\":
                result.extend("  " if nxt else " ")
                i += 2 if nxt else 1
                continue
            if char == in_string:
                result.append(" ")
                in_string = None
            else:
                result.append("\n" if char == "\n" else " ")
            i += 1
            continue

        if char == "/" and nxt == "/":
            result.extend("  ")
            in_line_comment = True
            i += 2
        elif char == "/" and nxt == "*":
            result.extend("  ")
            in_block_comment = True
            i += 2
        elif char in {'"', "'"}:
            result.append(" ")
            in_string = char
            i += 1
        else:
            result.append(char)
            i += 1

    return "".join(result)


def _function_call_checker(
    rule_id: str,
    severity: ReviewSeverity,
    functions: dict[str, str]
) -> Callable[[str], Iterable[ComplianceIssue]]:
    pattern = re.compile(r"\b(" + "|".join(re.escape(name) for name in functions) + r")\s*\(")

    def check(code: str) -> Iterable[ComplianceIssue]:
        cleaned = _strip_comments_and_strings(code)
        for match in pattern.finditer(cleaned):
            function_name = match.group(1)
            yield ComplianceIssue(
                rule_id=rule_id,
                severity=severity,
                message=f"{function_name}: {functions[function_name]}",
                line_number=_line_number(cleaned, match.start())
            )

    return check


def _function_call_checker_for_rule(
    rule_id: str,
    severity: ReviewSeverity,
    functions: dict[str, str]
) -> Callable[[str], Iterable[ComplianceIssue]]:
    return _function_call_checker(rule_id, severity, functions)


def _regex_checker(
    rule_id: str,
    severity: ReviewSeverity,
    pattern: str,
    message: str,
    flags: int = 0
) -> Callable[[str], Iterable[ComplianceIssue]]:
    compiled = re.compile(pattern, flags)

    def check(code: str) -> Iterable[ComplianceIssue]:
        cleaned = _strip_comments_and_strings(code)
        for match in compiled.finditer(cleaned):
            yield ComplianceIssue(
                rule_id=rule_id,
                severity=severity,
                message=message,
                line_number=_line_number(cleaned, match.start())
            )

    return check


def _c_recursion_check(code: str) -> Iterable[ComplianceIssue]:
    cleaned = _strip_comments_and_strings(code)
    function_pattern = re.compile(
        r"\b(?:[A-Za-z_][\w\s\*]+?)\s+([A-Za-z_]\w*)\s*\([^;]*?\)\s*\{",
        re.MULTILINE
    )

    for match in function_pattern.finditer(cleaned):
        name = match.group(1)
        body_start = match.end()
        depth = 1
        index = body_start
        while index < len(cleaned) and depth > 0:
            if cleaned[index] == "{":
                depth += 1
            elif cleaned[index] == "}":
                depth -= 1
            index += 1

        body = cleaned[body_start:index - 1]
        call_match = re.search(rf"\b{re.escape(name)}\s*\(", body)
        if call_match:
            yield ComplianceIssue(
                rule_id="MISRA-C:17.2",
                severity=ReviewSeverity.ERROR,
                message="MISRA C 禁止递归函数调用。",
                line_number=_line_number(cleaned, body_start + call_match.start())
            )


def _c_file_scope_mutable_state_check(code: str) -> Iterable[ComplianceIssue]:
    cleaned = _strip_comments_and_strings(code)
    declaration = re.compile(
        r"^\s*(?!typedef\b)(?!extern\b)(?!const\b)(?!static\s+const\b)"
        r"(?:static\s+)?(?:uint\d+_t|int\d+_t|int|char|float|double|bool)\s+"
        r"[A-Za-z_]\w*\s*(?:=|;|\[[^\]]+\]\s*(?:=|;))",
    )

    depth = 0
    for line_number, line in enumerate(cleaned.splitlines(), 1):
        depth_before_line = depth
        depth += line.count("{") - line.count("}")
        if depth_before_line == 0 and declaration.search(line):
            yield ComplianceIssue(
                rule_id="MISRA-C:8.7",
                severity=ReviewSeverity.WARNING,
                message="避免可变全局变量或文件作用域变量，除非确有必要并已文档化。",
                line_number=line_number
            )


def _unbounded_loop_check(code: str) -> Iterable[ComplianceIssue]:
    cleaned = _strip_comments_and_strings(code)
    loop_pattern = re.compile(
        r"(?:while\s*\(\s*(?:1|true|TRUE)\s*\)|for\s*\(\s*;\s*;\s*\))\s*\{",
        re.MULTILINE
    )

    for match in loop_pattern.finditer(cleaned):
        body_start = match.end()
        depth = 1
        index = body_start
        while index < len(cleaned) and depth > 0:
            if cleaned[index] == "{":
                depth += 1
            elif cleaned[index] == "}":
                depth -= 1
            index += 1

        body = cleaned[body_start:index - 1].lower()
        has_exit_or_monitor = any(
            token in body
            for token in ("break", "return", "timeout", "watchdog", "wdg", "deadline")
        )
        if not has_exit_or_monitor:
            yield ComplianceIssue(
                rule_id="ISO26262-SW:CONTROL-FLOW-01",
                severity=ReviewSeverity.ERROR,
                message="无界循环缺少超时、看门狗喂狗、deadline 检查或明确退出路径。",
                line_number=_line_number(cleaned, match.start())
            )


def _firmware_update_signature_check(code: str) -> Iterable[ComplianceIssue]:
    cleaned = _strip_comments_and_strings(code)
    function_pattern = re.compile(
        r"\b(?:[A-Za-z_][\w:<>,\s\*&]+?)\s+([A-Za-z_]\w*(?:ota|firmware|fw)[A-Za-z_]\w*(?:update|install|flash)|"
        r"(?:ota|firmware|fw)[A-Za-z_]\w*(?:update|install|flash))\s*\([^;]*?\)\s*\{",
        re.IGNORECASE | re.MULTILINE
    )

    for match in function_pattern.finditer(cleaned):
        body_start = match.end()
        depth = 1
        index = body_start
        while index < len(cleaned) and depth > 0:
            if cleaned[index] == "{":
                depth += 1
            elif cleaned[index] == "}":
                depth -= 1
            index += 1

        body = cleaned[body_start:index - 1].lower()
        has_integrity_check = any(
            token in body
            for token in ("verify_signature", "signature", "certificate", "hash", "sha256", "authentic")
        )
        if not has_integrity_check:
            yield ComplianceIssue(
                rule_id="UNECE-R156:SOFTWARE-INTEGRITY-01",
                severity=ReviewSeverity.CRITICAL,
                message="固件/OTA 更新路径缺少可见的真实性或完整性校验。",
                line_number=_line_number(cleaned, match.start())
            )


def _can_payload_bounds_check(code: str) -> Iterable[ComplianceIssue]:
    cleaned = _strip_comments_and_strings(code)
    function_pattern = re.compile(
        r"\b(?:[A-Za-z_][\w\s\*]+?)\s+([A-Za-z_]\w*)\s*\([^;]*?\)\s*\{",
        re.IGNORECASE | re.MULTILINE
    )

    for match in function_pattern.finditer(cleaned):
        function_name = match.group(1).lower()
        if "can" not in function_name or not any(
            verb in function_name for verb in ("send", "transmit", "prepare", "pack")
        ):
            continue

        body_start = match.end()
        depth = 1
        index = body_start
        while index < len(cleaned) and depth > 0:
            if cleaned[index] == "{":
                depth += 1
            elif cleaned[index] == "}":
                depth -= 1
            index += 1

        body = cleaned[body_start:index - 1].lower()
        has_bounds_check = (
            ("length" in body or "dlc" in body or "len" in body)
            and any(token in body for token in (">", "<=", "can_max", "8u", "8"))
        )
        has_null_check = any(token in body for token in ("== 0", "== null", "nullptr", "!= 0", "!= null"))
        if not has_bounds_check or not has_null_check:
            yield ComplianceIssue(
                rule_id="ISO26262-CAN:PAYLOAD-BOUNDS-01",
                severity=ReviewSeverity.ERROR,
                message="CAN 发送/打包路径应在使用前校验指针输入和 DLC/payload 长度。",
                line_number=_line_number(cleaned, match.start())
            )


def _hardcoded_secret_check(code: str) -> Iterable[ComplianceIssue]:
    secret_pattern = re.compile(
        r"\b(?:password|passwd|secret|api[_-]?key|private[_-]?key|token|credential)\b\s*(?:=|:)\s*\"[^\"]{6,}\"",
        re.IGNORECASE
    )
    for match in secret_pattern.finditer(code):
        yield ComplianceIssue(
            rule_id="ISO21434:SEC-CREDENTIAL-01",
            severity=ReviewSeverity.CRITICAL,
            message="车载软件禁止硬编码凭证或密钥。",
            line_number=_line_number(code, match.start())
        )


def _debug_bypass_check(code: str) -> Iterable[ComplianceIssue]:
    cleaned = _strip_comments_and_strings(code)
    pattern = re.compile(
        r"\b(?:disable[_-]?auth|auth[_-]?bypass|security[_-]?off|debug[_-]?unlock|backdoor)\w*\b",
        re.IGNORECASE
    )
    for match in pattern.finditer(cleaned):
        yield ComplianceIssue(
            rule_id="ISO21434:SEC-BYPASS-01",
            severity=ReviewSeverity.CRITICAL,
            message="发现认证绕过、调试解锁或后门标记。",
            line_number=_line_number(cleaned, match.start())
        )


def _assert_in_runtime_check(code: str) -> Iterable[ComplianceIssue]:
    cleaned = _strip_comments_and_strings(code)
    for match in re.finditer(r"\bassert\s*\(", cleaned):
        yield ComplianceIssue(
            rule_id="ISO26262-SW:DEFENSIVE-01",
            severity=ReviewSeverity.WARNING,
            message="运行时安全处理不应依赖 assert，应使用显式检查和安全状态行为。",
            line_number=_line_number(cleaned, match.start())
        )


C_RULES = [
    ComplianceRule(
        "MISRA-C:21.3",
        "MISRA C 2012",
        ReviewSeverity.ERROR,
        "禁止动态内存分配。",
        _function_call_checker(
            "MISRA-C:21.3",
            ReviewSeverity.ERROR,
            {
                "malloc": "禁止动态内存分配",
                "calloc": "禁止动态内存分配",
                "realloc": "禁止动态内存分配",
                "free": "禁止动态内存释放",
            }
        )
    ),
    ComplianceRule(
        "MISRA-C:21.6",
        "MISRA C 2012",
        ReviewSeverity.ERROR,
        "禁止使用高风险 C 库函数。",
        _function_call_checker(
            "MISRA-C:21.6",
            ReviewSeverity.ERROR,
            {
                "strcpy": "应使用带显式长度检查的有界拷贝",
                "strcat": "应使用带显式容量检查的有界拼接",
                "sprintf": "应使用带显式容量检查的 snprintf",
                "gets": "gets 无法限制输入长度，禁止使用",
                "memcpy": "安全关键 C 代码中优先使用显式有界循环",
                "memset": "安全关键 C 代码中优先使用显式初始化循环",
            }
        )
    ),
    ComplianceRule(
        "MISRA-C:17.2",
        "MISRA C 2012",
        ReviewSeverity.ERROR,
        "禁止递归调用。",
        _c_recursion_check
    ),
    ComplianceRule(
        "MISRA-C:11.5",
        "MISRA C 2012",
        ReviewSeverity.WARNING,
        "从 void 指针转换会降低类型安全。",
        _regex_checker(
            "MISRA-C:11.5",
            ReviewSeverity.WARNING,
            r"\([A-Za-z_][\w\s\*]*\*\)\s*(?:malloc|calloc|realloc|\w+)",
            "避免从 void 指针或无类型指针表达式进行转换。"
        )
    ),
    ComplianceRule(
        "MISRA-C:8.7",
        "MISRA C 2012",
        ReviewSeverity.WARNING,
        "应尽量减少文件作用域可变状态。",
        _c_file_scope_mutable_state_check
    ),
    ComplianceRule(
        "ISO26262-SW:CONTROL-FLOW-01",
        "ISO 26262-6",
        ReviewSeverity.ERROR,
        "安全循环需要有界执行或监督机制。",
        _unbounded_loop_check
    ),
    ComplianceRule(
        "ISO26262-SW:DEFENSIVE-01",
        "ISO 26262-6",
        ReviewSeverity.WARNING,
        "运行时安全处理不能依赖 assert。",
        _assert_in_runtime_check
    ),
    ComplianceRule(
        "ISO26262-CAN:PAYLOAD-BOUNDS-01",
        "ISO 26262 / CAN safety practice",
        ReviewSeverity.ERROR,
        "CAN 发送路径需要指针和 payload 边界校验。",
        _can_payload_bounds_check
    ),
    ComplianceRule(
        "ISO21434:SEC-CREDENTIAL-01",
        "ISO/SAE 21434",
        ReviewSeverity.CRITICAL,
        "车载软件不得硬编码凭证。",
        _hardcoded_secret_check
    ),
    ComplianceRule(
        "ISO21434:SEC-BYPASS-01",
        "ISO/SAE 21434",
        ReviewSeverity.CRITICAL,
        "车载软件不得包含认证绕过标记。",
        _debug_bypass_check
    ),
    ComplianceRule(
        "ISO21434:CRYPTO-01",
        "ISO/SAE 21434",
        ReviewSeverity.ERROR,
        "禁止弱加密和非安全随机数。",
        _function_call_checker_for_rule(
            "ISO21434:CRYPTO-01",
            ReviewSeverity.ERROR,
            {
                "md5": "安全决策中不可接受 MD5",
                "sha1": "安全决策中不可接受 SHA-1",
                "rand": "rand 不适用于安全或安全关键随机数",
                "srand": "srand/rand 不适用于安全或安全关键随机数",
            }
        )
    ),
    ComplianceRule(
        "UNECE-R156:SOFTWARE-INTEGRITY-01",
        "UNECE R156",
        ReviewSeverity.CRITICAL,
        "OTA 和固件更新必须进行真实性和完整性校验。",
        _firmware_update_signature_check
    ),
]


CPP_RULES = [
    ComplianceRule(
        "AUTOSAR-M18-4-1",
        "AUTOSAR C++14",
        ReviewSeverity.ERROR,
        "不应直接使用动态堆分配。",
        _regex_checker(
            "AUTOSAR-M18-4-1",
            ReviewSeverity.ERROR,
            r"\b(?:new|delete)\b",
            "避免直接 new/delete；使用 RAII 容器或智能指针工厂。"
        )
    ),
    ComplianceRule(
        "AUTOSAR-A18-5-2",
        "AUTOSAR C++14",
        ReviewSeverity.ERROR,
        "C++ 中不得使用 C 内存分配 API。",
        _function_call_checker(
            "AUTOSAR-A18-5-2",
            ReviewSeverity.ERROR,
            {
                "malloc": "应改用 RAII 容器或智能指针",
                "calloc": "应改用 RAII 容器或智能指针",
                "realloc": "应改用 RAII 容器或智能指针",
                "free": "应改用 RAII 容器或智能指针",
            }
        )
    ),
    ComplianceRule(
        "AUTOSAR-A5-2-2",
        "AUTOSAR C++14",
        ReviewSeverity.ERROR,
        "禁止 C 风格类型转换。",
        _regex_checker(
            "AUTOSAR-A5-2-2",
            ReviewSeverity.ERROR,
            r"\([A-Za-z_][\w:\s<>,\*&]*\)\s*[A-Za-z_0-9]",
            "使用 static_cast、const_cast 或其他显式 C++ 转换形式。"
        )
    ),
    ComplianceRule(
        "AUTOSAR-A18-1-1",
        "AUTOSAR C++14",
        ReviewSeverity.WARNING,
        "裸数组应替换为 std::array 或 std::vector。",
        _regex_checker(
            "AUTOSAR-A18-1-1",
            ReviewSeverity.WARNING,
            r"\b(?:std::)?(?:uint\d+_t|int\d+_t|int|char|float|double|bool)\s+[A-Za-z_]\w*\s*\[[^\]]+\]",
            "优先使用 std::array 或 std::vector 替代 C 风格数组。"
        )
    ),
    ComplianceRule(
        "AUTOSAR-A4-10-2",
        "AUTOSAR C++14",
        ReviewSeverity.WARNING,
        "不应使用 NULL。",
        _regex_checker(
            "AUTOSAR-A4-10-2",
            ReviewSeverity.WARNING,
            r"\bNULL\b",
            "使用 nullptr 替代 NULL。"
        )
    ),
    ComplianceRule(
        "AUTOSAR-A7-1-1",
        "AUTOSAR C++14",
        ReviewSeverity.INFO,
        "编译期常量应使用 constexpr。",
        _regex_checker(
            "AUTOSAR-A7-1-1",
            ReviewSeverity.INFO,
            r"(?m)^\s*#define\s+[A-Za-z_]\w+\s+",
            "优先使用 constexpr 或作用域枚举常量替代预处理宏。"
        )
    ),
    ComplianceRule(
        "ISO26262-SW:CONTROL-FLOW-01",
        "ISO 26262-6",
        ReviewSeverity.ERROR,
        "安全循环需要有界执行或监督机制。",
        _unbounded_loop_check
    ),
    ComplianceRule(
        "ISO26262-SW:DEFENSIVE-01",
        "ISO 26262-6",
        ReviewSeverity.WARNING,
        "运行时安全处理不能依赖 assert。",
        _assert_in_runtime_check
    ),
    ComplianceRule(
        "ISO21434:SEC-CREDENTIAL-01",
        "ISO/SAE 21434",
        ReviewSeverity.CRITICAL,
        "车载软件不得硬编码凭证。",
        _hardcoded_secret_check
    ),
    ComplianceRule(
        "ISO21434:SEC-BYPASS-01",
        "ISO/SAE 21434",
        ReviewSeverity.CRITICAL,
        "车载软件不得包含认证绕过标记。",
        _debug_bypass_check
    ),
    ComplianceRule(
        "ISO21434:CRYPTO-01",
        "ISO/SAE 21434",
        ReviewSeverity.ERROR,
        "禁止弱加密和非安全随机数。",
        _function_call_checker_for_rule(
            "ISO21434:CRYPTO-01",
            ReviewSeverity.ERROR,
            {
                "md5": "安全决策中不可接受 MD5",
                "sha1": "安全决策中不可接受 SHA-1",
                "rand": "rand 不适用于安全或安全关键随机数",
                "srand": "srand/rand 不适用于安全或安全关键随机数",
            }
        )
    ),
    ComplianceRule(
        "UNECE-R156:SOFTWARE-INTEGRITY-01",
        "UNECE R156",
        ReviewSeverity.CRITICAL,
        "OTA 和固件更新必须进行真实性和完整性校验。",
        _firmware_update_signature_check
    ),
]
