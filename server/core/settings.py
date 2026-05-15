"""本地界面使用的配置读写工具。"""
import json
import os
from typing import Any


SETTINGS_DIR = os.path.join(os.path.expanduser("~"), ".v-pilot")
SETTINGS_FILE = os.path.join(SETTINGS_DIR, "settings.json")


DEFAULT_SETTINGS = {
    "llm_api_key": "",
    "llm_base_url": "https://api.openai.com/v1",
    "llm_model": "gpt-4",
}


def load_settings() -> dict[str, Any]:
    """读取本地设置文件。不存在时返回默认值。"""

    if not os.path.exists(SETTINGS_FILE):
        return dict(DEFAULT_SETTINGS)

    try:
        with open(SETTINGS_FILE, "r", encoding="utf-8") as file:
            data = json.load(file)
    except (OSError, json.JSONDecodeError):
        return dict(DEFAULT_SETTINGS)

    settings = dict(DEFAULT_SETTINGS)
    settings.update({key: value for key, value in data.items() if key in settings})
    return settings


def save_settings(settings: dict[str, Any]) -> dict[str, Any]:
    """保存本地设置文件并返回写入后的结果。"""

    current = load_settings()
    current.update({key: value for key, value in settings.items() if key in DEFAULT_SETTINGS})

    os.makedirs(SETTINGS_DIR, exist_ok=True)
    with open(SETTINGS_FILE, "w", encoding="utf-8") as file:
        json.dump(current, file, ensure_ascii=False, indent=2)

    return current


def get_masked_settings() -> dict[str, Any]:
    """返回适合前端展示的设置，不暴露完整密钥。"""

    settings = load_settings()
    api_key = settings.get("llm_api_key", "")
    masked_key = ""
    if api_key:
        masked_key = f"{api_key[:4]}...{api_key[-4:]}" if len(api_key) > 8 else "*" * len(api_key)

    return {
        "llm_api_key_masked": masked_key,
        "llm_api_key_set": bool(api_key),
        "llm_base_url": settings.get("llm_base_url", DEFAULT_SETTINGS["llm_base_url"]),
        "llm_model": settings.get("llm_model", DEFAULT_SETTINGS["llm_model"]),
    }
