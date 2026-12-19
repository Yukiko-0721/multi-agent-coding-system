"""场景配置加载、默认值合并与校验。"""
import copy
import json
import math
import os
from dataclasses import dataclass
from typing import Optional

from carla_sim.errors import ConfigError

DEFAULT_SIMULATION = {
    "duration": 20.0,
    "dt": 0.05,
    "map": None,
    "spawn_index": 0,
    "ego_blueprint": "vehicle.tesla.model3",
    "lane_width": 3.5,
    "waypoints_ahead": 5,
    "waypoints_spacing": 8.0,
    "first_waypoint_offset": 4.0,
}
DEFAULT_BUS = {"enabled": False, "kind": "can", "max_frames_per_tick": 8}
DEFAULT_SERVICE_LAYER = {
    "enabled": False,
    "hardened": False,
    "max_requests_per_tick": 10,
    "max_failed_auth_attempts": 3,
}
DEFAULT_CLOUD_LAYER = {
    "enabled": False,
    "hardened": False,
}
DEFAULT_METRICS = {"cross_track_threshold": 1.75, "collision_gap": 0.5, "ttc_threshold": 1.0}


@dataclass
class SimConfig:
    """一次运行（CLI 或接口）解析后的配置。"""

    scenario_path: str
    controller_path: str = ""
    backend: str = "mock"
    host: str = ""
    port: int = 2000
    timeout: float = 10.0
    output_dir: str = "carla_sim/runs"
    run_id: Optional[str] = None


def merge_defaults(scenario: dict) -> dict:
    """深拷贝场景并补齐顶层分节缺省值。"""
    if not isinstance(scenario, dict):
        raise ConfigError("场景配置必须是 JSON 对象。")
    merged = copy.deepcopy(scenario)
    merged.setdefault("name", "scenario")
    merged.setdefault("description", "")

    simulation = merged.get("simulation")
    if simulation is None:
        simulation = {}
    if not isinstance(simulation, dict):
        raise ConfigError("simulation 必须是对象。")
    merged_simulation = copy.deepcopy(DEFAULT_SIMULATION)
    merged_simulation.update(simulation)
    merged["simulation"] = merged_simulation

    sections = (
        ("bus", DEFAULT_BUS),
        ("service_layer", DEFAULT_SERVICE_LAYER),
        ("cloud_layer", DEFAULT_CLOUD_LAYER),
        ("metrics", DEFAULT_METRICS),
    )
    for key, defaults in sections:
        section = merged.get(key)
        if section is None:
            section = {}
        if not isinstance(section, dict):
            raise ConfigError(f"{key} 必须是对象。")
        merged_section = copy.deepcopy(defaults)
        merged_section.update(section)
        merged[key] = merged_section

    attacks = merged.get("attacks")
    if attacks is None:
        attacks = []
    if not isinstance(attacks, list):
        raise ConfigError("attacks 必须是数组。")
    merged["attacks"] = copy.deepcopy(attacks)
    return merged


def _require_number(section: dict, key: str, positive: bool = False, non_negative: bool = False) -> float:
    value = section.get(key)
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        raise ConfigError(f"{key} 必须是数值: {value!r}")
    number = float(value)
    if not math.isfinite(number):
        raise ConfigError(f"{key} 必须是有限数值: {value!r}")
    if positive and number <= 0:
        raise ConfigError(f"{key} 必须 > 0: {number}")
    if non_negative and number < 0:
        raise ConfigError(f"{key} 必须 >= 0: {number}")
    section[key] = number
    return number


def _require_int(section: dict, key: str, min_value: int = 0) -> int:
    value = section.get(key)
    if isinstance(value, bool) or not isinstance(value, int):
        raise ConfigError(f"{key} 必须是整数: {value!r}")
    if value < min_value:
        raise ConfigError(f"{key} 必须 >= {min_value}: {value}")
    return value


