"""Static automotive safety and compliance checks.

The rules here intentionally cover high-signal, easy-to-detect violations.
They are not a substitute for a certified analyzer, but they give the agent
workflow deterministic guardrails before LLM review.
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
    """Run static compliance checks for the requested language."""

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
    """Remove comments and string bodies while preserving line positions."""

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
                message="Recursive function calls are prohibited by MISRA C.",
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
                message="Avoid mutable global or file-scope variables unless they are required and documented.",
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
                message="Unbounded loop lacks timeout, watchdog service, deadline check, or explicit exit path.",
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
                message="Firmware/OTA update path lacks visible authenticity or integrity verification.",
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
                message="CAN send/pack path should validate pointer inputs and DLC/payload length before use.",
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
            message="Hardcoded credentials or secrets are prohibited in vehicle software.",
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
            message="Authentication bypass, debug unlock, or backdoor marker found.",
            line_number=_line_number(cleaned, match.start())
        )


def _assert_in_runtime_check(code: str) -> Iterable[ComplianceIssue]:
    cleaned = _strip_comments_and_strings(code)
    for match in re.finditer(r"\bassert\s*\(", cleaned):
        yield ComplianceIssue(
            rule_id="ISO26262-SW:DEFENSIVE-01",
            severity=ReviewSeverity.WARNING,
            message="Do not rely on assert for runtime safety handling; use explicit checks and safe-state behavior.",
            line_number=_line_number(cleaned, match.start())
        )


C_RULES = [
    ComplianceRule(
        "MISRA-C:21.3",
        "MISRA C 2012",
        ReviewSeverity.ERROR,
        "Dynamic memory allocation is prohibited.",
        _function_call_checker(
            "MISRA-C:21.3",
            ReviewSeverity.ERROR,
            {
                "malloc": "dynamic memory allocation is prohibited",
                "calloc": "dynamic memory allocation is prohibited",
                "realloc": "dynamic memory allocation is prohibited",
                "free": "dynamic memory release is prohibited",
            }
        )
    ),
    ComplianceRule(
        "MISRA-C:21.6",
        "MISRA C 2012",
        ReviewSeverity.ERROR,
        "Unsafe C library calls must not be used.",
        _function_call_checker(
            "MISRA-C:21.6",
            ReviewSeverity.ERROR,
            {
                "strcpy": "use a bounded copy with explicit length checks",
                "strcat": "use bounded concatenation with explicit capacity checks",
                "sprintf": "use snprintf with explicit capacity checks",
                "gets": "gets cannot bound input and must not be used",
                "memcpy": "prefer explicit bounded loops in safety-critical C",
                "memset": "prefer explicit initialization loops in safety-critical C",
            }
        )
    ),
    ComplianceRule(
        "MISRA-C:17.2",
        "MISRA C 2012",
        ReviewSeverity.ERROR,
        "Recursive calls are prohibited.",
        _c_recursion_check
    ),
    ComplianceRule(
        "MISRA-C:11.5",
        "MISRA C 2012",
        ReviewSeverity.WARNING,
        "Casting from void pointer reduces type safety.",
        _regex_checker(
            "MISRA-C:11.5",
            ReviewSeverity.WARNING,
            r"\([A-Za-z_][\w\s\*]*\*\)\s*(?:malloc|calloc|realloc|\w+)",
            "Avoid casts from void pointer or untyped pointer expressions."
        )
    ),
    ComplianceRule(
        "MISRA-C:8.7",
        "MISRA C 2012",
        ReviewSeverity.WARNING,
        "File-scope mutable state should be minimized.",
        _c_file_scope_mutable_state_check
    ),
    ComplianceRule(
        "ISO26262-SW:CONTROL-FLOW-01",
        "ISO 26262-6",
        ReviewSeverity.ERROR,
        "Safety loops need bounded execution or supervision.",
        _unbounded_loop_check
    ),
    ComplianceRule(
        "ISO26262-SW:DEFENSIVE-01",
        "ISO 26262-6",
        ReviewSeverity.WARNING,
        "Runtime safety handling must not depend on assert.",
        _assert_in_runtime_check
    ),
    ComplianceRule(
        "ISO26262-CAN:PAYLOAD-BOUNDS-01",
        "ISO 26262 / CAN safety practice",
        ReviewSeverity.ERROR,
        "CAN send paths need pointer and payload bounds validation.",
        _can_payload_bounds_check
    ),
    ComplianceRule(
        "ISO21434:SEC-CREDENTIAL-01",
        "ISO/SAE 21434",
        ReviewSeverity.CRITICAL,
        "Vehicle software must not hardcode credentials.",
        _hardcoded_secret_check
    ),
    ComplianceRule(
        "ISO21434:SEC-BYPASS-01",
        "ISO/SAE 21434",
        ReviewSeverity.CRITICAL,
        "Vehicle software must not include authentication bypass markers.",
        _debug_bypass_check
    ),
    ComplianceRule(
        "ISO21434:CRYPTO-01",
        "ISO/SAE 21434",
        ReviewSeverity.ERROR,
        "Weak crypto and non-secure randomness are prohibited.",
        _function_call_checker_for_rule(
            "ISO21434:CRYPTO-01",
            ReviewSeverity.ERROR,
            {
                "md5": "MD5 is not acceptable for security decisions",
                "sha1": "SHA-1 is not acceptable for security decisions",
                "rand": "rand is not suitable for security or safety-critical randomness",
                "srand": "srand/rand is not suitable for security or safety-critical randomness",
            }
        )
    ),
    ComplianceRule(
        "UNECE-R156:SOFTWARE-INTEGRITY-01",
        "UNECE R156",
        ReviewSeverity.CRITICAL,
        "OTA and firmware updates require authenticity and integrity checks.",
        _firmware_update_signature_check
    ),
]


CPP_RULES = [
    ComplianceRule(
        "AUTOSAR-M18-4-1",
        "AUTOSAR C++14",
        ReviewSeverity.ERROR,
        "Dynamic heap allocation should not be used directly.",
        _regex_checker(
            "AUTOSAR-M18-4-1",
            ReviewSeverity.ERROR,
            r"\b(?:new|delete)\b",
            "Avoid direct new/delete; use RAII containers or smart-pointer factories."
        )
    ),
    ComplianceRule(
        "AUTOSAR-A18-5-2",
        "AUTOSAR C++14",
        ReviewSeverity.ERROR,
        "C allocation APIs must not be used in C++.",
        _function_call_checker(
            "AUTOSAR-A18-5-2",
            ReviewSeverity.ERROR,
            {
                "malloc": "use RAII containers or smart pointers instead",
                "calloc": "use RAII containers or smart pointers instead",
                "realloc": "use RAII containers or smart pointers instead",
                "free": "use RAII containers or smart pointers instead",
            }
        )
    ),
    ComplianceRule(
        "AUTOSAR-A5-2-2",
        "AUTOSAR C++14",
        ReviewSeverity.ERROR,
        "C-style casts are prohibited.",
        _regex_checker(
            "AUTOSAR-A5-2-2",
            ReviewSeverity.ERROR,
            r"\([A-Za-z_][\w:\s<>,\*&]*\)\s*[A-Za-z_0-9]",
            "Use static_cast, const_cast, or another explicit C++ cast form."
        )
    ),
    ComplianceRule(
        "AUTOSAR-A18-1-1",
        "AUTOSAR C++14",
        ReviewSeverity.WARNING,
        "Raw arrays should be replaced by std::array or std::vector.",
        _regex_checker(
            "AUTOSAR-A18-1-1",
            ReviewSeverity.WARNING,
            r"\b(?:std::)?(?:uint\d+_t|int\d+_t|int|char|float|double|bool)\s+[A-Za-z_]\w*\s*\[[^\]]+\]",
            "Prefer std::array or std::vector over C-style arrays."
        )
    ),
    ComplianceRule(
        "AUTOSAR-A4-10-2",
        "AUTOSAR C++14",
        ReviewSeverity.WARNING,
        "NULL should not be used.",
        _regex_checker(
            "AUTOSAR-A4-10-2",
            ReviewSeverity.WARNING,
            r"\bNULL\b",
            "Use nullptr instead of NULL."
        )
    ),
    ComplianceRule(
        "AUTOSAR-A7-1-1",
        "AUTOSAR C++14",
        ReviewSeverity.INFO,
        "Use constexpr for compile-time constants.",
        _regex_checker(
            "AUTOSAR-A7-1-1",
            ReviewSeverity.INFO,
            r"(?m)^\s*#define\s+[A-Za-z_]\w+\s+",
            "Prefer constexpr or scoped enum constants over preprocessor macros."
        )
    ),
    ComplianceRule(
        "ISO26262-SW:CONTROL-FLOW-01",
        "ISO 26262-6",
        ReviewSeverity.ERROR,
        "Safety loops need bounded execution or supervision.",
        _unbounded_loop_check
    ),
    ComplianceRule(
        "ISO26262-SW:DEFENSIVE-01",
        "ISO 26262-6",
        ReviewSeverity.WARNING,
        "Runtime safety handling must not depend on assert.",
        _assert_in_runtime_check
    ),
    ComplianceRule(
        "ISO21434:SEC-CREDENTIAL-01",
        "ISO/SAE 21434",
        ReviewSeverity.CRITICAL,
        "Vehicle software must not hardcode credentials.",
        _hardcoded_secret_check
    ),
    ComplianceRule(
        "ISO21434:SEC-BYPASS-01",
        "ISO/SAE 21434",
        ReviewSeverity.CRITICAL,
        "Vehicle software must not include authentication bypass markers.",
        _debug_bypass_check
    ),
    ComplianceRule(
        "ISO21434:CRYPTO-01",
        "ISO/SAE 21434",
        ReviewSeverity.ERROR,
        "Weak crypto and non-secure randomness are prohibited.",
        _function_call_checker_for_rule(
            "ISO21434:CRYPTO-01",
            ReviewSeverity.ERROR,
            {
                "md5": "MD5 is not acceptable for security decisions",
                "sha1": "SHA-1 is not acceptable for security decisions",
                "rand": "rand is not suitable for security or safety-critical randomness",
                "srand": "srand/rand is not suitable for security or safety-critical randomness",
            }
        )
    ),
    ComplianceRule(
        "UNECE-R156:SOFTWARE-INTEGRITY-01",
        "UNECE R156",
        ReviewSeverity.CRITICAL,
        "OTA and firmware updates require authenticity and integrity checks.",
        _firmware_update_signature_check
    ),
]
