"""CARLA 控制器脚本（python-carla）的 AST 静态契约检查。"""
import ast
from typing import List, Optional

from core.state import ReviewSeverity
from rules.compliance import ComplianceIssue

RULE_PREFIX = "CARLA-CONTRACT"
NETWORK_MODULES = {"socket", "requests", "urllib", "http", "subprocess"}


def _issue(
    rule_id: str,
    severity: ReviewSeverity,
    message: str,
    line_number: Optional[int] = None,
) -> ComplianceIssue:
    return ComplianceIssue(
        rule_id=f"{RULE_PREFIX}-{rule_id}",
        severity=severity,
        message=message,
        line_number=line_number,
    )


def check_carla_script(code: str) -> List[ComplianceIssue]:
    """检查 python-carla 控制器脚本是否满足 carla_sim 契约（不执行用户代码）。"""
    issues: List[ComplianceIssue] = []
    try:
        tree = ast.parse(code)
    except SyntaxError as exc:
        line = exc.lineno if exc.lineno else 1
        return [_issue("001", ReviewSeverity.ERROR, f"Python 语法错误: {exc.msg}", line)]

    create_controller_defs = [
        node
        for node in tree.body
        if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef))
        and node.name == "create_controller"
    ]
    if not create_controller_defs:
        issues.append(
            _issue("002", ReviewSeverity.ERROR, "缺少顶层函数 create_controller(config)。", 1)
        )
    else:
        func = create_controller_defs[0]
        positional = list(func.args.posonlyargs) + list(func.args.args)
        if len(positional) == 0 and func.args.vararg is None:
            issues.append(
                _issue(
                    "003",
                    ReviewSeverity.ERROR,
                    "顶层函数 create_controller 必须能接收位置参数 config。",
                    func.lineno,
                )
            )

    time_module_aliases = set()
    sleep_names = set()
    os_module_aliases = set()
    os_system_names = set()
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            for alias in node.names:
                top = alias.name.split(".")[0]
                bound = alias.asname or top
                if alias.name == "time":
                    time_module_aliases.add(bound)
                if alias.name == "os":
                    os_module_aliases.add(bound)
                if alias.name == "carla" or alias.name.startswith("carla."):
                    issues.append(
                        _issue(
                            "004",
                            ReviewSeverity.ERROR,
                            "契约脚本禁止 import carla（CARLA 连接由 carla_sim 负责）。",
                            node.lineno,
                        )
                    )
                if top in NETWORK_MODULES:
                    issues.append(
                        _issue(
                            "007",
                            ReviewSeverity.WARNING,
                            f"脚本导入了网络或子进程相关模块 {alias.name}，请确认确有必要。",
                            node.lineno,
                        )
                    )
        elif isinstance(node, ast.ImportFrom):
            module = node.module or ""
            top = module.split(".")[0]
            if module == "carla" or module.startswith("carla."):
                issues.append(
                    _issue(
                        "004",
                        ReviewSeverity.ERROR,
                        "契约脚本禁止从 carla 导入（CARLA 连接由 carla_sim 负责）。",
                        node.lineno,
                    )
                )
            if top in NETWORK_MODULES:
                issues.append(
                    _issue(
                        "007",
                        ReviewSeverity.WARNING,
                        f"脚本导入了网络或子进程相关模块 {module}，请确认确有必要。",
                        node.lineno,
                    )
                )
            if module == "time":
                for alias in node.names:
                    if alias.name == "sleep":
                        sleep_names.add(alias.asname or "sleep")
            if module == "os":
                for alias in node.names:
                    if alias.name == "system":
                        os_system_names.add(alias.asname or "system")

    for node in ast.walk(tree):
        if not isinstance(node, ast.Call):
            continue
        func = node.func
        if isinstance(func, ast.Name):
            if func.id in {"eval", "exec"}:
                issues.append(
                    _issue(
                        "006",
                        ReviewSeverity.ERROR,
                        f"契约脚本禁止使用 {func.id}。",
                        node.lineno,
                    )
                )
            elif func.id in sleep_names:
                issues.append(
                    _issue("005", ReviewSeverity.ERROR, "契约脚本禁止调用 time.sleep。", node.lineno)
                )
            elif func.id in os_system_names:
                issues.append(
                    _issue(
                        "007",
                        ReviewSeverity.WARNING,
                        "脚本调用了 os.system，请确认确有必要。",
                        node.lineno,
                    )
                )
        elif isinstance(func, ast.Attribute):
            owner = func.value
            if isinstance(owner, ast.Name):
                if owner.id in time_module_aliases and func.attr == "sleep":
                    issues.append(
                        _issue(
                            "005",
                            ReviewSeverity.ERROR,
                            "契约脚本禁止调用 time.sleep。",
                            node.lineno,
                        )
                    )
                if owner.id in os_module_aliases and func.attr == "system":
                    issues.append(
                        _issue(
                            "007",
                            ReviewSeverity.WARNING,
                            "脚本调用了 os.system，请确认确有必要。",
                            node.lineno,
                        )
                    )
    return issues
