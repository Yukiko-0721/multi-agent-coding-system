"""Tests for architect decision parsing and failure handling."""
import os
import sys

if hasattr(sys.stdout, "reconfigure"):
    sys.stdout.reconfigure(encoding="utf-8")

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "server"))

from agents.architect import ArchitectAgent


def test_architect_rejects_invalid_json_response():
    agent = ArchitectAgent(use_llm=False)

    decision = agent._parse_decision("approve this code please")

    assert decision["decision"] == "REJECT"
    assert decision["reason"] == "架构决策响应不是合法的 JSON。"
    assert decision["suggestions"]


def main():
    test_architect_rejects_invalid_json_response()
    print("Architect tests passed.")


if __name__ == "__main__":
    main()
