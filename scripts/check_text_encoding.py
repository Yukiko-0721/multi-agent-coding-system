"""检查仓库文本文件是否统一为 UTF-8。"""

from __future__ import annotations

import argparse
import subprocess
import sys
from pathlib import Path
from typing import Iterable

ROOT = Path(__file__).resolve().parents[1]

SKIP_DIR_NAMES = {
    ".git",
    ".pytest_cache",
    "__pycache__",
    "node_modules",
}

SKIP_PREFIXES = {
    "extension/out/",
}

GENERATED_PREFIXES = {
    "log/",
    "output/",
}

BINARY_EXTENSIONS = {
    ".bmp",
    ".class",
    ".dll",
    ".exe",
    ".gif",
    ".ico",
    ".jar",
    ".jpeg",
    ".jpg",
    ".pdf",
    ".png",
    ".pyc",
    ".pyd",
    ".pyo",
    ".so",
    ".wav",
    ".zip",
}


def _to_posix(relative_path: Path) -> str:
    return relative_path.as_posix()


def should_skip_path(relative_path: Path, include_generated: bool = False) -> bool:
    parts = set(relative_path.parts)
    if parts & SKIP_DIR_NAMES:
        return True

    posix_path = _to_posix(relative_path)
    if any(posix_path.startswith(prefix) for prefix in SKIP_PREFIXES):
        return True
    if not include_generated and any(
        posix_path.startswith(prefix) for prefix in GENERATED_PREFIXES
    ):
        return True

    return relative_path.suffix.lower() in BINARY_EXTENSIONS


def is_probably_binary(data: bytes) -> bool:
    if b"\x00" in data:
        return True

    text_bytes = b"\t\n\r\f\b"
    for byte in data[:1024]:
        if byte < 32 and byte not in text_bytes:
            return True
    return False


def iter_repo_files(root: Path) -> Iterable[Path]:
    try:
        completed = subprocess.run(
            ["git", "ls-files", "-z"],
            cwd=root,
            check=True,
            capture_output=True,
        )
    except (FileNotFoundError, subprocess.CalledProcessError):
        for path in root.rglob("*"):
            if path.is_file():
                yield path
        return

    for raw_path in completed.stdout.split(b"\x00"):
        if not raw_path:
            continue
        yield root / raw_path.decode("utf-8")


def check_text_file(path: Path) -> list[str]:
    issues: list[str] = []
    raw = path.read_bytes()

    if is_probably_binary(raw):
        return issues

    try:
        text = raw.decode("utf-8-sig")
    except UnicodeDecodeError as exc:
        issues.append(f"无法按 UTF-8 解码: {exc}")
        return issues

    if "\ufffd" in text:
        issues.append("包含替换字符 U+FFFD，疑似发生过错误转码。")

    return issues


def scan_repository(root: Path, include_generated: bool = False) -> list[tuple[Path, list[str]]]:
    problems: list[tuple[Path, list[str]]] = []
    for path in iter_repo_files(root):
        relative_path = path.relative_to(root)
        if should_skip_path(relative_path, include_generated=include_generated):
            continue

        issues = check_text_file(path)
        if issues:
            problems.append((relative_path, issues))
    return problems


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        description="检查仓库文本文件是否统一为 UTF-8，并跳过常见二进制/生成目录。"
    )
    parser.add_argument(
        "--include-generated",
        action="store_true",
        help="把 log/ 和 output/ 也纳入检查。",
    )
    return parser


def main() -> int:
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8")
    if hasattr(sys.stderr, "reconfigure"):
        sys.stderr.reconfigure(encoding="utf-8")

    args = build_parser().parse_args()
    problems = scan_repository(ROOT, include_generated=args.include_generated)

    if not problems:
        print("编码检查通过：已检查的文本文件均可按 UTF-8 读取。")
        print("提示：如果终端里看到中文乱码，优先怀疑控制台编码，而不是文件字节本身损坏。")
        return 0

    print("发现疑似编码问题：")
    for relative_path, issues in problems:
        print(f"- {relative_path.as_posix()}")
        for issue in issues:
            print(f"  - {issue}")
    return 1


if __name__ == "__main__":
    raise SystemExit(main())