def validate_scenario(scenario: dict) -> dict:
    """合并默认值并校验场景字段、攻击条目与依赖一致性。"""
    merged = merge_defaults(scenario)

    if not isinstance(merged.get("name"), str) or not merged["name"]:
        raise ConfigError("name 必须是非空字符串。")
    if not isinstance(merged.get("description"), str):
        raise ConfigError("description 必须是字符串。")

    simulation = merged["simulation"]
    _require_number(simulation, "duration", positive=True)
    _require_number(simulation, "dt", positive=True)
    _require_number(simulation, "lane_width", positive=True)
    _require_number(simulation, "waypoints_spacing", positive=True)
    _require_number(simulation, "first_waypoint_offset", non_negative=True)
    _require_int(simulation, "spawn_index", min_value=0)
    _require_int(simulation, "waypoints_ahead", min_value=1)
    if simulation["map"] is not None and not isinstance(simulation["map"], str):
        raise ConfigError("simulation.map 必须是字符串或 null。")
    if not isinstance(simulation["ego_blueprint"], str) or not simulation["ego_blueprint"]:
        raise ConfigError("simulation.ego_blueprint 必须是非空字符串。")

    bus = merged["bus"]
    if not isinstance(bus.get("enabled"), bool):
        raise ConfigError("bus.enabled 必须是布尔值。")
    if bus.get("kind") not in {"can", "lin"}:
        raise ConfigError(f"bus.kind 非法: {bus.get('kind')!r}")
    _require_int(bus, "max_frames_per_tick", min_value=1)

    service_layer = merged["service_layer"]
    for key in ("enabled", "hardened"):
        if not isinstance(service_layer.get(key), bool):
            raise ConfigError(f"service_layer.{key} 必须是布尔值。")
    _require_int(service_layer, "max_requests_per_tick", min_value=1)
    _require_int(service_layer, "max_failed_auth_attempts", min_value=1)

    cloud_layer = merged["cloud_layer"]
    for key in ("enabled", "hardened"):
        if not isinstance(cloud_layer.get(key), bool):
            raise ConfigError(f"cloud_layer.{key} 必须是布尔值。")

    metrics = merged["metrics"]
    _require_number(metrics, "cross_track_threshold", positive=True)
    _require_number(metrics, "collision_gap", non_negative=True)
    _require_number(metrics, "ttc_threshold", positive=True)

    for index, entry in enumerate(merged["attacks"]):
        if not isinstance(entry, dict):
            raise ConfigError(f"attacks[{index}] 必须是对象。")
        attack_type = entry.get("type")
        if not isinstance(attack_type, str) or not attack_type:
            raise ConfigError(f"attacks[{index}].type 必须是非空字符串。")
        start = entry.get("start", 0.0)
        if isinstance(start, bool) or not isinstance(start, (int, float)) or start < 0:
            raise ConfigError(f"attacks[{index}].start 必须是非负数值。")
        duration = entry.get("duration")
        if duration is not None:
            if isinstance(duration, bool) or not isinstance(duration, (int, float)) or duration < 0:
                raise ConfigError(f"attacks[{index}].duration 必须是非负数值或 null。")
        params = entry.get("params")
        if params is None:
            params = {}
            entry["params"] = params
        if not isinstance(params, dict):
            raise ConfigError(f"attacks[{index}].params 必须是对象。")

        if attack_type == "can_inject":
            attack_bus = params.get("bus", "can")
            if attack_bus == "lin":
                if not bus["enabled"] or bus["kind"] != "lin":
                    raise ConfigError("can_inject（LIN 模式）要求 bus.enabled=true 且 bus.kind='lin'。")
            elif attack_bus == "can":
                if not bus["enabled"] or bus["kind"] != "can":
                    raise ConfigError("can_inject（CAN 模式）要求 bus.enabled=true 且 bus.kind='can'。")
            else:
                raise ConfigError(f"can_inject: 未知 bus {attack_bus!r}")
        elif attack_type == "someip_uds":
            if not service_layer["enabled"]:
                raise ConfigError("someip_uds 攻击要求 service_layer.enabled=true。")
        elif attack_type in {"tls_downgrade", "app_replay", "ota_firmware_replace"}:
            if not cloud_layer["enabled"]:
                raise ConfigError(
                    f"{attack_type} 攻击要求 cloud_layer.enabled=true。"
                )
    return merged


def load_scenario(path: str) -> dict:
    """读取 JSON 场景文件并校验。"""
    if not path:
        raise ConfigError("场景文件路径不能为空。")
    try:
        with open(path, "r", encoding="utf-8") as file:
            data = json.load(file)
    except OSError as exc:
        raise ConfigError(f"无法读取场景文件 {path}: {exc}") from exc
    except ValueError as exc:
        raise ConfigError(f"场景文件不是合法 JSON {path}: {exc}") from exc
    return validate_scenario(data)


def default_controller_config(scenario: dict, origin: dict) -> dict:
    """构造传给 create_controller(config) 的配置字典。"""
    simulation = scenario.get("simulation", {})
    return {
        "scenario_name": scenario.get("name", "scenario"),
        "dt": float(simulation.get("dt", DEFAULT_SIMULATION["dt"])),
        "duration": float(simulation.get("duration", DEFAULT_SIMULATION["duration"])),
        "lane_width": float(simulation.get("lane_width", DEFAULT_SIMULATION["lane_width"])),
        "origin": {"lat": float(origin["lat"]), "lon": float(origin["lon"])},
    }


def env_defaults() -> dict:
    """读取 CARLA_HOST / CARLA_PORT / CARLA_TIMEOUT 环境变量作为后备默认值。"""
    host = os.environ.get("CARLA_HOST", "").strip()
    port_raw = os.environ.get("CARLA_PORT", "").strip()
    timeout_raw = os.environ.get("CARLA_TIMEOUT", "").strip()
    port = None
    if port_raw:
        try:
            port = int(port_raw)
        except ValueError as exc:
            raise ConfigError(f"环境变量 CARLA_PORT 不是整数: {port_raw!r}") from exc
    timeout = None
    if timeout_raw:
        try:
            timeout = float(timeout_raw)
        except ValueError as exc:
            raise ConfigError(f"环境变量 CARLA_TIMEOUT 不是数值: {timeout_raw!r}") from exc
    return {"host": host, "port": port, "timeout": timeout}
