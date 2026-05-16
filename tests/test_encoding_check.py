"""UTF-8 编码检查脚本测试。"""

from __future__ import annotations

import importlib.util
from pathlib import Path


MODULE_PATH = Path(__file__).resolve().parents[1] / "scripts" / "check_text_encoding.py"
SPEC = importlib.util.spec_from_file_location("check_text_encoding", MODULE_PATH)
assert SPEC and SPEC.loader
MODULE = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(MODULE)


def test_should_skip_generated_and_cache_paths():
    assert MODULE.should_skip_path(Path("log/workflow.md")) is True
    assert MODULE.should_skip_path(Path("__pycache__/demo.pyc")) is True
    assert MODULE.should_skip_path(Path("server/app.py")) is False


def test_check_text_file_accepts_utf8_bom(tmp_path: Path):
    path = tmp_path / "bom.txt"
    path.write_bytes(b"\xef\xbb\xbf\xe4\xb8\xad\xe6\x96\x87\n")

    assert MODULE.check_text_file(path) == []


def test_check_text_file_reports_non_utf8_text(tmp_path: Path):
    path = tmp_path / "gbk.txt"
    path.write_bytes("中文内容".encode("gbk"))

    issues = MODULE.check_text_file(path)

    assert issues
    assert "UTF-8" in issues[0]


def test_check_text_file_skips_binary_payload(tmp_path: Path):
    path = tmp_path / "data.bin"
    path.write_bytes(b"\x00\x01\x02\x03")

    assert MODULE.check_text_file(path) == []
