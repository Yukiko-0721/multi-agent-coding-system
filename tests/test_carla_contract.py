"""V-Pilot 的 CARLA 控制器语言接入与静态契约检查测试。"""
import os
import sys

if hasattr(sys.stdout, "reconfigure"):
    sys.stdout.reconfigure(encoding="utf-8")

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "server"))


def test_language_rules_accept_python_carla_aliases():
    from llm.prompts import (
        get_coder_system_prompt,
        get_language_rules,
        get_safety_system_prompt,
    )

    rules = get_language_rules("python-carla")
    assert rules["name"] == "Python (CARLA 控制器)"
    assert "CARLA 控制器脚本契约（carla_sim）" in rules["standard"]
    assert get_language_rules("carla") is rules
    assert get_language_rules("carla-python") is rules
    prompt = get_coder_system_prompt("python-carla")
    assert "create_controller" in prompt
    assert "111320" in prompt
    assert "110540" in prompt
    assert "__main__" in prompt
    safety_prompt = get_safety_system_prompt("carla")
    assert "Python (CARLA 控制器)" in safety_prompt


def test_coder_extracts_python_carla_fence():
    from agents.coder import CoderAgent

    coder = CoderAgent(use_llm=False)
    response = (
        "```python-carla\n"
        "def create_controller(config):\n"
        "    return None\n"
        "```"
    )
    extracted = coder._extract_code_from_response(response)
    assert extracted.startswith("def create_controller")


def test_logger_maps_python_carla_to_py(tmp_path):
    from core.logger import WorkflowLogger

    logger = WorkflowLogger()
    logger.output_dir = str(tmp_path)
    logger.session_id = "carla_test_session"
    path = logger.save_output("x = 1", "req", "APPROVED", 1, "python-carla")
    assert path.endswith(".py")
    assert os.path.isfile(path)


def test_ui_has_python_carla_option():
    ui_path = os.path.join(os.path.dirname(__file__), "..", "server", "ui", "index.html")
    with open(ui_path, "r", encoding="utf-8") as file:
        html = file.read()
    assert '<option value="python-carla">Python (CARLA)</option>' in html


VALID_TEMPLATE = '''"""合规的 CARLA 控制器模板。"""


def create_controller(config: dict):
    """返回提供 step(obs) 的控制器对象。"""

    class Controller:
        def __init__(self, cfg: dict):
            self.origin = cfg["origin"]

        def step(self, obs: dict) -> dict:
            return {"throttle": 0.5, "steer": 0.0, "brake": 0.0}

    return Controller(config)


if __name__ == "__main__":
    from carla_sim.runner import main
    raise SystemExit(main(controller_factory=create_controller))
'''


def _rule_ids(code: str) -> set:
    from rules.carla_contract import check_carla_script

    return {issue.rule_id for issue in check_carla_script(code)}


def test_valid_template_has_no_errors():
    from core.state import ReviewSeverity
    from rules.carla_contract import check_carla_script

    issues = check_carla_script(VALID_TEMPLATE)
    errors = [
        issue
        for issue in issues
        if issue.severity in {ReviewSeverity.ERROR, ReviewSeverity.CRITICAL}
    ]
    assert errors == []


def test_syntax_error_reports_001():
    from core.state import ReviewSeverity
    from rules.carla_contract import check_carla_script

    issues = check_carla_script("def create_controller(:\n    pass\n")
    assert len(issues) == 1
    assert issues[0].rule_id == "CARLA-CONTRACT-001"
    assert issues[0].severity == ReviewSeverity.ERROR
    assert issues[0].line_number is not None


def test_missing_create_controller_reports_002():
    assert "CARLA-CONTRACT-002" in _rule_ids("def other(config):\n    return None\n")


def test_create_controller_without_positional_param_reports_003():
    assert "CARLA-CONTRACT-003" in _rule_ids("def create_controller():\n    return None\n")
    assert "CARLA-CONTRACT-003" not in _rule_ids(
        "def create_controller(config=None):\n    return None\n"
    )
    assert "CARLA-CONTRACT-003" not in _rule_ids(
        "def create_controller(*args):\n    return None\n"
    )


def test_import_carla_reports_004():
    assert "CARLA-CONTRACT-004" in _rule_ids(
        "import carla\n\ndef create_controller(config):\n    return None\n"
    )
    assert "CARLA-CONTRACT-004" in _rule_ids(
        "from carla import Client\n\ndef create_controller(config):\n    return None\n"
    )


def test_sleep_reports_005():
    assert "CARLA-CONTRACT-005" in _rule_ids(
        "import time\n\ndef create_controller(config):\n    time.sleep(0.1)\n    return None\n"
    )
    assert "CARLA-CONTRACT-005" in _rule_ids(
        "from time import sleep\n\ndef create_controller(config):\n    sleep(0.1)\n    return None\n"
    )


def test_eval_exec_report_006():
    assert "CARLA-CONTRACT-006" in _rule_ids(
        "def create_controller(config):\n    eval('1')\n    return None\n"
    )
    assert "CARLA-CONTRACT-006" in _rule_ids(
        "def create_controller(config):\n    exec('pass')\n    return None\n"
    )


def test_network_imports_and_os_system_report_007_warning():
    from core.state import ReviewSeverity
    from rules.carla_contract import check_carla_script

    samples = [
        "import socket\n\ndef create_controller(config):\n    return None\n",
        "import subprocess\n\ndef create_controller(config):\n    return None\n",
        "import os\n\ndef create_controller(config):\n    os.system('echo hi')\n    return None\n",
    ]
    for code in samples:
        issues = [
            issue
            for issue in check_carla_script(code)
            if issue.rule_id == "CARLA-CONTRACT-007"
        ]
        assert issues, code
        assert all(issue.severity == ReviewSeverity.WARNING for issue in issues)


def test_compliance_routes_python_carla_aliases():
    from rules.compliance import run_compliance_checks

    for language in ("python-carla", "carla", "carla-python"):
        issues = run_compliance_checks("import carla\n", language)
        assert any(issue.rule_id == "CARLA-CONTRACT-004" for issue in issues)
    assert run_compliance_checks("import carla\n", "python") == []
