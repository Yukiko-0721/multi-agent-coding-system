"""本地界面使用的配置读写工具。"""
import json
import os
from typing import Any


SETTINGS_DIR = os.path.join(os.path.expanduser("~"), ".v-pilot")
SETTINGS_FILE = os.path.join(SETTINGS_DIR, "settings.json")

AGENT_KEYS = ("coder", "safety", "architect", "protocol_expert")


def _default_agent_settings() -> dict[str, str]:
    return {
        "api_key": "",
        "base_url": "https://api.openai.com/v1",
        "model": "gpt-4",
    }


DEFAULT_SETTINGS = {
    "default": {
        "api_key": "",
        "base_url": "https://api.openai.com/v1",
        "model": "gpt-4",
    },
    "agents": {
        agent_key: _default_agent_settings()
        for agent_key in AGENT_KEYS
    },
}


def _normalize_settings(data: dict[str, Any]) -> dict[str, Any]:
    settings = {
        "default": dict(DEFAULT_SETTINGS["default"]),
        "agents": {
            agent_key: _default_agent_settings()
            for agent_key in AGENT_KEYS
        },
    }

    default_data = data.get("default", {}) if isinstance(data, dict) else {}
    if isinstance(default_data, dict):
        settings["default"].update(
            {
                key: default_data[key]
                for key in ("api_key", "base_url", "model")
                if key in default_data
            }
        )

    agents_data = data.get("agents", {}) if isinstance(data, dict) else {}
    if isinstance(agents_data, dict):
        for agent_key in AGENT_KEYS:
            agent_data = agents_data.get(agent_key, {})
            if isinstance(agent_data, dict):
                settings["agents"][agent_key].update(
                    {
                        key: agent_data[key]
                        for key in ("api_key", "base_url", "model")
                        if key in agent_data
                    }
                )

    return settings


def load_settings() -> dict[str, Any]:
    """读取本地设置文件。不存在时返回默认值。"""

    if not os.path.exists(SETTINGS_FILE):
        return _normalize_settings({})

    try:
        with open(SETTINGS_FILE, "r", encoding="utf-8") as file:
            data = json.load(file)
    except (OSError, json.JSONDecodeError):
        return _normalize_settings({})

    return _normalize_settings(data)


def save_settings(settings: dict[str, Any]) -> dict[str, Any]:
    """保存本地设置文件并返回写入后的结果。"""

    current = load_settings()
    updated = _normalize_settings(settings)

    current["default"].update(updated["default"])
    for agent_key in AGENT_KEYS:
        current["agents"][agent_key].update(updated["agents"][agent_key])

    os.makedirs(SETTINGS_DIR, exist_ok=True)
    with open(SETTINGS_FILE, "w", encoding="utf-8") as file:
        json.dump(current, file, ensure_ascii=False, indent=2)

    return current


def _mask_api_key(api_key: str) -> str:
    if not api_key:
        return ""
    if len(api_key) > 8:
        return f"{api_key[:4]}...{api_key[-4:]}"
    return "*" * len(api_key)


def get_masked_settings() -> dict[str, Any]:
    """返回适合前端展示的设置，不暴露完整密钥。"""

    settings = load_settings()

    return {
        "default": {
            "api_key_masked": _mask_api_key(settings["default"]["api_key"]),
            "api_key_set": bool(settings["default"]["api_key"]),
            "base_url": settings["default"]["base_url"],
            "model": settings["default"]["model"],
        },
        "agents": {
            agent_key: {
                "api_key_masked": _mask_api_key(settings["agents"][agent_key]["api_key"]),
                "api_key_set": bool(settings["agents"][agent_key]["api_key"]),
                "base_url": settings["agents"][agent_key]["base_url"],
                "model": settings["agents"][agent_key]["model"],
            }
            for agent_key in AGENT_KEYS
        },
    }
