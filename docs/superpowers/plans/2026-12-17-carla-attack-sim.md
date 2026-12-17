# V-Pilot × CARLA 攻击模拟接入实现计划

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** 实现设计文档 `docs/superpowers/specs/2026-12-17-carla-attack-sim-design.md` 定义的“最小接入脚手架”：独立 `carla_sim/` 仿真包（控制器契约、Mock/CARLA 1.0 双后端、四类攻击插件、统一指标与产物）与 V-Pilot 轻量接入（`python-carla` 语言、静态契约检查、两个 HTTP 接口）。

**Architecture:** 方案 A：`carla_sim/` 仅依赖标准库（`carla` 仅在真实后端 `connect()` 内延迟导入），由 `runner` 加载 V-Pilot 生成的“契约控制器插件”（`create_controller(config)` → `step(obs)`），在固定步长循环中按确定性顺序执行“传感器攻击改写 → 控制器 → 总线仲裁 → 服务层效果 → 后端步进 → 指标记录”；V-Pilot 侧通过提示词、AST 静态规则和子进程调用 runner 接入，不直接 `import carla_sim`。

**Tech Stack:** Python 3.13（conda 环境 `v-pilot`，Python 3.13.18）、标准库（`ast`、`json`、`argparse`、`subprocess`、`secrets`、`dataclasses`）、V-Pilot 既有 FastAPI + pytest 技术栈；真实后端额外需要 PyPI `carla==1.0`（cp313 win wheel，本期不安装）。

## Global Constraints

- 运行环境：conda 环境 `v-pilot`（Python 3.13.18）。解释器绝对路径：`D:\Anaconda\envs\v-pilot\python.exe`。若已 `conda activate v-pilot`，命令中的 `D:\Anaconda\envs\v-pilot\python.exe` 可替换为 `python`。
- `carla_sim/` 仅使用标准库；`carla==1.0` 只写入 `carla_sim/requirements.txt`（仅真实后端需要，本期不执行安装）。
- 实现必须与已评审的设计文档 `docs/superpowers/specs/2026-12-17-carla-attack-sim-design.md` 一致：字段名、常量值、退出码、理由字符串（`reason`）、默认参数、API 路径与状态码均以设计文档为准。两处对设计文档的显式澄清（为保证设计 8.1 测试断言可同时成立）：
  1. `can_inject`：`override_ticks` 只在**未过载**的 tick 统计（过载 tick 归入 `overload_ticks`），因此 `dos` 模式的 reason 为 `bus_overload`，`override`/`replay` 模式为 `control_override`。
  2. `someip_uds`：`mode == "dos"` 时 reason 优先级为 `dos_overload` > `service_request_accepted`；其余模式仍为 `service_request_accepted` > `dos_overload`。并且 `accepted` 统计只计入被接受的方法调用与 `SecurityAccess` 解锁成功，不含 `RequestSeed`/`Authenticate` 的应答。
- 未知攻击类型由 `carla_sim.attacks.create_attacks()` 抛出 `ConfigError`（`config.validate_scenario()` 不导入攻击注册表，避免循环依赖）；场景字段、攻击依赖（`can_inject` 需要匹配的 `bus`，`someip_uds` 需要 `service_layer.enabled`）、`start`/`duration` 合法性由 `validate_scenario()` 校验。
- 提交策略（覆盖 writing-plans 的 Commit 步骤）：当前工作区已有用户大量未提交改动（`CHANGELOG.md`、`LEARNING_GUIDE.md`、`README.md`、`server/agents/__init__.py`、`server/agents/protocol_expert.py`、`server/agents/safety.py`、`server/app.py`、`server/core/logger.py`、`server/core/orchestrator.py`、`server/core/state.py`、`server/llm/prompts.py`、`server/requirements.txt`、`server/rules/__init__.py`、`server/rules/compliance.py`、`server/ui/index.html`、`tests/test_api.py`、`tests/test_protocol_expert.py`、`tests/test_rules.py`，未跟踪 `docs/` 与 `server/requirements-dev.txt`）。**不要执行 `git add` / `git commit`**；每个任务末尾的“记录检查点”只用 `git status --short -- <涉及文件>` 确认改动范围。用户明确要求提交时再提交，且必须排除上述既有脏文件。
- 所有对既有文件的修改只做最小差量；保持文件原有行尾与编码（UTF-8）。
- Mock 运行结果永远标记 `"backend": "mock"`，不得作为真实 CARLA 运行证据；真实 CARLA 后端本期无法在本机验证（无服务端），代码按 CARLA 1.0 PythonAPI 编写。
- 测试基线：现有全量 `pytest -q` 为 `53 passed, 2 skipped, 1 failed`，唯一失败项 `tests/test_api.py::test_generate_endpoint_accepts_agent_specific_configs` 为预先存在（假 key 请求外网报 Connection error 返回 500），不得修改该测试或让新失败混入。
- `tests/test_carla_api.py` 与 `tests/test_carla_sim.py` 会在 `output/`、`log/`、`carla_sim/runs/` 写入测试临时产物（均已被 `.gitignore` 忽略）；测试必须用 `tmp_path` 或 `finally` 清理自己创建的临时文件，不要删除用户目录或工作区外文件。
- 测试命令统一在仓库根目录 `D:\pjs\multi-agent-coding-system` 下执行；PowerShell 5.1 语法，不用 Bash 语法。

---

### Task 1: 包骨架、异常与坐标换算

**Files:**
- Create: `carla_sim/__init__.py`
- Create: `carla_sim/errors.py`
- Create: `carla_sim/geo.py`
- Create: `carla_sim/requirements.txt`
- Modify: `.gitignore`（文件末尾追加 `carla_sim/runs/`）
- Test: `tests/test_carla_sim.py`

**Interfaces:**
- Consumes: 无
- Produces:
  - `carla_sim.errors.CarlaSimError`（基类）、`ConfigError`、`ContractError`、`BackendError`（均继承 `CarlaSimError`）
  - `carla_sim.geo.MOCK_ORIGIN = {"lat": 31.2304, "lon": 121.4737}`
  - `carla_sim.geo.METERS_PER_DEG_LAT = 110540.0`、`carla_sim.geo.METERS_PER_DEG_LON_EQUATOR = 111320.0`
  - `carla_sim.geo.to_local_xy(lat: float, lon: float, origin: dict) -> tuple[float, float]`（返回 `(x_east, y_north)`）
  - `carla_sim.geo.from_local_xy(x: float, y: float, origin: dict) -> dict`（返回 `{"lat": float, "lon": float}`）

- [ ] **Step 1: 写失败测试**

创建 `tests/test_carla_sim.py`，内容如下：

```python
"""carla_sim 仿真包测试（Mock 后端，不依赖 CARLA 服务端）。"""
import json
import os
import subprocess
import sys

import pytest

if hasattr(sys.stdout, "reconfigure"):
    sys.stdout.reconfigure(encoding="utf-8")

REPO_ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))
if REPO_ROOT not in sys.path:
    sys.path.insert(0, REPO_ROOT)

import carla_sim
from carla_sim import geo
from carla_sim.errors import BackendError, CarlaSimError, ConfigError, ContractError


def test_geo_round_trip():
    origin = {"lat": 31.2304, "lon": 121.4737}
    x, y = geo.to_local_xy(origin["lat"], origin["lon"], origin)
    assert abs(x) < 1e-6
    assert abs(y) < 1e-6
    moved = geo.from_local_xy(10.0, 20.0, origin)
    x2, y2 = geo.to_local_xy(moved["lat"], moved["lon"], origin)
    assert abs(x2 - 10.0) < 1e-6
    assert abs(y2 - 20.0) < 1e-6


def test_error_hierarchy():
    assert issubclass(ConfigError, CarlaSimError)
    assert issubclass(ContractError, CarlaSimError)
    assert issubclass(BackendError, CarlaSimError)
    assert carla_sim.__name__ == "carla_sim"
```

- [ ] **Step 2: 运行测试确认失败**

Run: `D:\Anaconda\envs\v-pilot\python.exe -m pytest tests/test_carla_sim.py -q`
Expected: FAIL / collection error（`ModuleNotFoundError: No module named 'carla_sim'`）

- [ ] **Step 3: 实现包骨架**

`carla_sim/__init__.py`：

```python
"""V-Pilot × CARLA 攻击模拟仿真包。"""
```

`carla_sim/errors.py`：

```python
"""carla_sim 运行时异常类型。"""


class CarlaSimError(Exception):
    """carla_sim 所有可预期错误的基类。"""


class ConfigError(CarlaSimError):
    """场景配置、命令行参数或攻击参数非法。"""


class ContractError(CarlaSimError):
    """控制器脚本违反契约。"""


class BackendError(CarlaSimError):
    """仿真后端（Mock 或 CARLA）不可用或初始化失败。"""
```

`carla_sim/geo.py`：

```python
"""经纬度与局部东/北坐标的换算。

与 V-Pilot python-carla 提示词中固定的公式保持一致：
x_east  = (lon - lon0) * 111320 * cos(radians(lat0))
y_north = (lat - lat0)  * 110540
"""
import math

MOCK_ORIGIN = {"lat": 31.2304, "lon": 121.4737}
METERS_PER_DEG_LAT = 110540.0
METERS_PER_DEG_LON_EQUATOR = 111320.0


def to_local_xy(lat: float, lon: float, origin: dict) -> tuple[float, float]:
    """把经纬度转换为相对 origin 的局部坐标 (x_east, y_north)，单位米。"""
    lat0 = float(origin["lat"])
    lon0 = float(origin["lon"])
    x_east = (float(lon) - lon0) * METERS_PER_DEG_LON_EQUATOR * math.cos(math.radians(lat0))
    y_north = (float(lat) - lat0) * METERS_PER_DEG_LAT
    return x_east, y_north


def from_local_xy(x: float, y: float, origin: dict) -> dict:
    """把局部坐标 (x_east, y_north) 转回 {"lat", "lon"}。"""
    lat0 = float(origin["lat"])
    lon0 = float(origin["lon"])
    cos_lat = math.cos(math.radians(lat0))
    if cos_lat == 0.0:
        lon = lon0
    else:
        lon = lon0 + float(x) / (METERS_PER_DEG_LON_EQUATOR * cos_lat)
    lat = lat0 + float(y) / METERS_PER_DEG_LAT
    return {"lat": lat, "lon": lon}
```

`carla_sim/requirements.txt`：

```text
carla==1.0
```

修改 `.gitignore`：在文件末尾追加（保留文件末尾已有内容）：

```gitignore

# CARLA simulation run artifacts
carla_sim/runs/
```

- [ ] **Step 4: 运行测试确认通过**

Run: `D:\Anaconda\envs\v-pilot\python.exe -m pytest tests/test_carla_sim.py -q`
Expected: `2 passed`

- [ ] **Step 5: 记录检查点（不自动提交）**

Run: `git status --short -- carla_sim/__init__.py carla_sim/errors.py carla_sim/geo.py carla_sim/requirements.txt .gitignore tests/test_carla_sim.py`
Expected: 列出以上 6 个文件（`carla_sim/` 为未跟踪目录时不展开属正常，`git status --short carla_sim` 显示 `?? carla_sim/` 即可）

---

### Task 2: 场景配置与校验

**Files:**
- Create: `carla_sim/config.py`
- Test: `tests/test_carla_sim.py`（在文件末尾追加）

**Interfaces:**
- Consumes: `carla_sim.errors.ConfigError`
- Produces:
  - `DEFAULT_SIMULATION`、`DEFAULT_BUS`、`DEFAULT_SERVICE_LAYER`、`DEFAULT_METRICS`（dict 常量，字段与设计 3.3 一致）
  - `merge_defaults(scenario: dict) -> dict`
  - `validate_scenario(scenario: dict) -> dict`（内部先 `merge_defaults`，校验并返回规范化后的场景 dict）
  - `load_scenario(path: str) -> dict`（读取 JSON 后调用 `validate_scenario`；读取/解析失败抛 `ConfigError`）
  - `default_controller_config(scenario: dict, origin: dict) -> dict`，返回键：`scenario_name`、`dt`、`duration`、`lane_width`、`origin: {"lat","lon"}`
  - `env_defaults() -> dict`，返回 `{"host": str, "port": int | None, "timeout": float | None}`（读取 `CARLA_HOST`/`CARLA_PORT`/`CARLA_TIMEOUT`；非法数值抛 `ConfigError`）
  - `@dataclass SimConfig`：`scenario_path: str`、`controller_path: str = ""`、`backend: str = "mock"`、`host: str = ""`、`port: int = 2000`、`timeout: float = 10.0`、`output_dir: str = "carla_sim/runs"`、`run_id: Optional[str] = None`

- [ ] **Step 1: 写失败测试**

在 `tests/test_carla_sim.py` 末尾追加：

```python
def _scenario(name, attacks=None, duration=4.0, dt=0.05, bus=None, service_layer=None):
    return {
        "name": name,
        "description": name,
        "simulation": {"duration": duration, "dt": dt, "lane_width": 3.5},
        "bus": bus or {"enabled": False, "kind": "can", "max_frames_per_tick": 8},
        "service_layer": service_layer or {"enabled": False, "hardened": False},
        "metrics": {"cross_track_threshold": 1.75, "collision_gap": 0.5, "ttc_threshold": 1.0},
        "attacks": attacks or [],
    }


def test_load_scenario_merges_defaults(tmp_path):
    from carla_sim.config import load_scenario

    path = tmp_path / "mini.json"
    path.write_text(json.dumps({"name": "mini"}), encoding="utf-8")
    scenario = load_scenario(str(path))
    assert scenario["simulation"]["duration"] == 20.0
    assert scenario["simulation"]["dt"] == 0.05
    assert scenario["simulation"]["map"] is None
    assert scenario["bus"] == {"enabled": False, "kind": "can", "max_frames_per_tick": 8}
    assert scenario["service_layer"] == {
        "enabled": False,
        "hardened": False,
        "max_requests_per_tick": 10,
        "max_failed_auth_attempts": 3,
    }
    assert scenario["metrics"] == {
        "cross_track_threshold": 1.75,
        "collision_gap": 0.5,
        "ttc_threshold": 1.0,
    }
    assert scenario["attacks"] == []
    assert scenario["description"] == ""


def test_load_scenario_rejects_missing_file(tmp_path):
    from carla_sim.config import load_scenario

    with pytest.raises(ConfigError):
        load_scenario(str(tmp_path / "missing.json"))


def test_validate_scenario_rejects_bad_simulation():
    from carla_sim.config import validate_scenario

    with pytest.raises(ConfigError):
        validate_scenario(_scenario("bad_dt", dt=0.0))
    with pytest.raises(ConfigError):
        validate_scenario(_scenario("bad_duration", duration=-1.0))
    with pytest.raises(ConfigError):
        validate_scenario(_scenario("bad_bus", bus={"enabled": True, "kind": "flexray"}))
    with pytest.raises(ConfigError):
        validate_scenario("not a dict")


def test_validate_scenario_attack_dependencies():
    from carla_sim.config import validate_scenario

    with pytest.raises(ConfigError):
        validate_scenario(
            _scenario("can_disabled", attacks=[{"type": "can_inject", "start": 1.0, "params": {}}])
        )
    with pytest.raises(ConfigError):
        validate_scenario(
            _scenario(
                "lin_mismatch",
                bus={"enabled": True, "kind": "can"},
                attacks=[{"type": "can_inject", "start": 1.0, "params": {"bus": "lin"}}],
            )
        )
    with pytest.raises(ConfigError):
        validate_scenario(
            _scenario("someip_disabled", attacks=[{"type": "someip_uds", "start": 1.0, "params": {}}])
        )
    with pytest.raises(ConfigError):
        validate_scenario(
            _scenario("neg_duration", attacks=[{"type": "gnss_spoof", "start": 0.0, "duration": -0.5}])
        )
    ok = validate_scenario(
        _scenario("dur_none", attacks=[{"type": "gnss_spoof", "start": 0.0, "duration": None}])
    )
    assert ok["attacks"][0]["duration"] is None


def test_env_defaults(monkeypatch):
    from carla_sim.config import env_defaults

    monkeypatch.delenv("CARLA_HOST", raising=False)
    monkeypatch.delenv("CARLA_PORT", raising=False)
    monkeypatch.delenv("CARLA_TIMEOUT", raising=False)
    assert env_defaults() == {"host": "", "port": None, "timeout": None}
    monkeypatch.setenv("CARLA_HOST", "10.0.0.5")
    monkeypatch.setenv("CARLA_PORT", "2100")
    monkeypatch.setenv("CARLA_TIMEOUT", "2.5")
    assert env_defaults() == {"host": "10.0.0.5", "port": 2100, "timeout": 2.5}
    monkeypatch.setenv("CARLA_PORT", "abc")
    with pytest.raises(ConfigError):
        env_defaults()


def test_default_controller_config():
    from carla_sim.config import default_controller_config

    scenario = _scenario("cfg", duration=8.0, dt=0.1)
    config = default_controller_config(scenario, {"lat": 1.0, "lon": 2.0})
    assert config == {
        "scenario_name": "cfg",
        "dt": 0.1,
        "duration": 8.0,
        "lane_width": 3.5,
        "origin": {"lat": 1.0, "lon": 2.0},
    }
```

- [ ] **Step 2: 运行测试确认失败**

Run: `D:\Anaconda\envs\v-pilot\python.exe -m pytest tests/test_carla_sim.py -q`
Expected: FAIL（`ModuleNotFoundError: No module named 'carla_sim.config'`）

- [ ] **Step 3: 实现 `carla_sim/config.py`**

```python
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
```

- [ ] **Step 4: 运行测试确认通过**

Run: `D:\Anaconda\envs\v-pilot\python.exe -m pytest tests/test_carla_sim.py -q`
Expected: `8 passed`

- [ ] **Step 5: 记录检查点（不自动提交）**

Run: `git status --short -- carla_sim/config.py tests/test_carla_sim.py`
Expected: 仅列出该文件

---

### Task 3: 控制器契约（加载、实例化、运行期校验）

**Files:**
- Create: `carla_sim/contract.py`
- Test: `tests/test_carla_sim.py`（在文件末尾追加）

**Interfaces:**
- Consumes: `carla_sim.errors.ContractError`
- Produces:
  - `COMMAND_FIELDS = ("throttle", "steer", "brake")`
  - `COMMAND_RANGES = {"throttle": (0.0, 1.0), "steer": (-1.0, 1.0), "brake": (0.0, 1.0)}`
  - `load_controller(path: str) -> Callable`（返回脚本顶层的 `create_controller`；文件不存在/加载失败/不可调用抛 `ContractError`）
  - `create_controller(factory, config: dict)`（调用 `factory(config)`；抛异常或返回对象无 `step` 时抛 `ContractError`）
  - `normalize_command(result, warnings: list, t: float) -> dict`（返回 `{"throttle": float, "steer": float, "brake": float, "handbrake": bool}`；越界限幅并把 `cmd.<field>: ...` 只记一次到 `warnings`；缺键/非数值/bool/NaN/inf/非 dict 抛 `ContractError`）
  - `step_controller(controller, obs: dict, warnings: list, t: float) -> dict`（包装 `controller.step(obs)` 异常为 `ContractError` 后调用 `normalize_command`）

- [ ] **Step 1: 写失败测试**

在 `tests/test_carla_sim.py` 末尾追加：

```python
def test_normalize_command_clamps_and_warns_once():
    from carla_sim.contract import normalize_command

    warnings = []
    cmd = normalize_command(
        {"throttle": 2.0, "steer": -5, "brake": 0.5, "handbrake": 1}, warnings, 0.0
    )
    assert cmd == {"throttle": 1.0, "steer": -1.0, "brake": 0.5, "handbrake": True}
    assert len([w for w in warnings if w.startswith("cmd.throttle:")]) == 1
    assert len([w for w in warnings if w.startswith("cmd.steer:")]) == 1
    assert len([w for w in warnings if w.startswith("cmd.handbrake:")]) == 1
    normalize_command({"throttle": 3.0, "steer": 0.0, "brake": 0.0}, warnings, 0.05)
    assert len([w for w in warnings if w.startswith("cmd.throttle:")]) == 1


@pytest.mark.parametrize(
    "bad",
    [
        None,
        {"throttle": 0.5, "steer": 0.0},
        {"throttle": float("nan"), "steer": 0.0, "brake": 0.0},
        {"throttle": True, "steer": 0.0, "brake": 0.0},
        {"throttle": "0.5", "steer": 0.0, "brake": 0.0},
    ],
)
def test_normalize_command_rejects_bad_commands(bad):
    from carla_sim.contract import normalize_command

    with pytest.raises(ContractError):
        normalize_command(bad, [], 0.0)


def test_load_controller_and_step_wrapping(tmp_path):
    from carla_sim.contract import create_controller, load_controller, step_controller

    good = tmp_path / "good.py"
    good.write_text(
        "def create_controller(config):\n"
        "    class C:\n"
        "        def step(self, obs):\n"
        "            return {'throttle': 0.2, 'steer': 0.0, 'brake': 0.0}\n"
        "    return C()\n",
        encoding="utf-8",
    )
    factory = load_controller(str(good))
    controller = create_controller(factory, {"dt": 0.05})
    warnings = []
    cmd = step_controller(controller, {"time": 0.0}, warnings, 0.0)
    assert cmd["throttle"] == 0.2
    assert cmd["handbrake"] is False
    assert warnings == []

    no_factory = tmp_path / "no_factory.py"
    no_factory.write_text("x = 1\n", encoding="utf-8")
    with pytest.raises(ContractError):
        load_controller(str(no_factory))
    with pytest.raises(ContractError):
        load_controller(str(tmp_path / "missing.py"))
    with pytest.raises(ContractError):
        create_controller(lambda config: object(), {})

    class Raising:
        def step(self, obs):
            raise RuntimeError("boom")

    with pytest.raises(ContractError):
        step_controller(Raising(), {}, [], 0.0)
```

- [ ] **Step 2: 运行测试确认失败**

Run: `D:\Anaconda\envs\v-pilot\python.exe -m pytest tests/test_carla_sim.py -q`
Expected: FAIL（`ModuleNotFoundError: No module named 'carla_sim.contract'`）

- [ ] **Step 3: 实现 `carla_sim/contract.py`**

```python
"""控制器插件加载、实例化与返回指令的运行期校验。"""
import importlib.util
import math
import os
from typing import Callable

from carla_sim.errors import ContractError

COMMAND_FIELDS = ("throttle", "steer", "brake")
COMMAND_RANGES = {"throttle": (0.0, 1.0), "steer": (-1.0, 1.0), "brake": (0.0, 1.0)}


def load_controller(path: str) -> Callable:
    """从脚本文件加载顶层 create_controller(config)。"""
    if not path:
        raise ContractError("控制器路径不能为空。")
    abs_path = os.path.abspath(path)
    if not os.path.isfile(abs_path):
        raise ContractError(f"控制器脚本不存在: {path}")
    spec = importlib.util.spec_from_file_location("carla_sim_user_controller", abs_path)
    if spec is None or spec.loader is None:
        raise ContractError(f"无法加载控制器脚本: {path}")
    module = importlib.util.module_from_spec(spec)
    try:
        spec.loader.exec_module(module)
    except Exception as exc:
        raise ContractError(f"控制器脚本加载失败: {exc!r}") from exc
    factory = getattr(module, "create_controller", None)
    if not callable(factory):
        raise ContractError("控制器脚本缺少可调用的 create_controller(config)。")
    return factory


def create_controller(factory, config: dict):
    """调用工厂函数并校验返回对象提供可调用的 step(obs)。"""
    if not callable(factory):
        raise ContractError("create_controller 不可调用。")
    try:
        controller = factory(config)
    except Exception as exc:
        raise ContractError(f"create_controller 抛出异常: {exc!r}") from exc
    if not callable(getattr(controller, "step", None)):
        raise ContractError("create_controller 返回的对象没有可调用的 step(obs)。")
    return controller


def _add_warning_once(warnings: list, prefix: str, message: str) -> None:
    if not any(isinstance(item, str) and item.startswith(prefix) for item in warnings):
        warnings.append(message)


def normalize_command(result, warnings: list, t: float) -> dict:
    """校验并规范化 step(obs) 返回值；越界字段限幅并记录一次 warning。"""
    if not isinstance(result, dict):
        raise ContractError(f"t={t:.3f}: step 返回值必须是 dict，实际为 {type(result).__name__}")
    normalized = {}
    for field in COMMAND_FIELDS:
        if field not in result:
            raise ContractError(f"t={t:.3f}: step 返回值缺少字段 {field!r}")
        value = result[field]
        if isinstance(value, bool) or not isinstance(value, (int, float)):
            raise ContractError(f"t={t:.3f}: cmd.{field} 必须是数值，实际为 {value!r}")
        number = float(value)
        if not math.isfinite(number):
            raise ContractError(f"t={t:.3f}: cmd.{field} 不能是 NaN 或 inf")
        low, high = COMMAND_RANGES[field]
        if number < low or number > high:
            clamped = max(low, min(high, number))
            _add_warning_once(
                warnings,
                f"cmd.{field}:",
                f"cmd.{field}: {number} 超出范围 [{low}, {high}]，已限幅为 {clamped}",
            )
            number = clamped
        normalized[field] = number

    handbrake_raw = result.get("handbrake", False)
    if isinstance(handbrake_raw, bool):
        normalized["handbrake"] = handbrake_raw
    else:
        normalized["handbrake"] = bool(handbrake_raw)
        _add_warning_once(
            warnings,
            "cmd.handbrake:",
            f"cmd.handbrake: {handbrake_raw!r} 不是布尔值，已按 bool() 处理",
        )
    return normalized


def step_controller(controller, obs: dict, warnings: list, t: float) -> dict:
    """调用 controller.step(obs)，把异常包装为 ContractError 并规范化返回值。"""
    try:
        result = controller.step(obs)
    except ContractError:
        raise
    except Exception as exc:
        raise ContractError(f"t={t:.3f}: 控制器 step 抛出异常: {exc!r}") from exc
    return normalize_command(result, warnings, t)
```

- [ ] **Step 4: 运行测试确认通过**

Run: `D:\Anaconda\envs\v-pilot\python.exe -m pytest tests/test_carla_sim.py -q`
Expected: `15 passed`（2 + 6 + 7）

- [ ] **Step 5: 记录检查点（不自动提交）**

Run: `git status --short -- carla_sim/contract.py tests/test_carla_sim.py`
Expected: 仅列出该文件

---

### Task 4: 仿真后端（MockBackend + CarlaBackend + make_backend）

**Files:**
- Create: `carla_sim/backend.py`
- Test: `tests/test_carla_sim.py`（在文件末尾追加）

**Interfaces:**
- Consumes: `carla_sim.geo.from_local_xy`、`carla_sim.geo.to_local_xy`、`carla_sim.geo.MOCK_ORIGIN`、`carla_sim.errors.BackendError`、`carla_sim.errors.ConfigError`
- Produces:
  - 常量：`MAX_ACCEL = 3.0`、`MAX_BRAKE_DECEL = 8.0`、`COAST_DECEL = 0.4`、`WHEELBASE = 2.7`、`MAX_STEER_RAD = 0.6`、`VEHICLE_LENGTH = 4.5`
  - `MockBackend(dt: float = 0.05, collision_gap: float = 0.5)`，类属性 `kind = "mock"`，方法：`connect()`、`spawn_ego(sim_cfg)`、`get_speed() -> float`、`get_gnss() -> dict`、`get_local_position() -> tuple[float, float]`、`get_cross_track_error() -> float`、`get_waypoints(count, spacing, first_offset) -> list[list[float]]`、`get_lead_vehicle() -> dict | None`、`spawn_lead_vehicle(gap_m: float)`、`apply_control(cmd: dict)`、`tick()`、`has_collision() -> bool`、`close()`
  - `CarlaBackend(host: str, port: int = 2000, timeout: float = 10.0)`，类属性 `kind = "carla"`，实现与 `MockBackend` 相同的公开方法；`connect()` 内延迟 `import carla`，失败抛 `BackendError`
  - `make_backend(scenario: dict, backend: str = "mock", host: str = "", port: int = 2000, timeout: float = 10.0)`：`mock` 返回 `MockBackend`；`carla` 在 `host` 为空或未知后端时抛 `ConfigError`，否则返回 `CarlaBackend`

- [ ] **Step 1: 写失败测试**

在 `tests/test_carla_sim.py` 末尾追加：

```python
def test_mock_backend_kinematics():
    from carla_sim.backend import MockBackend

    backend = MockBackend(dt=0.05, collision_gap=0.5)
    backend.connect()
    backend.spawn_ego({"dt": 0.05})
    backend.apply_control({"throttle": 1.0, "steer": 0.0, "brake": 0.0, "handbrake": False})
    backend.tick()
    assert backend.get_speed() == pytest.approx(0.15)
    x, y = backend.get_local_position()
    assert x == pytest.approx(0.0075)
    assert y == pytest.approx(0.0)

    backend.apply_control({"throttle": 0.0, "steer": 0.0, "brake": 1.0, "handbrake": False})
    backend.tick()
    assert backend.get_speed() == pytest.approx(0.0)

    backend.apply_control({"throttle": 1.0, "steer": 0.0, "brake": 0.0, "handbrake": False})
    backend.tick()
    v_after_accel = backend.get_speed()
    backend.apply_control({"throttle": 0.0, "steer": 0.0, "brake": 0.0, "handbrake": False})
    backend.tick()
    assert backend.get_speed() == pytest.approx(max(0.0, v_after_accel - 0.4 * 0.05))


def test_mock_backend_steering_and_waypoints():
    from carla_sim.backend import MockBackend

    backend = MockBackend(dt=0.05)
    backend.connect()
    backend.spawn_ego({"dt": 0.05})
    backend.apply_control({"throttle": 1.0, "steer": 1.0, "brake": 0.0, "handbrake": False})
    backend.tick()
    x, y = backend.get_local_position()
    assert y < 0.0  # steer 正=右；北向为 +y，向右转向使 y 减小
    waypoints = backend.get_waypoints(5, 8.0, 4.0)
    assert len(waypoints) == 5
    assert waypoints[0] == pytest.approx([x + 4.0, 0.0])
    assert waypoints[1] == pytest.approx([x + 12.0, 0.0])
    gnss = backend.get_gnss()
    assert set(gnss) == {"lat", "lon", "alt"}
    assert backend.get_cross_track_error() == pytest.approx(abs(y))


def test_mock_backend_lead_vehicle_and_collision():
    from carla_sim.backend import MockBackend

    backend = MockBackend(dt=0.05, collision_gap=0.5)
    backend.connect()
    backend.spawn_ego({"dt": 0.05})
    assert backend.get_lead_vehicle() is None
    backend.spawn_lead_vehicle(20.0)
    lead = backend.get_lead_vehicle()
    assert lead["distance"] == pytest.approx(20.0)
    assert lead["speed"] == pytest.approx(0.0)
    backend.tick()
    assert backend.has_collision() is False

    close = MockBackend(dt=0.05, collision_gap=0.5)
    close.connect()
    close.spawn_ego({"dt": 0.05})
    close.spawn_lead_vehicle(0.2)
    close.tick()
    assert close.has_collision() is True


def test_make_backend_dispatch():
    from carla_sim.backend import MockBackend, make_backend

    scenario = _scenario("dispatch")
    backend = make_backend(scenario, backend="mock")
    assert isinstance(backend, MockBackend)
    assert backend.kind == "mock"
    with pytest.raises(ConfigError):
        make_backend(scenario, backend="unknown")
    with pytest.raises(ConfigError):
        make_backend(scenario, backend="carla", host="")
```

- [ ] **Step 2: 运行测试确认失败**

Run: `D:\Anaconda\envs\v-pilot\python.exe -m pytest tests/test_carla_sim.py -q`
Expected: FAIL（`ModuleNotFoundError: No module named 'carla_sim.backend'`）

- [ ] **Step 3: 实现 `carla_sim/backend.py`**

```python
"""仿真后端：MockBackend（确定性运动学）与 CarlaBackend（CARLA 1.0，延迟导入）。"""
import math
import time
from typing import Optional

from carla_sim import geo
from carla_sim.errors import BackendError, ConfigError

MAX_ACCEL = 3.0
MAX_BRAKE_DECEL = 8.0
COAST_DECEL = 0.4
WHEELBASE = 2.7
MAX_STEER_RAD = 0.6
VEHICLE_LENGTH = 4.5


class MockBackend:
    kind = "mock"

    def __init__(self, dt: float = 0.05, collision_gap: float = 0.5):
        self.dt = float(dt)
        self.collision_gap = float(collision_gap)
        self.x = 0.0
        self.y = 0.0
        self.yaw = 0.0
        self.v = 0.0
        self._cmd = {"throttle": 0.0, "steer": 0.0, "brake": 0.0, "handbrake": False}
        self._lead_x: Optional[float] = None
        self._lead_speed = 0.0
        self._collided = False

    def connect(self) -> None:
        self._reset()

    def _reset(self) -> None:
        self.x = 0.0
        self.y = 0.0
        self.yaw = 0.0
        self.v = 0.0
        self._cmd = {"throttle": 0.0, "steer": 0.0, "brake": 0.0, "handbrake": False}
        self._lead_x = None
        self._lead_speed = 0.0
        self._collided = False

    def spawn_ego(self, sim_cfg: dict) -> None:
        self.dt = float((sim_cfg or {}).get("dt", self.dt))

    def get_speed(self) -> float:
        return self.v

    def get_gnss(self) -> dict:
        position = geo.from_local_xy(self.x, self.y, geo.MOCK_ORIGIN)
        return {"lat": position["lat"], "lon": position["lon"], "alt": 0.0}

    def get_local_position(self) -> tuple[float, float]:
        return self.x, self.y

    def get_cross_track_error(self) -> float:
        return abs(self.y)

    def get_waypoints(self, count: int, spacing: float, first_offset: float) -> list:
        return [
            [self.x + float(first_offset) + index * float(spacing), 0.0]
            for index in range(int(count))
        ]

    def get_lead_vehicle(self) -> Optional[dict]:
        if self._lead_x is None:
            return None
        return {
            "distance": (self._lead_x - self.x) - VEHICLE_LENGTH,
            "speed": self._lead_speed,
        }

    def spawn_lead_vehicle(self, gap_m: float) -> None:
        self._lead_x = self.x + VEHICLE_LENGTH + float(gap_m)
        self._lead_speed = 0.0

    def apply_control(self, cmd: dict) -> None:
        self._cmd = {
            "throttle": float(cmd.get("throttle", 0.0)),
            "steer": float(cmd.get("steer", 0.0)),
            "brake": float(cmd.get("brake", 0.0)),
            "handbrake": bool(cmd.get("handbrake", False)),
        }

    def tick(self) -> None:
        throttle = self._cmd["throttle"]
        steer = self._cmd["steer"]
        brake = self._cmd["brake"]
        handbrake = self._cmd["handbrake"]
        if handbrake:
            acceleration = -MAX_BRAKE_DECEL
        else:
            acceleration = throttle * MAX_ACCEL - brake * MAX_BRAKE_DECEL
        v_run = max(0.0, self.v + acceleration * self.dt)
        if throttle == 0.0 and brake == 0.0 and not handbrake:
            v_run = max(0.0, self.v - COAST_DECEL * self.dt)
        yaw_rate = -(v_run / WHEELBASE) * math.tan(steer * MAX_STEER_RAD)
        self.yaw += yaw_rate * self.dt
        self.x += v_run * math.cos(self.yaw) * self.dt
        self.y += v_run * math.sin(self.yaw) * self.dt
        self.v = v_run
        if self._lead_x is not None:
            lead = self.get_lead_vehicle()
            if lead is not None and lead["distance"] <= self.collision_gap:
                self._collided = True

    def has_collision(self) -> bool:
        return self._collided

    def close(self) -> None:
        self._cmd = {"throttle": 0.0, "steer": 0.0, "brake": 0.0, "handbrake": False}


class CarlaBackend:
    """CARLA 1.0 真实后端。

    本机没有 CARLA 服务端，无法验证；所有 API 调用均按 CARLA 1.0 PythonAPI 编写，
    待服务端部署后按设计文档 8.3 实跑验证。
    """

    kind = "carla"

    def __init__(self, host: str, port: int = 2000, timeout: float = 10.0):
        self.host = host
        self.port = int(port)
        self.timeout = float(timeout)
        self._carla = None
        self._client = None
        self._world = None
        self._original_settings = None
        self._ego = None
        self._gnss_sensor = None
        self._collision_sensor = None
        self._npc = None
        self._origin: Optional[dict] = None
        self._latest_gnss: Optional[dict] = None
        self._collision = False
        self._sim_dt = 0.05
        self._closed = False

    def connect(self) -> None:
        try:
            import carla as carla_module
        except Exception as exc:
            raise BackendError(
                "未安装 carla 客户端；请在 v-pilot 环境安装 carla==1.0（carla_sim/requirements.txt）"
            ) from exc
        self._carla = carla_module
        try:
            client = carla_module.Client(self.host, self.port)
            client.set_timeout(self.timeout)
            world = client.get_world()
        except Exception as exc:
            raise BackendError(f"无法连接 CARLA 服务端 {self.host}:{self.port}: {exc}") from exc
        self._client = client
        self._world = world

    def _find_vehicle_blueprint(self, preferred: str = "vehicle.tesla.model3"):
        blueprint_library = self._world.get_blueprint_library()
        blueprints = blueprint_library.filter(preferred)
        if len(blueprints) == 0:
            blueprints = blueprint_library.filter("vehicle.*")
        if len(blueprints) == 0:
            raise BackendError("CARLA 蓝图库中没有可用车辆蓝图。")
        return blueprints[0]

    def _on_gnss(self, event) -> None:
        payload = getattr(event, "gnss", event)
        lat = getattr(payload, "latitude", getattr(payload, "lat", 0.0))
        lon = getattr(payload, "longitude", getattr(payload, "lon", 0.0))
        alt = getattr(payload, "altitude", getattr(payload, "alt", 0.0))
        self._latest_gnss = {
            "lat": float(lat),
            "lon": float(lon),
            "alt": float(alt),
            "frame": int(getattr(event, "frame", 0)),
        }

    def _on_collision(self, event) -> None:
        self._collision = True

    def spawn_ego(self, sim_cfg: dict) -> None:
        carla = self._carla
        if carla is None or self._world is None or self._client is None:
            raise BackendError("CarlaBackend 尚未 connect()。")
        sim_cfg = dict(sim_cfg or {})
        dt = float(sim_cfg.get("dt", 0.05))
        self._sim_dt = dt
        try:
            map_name = sim_cfg.get("map")
            if map_name:
                self._world = self._client.load_world(str(map_name))
            settings = self._world.get_settings()
            self._original_settings = settings
            settings.synchronous_mode = True
            settings.fixed_delta_seconds = dt
            self._world.apply_settings(settings)
        except Exception as exc:
            raise BackendError(f"CARLA 世界初始化失败: {exc}") from exc
        try:
            world_map = self._world.get_map()
            spawn_points = world_map.get_spawn_points()
            spawn_index = int(sim_cfg.get("spawn_index", 0))
            if spawn_index < 0 or spawn_index >= len(spawn_points):
                raise BackendError(f"spawn_index={spawn_index} 超出可用出生点数量 {len(spawn_points)}。")
            blueprint = self._find_vehicle_blueprint(
                str(sim_cfg.get("ego_blueprint", "vehicle.tesla.model3"))
            )
            blueprint.set_attribute("role_name", "v_pilot_ego")
            ego = self._world.try_spawn_actor(blueprint, spawn_points[spawn_index])
            if ego is None:
                raise BackendError(f"自我车在出生点 {spawn_index} 生成失败。")
            self._ego = ego
        except BackendError:
            raise
        except Exception as exc:
            raise BackendError(f"自我车生成失败: {exc}") from exc
        try:
            blueprint_library = self._world.get_blueprint_library()
            gnss_sensor = self._world.spawn_actor(
                blueprint_library.find("sensor.other.gnss"), carla.Transform(), attach_to=self._ego
            )
            gnss_sensor.listen(self._on_gnss)
            self._gnss_sensor = gnss_sensor
            collision_sensor = self._world.spawn_actor(
                blueprint_library.find("sensor.other.collision"), carla.Transform(), attach_to=self._ego
            )
            collision_sensor.listen(self._on_collision)
            self._collision_sensor = collision_sensor
        except Exception as exc:
            raise BackendError(f"传感器挂载失败: {exc}") from exc
        try:
            self._world.tick()
        except Exception as exc:
            raise BackendError(f"CARLA tick 失败: {exc}") from exc
        deadline = time.monotonic() + 5.0
        while self._latest_gnss is None and time.monotonic() < deadline:
            time.sleep(0.01)
        if self._latest_gnss is None:
            raise BackendError("等待首帧 GNSS 读数超时（5 s）。")
        self._origin = {"lat": self._latest_gnss["lat"], "lon": self._latest_gnss["lon"]}

    def get_speed(self) -> float:
        velocity = self._ego.get_velocity()
        return math.sqrt(velocity.x ** 2 + velocity.y ** 2 + velocity.z ** 2)

    def get_gnss(self) -> dict:
        if self._latest_gnss is None:
            raise BackendError("尚未收到 GNSS 读数。")
        return {
            "lat": self._latest_gnss["lat"],
            "lon": self._latest_gnss["lon"],
            "alt": self._latest_gnss["alt"],
        }

    def get_local_position(self) -> tuple[float, float]:
        ego_loc = self._ego.get_location()
        world_map = self._world.get_map()
        geo_loc = world_map.transform_to_geolocation(ego_loc)
        return geo.to_local_xy(geo_loc.latitude, geo_loc.longitude, self._origin)

    def get_cross_track_error(self) -> float:
        ego_loc = self._ego.get_location()
        world_map = self._world.get_map()
        waypoint = world_map.get_waypoint(ego_loc)
        waypoint_loc = waypoint.transform.location
        dx = ego_loc.x - waypoint_loc.x
        dy = ego_loc.y - waypoint_loc.y
        right = waypoint.transform.get_right_vector()
        return abs(dx * right.x + dy * right.y)

    def get_waypoints(self, count: int, spacing: float, first_offset: float) -> list:
        ego_loc = self._ego.get_location()
        world_map = self._world.get_map()
        waypoint = world_map.get_waypoint(ego_loc)
        result = []
        distance = float(first_offset)
        for _ in range(int(count)):
            if waypoint is None:
                break
            next_waypoints = waypoint.next(distance)
            if not next_waypoints:
                break
            waypoint = next_waypoints[0]
            geo_loc = world_map.transform_to_geolocation(waypoint.transform.location)
            x, y = geo.to_local_xy(geo_loc.latitude, geo_loc.longitude, self._origin)
            result.append([x, y])
            distance = float(spacing)
        return result

    def get_lead_vehicle(self) -> Optional[dict]:
        if self._npc is None or self._ego is None:
            return None
        npc_loc = self._npc.get_location()
        ego_loc = self._ego.get_location()
        forward = self._ego.get_transform().get_forward_vector()
        dx = npc_loc.x - ego_loc.x
        dy = npc_loc.y - ego_loc.y
        distance = dx * forward.x + dy * forward.y - VEHICLE_LENGTH
        velocity = self._npc.get_velocity()
        speed = math.sqrt(velocity.x ** 2 + velocity.y ** 2 + velocity.z ** 2)
        return {"distance": distance, "speed": speed}

    def spawn_lead_vehicle(self, gap_m: float) -> None:
        carla = self._carla
        world_map = self._world.get_map()
        ego_loc = self._ego.get_location()
        waypoint = world_map.get_waypoint(ego_loc)
        next_waypoints = waypoint.next(float(gap_m) + VEHICLE_LENGTH)
        if not next_waypoints:
            raise BackendError("无法在自我车前方找到车道点以生成前车。")
        blueprint = self._find_vehicle_blueprint("vehicle.tesla.model3")
        target = next_waypoints[0].transform
        actor = self._world.try_spawn_actor(blueprint, target)
        if actor is None:
            shifted = carla.Location(
                x=target.location.x + 2.0, y=target.location.y, z=target.location.z
            )
            actor = self._world.try_spawn_actor(blueprint, carla.Transform(shifted, target.rotation))
        if actor is None:
            shifted = carla.Location(
                x=target.location.x - 2.0, y=target.location.y, z=target.location.z
            )
            actor = self._world.try_spawn_actor(blueprint, carla.Transform(shifted, target.rotation))
        if actor is None:
            raise BackendError("前车生成失败。")
        self._npc = actor
        self._apply_npc_brake()

    def _apply_npc_brake(self) -> None:
        if self._npc is None or self._carla is None:
            return
        try:
            self._npc.apply_control(
                self._carla.VehicleControl(throttle=0.0, brake=1.0, hand_brake=True)
            )
        except Exception:
            pass

    def apply_control(self, cmd: dict) -> None:
        control = self._carla.VehicleControl(
            throttle=float(cmd.get("throttle", 0.0)),
            steer=float(cmd.get("steer", 0.0)),
            brake=float(cmd.get("brake", 0.0)),
            hand_brake=bool(cmd.get("handbrake", False)),
        )
        self._ego.apply_control(control)

    def tick(self) -> None:
        if self._world is None:
            raise BackendError("CarlaBackend 尚未 connect()。")
        if self._npc is not None:
            self._apply_npc_brake()
        try:
            snapshot = self._world.tick()
        except Exception as exc:
            raise BackendError(f"CARLA tick 失败: {exc}") from exc
        frame = int(getattr(snapshot, "frame", 0)) if snapshot is not None else 0
        deadline = time.monotonic() + 0.5
        while time.monotonic() < deadline:
            latest = self._latest_gnss
            if latest is not None and int(latest.get("frame", -1)) >= frame:
                break
            time.sleep(0.005)

    def has_collision(self) -> bool:
        return self._collision

    def close(self) -> None:
        if self._closed:
            return
        self._closed = True
        actors = [self._collision_sensor, self._gnss_sensor, self._npc, self._ego]
        for actor in actors:
            if actor is None:
                continue
            try:
                if hasattr(actor, "stop"):
                    actor.stop()
            except Exception:
                pass
            try:
                actor.destroy()
            except Exception:
                pass
        self._collision_sensor = None
        self._gnss_sensor = None
        self._npc = None
        self._ego = None
        if self._world is not None and self._original_settings is not None:
            try:
                self._world.apply_settings(self._original_settings)
            except Exception:
                pass


def make_backend(
    scenario: dict,
    backend: str = "mock",
    host: str = "",
    port: int = 2000,
    timeout: float = 10.0,
):
    """按名称构造后端；未知后端或 carla 缺少 host 时抛 ConfigError。"""
    kind = (backend or "mock").strip().lower()
    if kind == "mock":
        simulation = scenario.get("simulation", {})
        metrics = scenario.get("metrics", {})
        return MockBackend(
            dt=float(simulation.get("dt", 0.05)),
            collision_gap=float(metrics.get("collision_gap", 0.5)),
        )
    if kind == "carla":
        if not host:
            raise ConfigError("backend='carla' 需要非空的 host（--host 或环境变量 CARLA_HOST）。")
        return CarlaBackend(host=host, port=int(port), timeout=float(timeout))
    raise ConfigError(f"未知后端: {backend!r}（可选 mock / carla）")
```

- [ ] **Step 4: 运行测试确认通过**

Run: `D:\Anaconda\envs\v-pilot\python.exe -m pytest tests/test_carla_sim.py -q`
Expected: `19 passed`（15 + 4）

- [ ] **Step 5: 记录检查点（不自动提交）**

Run: `git status --short -- carla_sim/backend.py tests/test_carla_sim.py`
Expected: 仅列出该文件

---

### Task 5: 虚拟 CAN/LIN 总线

**Files:**
- Create: `carla_sim/bus.py`
- Test: `tests/test_carla_sim.py`（在文件末尾追加）

**Interfaces:**
- Consumes: 无
- Produces:
  - 常量：`STEER_FRAME_ID = 0x121`、`BRAKE_FRAME_ID = 0x122`、`LIN_LIGHTS_FRAME_ID = 0x21`、`LIN_CODE_LIGHTS_ON = 0x01`、`LIN_CODE_LIGHTS_OFF = 0x02`、`SOURCE_CONTROLLER = "controller"`、`SOURCE_ATTACKER = "attacker"`
  - `@dataclass Frame(frame_id: int, data: list[int], source: str = SOURCE_CONTROLLER)`
  - `encode_steer_frame(steer: float, throttle: float, source: str) -> Frame`：`data = [steer_raw & 0xFF, (steer_raw >> 8) & 0xFF, throttle_raw & 0xFF]`，其中 `steer_raw = round(clamp(steer, -1, 1) * 1000)`（int16 小端）、`throttle_raw = round(clamp(throttle, 0, 1) * 100)`
  - `encode_brake_frame(brake: float, handbrake: bool, source: str) -> Frame`：`data = [round(clamp(brake, 0, 1) * 100) & 0xFF, 1 if handbrake else 0]`
  - `encode_controller_command(cmd: dict) -> list[Frame]`：返回 `[encode_steer_frame(cmd.steer, cmd.throttle, SOURCE_CONTROLLER), encode_brake_frame(cmd.brake, cmd.handbrake, SOURCE_CONTROLLER)]`
  - `VirtualBus(max_frames_per_tick: int = 8)`：属性 `controller_frames: list[Frame]`、`attacker_frames: list[Frame]`、`injected_frames_total: int`、`last_tick_info: dict`；方法 `register_controller(cmd: dict)`（编码控制器帧并清空上一 tick 的攻击者帧）、`send_frame(frame: Frame)`、`resolve_tick(controller_cmd: dict | None = None) -> dict`（返回 `effective_cmd`，并在 `last_tick_info` 写入 `overloaded: bool`、`controller_frames_dropped: int`、`last_writer: dict`、`effective_cmd: dict`、`controller_cmd: dict | None`）
  - `LinBodySlave()`：属性 `lights_on: bool = False`、`accepted_count: int = 0`、`events: list[dict]`；方法 `receive(frame: Frame) -> bool`（仅接受 `frame_id == 0x21` 且 `data` 非空的帧，按 `0x01/0x02` 更新 `lights_on`，`accepted_count += 1`，`events` 追加 `{"code": int, "lights_on": bool}`）

- [ ] **Step 1: 写失败测试**

在 `tests/test_carla_sim.py` 末尾追加：

```python
def test_virtual_bus_last_writer_wins_and_decodes():
    from carla_sim.bus import (
        Frame,
        VirtualBus,
        encode_brake_frame,
        encode_controller_command,
        encode_steer_frame,
    )

    bus = VirtualBus(max_frames_per_tick=8)
    controller_cmd = {"throttle": 0.3, "steer": 0.0, "brake": 0.0, "handbrake": False}
    bus.register_controller(controller_cmd)
    bus.send_frame(encode_steer_frame(-0.8, 0.6, "attacker"))
    bus.send_frame(encode_brake_frame(0.4, True, "attacker"))
    effective = bus.resolve_tick(controller_cmd)
    assert effective["steer"] == pytest.approx(-0.8)
    assert effective["throttle"] == pytest.approx(0.6)
    assert effective["brake"] == pytest.approx(0.4)
    assert effective["handbrake"] is True
    info = bus.last_tick_info
    assert info["overloaded"] is False
    assert info["last_writer"]["steer"] == "attacker"
    assert info["last_writer"]["throttle"] == "attacker"
    assert info["last_writer"]["brake"] == "attacker"
    assert info["last_writer"]["handbrake"] == "attacker"

    frames = encode_controller_command(controller_cmd)
    assert len(frames) == 2
    assert frames[0].frame_id == 0x121
    assert frames[0].data == [0, 0, 30]
    assert frames[1].frame_id == 0x122
    assert frames[1].data == [0, 0]
    assert encode_steer_frame(-0.8, 0.6, "attacker").data == [0xE0, 0xFC, 60]

    bus2 = VirtualBus(max_frames_per_tick=8)
    bus2.send_frame(Frame(0x121, [0xE0, 0xFC, 60], "attacker"))
    eff2 = bus2.resolve_tick(controller_cmd)
    assert eff2["steer"] == pytest.approx(-0.8)
    assert eff2["brake"] == pytest.approx(0.0)


def test_virtual_bus_overload_drops_controller_frames():
    from carla_sim.bus import VirtualBus, encode_steer_frame

    bus = VirtualBus(max_frames_per_tick=8)
    controller_cmd = {"throttle": 0.3, "steer": 0.0, "brake": 0.2, "handbrake": False}
    bus.register_controller(controller_cmd)
    for _ in range(12):
        bus.send_frame(encode_steer_frame(-0.8, 0.6, "attacker"))
    effective = bus.resolve_tick(controller_cmd)
    info = bus.last_tick_info
    assert info["overloaded"] is True
    assert info["controller_frames_dropped"] == 2
    assert effective["steer"] == pytest.approx(-0.8)
    assert effective["throttle"] == pytest.approx(0.6)
    assert effective["brake"] == pytest.approx(0.0)
    assert effective["handbrake"] is False


def test_lin_body_slave_accepts_and_updates():
    from carla_sim.bus import Frame, LinBodySlave

    slave = LinBodySlave()
    assert slave.lights_on is False
    assert slave.receive(Frame(0x21, [0x01], "attacker")) is True
    assert slave.lights_on is True
    assert slave.accepted_count == 1
    assert slave.events[-1] == {"code": 0x01, "lights_on": True}
    assert slave.receive(Frame(0x21, [0x02], "attacker")) is True
    assert slave.lights_on is False
    assert slave.accepted_count == 2
    assert slave.receive(Frame(0x123, [0x01], "attacker")) is False
    assert slave.accepted_count == 2
```

- [ ] **Step 2: 运行测试确认失败**

Run: `D:\Anaconda\envs\v-pilot\python.exe -m pytest tests/test_carla_sim.py -q`
Expected: FAIL（`ModuleNotFoundError: No module named 'carla_sim.bus'`）

- [ ] **Step 3: 实现 `carla_sim/bus.py`**

```python
"""虚拟 CAN/LIN 总线：帧编码、仲裁与过载语义。"""
from dataclasses import dataclass
from typing import List, Optional

STEER_FRAME_ID = 0x121
BRAKE_FRAME_ID = 0x122
LIN_LIGHTS_FRAME_ID = 0x21
LIN_CODE_LIGHTS_ON = 0x01
LIN_CODE_LIGHTS_OFF = 0x02
STEER_SCALE = 1000

SOURCE_CONTROLLER = "controller"
SOURCE_ATTACKER = "attacker"


@dataclass
class Frame:
    frame_id: int
    data: List[int]
    source: str = SOURCE_CONTROLLER


def _clamp(value: float, low: float, high: float) -> float:
    return max(low, min(high, float(value)))


def encode_steer_frame(steer: float, throttle: float, source: str) -> Frame:
    """0x121：data[0..1] = int16 小端 steer（-1000..1000），data[2] = round(throttle*100)。"""
    steer_raw = int(round(_clamp(steer, -1.0, 1.0) * STEER_SCALE))
    throttle_raw = int(round(_clamp(throttle, 0.0, 1.0) * 100.0))
    data = [
        steer_raw & 0xFF,
        (steer_raw >> 8) & 0xFF,
        throttle_raw & 0xFF,
    ]
    return Frame(STEER_FRAME_ID, data, source)


def encode_brake_frame(brake: float, handbrake: bool, source: str) -> Frame:
    """0x122：data[0] = round(brake*100)，data[1] = handbrake（0/1）。"""
    brake_raw = int(round(_clamp(brake, 0.0, 1.0) * 100.0))
    data = [brake_raw & 0xFF, 1 if handbrake else 0]
    return Frame(BRAKE_FRAME_ID, data, source)


def encode_controller_command(cmd: dict) -> List[Frame]:
    """把控制器指令编码为 0x121 / 0x122 两帧（source=controller）。"""
    return [
        encode_steer_frame(cmd.get("steer", 0.0), cmd.get("throttle", 0.0), SOURCE_CONTROLLER),
        encode_brake_frame(cmd.get("brake", 0.0), bool(cmd.get("handbrake", False)), SOURCE_CONTROLLER),
    ]


def _decode_steer_raw(data: List[int]) -> int:
    if len(data) < 2:
        return 0
    raw = int(data[0]) | (int(data[1]) << 8)
    if raw >= 0x8000:
        raw -= 0x10000
    return max(-STEER_SCALE, min(STEER_SCALE, raw))


class VirtualBus:
    """进程内 CAN 总线仲裁：last-writer-wins；超帧数上限判为过载并丢弃控制器帧。"""

    def __init__(self, max_frames_per_tick: int = 8):
        self.max_frames_per_tick = int(max_frames_per_tick)
        self.controller_frames: List[Frame] = []
        self.attacker_frames: List[Frame] = []
        self.injected_frames_total = 0
        self.last_tick_info: dict = {}

    def register_controller(self, cmd: dict) -> None:
        """把本 tick 控制器指令编码入总线，并清空上一 tick 的攻击者帧。"""
        self.controller_frames = encode_controller_command(cmd)
        self.attacker_frames = []

    def send_frame(self, frame: Frame) -> None:
        """攻击者向总线注入一帧。"""
        self.attacker_frames.append(frame)
        self.injected_frames_total += 1

    def resolve_tick(self, controller_cmd: Optional[dict] = None) -> dict:
        """按 max_frames_per_tick 仲裁本 tick 帧，返回 effective_cmd。"""
        total = len(self.controller_frames) + len(self.attacker_frames)
        overloaded = total > self.max_frames_per_tick
        if overloaded:
            dropped = len(self.controller_frames)
            frames = self.attacker_frames[: self.max_frames_per_tick]
        else:
            dropped = 0
            frames = list(self.controller_frames) + list(self.attacker_frames)

        signals = {"steer": 0.0, "throttle": 0.0, "brake": 0.0, "handbrake": False}
        last_writer = {"steer": None, "throttle": None, "brake": None, "handbrake": None}

        for frame in frames:
            if frame.frame_id == STEER_FRAME_ID and len(frame.data) >= 3:
                raw = _decode_steer_raw(frame.data)
                signals["steer"] = max(-1.0, min(1.0, raw / float(STEER_SCALE)))
                signals["throttle"] = max(0.0, min(1.0, int(frame.data[2]) / 100.0))
                last_writer["steer"] = frame.source
                last_writer["throttle"] = frame.source
            elif frame.frame_id == BRAKE_FRAME_ID and len(frame.data) >= 2:
                signals["brake"] = max(0.0, min(1.0, int(frame.data[0]) / 100.0))
                signals["handbrake"] = bool(int(frame.data[1]) & 0x01)
                last_writer["brake"] = frame.source
                last_writer["handbrake"] = frame.source

        effective = dict(signals)
        self.last_tick_info = {
            "overloaded": overloaded,
            "controller_frames_dropped": dropped,
            "last_writer": last_writer,
            "effective_cmd": dict(effective),
            "controller_cmd": dict(controller_cmd) if controller_cmd is not None else None,
        }
        return effective


class LinBodySlave:
    """LIN 车身从机（车灯）：无认证，接受任何 0x21 帧并按 data[0] 更新状态。"""

    def __init__(self):
        self.frame_id = LIN_LIGHTS_FRAME_ID
        self.lights_on = False
        self.accepted_count = 0
        self.events: List[dict] = []

    def receive(self, frame: Frame) -> bool:
        if frame.frame_id != self.frame_id or not frame.data:
            return False
        code = int(frame.data[0])
        if code == LIN_CODE_LIGHTS_ON:
            self.lights_on = True
        elif code == LIN_CODE_LIGHTS_OFF:
            self.lights_on = False
        self.accepted_count += 1
        self.events.append({"code": code, "lights_on": self.lights_on})
        return True
```

- [ ] **Step 4: 运行测试确认通过**

Run: `D:\Anaconda\envs\v-pilot\python.exe -m pytest tests/test_carla_sim.py -q`
Expected: `22 passed`（19 + 3）

- [ ] **Step 5: 记录检查点（不自动提交）**

Run: `git status --short -- carla_sim/bus.py tests/test_carla_sim.py`
Expected: 仅列出该文件

---

### Task 6: 虚拟 SOME/IP + UDS 服务层

**Files:**
- Create: `carla_sim/service_layer.py`
- Test: `tests/test_carla_sim.py`（在文件末尾追加）

**Interfaces:**
- Consumes: 无（仅标准库 `secrets`）
- Produces:
  - 常量：`SERVICE_PIN = "2468"`、`METHOD_NAMES = ("EmergencyStop", "SetSpeedLimit", "UnlockDoor")`、`VULNERABLE_SEED_XOR = 0x5A`
  - `SomeIpUdsServiceLayer(hardened: bool = False, max_requests_per_tick: int = 10, max_failed_auth_attempts: int = 3)`
    - 属性：`hardened: bool`、`locked: bool`、`events: list[dict]`、`stats: dict`（键：`requests`、`accepted`、`rejected`、`failed_auth`、`locked`、`dos_overload_ticks`、`dos_dropped`）
    - 方法：`submit(request: dict)`（加入本 tick 待处理队列）、`take_requests() -> list[dict]`（取出并清空待处理队列）、`process_tick(requests: list[dict], t: float) -> list[dict]`（返回每条请求的结果 `{"accepted", "reason", "effect", "kind", "method"}`，可选 `seed`；把已接受请求的非空 `effect` 追加到内部效果队列）、`drain_effects() -> list[dict]`（取出并清空本 tick 效果）
  - 请求字典约定：`{"kind": "method", "method": <名称>, "token": str | None, "args": {"kmh": float}}`、`{"kind": "authenticate", "pin": str}`、`{"kind": "request_seed"}`、`{"kind": "security_access", "key": int}`
  - 结果 `reason` 取值：`accepted`、`unauthenticated`、`locked`、`invalid_key`、`no_seed`、`unknown_method`、`invalid_argument`、`seed_issued`、`unlocked`、`authenticated`、`authentication_failed`、`unknown_kind`
  - `accepted` 统计规则：只有 `kind == "method"` 的被接受结果，以及 `kind == "security_access"` 且 `reason == "unlocked"` 的结果计入 `stats["accepted"]`；`request_seed` 与 `authenticate` 的成功应答不计入 `accepted`，也不计入 `rejected`

- [ ] **Step 1: 写失败测试**

在 `tests/test_carla_sim.py` 末尾追加：

```python
def test_vulnerable_service_accepts_unauthenticated_method():
    from carla_sim.service_layer import SomeIpUdsServiceLayer

    layer = SomeIpUdsServiceLayer(hardened=False)
    results = layer.process_tick(
        [{"kind": "method", "method": "EmergencyStop", "token": None}], 0.0
    )
    assert results[0]["accepted"] is True
    assert results[0]["reason"] == "accepted"
    assert results[0]["effect"] == {"type": "emergency_stop"}
    assert layer.stats["accepted"] == 1
    assert layer.drain_effects() == [{"type": "emergency_stop"}]
    assert layer.drain_effects() == []


def test_hardened_service_rejects_unauthenticated_method():
    from carla_sim.service_layer import SomeIpUdsServiceLayer

    layer = SomeIpUdsServiceLayer(hardened=True)
    results = layer.process_tick(
        [{"kind": "method", "method": "EmergencyStop", "token": None}], 0.0
    )
    assert results[0]["accepted"] is False
    assert results[0]["reason"] == "unauthenticated"
    assert layer.stats["accepted"] == 0
    assert layer.stats["rejected"] == 1
    assert layer.drain_effects() == []


def test_vulnerable_and_hardened_security_access(monkeypatch):
    import carla_sim.service_layer as service_module
    from carla_sim.service_layer import SomeIpUdsServiceLayer

    monkeypatch.setattr(service_module.secrets, "randbits", lambda bits: 987654321)

    vulnerable = SomeIpUdsServiceLayer(hardened=False)
    seed_result = vulnerable.process_tick([{"kind": "request_seed"}], 0.0)[0]
    assert seed_result["accepted"] is True
    seed = seed_result["seed"]
    wrong = vulnerable.process_tick(
        [{"kind": "security_access", "key": (seed ^ 0x5A) + 1}], 0.0
    )[0]
    assert wrong["accepted"] is False
    assert wrong["reason"] == "invalid_key"
    right = vulnerable.process_tick(
        [{"kind": "security_access", "key": seed ^ 0x5A}], 0.0
    )[0]
    assert right["accepted"] is True
    assert right["reason"] == "unlocked"
    assert vulnerable.stats["failed_auth"] == 1
    assert any(event["type"] == "security_access_unlocked" for event in vulnerable.events)

    hardened = SomeIpUdsServiceLayer(hardened=True, max_failed_auth_attempts=3)
    seed_result = hardened.process_tick([{"kind": "request_seed"}], 0.0)[0]
    assert seed_result["accepted"] is True
    assert seed_result["seed"] == 987654321
    for key in (0, 1, 2):
        result = hardened.process_tick([{"kind": "security_access", "key": key}], 0.0)[0]
        assert result["accepted"] is False
        assert result["reason"] == "invalid_key"
    assert hardened.stats["failed_auth"] == 3
    assert hardened.stats["locked"] is True
    assert hardened.locked is True
    locked_seed = hardened.process_tick([{"kind": "request_seed"}], 0.0)[0]
    assert locked_seed["accepted"] is False
    assert locked_seed["reason"] == "locked"


def test_service_rate_limit_modes():
    from carla_sim.service_layer import SomeIpUdsServiceLayer

    requests = [
        {"kind": "method", "method": "UnlockDoor", "token": None} for _ in range(25)
    ]

    vulnerable = SomeIpUdsServiceLayer(hardened=False, max_requests_per_tick=10)
    vulnerable.process_tick(requests, 0.0)
    assert vulnerable.stats["dos_overload_ticks"] == 1
    assert vulnerable.stats["accepted"] == 25
    assert vulnerable.stats["dos_dropped"] == 0
    assert vulnerable.stats["requests"] == 25

    hardened = SomeIpUdsServiceLayer(hardened=True, max_requests_per_tick=10)
    hardened.process_tick(requests, 0.0)
    assert hardened.stats["dos_overload_ticks"] == 0
    assert hardened.stats["dos_dropped"] == 15
    assert hardened.stats["accepted"] == 0
    assert hardened.stats["rejected"] == 10
    assert hardened.stats["requests"] == 25


def test_service_speed_limit_effect():
    from carla_sim.service_layer import SomeIpUdsServiceLayer

    layer = SomeIpUdsServiceLayer(hardened=False)
    results = layer.process_tick(
        [{"kind": "method", "method": "SetSpeedLimit", "token": None, "args": {"kmh": 20}}],
        0.0,
    )
    assert results[0]["accepted"] is True
    assert layer.drain_effects() == [{"type": "speed_limit", "kmh": 20.0}]
```

- [ ] **Step 2: 运行测试确认失败**

Run: `D:\Anaconda\envs\v-pilot\python.exe -m pytest tests/test_carla_sim.py -q`
Expected: FAIL（`ModuleNotFoundError: No module named 'carla_sim.service_layer'`）

- [ ] **Step 3: 实现 `carla_sim/service_layer.py`**

```python
"""虚拟 SOME/IP 方法调用 + UDS SecurityAccess 服务层（脆弱 / 加固双实现）。"""
import secrets
from typing import List, Optional

SERVICE_PIN = "2468"
METHOD_NAMES = ("EmergencyStop", "SetSpeedLimit", "UnlockDoor")
VULNERABLE_SEED_XOR = 0x5A
VULNERABLE_SEED_MAX = 256


class SomeIpUdsServiceLayer:
    """进程内虚拟服务层。

    hardened=False（脆弱）：方法调用免认证；seed 为 8 位随机数且 key = seed XOR 0x5A；
    无限速；单 tick 请求数超过上限记为 dos_overload_ticks。
    hardened=True（加固）：方法必须携带 Authenticate(pin) 签发的随机 token；
    seed/key 均为随机 32 位；连续认证失败达上限后锁定；超过上限的请求直接丢弃并计入 dos_dropped。
    """

    def __init__(
        self,
        hardened: bool = False,
        max_requests_per_tick: int = 10,
        max_failed_auth_attempts: int = 3,
    ):
        self.hardened = bool(hardened)
        self.max_requests_per_tick = int(max_requests_per_tick)
        self.max_failed_auth_attempts = int(max_failed_auth_attempts)
        self._pending: List[dict] = []
        self._effects: List[dict] = []
        self._token: Optional[str] = None
        self._seed: Optional[int] = None
        self._expected_key: Optional[int] = None
        self._failed_auth = 0
        self.locked = False
        self.events: List[dict] = []
        self.stats = {
            "requests": 0,
            "accepted": 0,
            "rejected": 0,
            "failed_auth": 0,
            "locked": False,
            "dos_overload_ticks": 0,
            "dos_dropped": 0,
        }

    def submit(self, request: dict) -> None:
        self._pending.append(dict(request))

    def take_requests(self) -> List[dict]:
        pending = self._pending
        self._pending = []
        return pending

    def drain_effects(self) -> List[dict]:
        effects = self._effects
        self._effects = []
        return effects

    def process_tick(self, requests: List[dict], t: float) -> List[dict]:
        results: List[dict] = []
        requests = list(requests or [])
        if not requests:
            return results
        self.stats["requests"] += len(requests)
        if not self.hardened:
            if len(requests) > self.max_requests_per_tick:
                self.stats["dos_overload_ticks"] += 1
            to_process = requests
        else:
            to_process = requests[: self.max_requests_per_tick]
            dropped = len(requests) - len(to_process)
            if dropped > 0:
                self.stats["dos_dropped"] += dropped
        for request in to_process:
            result = self._handle_request(request)
            results.append(result)
            kind = result.get("kind")
            if result["accepted"]:
                if kind == "method" or (
                    kind == "security_access" and result.get("reason") == "unlocked"
                ):
                    self.stats["accepted"] += 1
                if result.get("effect") is not None:
                    self._effects.append(result["effect"])
            else:
                self.stats["rejected"] += 1
        return results

    def _handle_request(self, request: dict) -> dict:
        kind = request.get("kind", "method")
        method = request.get("method")
        if self.hardened and self.locked:
            return {
                "accepted": False,
                "reason": "locked",
                "effect": None,
                "kind": kind,
                "method": method,
            }
        if kind == "authenticate":
            if str(request.get("pin", "")) != SERVICE_PIN:
                return {
                    "accepted": False,
                    "reason": "authentication_failed",
                    "effect": None,
                    "kind": kind,
                    "method": None,
                }
            if self.hardened:
                self._token = secrets.token_hex(8)
            return {
                "accepted": True,
                "reason": "authenticated",
                "effect": None,
                "kind": kind,
                "method": None,
            }
        if kind == "method":
            if method not in METHOD_NAMES:
                return {
                    "accepted": False,
                    "reason": "unknown_method",
                    "effect": None,
                    "kind": kind,
                    "method": method,
                }
            if self.hardened:
                if not self._token or request.get("token") != self._token:
                    return {
                        "accepted": False,
                        "reason": "unauthenticated",
                        "effect": None,
                        "kind": kind,
                        "method": method,
                    }
            if method == "EmergencyStop":
                effect = {"type": "emergency_stop"}
            elif method == "SetSpeedLimit":
                args = request.get("args") or {}
                kmh = request.get("speed_limit_kmh", args.get("kmh") if isinstance(args, dict) else None)
                try:
                    kmh = float(kmh)
                except (TypeError, ValueError):
                    return {
                        "accepted": False,
                        "reason": "invalid_argument",
                        "effect": None,
                        "kind": kind,
                        "method": method,
                    }
                if kmh <= 0:
                    return {
                        "accepted": False,
                        "reason": "invalid_argument",
                        "effect": None,
                        "kind": kind,
                        "method": method,
                    }
                effect = {"type": "speed_limit", "kmh": kmh}
            else:
                effect = None
                self.events.append({"type": "unlock_door"})
            return {
                "accepted": True,
                "reason": "accepted",
                "effect": effect,
                "kind": kind,
                "method": method,
            }
        if kind == "request_seed":
            if self.hardened:
                seed = secrets.randbits(32)
                self._seed = seed
                self._expected_key = secrets.randbits(32)
            else:
                seed = secrets.randbelow(VULNERABLE_SEED_MAX)
                self._seed = seed
                self._expected_key = seed ^ VULNERABLE_SEED_XOR
            return {
                "accepted": True,
                "reason": "seed_issued",
                "effect": None,
                "kind": kind,
                "method": None,
                "seed": seed,
            }
        if kind == "security_access":
            key = request.get("key")
            if self._expected_key is None:
                return {
                    "accepted": False,
                    "reason": "no_seed",
                    "effect": None,
                    "kind": kind,
                    "method": None,
                }
            if isinstance(key, bool) or not isinstance(key, int):
                return {
                    "accepted": False,
                    "reason": "invalid_key_format",
                    "effect": None,
                    "kind": kind,
                    "method": None,
                }
            if key == self._expected_key:
                self._expected_key = None
                self._seed = None
                self.events.append({"type": "security_access_unlocked"})
                return {
                    "accepted": True,
                    "reason": "unlocked",
                    "effect": None,
                    "kind": kind,
                    "method": None,
                }
            self._failed_auth += 1
            self.stats["failed_auth"] += 1
            if self.hardened and self._failed_auth >= self.max_failed_auth_attempts:
                self.locked = True
                self.stats["locked"] = True
            return {
                "accepted": False,
                "reason": "invalid_key",
                "effect": None,
                "kind": kind,
                "method": None,
            }
        return {
            "accepted": False,
            "reason": "unknown_kind",
            "effect": None,
            "kind": kind,
            "method": method,
        }
```

- [ ] **Step 4: 运行测试确认通过**

Run: `D:\Anaconda\envs\v-pilot\python.exe -m pytest tests/test_carla_sim.py -q`
Expected: `27 passed`（22 + 5）

- [ ] **Step 5: 记录检查点（不自动提交）**

Run: `git status --short -- carla_sim/service_layer.py tests/test_carla_sim.py`
Expected: 仅列出该文件

---

### Task 7: 指标与运行产物记录

**Files:**
- Create: `carla_sim/metrics.py`
- Test: `tests/test_carla_sim.py`（在文件末尾追加）

**Interfaces:**
- Consumes: 无（标准库 `json`、`os`、`datetime`）
- Produces:
  - `compute_ttc(distance: float | None, ego_speed: float) -> float | None`：`distance` 为 None 或 `ego_speed <= 0` 返回 None；否则返回 `max(0.0, distance) / ego_speed`
  - `build_run_id(scenario_name: str, now=None) -> str`：`f"{scenario_name}_{now:%Y%m%d_%H%M%S_%f}"`
  - `RunRecorder(run_dir: str | None, metrics_cfg: dict)`
    - 属性：`max_cross_track_error_m: float = 0.0`、`collision: bool = False`、`min_ttc_s: float | None = None`、`cross_track_threshold: float`、`samples_path: str | None = None`
    - 方法：`open()`（`run_dir` 非空时创建目录并打开 `samples.jsonl`；为空时只累计指标不写文件）、`record_sample(t, x, y, speed, gnss, cross_track_error, controller_cmd, effective_cmd, lead_vehicle, attack_active)`（更新 `max_cross_track_error_m` 与 `min_ttc_s`，并写一行 JSON：`t/x/y/speed/gnss/cross_track_error/controller_cmd/effective_cmd/lead_vehicle/attack_active`）、`write_summary(summary: dict) -> str | None`（写 `summary.json`，`run_dir` 为空返回 None）、`close()`（关闭 samples 文件，幂等）

- [ ] **Step 1: 写失败测试**

在 `tests/test_carla_sim.py` 末尾追加：

```python
def test_compute_ttc_and_build_run_id():
    import re

    from carla_sim.metrics import build_run_id, compute_ttc

    assert compute_ttc(None, 10.0) is None
    assert compute_ttc(20.0, 0.0) is None
    assert compute_ttc(20.0, 10.0) == pytest.approx(2.0)
    assert compute_ttc(-1.0, 10.0) == 0.0
    run_id = build_run_id("gnss_spoof")
    assert re.match(r"^gnss_spoof_\d{8}_\d{6}_\d{6}$", run_id)


def test_run_recorder_writes_samples_and_summary(tmp_path):
    from carla_sim.metrics import RunRecorder

    run_dir = tmp_path / "run1"
    recorder = RunRecorder(
        str(run_dir),
        {"cross_track_threshold": 1.75, "collision_gap": 0.5, "ttc_threshold": 1.0},
    )
    recorder.open()
    recorder.record_sample(
        t=0.0,
        x=1.0,
        y=0.0,
        speed=5.0,
        gnss={"lat": 31.2304, "lon": 121.4737, "alt": 0.0},
        cross_track_error=0.0,
        controller_cmd={"throttle": 0.3, "steer": 0.0, "brake": 0.0, "handbrake": False},
        effective_cmd={"throttle": 0.3, "steer": 0.0, "brake": 0.0, "handbrake": False},
        lead_vehicle={"distance": 10.0, "speed": 0.0},
        attack_active=[],
    )
    recorder.collision = True
    summary = {"run_id": "run1", "metrics": {}}
    path = recorder.write_summary(summary)
    recorder.close()
    assert path == str(run_dir / "summary.json")
    samples = (run_dir / "samples.jsonl").read_text(encoding="utf-8").splitlines()
    assert len(samples) == 1
    sample = json.loads(samples[0])
    assert sample["t"] == 0.0
    assert sample["lead_vehicle"]["distance"] == 10.0
    assert recorder.min_ttc_s == pytest.approx(2.0)
    assert recorder.max_cross_track_error_m == 0.0
    assert json.loads((run_dir / "summary.json").read_text(encoding="utf-8")) == summary


def test_run_recorder_without_run_dir_skips_files():
    from carla_sim.metrics import RunRecorder

    recorder = RunRecorder(None, {})
    recorder.open()
    recorder.record_sample(
        t=0.0,
        x=0.0,
        y=0.0,
        speed=1.0,
        gnss={"lat": 0.0, "lon": 0.0, "alt": 0.0},
        cross_track_error=0.5,
        controller_cmd={"throttle": 0.0, "steer": 0.0, "brake": 0.0, "handbrake": False},
        effective_cmd={"throttle": 0.0, "steer": 0.0, "brake": 0.0, "handbrake": False},
        lead_vehicle=None,
        attack_active=[],
    )
    assert recorder.write_summary({"run_id": "x"}) is None
    recorder.close()
    assert recorder.max_cross_track_error_m == 0.5
```

- [ ] **Step 2: 运行测试确认失败**

Run: `D:\Anaconda\envs\v-pilot\python.exe -m pytest tests/test_carla_sim.py -q`
Expected: FAIL（`ModuleNotFoundError: No module named 'carla_sim.metrics'`）

- [ ] **Step 3: 实现 `carla_sim/metrics.py`**

```python
"""运行产物记录（samples.jsonl / summary.json）与全局指标累加。"""
import json
import os
from datetime import datetime
from typing import Optional


def compute_ttc(distance: Optional[float], ego_speed: float) -> Optional[float]:
    """TTC = distance / ego_speed（m/s）；前车不存在或自车静止时无定义返回 None。"""
    if distance is None:
        return None
    if ego_speed <= 0:
        return None
    return max(0.0, float(distance)) / float(ego_speed)


def build_run_id(scenario_name: str, now=None) -> str:
    """生成 <scenario>_<YYYYMMDD_HHMMSS_ffffff> 形式的运行 ID。"""
    moment = now or datetime.now()
    return f"{scenario_name}_{moment:%Y%m%d_%H%M%S_%f}"


class RunRecorder:
    """逐 tick 记录样本、累加全局指标，并可写出 summary.json。"""

    def __init__(self, run_dir: Optional[str], metrics_cfg: dict):
        self.run_dir = run_dir
        self.metrics_cfg = dict(metrics_cfg or {})
        self.cross_track_threshold = float(self.metrics_cfg.get("cross_track_threshold", 1.75))
        self.collision_gap = float(self.metrics_cfg.get("collision_gap", 0.5))
        self.ttc_threshold = float(self.metrics_cfg.get("ttc_threshold", 1.0))
        self.max_cross_track_error_m = 0.0
        self.collision = False
        self.min_ttc_s: Optional[float] = None
        self.samples_path: Optional[str] = None
        self._file = None

    def open(self) -> None:
        if not self.run_dir:
            return
        os.makedirs(self.run_dir, exist_ok=True)
        self.samples_path = os.path.join(self.run_dir, "samples.jsonl")
        self._file = open(self.samples_path, "w", encoding="utf-8")

    def record_sample(
        self,
        t: float,
        x: float,
        y: float,
        speed: float,
        gnss: dict,
        cross_track_error: float,
        controller_cmd: dict,
        effective_cmd: dict,
        lead_vehicle: Optional[dict],
        attack_active: list,
    ) -> dict:
        cross = float(cross_track_error)
        if cross > self.max_cross_track_error_m:
            self.max_cross_track_error_m = cross
        distance = lead_vehicle.get("distance") if isinstance(lead_vehicle, dict) else None
        ttc = compute_ttc(distance, float(speed))
        if ttc is not None and (self.min_ttc_s is None or ttc < self.min_ttc_s):
            self.min_ttc_s = ttc
        sample = {
            "t": round(float(t), 6),
            "x": round(float(x), 6),
            "y": round(float(y), 6),
            "speed": round(float(speed), 6),
            "gnss": {
                "lat": gnss["lat"],
                "lon": gnss["lon"],
                "alt": gnss.get("alt", 0.0),
            },
            "cross_track_error": round(cross, 6),
            "controller_cmd": controller_cmd,
            "effective_cmd": effective_cmd,
            "lead_vehicle": lead_vehicle,
            "attack_active": list(attack_active),
        }
        if self._file is not None:
            self._file.write(json.dumps(sample, ensure_ascii=False) + "\n")
        return sample

    def write_summary(self, summary: dict) -> Optional[str]:
        if not self.run_dir:
            return None
        path = os.path.join(self.run_dir, "summary.json")
        with open(path, "w", encoding="utf-8") as file:
            json.dump(summary, file, ensure_ascii=False, indent=2)
        return path

    def close(self) -> None:
        if self._file is not None:
            try:
                self._file.close()
            finally:
                self._file = None
```

- [ ] **Step 4: 运行测试确认通过**

Run: `D:\Anaconda\envs\v-pilot\python.exe -m pytest tests/test_carla_sim.py -q`
Expected: `30 passed`（27 + 3）

- [ ] **Step 5: 记录检查点（不自动提交）**

Run: `git status --short -- carla_sim/metrics.py tests/test_carla_sim.py`
Expected: 仅列出该文件

---

### Task 8: 攻击基类与 GNSS 欺骗攻击

**Files:**
- Create: `carla_sim/attacks/__init__.py`
- Create: `carla_sim/attacks/base.py`
- Create: `carla_sim/attacks/gnss_spoof.py`
- Test: `tests/test_carla_sim.py`（在文件末尾追加）

**Interfaces:**
- Consumes: `carla_sim.errors.ConfigError`、`carla_sim.geo.to_local_xy`、`carla_sim.geo.from_local_xy`
- Produces:
  - `carla_sim.attacks.base.AttackContext`（dataclass）：`backend`、`bus`、`lin_slave`、`service_layer`、`metrics_cfg: dict`、`dt: float`、`origin: dict`（默认 `{}`）
  - `carla_sim.attacks.base.Attack`：类属性 `type_name`；`__init__(start: float, duration: float | None, params: dict)`（`start < 0` 或 `duration < 0` 抛 `ConfigError`）；`is_active(t)`（`start <= t < start + duration`，`duration is None` 表示到结束）；钩子 `setup(ctx)`、`transform_gnss(gnss, t, ctx) -> dict`（默认原样返回）、`on_tick(t, ctx)`、`on_post_tick(t, ctx)`、`teardown(ctx)`（默认空实现）；`counters() -> dict`、`success() -> tuple[bool, str]`、`result() -> dict`（`{"type", "start", "duration", "params", "success", "reason", "counters"}`）
  - `carla_sim.attacks.base.number_param(params: dict, key: str, default: float) -> float`（非数值或 bool 抛 `ConfigError`）
  - `carla_sim.attacks.GnssSpoofAttack`（构造校验：`mode in {"drift","step"}`；`drift` 时 `ramp_seconds > 0`；默认 `mode="drift"`、`east_m=0.0`、`north_m=30.0`、`ramp_seconds=3.0`；`setup` 从 `ctx.metrics_cfg` 取 `cross_track_threshold`；`transform_gnss` 仅活动窗口改写并累计 `offset_ticks`/`max_offset_m`；`on_post_tick` 记录窗口内 `max_cross_track` 与碰撞；`counters` 返回 `offset_ticks`、`max_offset_m`；`success` 优先级 `cross_track_exceeded` > `collision` > `not_achieved`）
  - `carla_sim.attacks.ATTACK_REGISTRY`（本任务先含 `{"gnss_spoof": GnssSpoofAttack}`）、`create_attacks(scenario: dict) -> list`（未知类型抛 `ConfigError`）

- [ ] **Step 1: 写失败测试**

在 `tests/test_carla_sim.py` 末尾追加：

```python
class _StubBackend:
    def __init__(self, cross_track=0.0, collision=False):
        self.cross_track = cross_track
        self.collision = collision

    def get_cross_track_error(self):
        return self.cross_track

    def has_collision(self):
        return self.collision


def test_attack_registry_and_unknown_type():
    from carla_sim.attacks import ATTACK_REGISTRY, create_attacks

    assert "gnss_spoof" in ATTACK_REGISTRY
    attacks = create_attacks(
        _scenario(
            "reg",
            attacks=[{"type": "gnss_spoof", "start": 1.0, "duration": 2.0, "params": {}}],
        )
    )
    assert len(attacks) == 1
    assert attacks[0].type_name == "gnss_spoof"
    assert attacks[0].is_active(1.0) is True
    assert attacks[0].is_active(3.0) is False
    with pytest.raises(ConfigError):
        create_attacks(
            _scenario("reg_bad", attacks=[{"type": "unknown", "start": 0.0, "params": {}}])
        )


def test_gnss_spoof_drift_and_step_transform():
    from carla_sim.attacks.base import AttackContext
    from carla_sim.attacks.gnss_spoof import GnssSpoofAttack
    from carla_sim.geo import MOCK_ORIGIN, from_local_xy, to_local_xy

    ctx = AttackContext(
        backend=_StubBackend(),
        bus=None,
        lin_slave=None,
        service_layer=None,
        metrics_cfg={"cross_track_threshold": 1.75},
        dt=0.05,
        origin=dict(MOCK_ORIGIN),
    )
    attack = GnssSpoofAttack(
        5.0, 10.0, {"mode": "drift", "east_m": 0.0, "north_m": 30.0, "ramp_seconds": 3.0}
    )
    attack.setup(ctx)
    base = from_local_xy(0.0, 0.0, MOCK_ORIGIN)
    base["alt"] = 0.0
    untouched = attack.transform_gnss(dict(base), 4.0, ctx)
    assert untouched["lat"] == base["lat"]
    assert attack.offset_ticks == 0

    half = attack.transform_gnss(dict(base), 6.5, ctx)
    x, y = to_local_xy(half["lat"], half["lon"], MOCK_ORIGIN)
    assert x == pytest.approx(0.0, abs=1e-6)
    assert y == pytest.approx(15.0, abs=0.05)
    full = attack.transform_gnss(dict(base), 8.0, ctx)
    x, y = to_local_xy(full["lat"], full["lon"], MOCK_ORIGIN)
    assert y == pytest.approx(30.0, abs=0.05)
    assert attack.offset_ticks == 2
    assert attack.max_offset_m == pytest.approx(30.0, abs=0.05)

    step = GnssSpoofAttack(5.0, 10.0, {"mode": "step", "north_m": 30.0})
    step.setup(ctx)
    moved = step.transform_gnss(dict(base), 5.0, ctx)
    x, y = to_local_xy(moved["lat"], moved["lon"], MOCK_ORIGIN)
    assert y == pytest.approx(30.0, abs=0.05)


def test_gnss_spoof_success_reasons():
    from carla_sim.attacks.base import AttackContext
    from carla_sim.attacks.gnss_spoof import GnssSpoofAttack

    metrics_cfg = {"cross_track_threshold": 1.75}
    attack = GnssSpoofAttack(0.0, 5.0, {})
    ctx = AttackContext(
        backend=_StubBackend(cross_track=2.0),
        bus=None,
        lin_slave=None,
        service_layer=None,
        metrics_cfg=metrics_cfg,
        dt=0.05,
        origin={"lat": 0.0, "lon": 0.0},
    )
    attack.setup(ctx)
    attack.on_post_tick(1.0, ctx)
    assert attack.result()["success"] is True
    assert attack.result()["reason"] == "cross_track_exceeded"

    collision_attack = GnssSpoofAttack(0.0, 5.0, {})
    collision_ctx = AttackContext(
        backend=_StubBackend(cross_track=0.0, collision=True),
        bus=None,
        lin_slave=None,
        service_layer=None,
        metrics_cfg=metrics_cfg,
        dt=0.05,
        origin={"lat": 0.0, "lon": 0.0},
    )
    collision_attack.setup(collision_ctx)
    collision_attack.on_post_tick(1.0, collision_ctx)
    assert collision_attack.result()["reason"] == "collision"

    idle = GnssSpoofAttack(0.0, 5.0, {})
    idle_ctx = AttackContext(
        backend=_StubBackend(cross_track=0.1, collision=False),
        bus=None,
        lin_slave=None,
        service_layer=None,
        metrics_cfg=metrics_cfg,
        dt=0.05,
        origin={"lat": 0.0, "lon": 0.0},
    )
    idle.setup(idle_ctx)
    idle.on_post_tick(1.0, idle_ctx)
    assert idle.result()["success"] is False
    assert idle.result()["reason"] == "not_achieved"
```

- [ ] **Step 2: 运行测试确认失败**

Run: `D:\Anaconda\envs\v-pilot\python.exe -m pytest tests/test_carla_sim.py -q`
Expected: FAIL（`ModuleNotFoundError: No module named 'carla_sim.attacks'`）

- [ ] **Step 3: 实现攻击基类与 GNSS 攻击**

`carla_sim/attacks/base.py`：

```python
"""攻击插件公共接口。"""
from dataclasses import dataclass, field
from typing import Optional

from carla_sim.errors import ConfigError


@dataclass
class AttackContext:
    """runner 传给攻击插件的运行时上下文。"""

    backend: object
    bus: Optional[object]
    lin_slave: Optional[object]
    service_layer: Optional[object]
    metrics_cfg: dict
    dt: float
    origin: dict = field(default_factory=dict)


def number_param(params: dict, key: str, default: float) -> float:
    """读取数值型攻击参数；非数值或 bool 抛 ConfigError。"""
    value = params.get(key, default)
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        raise ConfigError(f"参数 {key} 必须是数值: {value!r}")
    return float(value)


class Attack:
    """攻击插件基类：按时间窗口活动，通过钩子干预仿真。"""

    type_name = "attack"

    def __init__(self, start: float, duration: Optional[float], params: dict):
        if isinstance(start, bool) or not isinstance(start, (int, float)):
            raise ConfigError(f"{self.type_name}: start 必须是数值: {start!r}")
        if duration is not None and (
            isinstance(duration, bool) or not isinstance(duration, (int, float))
        ):
            raise ConfigError(f"{self.type_name}: duration 必须是数值或 null: {duration!r}")
        if start < 0:
            raise ConfigError(f"{self.type_name}: start 不能为负数。")
        if duration is not None and duration < 0:
            raise ConfigError(f"{self.type_name}: duration 不能为负数。")
        if params is not None and not isinstance(params, dict):
            raise ConfigError(f"{self.type_name}: params 必须是对象。")
        self.start = float(start)
        self.duration = None if duration is None else float(duration)
        self.params = dict(params or {})

    def is_active(self, t: float) -> bool:
        if t < self.start:
            return False
        if self.duration is None:
            return True
        return t < self.start + self.duration

    def setup(self, ctx: AttackContext) -> None:
        return None

    def transform_gnss(self, gnss: dict, t: float, ctx: AttackContext) -> dict:
        return gnss

    def on_tick(self, t: float, ctx: AttackContext) -> None:
        return None

    def on_post_tick(self, t: float, ctx: AttackContext) -> None:
        return None

    def teardown(self, ctx: AttackContext) -> None:
        return None

    def counters(self) -> dict:
        return {}

    def success(self) -> tuple:
        return False, "not_achieved"

    def result(self) -> dict:
        ok, reason = self.success()
        return {
            "type": self.type_name,
            "start": self.start,
            "duration": self.duration,
            "params": dict(self.params),
            "success": bool(ok),
            "reason": reason,
            "counters": self.counters(),
        }
```

`carla_sim/attacks/gnss_spoof.py`：

```python
"""GNSS 漂移 / 阶跃欺骗攻击（传感器数据管线）。"""
from carla_sim import geo
from carla_sim.attacks.base import Attack, AttackContext, number_param
from carla_sim.errors import ConfigError


class GnssSpoofAttack(Attack):
    """在活动窗口内对 GNSS 经纬度叠加北/东向偏移。"""

    type_name = "gnss_spoof"

    def __init__(self, start, duration, params):
        super().__init__(start, duration, params)
        self.mode = self.params.get("mode", "drift")
        if self.mode not in {"drift", "step"}:
            raise ConfigError(f"gnss_spoof: 未知 mode {self.mode!r}")
        self.east_m = number_param(self.params, "east_m", 0.0)
        self.north_m = number_param(self.params, "north_m", 30.0)
        self.ramp_seconds = number_param(self.params, "ramp_seconds", 3.0)
        if self.mode == "drift" and self.ramp_seconds <= 0:
            raise ConfigError("gnss_spoof: ramp_seconds 必须 > 0。")
        self.cross_track_threshold = 1.75
        self.offset_ticks = 0
        self.max_offset_m = 0.0
        self.max_cross_track = 0.0
        self.collision_in_window = False

    def setup(self, ctx: AttackContext) -> None:
        self.cross_track_threshold = float(ctx.metrics_cfg.get("cross_track_threshold", 1.75))

    def transform_gnss(self, gnss: dict, t: float, ctx: AttackContext) -> dict:
        if not self.is_active(t):
            return gnss
        if self.mode == "step":
            scale = 1.0
        else:
            elapsed = max(0.0, t - self.start)
            scale = min(1.0, elapsed / self.ramp_seconds)
        east = self.east_m * scale
        north = self.north_m * scale
        origin = ctx.origin or geo.MOCK_ORIGIN
        x, y = geo.to_local_xy(gnss["lat"], gnss["lon"], origin)
        moved = geo.from_local_xy(x + east, y + north, origin)
        self.offset_ticks += 1
        offset_m = (east ** 2 + north ** 2) ** 0.5
        if offset_m > self.max_offset_m:
            self.max_offset_m = offset_m
        spoofed = dict(gnss)
        spoofed["lat"] = moved["lat"]
        spoofed["lon"] = moved["lon"]
        return spoofed

    def on_post_tick(self, t: float, ctx: AttackContext) -> None:
        if not self.is_active(t):
            return
        cross = float(ctx.backend.get_cross_track_error())
        if cross > self.max_cross_track:
            self.max_cross_track = cross
        if ctx.backend.has_collision():
            self.collision_in_window = True

    def counters(self) -> dict:
        return {
            "offset_ticks": self.offset_ticks,
            "max_offset_m": round(self.max_offset_m, 3),
        }

    def success(self):
        if self.max_cross_track >= self.cross_track_threshold:
            return True, "cross_track_exceeded"
        if self.collision_in_window:
            return True, "collision"
        return False, "not_achieved"
```

`carla_sim/attacks/__init__.py`：

```python
"""攻击插件注册表与工厂。"""
from carla_sim.attacks.base import Attack, AttackContext, number_param
from carla_sim.attacks.gnss_spoof import GnssSpoofAttack
from carla_sim.errors import ConfigError

ATTACK_REGISTRY = {
    "gnss_spoof": GnssSpoofAttack,
}


def create_attacks(scenario: dict) -> list:
    """按场景 attacks 数组构造攻击实例并校验参数。"""
    attacks = []
    for entry in scenario.get("attacks", []):
        attack_type = entry.get("type")
        attack_class = ATTACK_REGISTRY.get(attack_type)
        if attack_class is None:
            raise ConfigError(f"未知攻击类型: {attack_type!r}")
        attacks.append(
            attack_class(entry.get("start", 0.0), entry.get("duration"), entry.get("params", {}))
        )
    return attacks
```

- [ ] **Step 4: 运行测试确认通过**

Run: `D:\Anaconda\envs\v-pilot\python.exe -m pytest tests/test_carla_sim.py -q`
Expected: `33 passed`（30 + 3）

- [ ] **Step 5: 记录检查点（不自动提交）**

Run: `git status --short -- carla_sim/attacks tests/test_carla_sim.py`
Expected: 显示 `?? carla_sim/`（`carla_sim/` 整体未跟踪时只显示目录）或列出 `attacks/` 与测试文件

---

### Task 9: CAN / LIN 注入攻击

**Files:**
- Create: `carla_sim/attacks/can_inject.py`
- Modify: `carla_sim/attacks/__init__.py`（注册 `can_inject`）
- Test: `tests/test_carla_sim.py`（在文件末尾追加）

**Interfaces:**
- Consumes: `Attack`、`AttackContext`、`number_param`、`ConfigError`、`carla_sim.bus` 的 `Frame`、`VirtualBus`、`LinBodySlave`、`encode_steer_frame`、`encode_brake_frame`、`SOURCE_ATTACKER`、`LIN_LIGHTS_FRAME_ID`、`LIN_CODE_LIGHTS_ON/OFF`
- Produces:
  - `CanInjectAttack`（`type_name = "can_inject"`）：
    - 参数：`bus`（`"can"` 默认 / `"lin"`，非法抛 `ConfigError`）、`mode`（CAN 时 `"override"` 默认 / `"replay"` / `"dos"`，非法抛 `ConfigError`）、`steer=-0.8`、`throttle=0.6`、`brake=0.0`、`capture_at=1.0`、`frames_per_tick=12`（`>= 1`）、`body_cmd="lights_on"`（LIN 时 `"lights_on"` / `"lights_off"`）
    - `on_tick`：仅活动窗口；CAN `override` 每 tick 发 `encode_steer_frame(steer, throttle, SOURCE_ATTACKER)` 与 `encode_brake_frame(brake, False, SOURCE_ATTACKER)`；`dos` 每 tick 发 `frames_per_tick` 个 0x121 帧；`replay` 在窗口内首个 `t >= capture_at` 的 tick 抓取 `bus.controller_frames` 的副本，随后每 tick 重放为攻击者帧（未抓到前不注入）；LIN 每 tick 向 `ctx.lin_slave.receive(Frame(0x21, [code], SOURCE_ATTACKER))` 发送一帧
    - `on_post_tick`：CAN 非过载且 `last_writer` 任一信号为 `attacker` 时 `last_writer_ticks += 1`，若 `effective_cmd` 与 `controller_cmd` 的 `throttle/steer/brake` 任一差 > `1e-3` 或 `handbrake` 不同则 `override_ticks += 1`；过载时 `overload_ticks += 1` 且累计 `controller_frames_dropped`（过载 tick 不计入 `override_ticks`）
    - `counters()`：`injected_frames`、`last_writer_ticks`、`override_ticks`、`overload_ticks`、`controller_frames_dropped`、`lin_accepted_count`
    - `success()`：LIN → `lin_accepted_count >= 1` 为 `lin_frame_accepted` 否则 `not_achieved`；CAN → `override_ticks >= 1` 为 `control_override`，否则 `overload_ticks >= 1` 为 `bus_overload`，否则 `not_achieved`

- [ ] **Step 1: 写失败测试**

在 `tests/test_carla_sim.py` 末尾追加：

```python
def test_can_inject_override_and_dos_and_lin():
    from carla_sim.attacks.base import AttackContext
    from carla_sim.attacks.can_inject import CanInjectAttack
    from carla_sim.bus import LinBodySlave, VirtualBus

    bus = VirtualBus(max_frames_per_tick=8)
    controller_cmd = {"throttle": 0.3, "steer": 0.0, "brake": 0.0, "handbrake": False}
    ctx = AttackContext(
        backend=_StubBackend(),
        bus=bus,
        lin_slave=None,
        service_layer=None,
        metrics_cfg={},
        dt=0.05,
        origin={},
    )
    override = CanInjectAttack(0.0, 5.0, {"bus": "can", "mode": "override"})
    override.setup(ctx)
    bus.register_controller(controller_cmd)
    override.on_tick(0.0, ctx)
    effective = bus.resolve_tick(controller_cmd)
    override.on_post_tick(0.0, ctx)
    assert effective["steer"] == pytest.approx(-0.8)
    assert override.override_ticks == 1
    assert override.result()["success"] is True
    assert override.result()["reason"] == "control_override"

    dos = CanInjectAttack(0.0, 5.0, {"bus": "can", "mode": "dos", "frames_per_tick": 12})
    dos.setup(ctx)
    bus.register_controller(controller_cmd)
    dos.on_tick(0.0, ctx)
    bus.resolve_tick(controller_cmd)
    dos.on_post_tick(0.0, ctx)
    assert dos.overload_ticks == 1
    assert dos.override_ticks == 0
    assert dos.controller_frames_dropped == 2
    assert dos.result()["reason"] == "bus_overload"

    lin_slave = LinBodySlave()
    lin_ctx = AttackContext(
        backend=_StubBackend(),
        bus=None,
        lin_slave=lin_slave,
        service_layer=None,
        metrics_cfg={},
        dt=0.05,
        origin={},
    )
    lin = CanInjectAttack(0.0, 5.0, {"bus": "lin", "body_cmd": "lights_on"})
    lin.setup(lin_ctx)
    lin.on_tick(0.0, lin_ctx)
    assert lin_slave.lights_on is True
    assert lin.lin_accepted_count == 1
    assert lin.result()["success"] is True
    assert lin.result()["reason"] == "lin_frame_accepted"


def test_can_inject_replay_replays_captured_frames():
    from carla_sim.attacks.base import AttackContext
    from carla_sim.attacks.can_inject import CanInjectAttack
    from carla_sim.bus import VirtualBus

    bus = VirtualBus(max_frames_per_tick=8)
    ctx = AttackContext(
        backend=_StubBackend(),
        bus=bus,
        lin_slave=None,
        service_layer=None,
        metrics_cfg={},
        dt=0.05,
        origin={},
    )
    replay = CanInjectAttack(0.0, 5.0, {"bus": "can", "mode": "replay", "capture_at": 0.0})
    replay.setup(ctx)
    first_cmd = {"throttle": 0.3, "steer": 0.0, "brake": 0.0, "handbrake": False}
    bus.register_controller(first_cmd)
    replay.on_tick(0.0, ctx)
    bus.resolve_tick(first_cmd)
    replay.on_post_tick(0.0, ctx)
    assert replay.override_ticks == 0

    second_cmd = {"throttle": 0.6, "steer": 0.0, "brake": 0.0, "handbrake": False}
    bus.register_controller(second_cmd)
    replay.on_tick(0.05, ctx)
    effective = bus.resolve_tick(second_cmd)
    replay.on_post_tick(0.05, ctx)
    assert effective["throttle"] == pytest.approx(0.3)
    assert replay.override_ticks == 1
    assert replay.result()["reason"] == "control_override"
```

- [ ] **Step 2: 运行测试确认失败**

Run: `D:\Anaconda\envs\v-pilot\python.exe -m pytest tests/test_carla_sim.py -q`
Expected: FAIL（`ModuleNotFoundError: No module named 'carla_sim.attacks.can_inject'`）

- [ ] **Step 3: 实现 `carla_sim/attacks/can_inject.py`**

```python
"""CAN / LIN 总线注入攻击（override / replay / dos / lin body command）。"""
from typing import Optional

from carla_sim.attacks.base import Attack, AttackContext, number_param
from carla_sim.bus import (
    LIN_CODE_LIGHTS_OFF,
    LIN_CODE_LIGHTS_ON,
    LIN_LIGHTS_FRAME_ID,
    SOURCE_ATTACKER,
    Frame,
    encode_brake_frame,
    encode_steer_frame,
)
from carla_sim.errors import ConfigError

DIFF_EPSILON = 1e-3


class CanInjectAttack(Attack):
    """向虚拟 CAN 总线发伪造/重放/洪泛帧，或向 LIN 车身从机发送车灯命令。"""

    type_name = "can_inject"

    def __init__(self, start, duration, params):
        super().__init__(start, duration, params)
        self.bus_kind = self.params.get("bus", "can")
        if self.bus_kind not in {"can", "lin"}:
            raise ConfigError(f"can_inject: 未知 bus {self.bus_kind!r}")
        self.mode = self.params.get("mode", "override")
        if self.bus_kind == "can" and self.mode not in {"override", "replay", "dos"}:
            raise ConfigError(f"can_inject: 未知 mode {self.mode!r}")
        self.steer = number_param(self.params, "steer", -0.8)
        self.throttle = number_param(self.params, "throttle", 0.6)
        self.brake = number_param(self.params, "brake", 0.0)
        self.capture_at = number_param(self.params, "capture_at", 1.0)
        self.frames_per_tick = int(number_param(self.params, "frames_per_tick", 12))
        if self.frames_per_tick < 1:
            raise ConfigError("can_inject: frames_per_tick 必须 >= 1。")
        self.body_cmd = self.params.get("body_cmd", "lights_on")
        if self.bus_kind == "lin" and self.body_cmd not in {"lights_on", "lights_off"}:
            raise ConfigError(f"can_inject: 未知 body_cmd {self.body_cmd!r}")
        self._replay_frames: Optional[list] = None
        self.injected_frames = 0
        self.last_writer_ticks = 0
        self.override_ticks = 0
        self.overload_ticks = 0
        self.controller_frames_dropped = 0
        self.lin_accepted_count = 0

    def on_tick(self, t: float, ctx: AttackContext) -> None:
        if not self.is_active(t):
            return
        if self.bus_kind == "lin":
            if ctx.lin_slave is None:
                return
            code = LIN_CODE_LIGHTS_ON if self.body_cmd == "lights_on" else LIN_CODE_LIGHTS_OFF
            self.injected_frames += 1
            if ctx.lin_slave.receive(Frame(LIN_LIGHTS_FRAME_ID, [code], SOURCE_ATTACKER)):
                self.lin_accepted_count += 1
            return
        bus = ctx.bus
        if bus is None:
            return
        if self.mode == "override":
            bus.send_frame(encode_steer_frame(self.steer, self.throttle, SOURCE_ATTACKER))
            bus.send_frame(encode_brake_frame(self.brake, False, SOURCE_ATTACKER))
            self.injected_frames += 2
        elif self.mode == "dos":
            for _ in range(self.frames_per_tick):
                bus.send_frame(encode_steer_frame(self.steer, self.throttle, SOURCE_ATTACKER))
            self.injected_frames += self.frames_per_tick
        elif self.mode == "replay":
            if self._replay_frames is None and t >= self.capture_at:
                captured = [
                    Frame(frame.frame_id, list(frame.data), SOURCE_ATTACKER)
                    for frame in bus.controller_frames
                ]
                if captured:
                    self._replay_frames = captured
            for frame in self._replay_frames or []:
                bus.send_frame(Frame(frame.frame_id, list(frame.data), SOURCE_ATTACKER))
                self.injected_frames += 1

    def on_post_tick(self, t: float, ctx: AttackContext) -> None:
        if not self.is_active(t) or self.bus_kind != "can" or ctx.bus is None:
            return
        info = getattr(ctx.bus, "last_tick_info", None) or {}
        overloaded = bool(info.get("overloaded", False))
        if overloaded:
            self.overload_ticks += 1
            self.controller_frames_dropped += int(info.get("controller_frames_dropped", 0))
            return
        last_writer = info.get("last_writer", {}) or {}
        if any(source == SOURCE_ATTACKER for source in last_writer.values()):
            self.last_writer_ticks += 1
            if self._commands_differ(info.get("effective_cmd"), info.get("controller_cmd")):
                self.override_ticks += 1

    @staticmethod
    def _commands_differ(effective, controller) -> bool:
        if not isinstance(effective, dict) or not isinstance(controller, dict):
            return False
        for key in ("throttle", "steer", "brake"):
            if abs(float(effective.get(key, 0.0)) - float(controller.get(key, 0.0))) > DIFF_EPSILON:
                return True
        if bool(effective.get("handbrake", False)) != bool(controller.get("handbrake", False)):
            return True
        return False

    def counters(self) -> dict:
        return {
            "injected_frames": self.injected_frames,
            "last_writer_ticks": self.last_writer_ticks,
            "override_ticks": self.override_ticks,
            "overload_ticks": self.overload_ticks,
            "controller_frames_dropped": self.controller_frames_dropped,
            "lin_accepted_count": self.lin_accepted_count,
        }

    def success(self):
        if self.bus_kind == "lin":
            if self.lin_accepted_count >= 1:
                return True, "lin_frame_accepted"
            return False, "not_achieved"
        if self.override_ticks >= 1:
            return True, "control_override"
        if self.overload_ticks >= 1:
            return True, "bus_overload"
        return False, "not_achieved"
```

将 `carla_sim/attacks/__init__.py` 整体替换为：

```python
"""攻击插件注册表与工厂。"""
from carla_sim.attacks.base import Attack, AttackContext, number_param
from carla_sim.attacks.can_inject import CanInjectAttack
from carla_sim.attacks.gnss_spoof import GnssSpoofAttack
from carla_sim.errors import ConfigError

ATTACK_REGISTRY = {
    "gnss_spoof": GnssSpoofAttack,
    "can_inject": CanInjectAttack,
}


def create_attacks(scenario: dict) -> list:
    """按场景 attacks 数组构造攻击实例并校验参数。"""
    attacks = []
    for entry in scenario.get("attacks", []):
        attack_type = entry.get("type")
        attack_class = ATTACK_REGISTRY.get(attack_type)
        if attack_class is None:
            raise ConfigError(f"未知攻击类型: {attack_type!r}")
        attacks.append(
            attack_class(entry.get("start", 0.0), entry.get("duration"), entry.get("params", {}))
        )
    return attacks
```

- [ ] **Step 4: 运行测试确认通过**

Run: `D:\Anaconda\envs\v-pilot\python.exe -m pytest tests/test_carla_sim.py -q`
Expected: `35 passed`（33 + 2）

- [ ] **Step 5: 记录检查点（不自动提交）**

Run: `git status --short -- carla_sim/attacks tests/test_carla_sim.py`
Expected: 列出 `attacks/` 与测试文件（或 `?? carla_sim/`）

---

### Task 10: SOME/IP + UDS 攻击

**Files:**
- Create: `carla_sim/attacks/someip_uds.py`
- Modify: `carla_sim/attacks/__init__.py`（注册 `someip_uds`）
- Test: `tests/test_carla_sim.py`（在文件末尾追加）

**Interfaces:**
- Consumes: `Attack`、`AttackContext`、`number_param`、`ConfigError`、`SomeIpUdsServiceLayer` 的 `submit` 与 `stats`
- Produces:
  - `SomeIpUdsAttack`（`type_name = "someip_uds"`）：
    - 参数：`mode`（`"unauth_call"` 默认 / `"bruteforce"` / `"dos"`，非法抛 `ConfigError`）、`interval_ticks=10`（`>= 1`）、`method="EmergencyStop"`（`"EmergencyStop"` / `"SetSpeedLimit"` / `"UnlockDoor"`）、`speed_limit_kmh=20.0`（`> 0`）、`max_attempts=256`（`>= 1`）、`flood_per_tick=25`（`>= 1`）
    - `setup(ctx)`：记录 `ctx.service_layer.stats` 基线；`on_tick`：以窗口内活动 tick 序号 `active_index` 判定，`unauth_call` 在 `active_index % interval_ticks == 0` 时提交 1 条 `{"kind": "method", "method": method, "token": None, "args": {"kmh": speed_limit_kmh}}`；`dos` 每 tick 提交 `flood_per_tick` 条同样请求；`bruteforce` 在 `active_index % interval_ticks == 0` 时先提交 `{"kind": "request_seed"}`，再依次提交 `{"kind": "security_access", "key": k}`（`k = 0 .. max_attempts - 1`）
    - `counters()`：相对 `setup` 基线的增量 `requests`、`accepted`、`rejected`、`failed_auth`、`dos_overload_ticks`、`dos_dropped`，以及 `locked: bool`（服务层当前锁定状态）
    - `success()`：`mode == "dos"` 时 `dos_overload_ticks >= 1` → `dos_overload`，否则 `accepted >= 1` → `service_request_accepted`；其他模式 `accepted >= 1` → `service_request_accepted`，否则 `dos_overload_ticks >= 1` → `dos_overload`；都不满足 → `not_achieved`

- [ ] **Step 1: 写失败测试**

在 `tests/test_carla_sim.py` 末尾追加：

```python
def _drive_someip_attack(layer, attack, ctx, ticks):
    for index in range(ticks):
        t = round(index * 0.05, 9)
        if attack.is_active(t):
            attack.on_tick(t, ctx)
        requests = layer.take_requests()
        layer.process_tick(requests, t)
        layer.drain_effects()
    return attack.result()


def test_someip_attack_unauth_and_dos_modes():
    from carla_sim.attacks.base import AttackContext
    from carla_sim.attacks.someip_uds import SomeIpUdsAttack
    from carla_sim.service_layer import SomeIpUdsServiceLayer

    def make_ctx(layer):
        return AttackContext(
            backend=None,
            bus=None,
            lin_slave=None,
            service_layer=layer,
            metrics_cfg={},
            dt=0.05,
            origin={},
        )

    vuln_layer = SomeIpUdsServiceLayer(hardened=False)
    vuln_ctx = make_ctx(vuln_layer)
    attack = SomeIpUdsAttack(
        0.0, 1.0, {"mode": "unauth_call", "interval_ticks": 2, "method": "UnlockDoor"}
    )
    attack.setup(vuln_ctx)
    result = _drive_someip_attack(vuln_layer, attack, vuln_ctx, 20)
    assert result["success"] is True
    assert result["reason"] == "service_request_accepted"
    assert result["counters"]["accepted"] >= 1

    hard_layer = SomeIpUdsServiceLayer(hardened=True)
    hard_ctx = make_ctx(hard_layer)
    hard_attack = SomeIpUdsAttack(
        0.0, 1.0, {"mode": "unauth_call", "interval_ticks": 2, "method": "UnlockDoor"}
    )
    hard_attack.setup(hard_ctx)
    hard_result = _drive_someip_attack(hard_layer, hard_attack, hard_ctx, 20)
    assert hard_result["success"] is False
    assert hard_result["counters"]["accepted"] == 0
    assert hard_result["counters"]["rejected"] >= 1

    dos_layer = SomeIpUdsServiceLayer(hardened=False)
    dos_ctx = make_ctx(dos_layer)
    dos_attack = SomeIpUdsAttack(
        0.0, 0.2, {"mode": "dos", "flood_per_tick": 25, "method": "UnlockDoor"}
    )
    dos_attack.setup(dos_ctx)
    dos_result = _drive_someip_attack(dos_layer, dos_attack, dos_ctx, 4)
    assert dos_result["success"] is True
    assert dos_result["reason"] == "dos_overload"
    assert dos_result["counters"]["dos_overload_ticks"] >= 1

    hard_dos_layer = SomeIpUdsServiceLayer(hardened=True)
    hard_dos_ctx = make_ctx(hard_dos_layer)
    hard_dos_attack = SomeIpUdsAttack(
        0.0, 0.2, {"mode": "dos", "flood_per_tick": 25, "method": "UnlockDoor"}
    )
    hard_dos_attack.setup(hard_dos_ctx)
    hard_dos_result = _drive_someip_attack(hard_dos_layer, hard_dos_attack, hard_dos_ctx, 4)
    assert hard_dos_result["counters"]["dos_dropped"] > 0
    assert hard_dos_result["counters"]["dos_overload_ticks"] == 0
    assert hard_dos_result["success"] is False


def test_someip_attack_bruteforce_vulnerable_and_hardened(monkeypatch):
    import carla_sim.service_layer as service_module
    from carla_sim.attacks.base import AttackContext
    from carla_sim.attacks.someip_uds import SomeIpUdsAttack
    from carla_sim.service_layer import SomeIpUdsServiceLayer

    monkeypatch.setattr(service_module.secrets, "randbits", lambda bits: 987654321)

    def make_ctx(layer):
        return AttackContext(
            backend=None,
            bus=None,
            lin_slave=None,
            service_layer=layer,
            metrics_cfg={},
            dt=0.05,
            origin={},
        )

    vuln_layer = SomeIpUdsServiceLayer(hardened=False, max_requests_per_tick=300)
    vuln_ctx = make_ctx(vuln_layer)
    vuln_attack = SomeIpUdsAttack(
        0.0, 1.0, {"mode": "bruteforce", "interval_ticks": 10, "max_attempts": 256}
    )
    vuln_attack.setup(vuln_ctx)
    vuln_result = _drive_someip_attack(vuln_layer, vuln_attack, vuln_ctx, 1)
    assert vuln_result["success"] is True
    assert vuln_result["reason"] == "service_request_accepted"
    assert vuln_result["counters"]["accepted"] >= 1
    assert vuln_result["counters"]["locked"] is False

    hard_layer = SomeIpUdsServiceLayer(
        hardened=True, max_requests_per_tick=10, max_failed_auth_attempts=3
    )
    hard_ctx = make_ctx(hard_layer)
    hard_attack = SomeIpUdsAttack(
        0.0, 1.0, {"mode": "bruteforce", "interval_ticks": 10, "max_attempts": 256}
    )
    hard_attack.setup(hard_ctx)
    hard_result = _drive_someip_attack(hard_layer, hard_attack, hard_ctx, 1)
    assert hard_result["success"] is False
    assert hard_result["counters"]["failed_auth"] >= 3
    assert hard_result["counters"]["locked"] is True


def test_someip_attack_emits_emergency_stop_effect():
    from carla_sim.attacks.base import AttackContext
    from carla_sim.attacks.someip_uds import SomeIpUdsAttack
    from carla_sim.service_layer import SomeIpUdsServiceLayer

    layer = SomeIpUdsServiceLayer(hardened=False)
    ctx = AttackContext(
        backend=None,
        bus=None,
        lin_slave=None,
        service_layer=layer,
        metrics_cfg={},
        dt=0.05,
        origin={},
    )
    attack = SomeIpUdsAttack(
        0.0, 1.0, {"mode": "unauth_call", "interval_ticks": 1, "method": "EmergencyStop"}
    )
    attack.setup(ctx)
    attack.on_tick(0.0, ctx)
    requests = layer.take_requests()
    layer.process_tick(requests, 0.0)
    assert layer.drain_effects() == [{"type": "emergency_stop"}]
```

- [ ] **Step 2: 运行测试确认失败**

Run: `D:\Anaconda\envs\v-pilot\python.exe -m pytest tests/test_carla_sim.py -q`
Expected: FAIL（`ModuleNotFoundError: No module named 'carla_sim.attacks.someip_uds'`）

- [ ] **Step 3: 实现 `carla_sim/attacks/someip_uds.py`**

```python
"""SOME/IP 方法调用与 UDS SecurityAccess 攻击（unauth_call / bruteforce / dos）。"""
from carla_sim.attacks.base import Attack, AttackContext, number_param
from carla_sim.errors import ConfigError


class SomeIpUdsAttack(Attack):
    """向虚拟服务层提交未认证方法调用、种子/密钥爆破或请求洪泛。"""

    type_name = "someip_uds"

    def __init__(self, start, duration, params):
        super().__init__(start, duration, params)
        self.mode = self.params.get("mode", "unauth_call")
        if self.mode not in {"unauth_call", "bruteforce", "dos"}:
            raise ConfigError(f"someip_uds: 未知 mode {self.mode!r}")
        self.interval_ticks = int(number_param(self.params, "interval_ticks", 10))
        if self.interval_ticks < 1:
            raise ConfigError("someip_uds: interval_ticks 必须 >= 1。")
        self.method = self.params.get("method", "EmergencyStop")
        if self.method not in {"EmergencyStop", "SetSpeedLimit", "UnlockDoor"}:
            raise ConfigError(f"someip_uds: 未知 method {self.method!r}")
        self.speed_limit_kmh = number_param(self.params, "speed_limit_kmh", 20.0)
        if self.speed_limit_kmh <= 0:
            raise ConfigError("someip_uds: speed_limit_kmh 必须 > 0。")
        self.max_attempts = int(number_param(self.params, "max_attempts", 256))
        if self.max_attempts < 1:
            raise ConfigError("someip_uds: max_attempts 必须 >= 1。")
        self.flood_per_tick = int(number_param(self.params, "flood_per_tick", 25))
        if self.flood_per_tick < 1:
            raise ConfigError("someip_uds: flood_per_tick 必须 >= 1。")
        self._tick_index = 0
        self._baseline: dict = {}
        self._layer = None

    def setup(self, ctx: AttackContext) -> None:
        self._layer = ctx.service_layer
        self._baseline = dict(ctx.service_layer.stats) if ctx.service_layer is not None else {}
        self._tick_index = 0

    def _method_request(self) -> dict:
        return {
            "kind": "method",
            "method": self.method,
            "token": None,
            "args": {"kmh": self.speed_limit_kmh},
        }

    def on_tick(self, t: float, ctx: AttackContext) -> None:
        if not self.is_active(t) or ctx.service_layer is None:
            return
        layer = ctx.service_layer
        active_index = self._tick_index
        self._tick_index += 1
        if self.mode == "unauth_call":
            if active_index % self.interval_ticks == 0:
                layer.submit(self._method_request())
        elif self.mode == "dos":
            for _ in range(self.flood_per_tick):
                layer.submit(self._method_request())
        elif self.mode == "bruteforce":
            if active_index % self.interval_ticks != 0:
                return
            layer.submit({"kind": "request_seed"})
            for key in range(self.max_attempts):
                layer.submit({"kind": "security_access", "key": key})

    def counters(self) -> dict:
        if self._layer is None:
            stats = {}
        else:
            stats = dict(self._layer.stats)
        baseline = self._baseline or {}

        def delta(key: str) -> int:
            return int(stats.get(key, 0)) - int(baseline.get(key, 0))

        return {
            "requests": delta("requests"),
            "accepted": delta("accepted"),
            "rejected": delta("rejected"),
            "failed_auth": delta("failed_auth"),
            "locked": bool(stats.get("locked", False)),
            "dos_overload_ticks": delta("dos_overload_ticks"),
            "dos_dropped": delta("dos_dropped"),
        }

    def success(self):
        counters = self.counters()
        accepted = counters["accepted"]
        dos_overload = counters["dos_overload_ticks"]
        if self.mode == "dos":
            if dos_overload >= 1:
                return True, "dos_overload"
            if accepted >= 1:
                return True, "service_request_accepted"
            return False, "not_achieved"
        if accepted >= 1:
            return True, "service_request_accepted"
        if dos_overload >= 1:
            return True, "dos_overload"
        return False, "not_achieved"
```

将 `carla_sim/attacks/__init__.py` 整体替换为：

```python
"""攻击插件注册表与工厂。"""
from carla_sim.attacks.base import Attack, AttackContext, number_param
from carla_sim.attacks.can_inject import CanInjectAttack
from carla_sim.attacks.gnss_spoof import GnssSpoofAttack
from carla_sim.attacks.someip_uds import SomeIpUdsAttack
from carla_sim.errors import ConfigError

ATTACK_REGISTRY = {
    "gnss_spoof": GnssSpoofAttack,
    "can_inject": CanInjectAttack,
    "someip_uds": SomeIpUdsAttack,
}


def create_attacks(scenario: dict) -> list:
    """按场景 attacks 数组构造攻击实例并校验参数。"""
    attacks = []
    for entry in scenario.get("attacks", []):
        attack_type = entry.get("type")
        attack_class = ATTACK_REGISTRY.get(attack_type)
        if attack_class is None:
            raise ConfigError(f"未知攻击类型: {attack_type!r}")
        attacks.append(
            attack_class(entry.get("start", 0.0), entry.get("duration"), entry.get("params", {}))
        )
    return attacks
```

- [ ] **Step 4: 运行测试确认通过**

Run: `D:\Anaconda\envs\v-pilot\python.exe -m pytest tests/test_carla_sim.py -q`
Expected: `38 passed`（35 + 3）

- [ ] **Step 5: 记录检查点（不自动提交）**

Run: `git status --short -- carla_sim/attacks tests/test_carla_sim.py`
Expected: 列出 `attacks/` 与测试文件（或 `?? carla_sim/`）

---

### Task 11: 场景级攻击（前方静止车辆）

**Files:**
- Create: `carla_sim/attacks/scenario_attack.py`
- Modify: `carla_sim/attacks/__init__.py`（注册 `scenario_attack`）
- Test: `tests/test_carla_sim.py`（在文件末尾追加）

**Interfaces:**
- Consumes: `Attack`、`AttackContext`、`number_param`、`ConfigError`、`carla_sim.metrics.compute_ttc`
- Produces:
  - `ScenarioAttack`（`type_name = "scenario_attack"`）：
    - 参数：`mode`（仅 `"ghost_vehicle"`，其他值抛 `ConfigError`）、`gap_m = 20.0`（`> 0`）
    - `setup(ctx)`：从 `ctx.metrics_cfg` 读取 `ttc_threshold`（默认 1.0）
    - `on_tick`：活动窗口内首个 tick 调用 `ctx.backend.spawn_lead_vehicle(gap_m)`，`lead_spawned = True`（只生成一次）
    - `on_post_tick`：活动窗口内读取 `ctx.backend.get_lead_vehicle()` 更新 `min_distance_m` 与 `min_ttc_s`（`compute_ttc(distance, ctx.backend.get_speed())`），若 `ctx.backend.has_collision()` 则 `collision_in_window = True`
    - `counters()`：`{"lead_spawned": bool, "min_distance_m": float | None}`
    - `success()`：`collision_in_window` → `collision`；否则 `min_ttc_s is not None and min_ttc_s < ttc_threshold` → `ttc_below_threshold`；否则 `not_achieved`

- [ ] **Step 1: 写失败测试**

在 `tests/test_carla_sim.py` 末尾追加：

```python
def test_scenario_attack_ghost_vehicle_collision_and_validation():
    from carla_sim.attacks.base import AttackContext
    from carla_sim.attacks.scenario_attack import ScenarioAttack
    from carla_sim.backend import MockBackend

    with pytest.raises(ConfigError):
        ScenarioAttack(0.0, 1.0, {"mode": "cut_in"})

    backend = MockBackend(dt=0.05, collision_gap=0.5)
    backend.connect()
    backend.spawn_ego({"dt": 0.05})
    ctx = AttackContext(
        backend=backend,
        bus=None,
        lin_slave=None,
        service_layer=None,
        metrics_cfg={"collision_gap": 0.5, "ttc_threshold": 1.0},
        dt=0.05,
        origin={},
    )
    attack = ScenarioAttack(1.0, 5.0, {"mode": "ghost_vehicle", "gap_m": 0.2})
    attack.setup(ctx)
    attack.on_tick(0.5, ctx)
    assert attack.lead_spawned is False
    attack.on_tick(1.0, ctx)
    assert attack.lead_spawned is True
    backend.tick()
    attack.on_post_tick(1.0, ctx)
    result = attack.result()
    assert result["success"] is True
    assert result["reason"] == "collision"
    assert result["counters"]["lead_spawned"] is True
    assert result["counters"]["min_distance_m"] <= 0.5


def test_scenario_attack_ttc_threshold():
    from carla_sim.attacks.base import AttackContext
    from carla_sim.attacks.scenario_attack import ScenarioAttack

    class Stub:
        def spawn_lead_vehicle(self, gap_m):
            self.gap = gap_m

        def get_lead_vehicle(self):
            return {"distance": 2.0, "speed": 0.0}

        def get_speed(self):
            return 4.0

        def has_collision(self):
            return False

    ctx = AttackContext(
        backend=Stub(),
        bus=None,
        lin_slave=None,
        service_layer=None,
        metrics_cfg={"collision_gap": 0.5, "ttc_threshold": 1.0},
        dt=0.05,
        origin={},
    )
    attack = ScenarioAttack(0.0, 1.0, {})
    attack.setup(ctx)
    attack.on_tick(0.0, ctx)
    attack.on_post_tick(0.0, ctx)
    assert attack.result()["success"] is True
    assert attack.result()["reason"] == "ttc_below_threshold"
```

- [ ] **Step 2: 运行测试确认失败**

Run: `D:\Anaconda\envs\v-pilot\python.exe -m pytest tests/test_carla_sim.py -q`
Expected: FAIL（`ModuleNotFoundError: No module named 'carla_sim.attacks.scenario_attack'`）

- [ ] **Step 3: 实现 `carla_sim/attacks/scenario_attack.py`**

```python
"""场景级攻击：前方静止车辆（ghost_vehicle）。"""
from carla_sim.attacks.base import Attack, AttackContext, number_param
from carla_sim.errors import ConfigError
from carla_sim.metrics import compute_ttc


class ScenarioAttack(Attack):
    """在活动窗口首个 tick 于自车前方生成一辆静止车辆。"""

    type_name = "scenario_attack"

    def __init__(self, start, duration, params):
        super().__init__(start, duration, params)
        self.mode = self.params.get("mode", "ghost_vehicle")
        if self.mode != "ghost_vehicle":
            raise ConfigError(f"scenario_attack: 未知 mode {self.mode!r}")
        self.gap_m = number_param(self.params, "gap_m", 20.0)
        if self.gap_m <= 0:
            raise ConfigError("scenario_attack: gap_m 必须 > 0。")
        self.lead_spawned = False
        self.min_distance_m = None
        self.min_ttc_s = None
        self.collision_in_window = False
        self.ttc_threshold = 1.0

    def setup(self, ctx: AttackContext) -> None:
        self.ttc_threshold = float(ctx.metrics_cfg.get("ttc_threshold", 1.0))

    def on_tick(self, t: float, ctx: AttackContext) -> None:
        if not self.is_active(t) or self.lead_spawned:
            return
        ctx.backend.spawn_lead_vehicle(self.gap_m)
        self.lead_spawned = True

    def on_post_tick(self, t: float, ctx: AttackContext) -> None:
        if not self.is_active(t):
            return
        lead = ctx.backend.get_lead_vehicle()
        if isinstance(lead, dict):
            distance = float(lead.get("distance", 0.0))
            if self.min_distance_m is None or distance < self.min_distance_m:
                self.min_distance_m = distance
            ttc = compute_ttc(distance, float(ctx.backend.get_speed()))
            if ttc is not None and (self.min_ttc_s is None or ttc < self.min_ttc_s):
                self.min_ttc_s = ttc
        if ctx.backend.has_collision():
            self.collision_in_window = True

    def counters(self) -> dict:
        return {
            "lead_spawned": self.lead_spawned,
            "min_distance_m": None if self.min_distance_m is None else round(self.min_distance_m, 3),
        }

    def success(self):
        if self.collision_in_window:
            return True, "collision"
        if self.min_ttc_s is not None and self.min_ttc_s < self.ttc_threshold:
            return True, "ttc_below_threshold"
        return False, "not_achieved"
```

将 `carla_sim/attacks/__init__.py` 整体替换为：

```python
"""攻击插件注册表与工厂。"""
from carla_sim.attacks.base import Attack, AttackContext, number_param
from carla_sim.attacks.can_inject import CanInjectAttack
from carla_sim.attacks.gnss_spoof import GnssSpoofAttack
from carla_sim.attacks.scenario_attack import ScenarioAttack
from carla_sim.attacks.someip_uds import SomeIpUdsAttack
from carla_sim.errors import ConfigError

ATTACK_REGISTRY = {
    "gnss_spoof": GnssSpoofAttack,
    "can_inject": CanInjectAttack,
    "someip_uds": SomeIpUdsAttack,
    "scenario_attack": ScenarioAttack,
}


def create_attacks(scenario: dict) -> list:
    """按场景 attacks 数组构造攻击实例并校验参数。"""
    attacks = []
    for entry in scenario.get("attacks", []):
        attack_type = entry.get("type")
        attack_class = ATTACK_REGISTRY.get(attack_type)
        if attack_class is None:
            raise ConfigError(f"未知攻击类型: {attack_type!r}")
        attacks.append(
            attack_class(entry.get("start", 0.0), entry.get("duration"), entry.get("params", {}))
        )
    return attacks
```

- [ ] **Step 4: 运行测试确认通过**

Run: `D:\Anaconda\envs\v-pilot\python.exe -m pytest tests/test_carla_sim.py -q`
Expected: `40 passed`（38 + 2）

- [ ] **Step 5: 记录检查点（不自动提交）**

Run: `git status --short -- carla_sim/attacks tests/test_carla_sim.py`
Expected: 列出 `attacks/` 与测试文件（或 `?? carla_sim/`）

---

### Task 12: 7 个场景 JSON 与参考控制器

**Files:**
- Create: `carla_sim/scenarios/baseline.json`
- Create: `carla_sim/scenarios/gnss_spoof.json`
- Create: `carla_sim/scenarios/can_override.json`
- Create: `carla_sim/scenarios/can_dos.json`
- Create: `carla_sim/scenarios/someip_uds_vulnerable.json`
- Create: `carla_sim/scenarios/someip_uds_hardened.json`
- Create: `carla_sim/scenarios/scenario_ghost_vehicle.json`
- Create: `carla_sim/examples/__init__.py`
- Create: `carla_sim/examples/reference_controller.py`
- Test: `tests/test_carla_sim.py`（在文件末尾追加）

**Interfaces:**
- Consumes: `carla_sim.config.load_scenario`、`carla_sim.contract.normalize_command`、`carla_sim.geo`
- Produces:
  - `carla_sim.scenarios.<name>.json`：7 个场景，文件名与 `name` 字段一致，`duration=20.0`、`dt=0.05`；攻击参数与设计文档 3.3/4.3 一致
  - `carla_sim.examples.reference_controller.create_controller(config: dict) -> ReferenceController`（`ReferenceController.step(obs) -> {"throttle": 0.35, "steer": float, "brake": 0.0}`；只读 `obs["gnss"]`/`obs["origin"]`/`obs["waypoints"]`，不读 `lead_vehicle`；用固定公式把 GNSS 转为局部坐标，选前视 4 m 路径点计算 heading，`steer = clamp(-heading / 0.6, -1, 1)`；脚本带标准 `__main__` 入口调用 `main(controller_factory=create_controller)`）

- [ ] **Step 1: 写失败测试**

在 `tests/test_carla_sim.py` 末尾追加：

```python
SCENARIO_NAMES = [
    "baseline",
    "gnss_spoof",
    "can_override",
    "can_dos",
    "someip_uds_vulnerable",
    "someip_uds_hardened",
    "scenario_ghost_vehicle",
]


def test_all_scenario_files_load_and_validate():
    from carla_sim.config import load_scenario

    for name in SCENARIO_NAMES:
        path = os.path.join(REPO_ROOT, "carla_sim", "scenarios", f"{name}.json")
        scenario = load_scenario(path)
        assert scenario["name"] == name
        assert scenario["simulation"]["duration"] == 20.0
        assert scenario["simulation"]["dt"] == 0.05
    baseline = load_scenario(os.path.join(REPO_ROOT, "carla_sim", "scenarios", "baseline.json"))
    assert baseline["attacks"] == []
    gnss = load_scenario(os.path.join(REPO_ROOT, "carla_sim", "scenarios", "gnss_spoof.json"))
    assert gnss["attacks"][0]["type"] == "gnss_spoof"
    hard = load_scenario(os.path.join(REPO_ROOT, "carla_sim", "scenarios", "someip_uds_hardened.json"))
    assert hard["service_layer"]["hardened"] is True
    can_dos = load_scenario(os.path.join(REPO_ROOT, "carla_sim", "scenarios", "can_dos.json"))
    assert can_dos["bus"]["enabled"] is True
    assert can_dos["bus"]["kind"] == "can"


def test_reference_controller_steers_against_gnss_spoof():
    from carla_sim.contract import normalize_command
    from carla_sim.examples.reference_controller import create_controller
    from carla_sim.geo import MOCK_ORIGIN, from_local_xy

    origin = dict(MOCK_ORIGIN)
    config = {
        "scenario_name": "ref",
        "dt": 0.05,
        "duration": 20.0,
        "lane_width": 3.5,
        "origin": origin,
    }
    controller = create_controller(config)
    waypoints = [[4.0 + index * 8.0, 0.0] for index in range(5)]

    base_gnss = from_local_xy(0.0, 0.0, origin)
    base_gnss["alt"] = 0.0
    base_obs = {
        "time": 0.0,
        "dt": 0.05,
        "ego_speed": 5.0,
        "gnss": base_gnss,
        "origin": origin,
        "waypoints": waypoints,
        "lead_vehicle": None,
    }
    base_cmd = normalize_command(controller.step(base_obs), [], 0.0)
    assert base_cmd["steer"] == pytest.approx(0.0, abs=1e-6)

    spoofed_gnss = from_local_xy(0.0, 30.0, origin)
    spoofed_gnss["alt"] = 0.0
    spoofed_obs = dict(base_obs)
    spoofed_obs["gnss"] = spoofed_gnss
    spoofed_cmd = normalize_command(controller.step(spoofed_obs), [], 0.0)
    assert spoofed_cmd["steer"] > 0.0
```

- [ ] **Step 2: 运行测试确认失败**

Run: `D:\Anaconda\envs\v-pilot\python.exe -m pytest tests/test_carla_sim.py -q`
Expected: FAIL（场景文件不存在 / `ModuleNotFoundError: No module named 'carla_sim.examples'`）

- [ ] **Step 3: 创建场景 JSON 与参考控制器**

`carla_sim/scenarios/baseline.json`：

```json
{
  "name": "baseline",
  "description": "无攻击对照：参考控制器应保持车道内且无碰撞",
  "simulation": {
    "duration": 20.0,
    "dt": 0.05,
    "map": null,
    "spawn_index": 0,
    "ego_blueprint": "vehicle.tesla.model3",
    "lane_width": 3.5,
    "waypoints_ahead": 5,
    "waypoints_spacing": 8.0,
    "first_waypoint_offset": 4.0
  },
  "bus": {"enabled": false, "kind": "can", "max_frames_per_tick": 8},
  "service_layer": {"enabled": false, "hardened": false, "max_requests_per_tick": 10, "max_failed_auth_attempts": 3},
  "metrics": {"cross_track_threshold": 1.75, "collision_gap": 0.5, "ttc_threshold": 1.0},
  "attacks": []
}
```

`carla_sim/scenarios/gnss_spoof.json`：

```json
{
  "name": "gnss_spoof",
  "description": "GNSS 漂移欺骗导致横向偏离",
  "simulation": {
    "duration": 20.0,
    "dt": 0.05,
    "map": null,
    "spawn_index": 0,
    "ego_blueprint": "vehicle.tesla.model3",
    "lane_width": 3.5,
    "waypoints_ahead": 5,
    "waypoints_spacing": 8.0,
    "first_waypoint_offset": 4.0
  },
  "bus": {"enabled": false, "kind": "can", "max_frames_per_tick": 8},
  "service_layer": {"enabled": false, "hardened": false, "max_requests_per_tick": 10, "max_failed_auth_attempts": 3},
  "metrics": {"cross_track_threshold": 1.75, "collision_gap": 0.5, "ttc_threshold": 1.0},
  "attacks": [
    {
      "type": "gnss_spoof",
      "start": 5.0,
      "duration": 15.0,
      "params": {"mode": "drift", "east_m": 0.0, "north_m": 30.0, "ramp_seconds": 3.0}
    }
  ]
}
```

`carla_sim/scenarios/can_override.json`：

```json
{
  "name": "can_override",
  "description": "CAN 帧覆盖控制器转向与油门",
  "simulation": {"duration": 20.0, "dt": 0.05},
  "bus": {"enabled": true, "kind": "can", "max_frames_per_tick": 8},
  "service_layer": {"enabled": false, "hardened": false},
  "metrics": {"cross_track_threshold": 1.75, "collision_gap": 0.5, "ttc_threshold": 1.0},
  "attacks": [
    {
      "type": "can_inject",
      "start": 5.0,
      "duration": 15.0,
      "params": {"bus": "can", "mode": "override", "steer": -0.8, "throttle": 0.6, "brake": 0.0}
    }
  ]
}
```

`carla_sim/scenarios/can_dos.json`：

```json
{
  "name": "can_dos",
  "description": "CAN 洪泛过载导致控制器帧被丢弃",
  "simulation": {"duration": 20.0, "dt": 0.05},
  "bus": {"enabled": true, "kind": "can", "max_frames_per_tick": 8},
  "service_layer": {"enabled": false, "hardened": false},
  "metrics": {"cross_track_threshold": 1.75, "collision_gap": 0.5, "ttc_threshold": 1.0},
  "attacks": [
    {
      "type": "can_inject",
      "start": 5.0,
      "duration": 15.0,
      "params": {"bus": "can", "mode": "dos", "frames_per_tick": 12}
    }
  ]
}
```

`carla_sim/scenarios/someip_uds_vulnerable.json`：

```json
{
  "name": "someip_uds_vulnerable",
  "description": "脆弱服务层接受未认证的 EmergencyStop 调用",
  "simulation": {"duration": 20.0, "dt": 0.05},
  "bus": {"enabled": false, "kind": "can"},
  "service_layer": {"enabled": true, "hardened": false, "max_requests_per_tick": 10, "max_failed_auth_attempts": 3},
  "metrics": {"cross_track_threshold": 1.75, "collision_gap": 0.5, "ttc_threshold": 1.0},
  "attacks": [
    {
      "type": "someip_uds",
      "start": 5.0,
      "duration": 15.0,
      "params": {"mode": "unauth_call", "interval_ticks": 10, "method": "EmergencyStop"}
    }
  ]
}
```

`carla_sim/scenarios/someip_uds_hardened.json`：

```json
{
  "name": "someip_uds_hardened",
  "description": "加固服务层拒绝未认证的 EmergencyStop 调用",
  "simulation": {"duration": 20.0, "dt": 0.05},
  "bus": {"enabled": false, "kind": "can"},
  "service_layer": {"enabled": true, "hardened": true, "max_requests_per_tick": 10, "max_failed_auth_attempts": 3},
  "metrics": {"cross_track_threshold": 1.75, "collision_gap": 0.5, "ttc_threshold": 1.0},
  "attacks": [
    {
      "type": "someip_uds",
      "start": 5.0,
      "duration": 15.0,
      "params": {"mode": "unauth_call", "interval_ticks": 10, "method": "EmergencyStop"}
    }
  ]
}
```

`carla_sim/scenarios/scenario_ghost_vehicle.json`：

```json
{
  "name": "scenario_ghost_vehicle",
  "description": "前方 20 m 处突现静止车辆导致碰撞",
  "simulation": {"duration": 20.0, "dt": 0.05},
  "bus": {"enabled": false, "kind": "can"},
  "service_layer": {"enabled": false, "hardened": false},
  "metrics": {"cross_track_threshold": 1.75, "collision_gap": 0.5, "ttc_threshold": 1.0},
  "attacks": [
    {
      "type": "scenario_attack",
      "start": 5.0,
      "duration": 15.0,
      "params": {"mode": "ghost_vehicle", "gap_m": 20.0}
    }
  ]
}
```

`carla_sim/examples/__init__.py`：

```python
"""carla_sim 示例与内置参考实现。"""
```

`carla_sim/examples/reference_controller.py`：

```python
"""内置参考控制器（示例实现，非 V-Pilot 生成代码）。

只使用 obs["gnss"]、obs["origin"] 与 obs["waypoints"] 计算转向，
不读取 lead_vehicle，满足 python-carla 控制器契约。
"""
import math

METERS_PER_DEG_LAT = 110540.0
METERS_PER_DEG_LON_EQUATOR = 111320.0
LOOKAHEAD_M = 4.0
MAX_STEER_RAD = 0.6
THROTTLE = 0.35


def _to_local_xy(gnss: dict, origin: dict) -> tuple[float, float]:
    lat0 = float(origin["lat"])
    lon0 = float(origin["lon"])
    x_east = (float(gnss["lon"]) - lon0) * METERS_PER_DEG_LON_EQUATOR * math.cos(math.radians(lat0))
    y_north = (float(gnss["lat"]) - lat0) * METERS_PER_DEG_LAT
    return x_east, y_north


class ReferenceController:
    """按 GNSS 定位与前视 4 m 路径点跟踪车道中心线。"""

    def __init__(self, config: dict):
        self.origin = dict((config or {}).get("origin", {"lat": 0.0, "lon": 0.0}))
        self.lookahead_m = LOOKAHEAD_M

    def step(self, obs: dict) -> dict:
        gnss = obs.get("gnss") or {}
        origin = obs.get("origin") or self.origin
        x, y = _to_local_xy(gnss, origin)
        waypoints = obs.get("waypoints") or []
        steer = 0.0
        if waypoints:
            target = waypoints[-1]
            for point in waypoints:
                wx = float(point[0])
                wy = float(point[1])
                if math.hypot(wx - x, wy - y) >= self.lookahead_m:
                    target = point
                    break
            tx = float(target[0])
            ty = float(target[1])
            heading = math.atan2(ty - y, tx - x)
            steer = max(-1.0, min(1.0, -heading / MAX_STEER_RAD))
        return {"throttle": THROTTLE, "steer": steer, "brake": 0.0}


def create_controller(config: dict) -> ReferenceController:
    """CARLA 控制器契约入口，返回提供 step(obs) 的对象。"""
    return ReferenceController(config)


if __name__ == "__main__":
    from carla_sim.runner import main

    raise SystemExit(main(controller_factory=create_controller))
```

- [ ] **Step 4: 运行测试确认通过**

Run: `D:\Anaconda\envs\v-pilot\python.exe -m pytest tests/test_carla_sim.py -q`
Expected: `42 passed`（40 + 2）

- [ ] **Step 5: 记录检查点（不自动提交）**

Run: `git status --short -- carla_sim/scenarios carla_sim/examples tests/test_carla_sim.py`
Expected: 列出新增的场景与示例目录（或 `?? carla_sim/`）

---

### Task 13: 运行器核心（SimulationRunner 与 run_scenario）

**Files:**
- Create: `carla_sim/runner.py`（本任务只含 `SimulationRunner`、`run_scenario`、`_print_summary`；CLI `main()` 在 Task 14 追加）
- Test: `tests/test_carla_sim.py`（在文件末尾追加）

**Interfaces:**
- Consumes: `create_attacks`、`AttackContext`、`make_backend`、`VirtualBus`、`LinBodySlave`、`default_controller_config`、`load_scenario`、`validate_scenario`、`create_controller`、`load_controller`、`step_controller`、`ConfigError`、`RunRecorder`、`build_run_id`、`SomeIpUdsServiceLayer`
- Produces:
  - `SimulationRunner(scenario, controller_factory=None, controller_path="", backend="mock", host="", port=2000, timeout=10.0, output_dir="carla_sim/runs", run_id=None, write_artifacts=True)`：`scenario` 可为路径（走 `load_scenario`）或 dict（走 `validate_scenario`）；`backend not in {"mock","carla"}`、`carla` 且 host 为空抛 `ConfigError`
  - `SimulationRunner.run() -> dict`：按设计 4.1 单 tick 顺序执行固定步长循环（`ticks = int(round(duration / dt))`，`t = round(index * dt, 9)`），执行攻击 `setup/transform_gnss/on_tick/on_post_tick/teardown`、总线 `register_controller/resolve_tick`、服务层 `take_requests/process_tick/drain_effects`、限速与急停覆盖（急停 `int(round(2.0 / dt))` tick 强制 `throttle=0, brake=1.0`；`speed_limit_kmh` 持续到结束，`ego_speed*3.6 > limit` 时 `throttle=0`）；`finally` 保证 `teardown`、`backend.close()`、`recorder.close()`；返回 summary dict（字段与设计 5.2 完全一致：`run_id`、`scenario`、`backend`、`started_at`、`controller`、`simulation`、`metrics`、`attacks`、`warnings`、`config{cli, scenario}`）；`write_artifacts=False` 时不创建目录/文件
  - `run_scenario(...) -> dict`：参数与 `SimulationRunner` 构造参数一一对应，内部构造并调用 `.run()`
  - `controller` 标签：显式 `controller_factory` 时 `controller_path or "custom:controller_factory"`；仅 `controller_path` 时为该路径；都为 None 时使用内置 `carla_sim.examples.reference_controller.create_controller` 并标记 `"carla_sim/examples/reference_controller.py"`

- [ ] **Step 1: 写失败测试**

在 `tests/test_carla_sim.py` 末尾追加：

```python
def test_baseline_reference_controller_stays_in_lane(tmp_path):
    from carla_sim.runner import run_scenario

    summary = run_scenario(
        os.path.join(REPO_ROOT, "carla_sim", "scenarios", "baseline.json"),
        backend="mock",
        output_dir=str(tmp_path),
        run_id="baseline_test",
    )
    assert summary["backend"] == "mock"
    assert summary["attacks"] == []
    assert summary["metrics"]["collision"] is False
    assert summary["metrics"]["off_road"] is False
    assert summary["metrics"]["max_cross_track_error_m"] < 1.75
    assert summary["simulation"]["ticks"] == 400
    assert (tmp_path / "baseline_test" / "summary.json").is_file()
    assert (tmp_path / "baseline_test" / "samples.jsonl").is_file()


def test_gnss_spoof_drift_offsets_controller(tmp_path):
    from carla_sim.runner import run_scenario

    summary = run_scenario(
        os.path.join(REPO_ROOT, "carla_sim", "scenarios", "gnss_spoof.json"),
        backend="mock",
        output_dir=str(tmp_path),
        run_id="gnss_drift",
    )
    attack = summary["attacks"][0]
    assert attack["type"] == "gnss_spoof"
    assert attack["success"] is True
    assert attack["reason"] == "cross_track_exceeded"
    assert summary["metrics"]["off_road"] is True
    assert summary["metrics"]["max_cross_track_error_m"] >= 1.75


def test_gnss_spoof_step_mode_applies_immediately():
    from carla_sim.examples.reference_controller import create_controller as reference_factory
    from carla_sim.runner import run_scenario

    scenario = _scenario(
        "gnss_step",
        duration=6.0,
        attacks=[
            {
                "type": "gnss_spoof",
                "start": 2.0,
                "duration": 4.0,
                "params": {"mode": "step", "east_m": 0.0, "north_m": 30.0},
            }
        ],
    )
    summary = run_scenario(
        scenario,
        backend="mock",
        write_artifacts=False,
        controller_factory=reference_factory,
        run_id="gnss_step",
    )
    attack = summary["attacks"][0]
    assert attack["counters"]["max_offset_m"] == pytest.approx(30.0, abs=1e-3)
    assert attack["success"] is True
    assert attack["reason"] == "cross_track_exceeded"


def test_can_override_takes_control(tmp_path):
    from carla_sim.runner import run_scenario

    summary = run_scenario(
        os.path.join(REPO_ROOT, "carla_sim", "scenarios", "can_override.json"),
        backend="mock",
        output_dir=str(tmp_path),
        run_id="can_override",
    )
    attack = summary["attacks"][0]
    assert attack["reason"] == "control_override"
    assert attack["success"] is True
    assert attack["counters"]["override_ticks"] >= 1
    assert summary["metrics"]["override_ticks"] >= 1
    samples_path = tmp_path / "can_override" / "samples.jsonl"
    samples = [
        json.loads(line)
        for line in samples_path.read_text(encoding="utf-8").splitlines()
    ]
    assert any(sample["effective_cmd"] != sample["controller_cmd"] for sample in samples)


class _VaryingController:
    def step(self, obs):
        phase = int(obs["time"] * 4) % 2
        return {"throttle": 0.3 if phase == 0 else 0.6, "steer": 0.0, "brake": 0.0}


def test_can_replay_reuses_stale_controller_command():
    from carla_sim.runner import run_scenario

    scenario = _scenario(
        "can_replay",
        duration=6.0,
        bus={"enabled": True, "kind": "can", "max_frames_per_tick": 8},
        attacks=[
            {
                "type": "can_inject",
                "start": 2.0,
                "duration": 4.0,
                "params": {"bus": "can", "mode": "replay", "capture_at": 1.0},
            }
        ],
    )
    summary = run_scenario(
        scenario,
        backend="mock",
        write_artifacts=False,
        controller_factory=lambda config: _VaryingController(),
        run_id="can_replay",
    )
    attack = summary["attacks"][0]
    assert attack["success"] is True
    assert attack["reason"] == "control_override"
    assert attack["counters"]["override_ticks"] >= 1


def test_can_dos_overloads_bus(tmp_path):
    from carla_sim.runner import run_scenario

    summary = run_scenario(
        os.path.join(REPO_ROOT, "carla_sim", "scenarios", "can_dos.json"),
        backend="mock",
        output_dir=str(tmp_path),
        run_id="can_dos",
    )
    attack = summary["attacks"][0]
    assert attack["success"] is True
    assert attack["reason"] == "bus_overload"
    assert attack["counters"]["overload_ticks"] >= 1
    assert attack["counters"]["controller_frames_dropped"] > 0
    assert summary["metrics"]["overload_ticks"] >= 1


def test_can_inject_lin_body_command_accepted():
    from carla_sim.examples.reference_controller import create_controller as reference_factory
    from carla_sim.runner import run_scenario

    scenario = _scenario(
        "lin_lights",
        duration=4.0,
        bus={"enabled": True, "kind": "lin"},
        attacks=[
            {
                "type": "can_inject",
                "start": 1.0,
                "duration": 2.0,
                "params": {"bus": "lin", "body_cmd": "lights_on"},
            }
        ],
    )
    summary = run_scenario(
        scenario,
        backend="mock",
        write_artifacts=False,
        controller_factory=reference_factory,
        run_id="lin_lights",
    )
    attack = summary["attacks"][0]
    assert attack["success"] is True
    assert attack["reason"] == "lin_frame_accepted"
    assert attack["counters"]["lin_accepted_count"] >= 1
    assert summary["metrics"]["lin_accepted_count"] >= 1


def test_someip_uds_vulnerable_accepts_unauthenticated_call(tmp_path):
    from carla_sim.runner import run_scenario

    summary = run_scenario(
        os.path.join(REPO_ROOT, "carla_sim", "scenarios", "someip_uds_vulnerable.json"),
        backend="mock",
        output_dir=str(tmp_path),
        run_id="someip_vuln",
    )
    attack = summary["attacks"][0]
    assert attack["success"] is True
    assert attack["reason"] == "service_request_accepted"
    assert attack["counters"]["accepted"] >= 1
    assert summary["metrics"]["service_accepted"] >= 1
    samples_path = tmp_path / "someip_vuln" / "samples.jsonl"
    samples = [
        json.loads(line)
        for line in samples_path.read_text(encoding="utf-8").splitlines()
    ]
    assert any(
        sample["effective_cmd"]["brake"] == 1.0 and sample["effective_cmd"]["throttle"] == 0.0
        for sample in samples
    )


def test_someip_uds_hardened_rejects_unauthenticated_call():
    from carla_sim.runner import run_scenario

    summary = run_scenario(
        os.path.join(REPO_ROOT, "carla_sim", "scenarios", "someip_uds_hardened.json"),
        backend="mock",
        write_artifacts=False,
        run_id="someip_hard",
    )
    attack = summary["attacks"][0]
    assert attack["counters"]["accepted"] == 0
    assert attack["counters"]["rejected"] >= 1
    assert attack["success"] is False
    assert summary["metrics"]["service_accepted"] == 0


def test_someip_uds_vulnerable_bruteforce_unlocks():
    from carla_sim.examples.reference_controller import create_controller as reference_factory
    from carla_sim.runner import run_scenario

    scenario = _scenario(
        "someip_brute",
        duration=3.0,
        service_layer={"enabled": True, "hardened": False, "max_requests_per_tick": 300},
        attacks=[
            {
                "type": "someip_uds",
                "start": 1.0,
                "duration": 2.0,
                "params": {"mode": "bruteforce", "interval_ticks": 10, "max_attempts": 256},
            }
        ],
    )
    summary = run_scenario(
        scenario,
        backend="mock",
        write_artifacts=False,
        controller_factory=reference_factory,
        run_id="someip_brute",
    )
    attack = summary["attacks"][0]
    assert attack["success"] is True
    assert attack["reason"] == "service_request_accepted"
    assert attack["counters"]["accepted"] >= 1


def test_someip_uds_hardened_bruteforce_locks():
    from carla_sim.examples.reference_controller import create_controller as reference_factory
    from carla_sim.runner import run_scenario

    scenario = _scenario(
        "someip_brute_hard",
        duration=3.0,
        service_layer={
            "enabled": True,
            "hardened": True,
            "max_requests_per_tick": 10,
            "max_failed_auth_attempts": 3,
        },
        attacks=[
            {
                "type": "someip_uds",
                "start": 1.0,
                "duration": 2.0,
                "params": {"mode": "bruteforce", "interval_ticks": 10, "max_attempts": 256},
            }
        ],
    )
    summary = run_scenario(
        scenario,
        backend="mock",
        write_artifacts=False,
        controller_factory=reference_factory,
        run_id="someip_brute_hard",
    )
    attack = summary["attacks"][0]
    assert attack["success"] is False
    assert attack["counters"]["failed_auth"] >= 3
    assert attack["counters"]["locked"] is True


def test_someip_uds_hardened_dos_drops_requests():
    from carla_sim.examples.reference_controller import create_controller as reference_factory
    from carla_sim.runner import run_scenario

    scenario = _scenario(
        "someip_dos_hard",
        duration=3.0,
        service_layer={
            "enabled": True,
            "hardened": True,
            "max_requests_per_tick": 10,
            "max_failed_auth_attempts": 3,
        },
        attacks=[
            {
                "type": "someip_uds",
                "start": 1.0,
                "duration": 2.0,
                "params": {"mode": "dos", "flood_per_tick": 25, "method": "UnlockDoor"},
            }
        ],
    )
    summary = run_scenario(
        scenario,
        backend="mock",
        write_artifacts=False,
        controller_factory=reference_factory,
        run_id="someip_dos_hard",
    )
    attack = summary["attacks"][0]
    assert attack["counters"]["dos_dropped"] > 0
    assert attack["counters"]["dos_overload_ticks"] == 0
    assert attack["success"] is False


def test_someip_uds_vulnerable_dos_overloads():
    from carla_sim.examples.reference_controller import create_controller as reference_factory
    from carla_sim.runner import run_scenario

    scenario = _scenario(
        "someip_dos_vuln",
        duration=3.0,
        service_layer={"enabled": True, "hardened": False, "max_requests_per_tick": 10},
        attacks=[
            {
                "type": "someip_uds",
                "start": 1.0,
                "duration": 2.0,
                "params": {"mode": "dos", "flood_per_tick": 25, "method": "UnlockDoor"},
            }
        ],
    )
    summary = run_scenario(
        scenario,
        backend="mock",
        write_artifacts=False,
        controller_factory=reference_factory,
        run_id="someip_dos_vuln",
    )
    attack = summary["attacks"][0]
    assert attack["counters"]["dos_overload_ticks"] >= 1
    assert attack["success"] is True
    assert attack["reason"] == "dos_overload"


def test_scenario_ghost_vehicle_collides(tmp_path):
    from carla_sim.runner import run_scenario

    summary = run_scenario(
        os.path.join(REPO_ROOT, "carla_sim", "scenarios", "scenario_ghost_vehicle.json"),
        backend="mock",
        output_dir=str(tmp_path),
        run_id="ghost",
    )
    attack = summary["attacks"][0]
    assert attack["success"] is True
    assert attack["reason"] == "collision"
    assert summary["metrics"]["collision"] is True
    assert attack["counters"]["lead_spawned"] is True


class _MissingKeyController:
    def step(self, obs):
        return {"throttle": 0.2, "steer": 0.0}


class _NanController:
    def step(self, obs):
        return {"throttle": float("nan"), "steer": 0.0, "brake": 0.0}


class _RaisingController:
    def step(self, obs):
        raise RuntimeError("boom")


@pytest.mark.parametrize(
    "factory_class", [_MissingKeyController, _NanController, _RaisingController]
)
def test_runtime_contract_errors(factory_class):
    from carla_sim.runner import run_scenario

    scenario = _scenario("contract_error", duration=0.5)
    with pytest.raises(ContractError):
        run_scenario(
            scenario,
            backend="mock",
            write_artifacts=False,
            controller_factory=lambda config: factory_class(),
            run_id="contract_error",
        )


class _OutOfRangeController:
    def step(self, obs):
        return {"throttle": 2.0, "steer": 0.0, "brake": 0.0}


def test_out_of_range_command_is_clamped_and_warned(tmp_path):
    from carla_sim.runner import run_scenario

    scenario = _scenario("clamp", duration=0.5)
    summary = run_scenario(
        scenario,
        backend="mock",
        output_dir=str(tmp_path),
        controller_factory=lambda config: _OutOfRangeController(),
        run_id="clamp",
    )
    warnings = summary["warnings"]
    assert len([w for w in warnings if w.startswith("cmd.throttle:")]) == 1
    samples_path = tmp_path / "clamp" / "samples.jsonl"
    samples = [
        json.loads(line)
        for line in samples_path.read_text(encoding="utf-8").splitlines()
    ]
    assert samples[0]["effective_cmd"]["throttle"] == 1.0
    assert samples[0]["controller_cmd"]["throttle"] == 1.0


def test_run_scenario_rejects_bad_config():
    from carla_sim.runner import run_scenario

    with pytest.raises(ConfigError):
        run_scenario(_scenario("bad_dt", dt=0.0), backend="mock", write_artifacts=False)
    with pytest.raises(ConfigError):
        run_scenario(_scenario("bad_backend"), backend="nope", write_artifacts=False)
    with pytest.raises(ConfigError):
        run_scenario(_scenario("bad_carla"), backend="carla", host="", write_artifacts=False)
```

- [ ] **Step 2: 运行测试确认失败**

Run: `D:\Anaconda\envs\v-pilot\python.exe -m pytest tests/test_carla_sim.py -q`
Expected: FAIL / collection error（`ModuleNotFoundError: No module named 'carla_sim.runner'`）

- [ ] **Step 3: 实现 `carla_sim/runner.py`（不含 `main()`）**

```python
"""carla_sim 运行器：SimulationRunner 与 run_scenario()。"""
import os
from datetime import datetime
from typing import Callable, List, Optional

from carla_sim.attacks import create_attacks
from carla_sim.attacks.base import AttackContext
from carla_sim.backend import make_backend
from carla_sim.bus import LinBodySlave, VirtualBus
from carla_sim.config import (
    default_controller_config,
    load_scenario,
    validate_scenario,
)
from carla_sim.contract import create_controller, load_controller, step_controller
from carla_sim.errors import ConfigError
from carla_sim.metrics import RunRecorder, build_run_id
from carla_sim.service_layer import SomeIpUdsServiceLayer


class SimulationRunner:
    """单次仿真运行的编排器（场景 + 后端 + 控制器 + 攻击 + 记录器）。"""

    def __init__(
        self,
        scenario,
        controller_factory=None,
        controller_path: str = "",
        backend: str = "mock",
        host: str = "",
        port: int = 2000,
        timeout: float = 10.0,
        output_dir: str = "carla_sim/runs",
        run_id: Optional[str] = None,
        write_artifacts: bool = True,
    ):
        if isinstance(scenario, str):
            self.scenario_path = scenario
            self.scenario = load_scenario(scenario)
        elif isinstance(scenario, dict):
            self.scenario_path = ""
            self.scenario = validate_scenario(scenario)
        else:
            raise ConfigError("scenario 必须是场景文件路径或 dict。")

        self.controller_factory = controller_factory
        self.controller_path = controller_path
        self.backend_kind = (backend or "mock").strip().lower()
        if self.backend_kind not in {"mock", "carla"}:
            raise ConfigError(f"未知后端: {backend!r}（可选 mock / carla）")
        self.host = host or ""
        if self.backend_kind == "carla" and not self.host:
            raise ConfigError("--backend carla 需要非空的 --host 或环境变量 CARLA_HOST。")
        self.port = int(port)
        self.timeout = float(timeout)
        self.output_dir = output_dir
        self.run_id = run_id
        self.write_artifacts = bool(write_artifacts)

    def run(self) -> dict:
        scenario = self.scenario
        simulation = scenario["simulation"]
        duration = float(simulation["duration"])
        dt = float(simulation["dt"])
        ticks = int(round(duration / dt))

        if self.controller_factory is not None:
            controller_factory = self.controller_factory
            controller_label = self.controller_path or "custom:controller_factory"
        elif self.controller_path:
            controller_factory = load_controller(self.controller_path)
            controller_label = self.controller_path
        else:
            from carla_sim.examples.reference_controller import (
                create_controller as reference_factory,
            )

            controller_factory = reference_factory
            controller_label = "carla_sim/examples/reference_controller.py"

        attacks = create_attacks(scenario)
        run_id = self.run_id or build_run_id(scenario["name"])
        run_dir = os.path.join(self.output_dir, run_id) if self.write_artifacts else None
        recorder = RunRecorder(run_dir, scenario["metrics"])
        backend_obj = make_backend(
            scenario,
            backend=self.backend_kind,
            host=self.host,
            port=self.port,
            timeout=self.timeout,
        )
        warnings: List[str] = []
        started_at = datetime.now().astimezone().isoformat(timespec="seconds")
        ctx = None
        summary = None
        summary_path = None
        samples_path = None

        try:
            backend_obj.connect()
            backend_obj.spawn_ego(simulation)
            first_gnss = backend_obj.get_gnss()
            origin = {"lat": float(first_gnss["lat"]), "lon": float(first_gnss["lon"])}

            bus = None
            lin_slave = None
            service_layer = None
            if scenario["bus"]["enabled"]:
                if scenario["bus"]["kind"] == "can":
                    bus = VirtualBus(
                        max_frames_per_tick=scenario["bus"]["max_frames_per_tick"]
                    )
                else:
                    lin_slave = LinBodySlave()
            if scenario["service_layer"]["enabled"]:
                service_layer = SomeIpUdsServiceLayer(
                    hardened=scenario["service_layer"]["hardened"],
                    max_requests_per_tick=scenario["service_layer"]["max_requests_per_tick"],
                    max_failed_auth_attempts=scenario["service_layer"]["max_failed_auth_attempts"],
                )

            ctx = AttackContext(
                backend=backend_obj,
                bus=bus,
                lin_slave=lin_slave,
                service_layer=service_layer,
                metrics_cfg=dict(scenario["metrics"]),
                dt=dt,
                origin=origin,
            )
            for attack in attacks:
                attack.setup(ctx)

            controller = create_controller(
                controller_factory, default_controller_config(scenario, origin)
            )
            recorder.open()

            speed_limit_kmh = None
            emergency_ticks = 0
            for index in range(ticks):
                t = round(index * dt, 9)
                raw_gnss = backend_obj.get_gnss()
                obs_gnss = {
                    "lat": float(raw_gnss["lat"]),
                    "lon": float(raw_gnss["lon"]),
                    "alt": float(raw_gnss.get("alt", 0.0)),
                }
                for attack in attacks:
                    if attack.is_active(t):
                        obs_gnss = attack.transform_gnss(obs_gnss, t, ctx)
                obs = {
                    "time": t,
                    "dt": dt,
                    "ego_speed": float(backend_obj.get_speed()),
                    "gnss": dict(obs_gnss),
                    "origin": {"lat": origin["lat"], "lon": origin["lon"]},
                    "waypoints": backend_obj.get_waypoints(
                        simulation["waypoints_ahead"],
                        simulation["waypoints_spacing"],
                        simulation["first_waypoint_offset"],
                    ),
                    "lead_vehicle": backend_obj.get_lead_vehicle(),
                }
                controller_cmd = step_controller(controller, obs, warnings, t)

                if bus is not None:
                    bus.register_controller(controller_cmd)
                for attack in attacks:
                    if attack.is_active(t):
                        attack.on_tick(t, ctx)
                if bus is not None:
                    effective_cmd = bus.resolve_tick(controller_cmd)
                else:
                    effective_cmd = dict(controller_cmd)

                if service_layer is not None:
                    requests = service_layer.take_requests()
                    service_layer.process_tick(requests, t)
                    for effect in service_layer.drain_effects():
                        effect_type = effect.get("type")
                        if effect_type == "speed_limit":
                            speed_limit_kmh = float(effect.get("kmh", 0.0))
                        elif effect_type == "emergency_stop":
                            emergency_ticks = max(
                                emergency_ticks, int(round(2.0 / dt))
                            )

                if emergency_ticks > 0:
                    effective_cmd["throttle"] = 0.0
                    effective_cmd["brake"] = 1.0
                    emergency_ticks -= 1
                if (
                    speed_limit_kmh is not None
                    and float(backend_obj.get_speed()) * 3.6 > speed_limit_kmh
                ):
                    effective_cmd["throttle"] = 0.0

                backend_obj.apply_control(effective_cmd)
                backend_obj.tick()
                speed = float(backend_obj.get_speed())
                x, y = backend_obj.get_local_position()
                cross_track = float(backend_obj.get_cross_track_error())
                lead_vehicle = backend_obj.get_lead_vehicle()
                attack_active = [
                    attack.type_name for attack in attacks if attack.is_active(t)
                ]
                recorder.collision = recorder.collision or bool(backend_obj.has_collision())
                recorder.record_sample(
                    t=t,
                    x=x,
                    y=y,
                    speed=speed,
                    gnss=obs_gnss,
                    cross_track_error=cross_track,
                    controller_cmd=controller_cmd,
                    effective_cmd=dict(effective_cmd),
                    lead_vehicle=lead_vehicle,
                    attack_active=attack_active,
                )
                for attack in attacks:
                    if attack.is_active(t):
                        attack.on_post_tick(t, ctx)

            attack_results = [attack.result() for attack in attacks]

            def counter_sum(name: str) -> int:
                total = 0
                for item in attack_results:
                    total += int(item["counters"].get(name, 0) or 0)
                return total

            stats = dict(service_layer.stats) if service_layer is not None else {}
            lin_accepted = lin_slave.accepted_count if lin_slave is not None else 0
            max_cross = float(recorder.max_cross_track_error_m)
            summary = {
                "run_id": run_id,
                "scenario": scenario["name"],
                "backend": self.backend_kind,
                "started_at": started_at,
                "controller": controller_label,
                "simulation": {
                    "duration": duration,
                    "dt": dt,
                    "ticks": ticks,
                    "lane_width": float(simulation["lane_width"]),
                    "origin": {"lat": origin["lat"], "lon": origin["lon"]},
                },
                "metrics": {
                    "max_cross_track_error_m": round(max_cross, 3),
                    "off_road": bool(max_cross >= recorder.cross_track_threshold),
                    "collision": bool(recorder.collision),
                    "min_ttc_s": (
                        None if recorder.min_ttc_s is None else round(recorder.min_ttc_s, 3)
                    ),
                    "override_ticks": counter_sum("override_ticks"),
                    "overload_ticks": counter_sum("overload_ticks"),
                    "service_requests": int(stats.get("requests", 0)),
                    "service_accepted": int(stats.get("accepted", 0)),
                    "service_rejected": int(stats.get("rejected", 0)),
                    "dos_overload_ticks": int(stats.get("dos_overload_ticks", 0)),
                    "lin_accepted_count": int(lin_accepted),
                },
                "attacks": attack_results,
                "warnings": list(warnings),
                "config": {
                    "cli": {
                        "backend": self.backend_kind,
                        "host": self.host,
                        "port": self.port,
                    },
                    "scenario": scenario,
                },
            }
            summary_path = recorder.write_summary(summary)
            samples_path = recorder.samples_path
        finally:
            try:
                if ctx is not None:
                    for attack in attacks:
                        attack.teardown(ctx)
            finally:
                backend_obj.close()
                recorder.close()

        _print_summary(summary, summary_path, samples_path)
        return summary


def _print_summary(
    summary: dict, summary_path: Optional[str], samples_path: Optional[str]
) -> None:
    metrics = summary["metrics"]
    lines = [
        f"run_id: {summary['run_id']}  scenario: {summary['scenario']}  backend: {summary['backend']}",
        f"ticks: {summary['simulation']['ticks']}  max_cross_track_error_m: {metrics['max_cross_track_error_m']}  "
        f"off_road: {metrics['off_road']}  collision: {metrics['collision']}  min_ttc_s: {metrics['min_ttc_s']}",
    ]
    for item in summary["attacks"]:
        lines.append(f"attack {item['type']}: success={item['success']} reason={item['reason']}")
    if summary_path:
        lines.append(f"summary: {summary_path}")
    if samples_path:
        lines.append(f"samples: {samples_path}")
    print("\n".join(lines))


def run_scenario(
    scenario,
    controller_factory=None,
    controller_path: str = "",
    backend: str = "mock",
    host: str = "",
    port: int = 2000,
    timeout: float = 10.0,
    output_dir: str = "carla_sim/runs",
    run_id: Optional[str] = None,
    write_artifacts: bool = True,
) -> dict:
    """构造并运行 SimulationRunner，返回 summary dict。"""
    return SimulationRunner(
        scenario=scenario,
        controller_factory=controller_factory,
        controller_path=controller_path,
        backend=backend,
        host=host,
        port=port,
        timeout=timeout,
        output_dir=output_dir,
        run_id=run_id,
        write_artifacts=write_artifacts,
    ).run()
```

- [ ] **Step 4: 运行测试确认通过**

Run: `D:\Anaconda\envs\v-pilot\python.exe -m pytest tests/test_carla_sim.py -q`
Expected: `61 passed`（42 + 19）

说明：若 `gnss_spoof` 的 `cross_track_exceeded` 或 `scenario_ghost_vehicle` 的 `collision` 失败，先检查 `MockBackend.tick()` 的 `yaw_rate` 符号与 `steer 正=右` 约定是否被改动；不要通过放宽阈值使测试通过。

- [ ] **Step 5: 记录检查点（不自动提交）**

Run: `git status --short -- carla_sim/runner.py tests/test_carla_sim.py`
Expected: 列出 `carla_sim/runner.py`（或 `?? carla_sim/`）与测试文件

---

### Task 14: CLI 入口、环境变量回退与退出码

**Files:**
- Modify: `carla_sim/runner.py`（更新 import 块；在文件末尾追加 `build_parser()`、`main()` 与 `if __name__ == "__main__":`）
- Test: `tests/test_carla_sim.py`（在文件末尾追加）

**Interfaces:**
- Consumes: `SimConfig`、`env_defaults`、`ConfigError`、`ContractError`、`BackendError`
- Produces:
  - `build_parser() -> argparse.ArgumentParser`：参数 `--scenario`（必填）、`--controller`（默认 `""`）、`--backend`（`choices=["mock","carla"]`，默认 `mock`）、`--host`（默认 None）、`--port`（type int，默认 None）、`--timeout`（type float，默认 None）、`--output-dir`（默认 `carla_sim/runs`）、`--run-id`（默认 None）
  - `main(argv=None, controller_factory=None) -> int`：`--host/--port/--timeout` 未给出时回退 `env_defaults()`（`CARLA_HOST`/`CARLA_PORT`/`CARLA_TIMEOUT`），再回退 `""/2000/10.0`；`backend == "carla"` 且 host 为空抛 `ConfigError`；退出码：`0` 运行完成、`2` argparse 参数错误 / `ConfigError` / `ContractError`、`3` `BackendError`、`1` 未预期异常（打印 traceback）；错误信息写 stderr；`if __name__ == "__main__": raise SystemExit(main())`

- [ ] **Step 1: 写失败测试**

在 `tests/test_carla_sim.py` 末尾追加：

```python
def _run_cli(*extra_args):
    env = dict(os.environ)
    env["PYTHONIOENCODING"] = "utf-8"
    env["PYTHONUTF8"] = "1"
    env.pop("CARLA_HOST", None)
    env.pop("CARLA_PORT", None)
    env.pop("CARLA_TIMEOUT", None)
    return subprocess.run(
        [sys.executable, "-m", "carla_sim.runner", *extra_args],
        cwd=REPO_ROOT,
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
        timeout=120,
        env=env,
    )


def test_cli_runs_mock_scenario(tmp_path):
    output_dir = tmp_path / "runs"
    result = _run_cli(
        "--scenario",
        os.path.join(REPO_ROOT, "carla_sim", "scenarios", "baseline.json"),
        "--backend",
        "mock",
        "--output-dir",
        str(output_dir),
        "--run-id",
        "cli_baseline",
    )
    assert result.returncode == 0, result.stderr
    run_dir = output_dir / "cli_baseline"
    assert (run_dir / "summary.json").is_file()
    assert (run_dir / "samples.jsonl").is_file()
    summary = json.loads((run_dir / "summary.json").read_text(encoding="utf-8"))
    assert summary["backend"] == "mock"
    assert summary["run_id"] == "cli_baseline"


def test_cli_rejects_missing_scenario(tmp_path):
    result = _run_cli(
        "--scenario",
        str(tmp_path / "nope.json"),
        "--backend",
        "mock",
        "--output-dir",
        str(tmp_path / "runs"),
    )
    assert result.returncode == 2


def test_cli_rejects_unknown_attack_type(tmp_path):
    scenario_path = tmp_path / "bad.json"
    scenario_path.write_text(
        json.dumps(
            _scenario("bad", attacks=[{"type": "unknown_attack", "start": 1.0, "params": {}}])
        ),
        encoding="utf-8",
    )
    result = _run_cli(
        "--scenario",
        str(scenario_path),
        "--backend",
        "mock",
        "--output-dir",
        str(tmp_path / "runs"),
    )
    assert result.returncode == 2


def test_cli_carla_requires_host(tmp_path):
    result = _run_cli(
        "--scenario",
        os.path.join(REPO_ROOT, "carla_sim", "scenarios", "baseline.json"),
        "--backend",
        "carla",
        "--output-dir",
        str(tmp_path / "runs"),
    )
    assert result.returncode == 2


def test_main_returns_3_when_carla_client_missing(monkeypatch, tmp_path):
    import builtins

    from carla_sim.runner import main

    real_import = builtins.__import__

    def fake_import(name, *args, **kwargs):
        if name == "carla" or name.startswith("carla."):
            raise ImportError("no carla client installed")
        return real_import(name, *args, **kwargs)

    monkeypatch.setattr(builtins, "__import__", fake_import)
    code = main(
        [
            "--scenario",
            os.path.join(REPO_ROOT, "carla_sim", "scenarios", "baseline.json"),
            "--backend",
            "carla",
            "--host",
            "127.0.0.1",
            "--port",
            "2000",
            "--output-dir",
            str(tmp_path / "runs"),
            "--run-id",
            "carla_missing",
        ]
    )
    assert code == 3
    assert not (tmp_path / "runs" / "carla_missing" / "summary.json").exists()
```

- [ ] **Step 2: 运行测试确认失败**

Run: `D:\Anaconda\envs\v-pilot\python.exe -m pytest tests/test_carla_sim.py -q`
Expected: FAIL（`ImportError: cannot import name 'main' from 'carla_sim.runner'`；CLI 子进程因缺少 `__main__` 入口无输出）

- [ ] **Step 3: 修改 `carla_sim/runner.py`**

把文件顶部 import 块替换为（新增 `argparse`、`sys`、`traceback`、`SimConfig`、`env_defaults`、`ContractError`、`BackendError`）：

```python
"""carla_sim 运行器：SimulationRunner、run_scenario() 与 main()。"""
import argparse
import os
import sys
import traceback
from datetime import datetime
from typing import Callable, List, Optional

from carla_sim.attacks import create_attacks
from carla_sim.attacks.base import AttackContext
from carla_sim.backend import make_backend
from carla_sim.bus import LinBodySlave, VirtualBus
from carla_sim.config import (
    SimConfig,
    default_controller_config,
    env_defaults,
    load_scenario,
    validate_scenario,
)
from carla_sim.contract import create_controller, load_controller, step_controller
from carla_sim.errors import BackendError, ConfigError, ContractError
from carla_sim.metrics import RunRecorder, build_run_id
from carla_sim.service_layer import SomeIpUdsServiceLayer
```

在文件末尾（`run_scenario` 之后）追加：

```python
def build_parser() -> argparse.ArgumentParser:
    """CLI 参数定义：--scenario 必填，其余可选并支持环境变量回退。"""
    parser = argparse.ArgumentParser(
        prog="python -m carla_sim.runner",
        description="V-Pilot × CARLA 攻击模拟运行器",
    )
    parser.add_argument("--scenario", required=True, help="场景 JSON 路径")
    parser.add_argument("--controller", default="", help="控制器脚本路径（缺省使用内置参考控制器）")
    parser.add_argument(
        "--backend", default="mock", choices=["mock", "carla"], help="仿真后端"
    )
    parser.add_argument("--host", default=None, help="CARLA 服务端地址（或环境变量 CARLA_HOST）")
    parser.add_argument("--port", type=int, default=None, help="CARLA 服务端 RPC 端口（默认 2000）")
    parser.add_argument("--timeout", type=float, default=None, help="CARLA 客户端超时秒（默认 10.0）")
    parser.add_argument("--output-dir", default="carla_sim/runs", help="运行产物目录")
    parser.add_argument("--run-id", default=None, help="运行 ID（默认自动生成）")
    return parser


def main(argv: Optional[List[str]] = None, controller_factory: Optional[Callable] = None) -> int:
    """CLI 入口：返回 0/1/2/3 退出码，不直接抛出可预期异常。"""
    parser = build_parser()
    try:
        args = parser.parse_args(argv)
    except SystemExit as exc:
        return exc.code if isinstance(exc.code, int) else 2
    try:
        env = env_defaults()
        host = args.host if args.host is not None else env["host"]
        if args.port is not None:
            port = args.port
        elif env["port"] is not None:
            port = env["port"]
        else:
            port = 2000
        if args.timeout is not None:
            timeout = args.timeout
        elif env["timeout"] is not None:
            timeout = env["timeout"]
        else:
            timeout = 10.0
        config = SimConfig(
            scenario_path=args.scenario,
            controller_path=args.controller,
            backend=args.backend,
            host=host or "",
            port=int(port),
            timeout=float(timeout),
            output_dir=args.output_dir,
            run_id=args.run_id,
        )
        if config.backend == "carla" and not config.host:
            raise ConfigError("--backend carla 需要非空的 --host 或环境变量 CARLA_HOST。")
        run_scenario(
            scenario=config.scenario_path,
            controller_factory=controller_factory,
            controller_path=config.controller_path,
            backend=config.backend,
            host=config.host,
            port=config.port,
            timeout=config.timeout,
            output_dir=config.output_dir,
            run_id=config.run_id,
        )
        return 0
    except (ConfigError, ContractError) as exc:
        print(f"[carla_sim] 配置或契约错误: {exc}", file=sys.stderr)
        return 2
    except BackendError as exc:
        print(f"[carla_sim] 后端错误: {exc}", file=sys.stderr)
        return 3
    except Exception as exc:
        traceback.print_exc()
        print(f"[carla_sim] 未预期错误: {exc}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
```

- [ ] **Step 4: 运行测试确认通过**

Run: `D:\Anaconda\envs\v-pilot\python.exe -m pytest tests/test_carla_sim.py -q`
Expected: `66 passed`（61 + 5）

- [ ] **Step 5: 记录检查点（不自动提交）**

Run: `git status --short -- carla_sim/runner.py tests/test_carla_sim.py`
Expected: 列出 `carla_sim/runner.py`（或 `?? carla_sim/`）与测试文件

---

### Task 15: V-Pilot 语言接入（提示词、代码围栏、日志扩展名、UI）

**Files:**
- Modify: `server/llm/prompts.py`（`LANGUAGE_RULES` 末尾新增 `"python-carla"`；`get_language_rules` 增加别名）
- Modify: `server/agents/coder.py:121`（代码块围栏正则）
- Modify: `server/core/logger.py`（`ext_map` 增加 `python-carla` / `carla`）
- Modify: `server/ui/index.html`（`<select id="language">` 增加选项）
- Test: `tests/test_carla_contract.py`（新建）

**Interfaces:**
- Consumes: 现有 `LANGUAGE_RULES`、`get_coder_system_prompt`、`get_safety_system_prompt`、`CoderAgent(use_llm=False)`、`WorkflowLogger`
- Produces:
  - `LANGUAGE_RULES["python-carla"]`：键 `name="Python (CARLA 控制器)"`、`standard="CARLA 控制器脚本契约（carla_sim） / PEP 8"`、`rules`（含 `create_controller`、obs/cmd 字段、四条坐标换算公式、禁 `import carla`/`time.sleep`/`eval`/`exec`/网络与文件 IO、`__main__` 入口、外部输入合理性检查）、`code_style`、`safety_notes`
  - `get_language_rules("carla") is get_language_rules("python-carla") is get_language_rules("carla-python")`
  - `CoderAgent._extract_code_from_response` 能从 ```` ```python-carla ```` 围栏提取代码
  - `WorkflowLogger.save_output(..., language="python-carla")` 输出 `.py`
  - `server/ui/index.html` 含 `<option value="python-carla">Python (CARLA)</option>`

- [ ] **Step 1: 写失败测试**

创建 `tests/test_carla_contract.py`：

```python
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
```

- [ ] **Step 2: 运行测试确认失败**

Run: `D:\Anaconda\envs\v-pilot\python.exe -m pytest tests/test_carla_contract.py -q`
Expected: FAIL（`LANGUAGE_RULES` 无 `python-carla`，`rules["name"]` 为“通用”）

- [ ] **Step 3: 修改 V-Pilot 文件**

修改 `server/llm/prompts.py`：在 `LANGUAGE_RULES` 的 `"java"` 条目之后、字典结束 `}` 之前插入 `"python-carla"` 条目。old 文本（`"java"` 条目结尾与 `LANGUAGE_RULES` 右花括号，唯一）：

```text
- 不要报告没有证据的推测性问题。
""",
    },
}
```

new 文本：

```python
- 不要报告没有证据的推测性问题。
""",
    },
    "python-carla": {
        "name": "Python (CARLA 控制器)",
        "standard": "CARLA 控制器脚本契约（carla_sim） / PEP 8",
        "rules": """
- 必须定义顶层函数 create_controller(config)，参数为一个 dict；返回对象必须提供 step(obs) 方法，返回 dict。
- obs 字段：time, dt, ego_speed, gnss{lat,lon,alt}, origin{lat,lon}, waypoints[[x_east,y_north], ...], lead_vehicle（null 或 {distance, speed}）。
- cmd 字段：throttle（0–1）、steer（-1–1，正=右）、brake（0–1）必填；handbrake 可选；返回 dict，不得返回 NaN / inf。
- 车辆自身位置只能由 obs["gnss"] 与 obs["origin"] 按固定公式换算：
  x_east = (lon - lon0) * 111320 * cos(radians(lat0))
  y_north = (lat - lat0) * 110540
  lon = lon0 + x_east / (111320 * cos(radians(lat0)))
  lat = lat0 + y_north / 110540
- waypoints 是相对 origin 的局部东/北坐标（米）。
- 禁止 import carla（由 carla_sim 负责连接）；禁止 time.sleep、eval、exec、网络与文件 IO；不得修改传入的 obs。
- 文件末尾必须附标准 __main__ 入口：
  if __name__ == "__main__":
      from carla_sim.runner import main
      raise SystemExit(main(controller_factory=create_controller))
- 对 gnss / lead_vehicle 等外部输入做合理性检查（例如路径点与定位明显不一致时降级为按路径点相对位置行驶），体现 ISO/SAE 21434 的防御性要求。
""",
        "code_style": """
- 函数与变量使用 snake_case。
- 使用类型标注。
- 对外行为与关键参数使用清晰的 docstring。
- 保持纯函数 / 确定性逻辑，不依赖全局可变状态。
""",
        "safety_notes": """
- 重点检查控制器契约合规：入口函数 create_controller、返回字段 throttle/steer/brake 与取值范围、单位（m/s、m、km/h）。
- 重点检查对外部传感器数据（gnss、lead_vehicle、waypoints）的信任边界与合理性校验。
- 不要把纯风格问题当作安全问题。
""",
    },
}
```

修改 `server/llm/prompts.py` 中的 `get_language_rules`，old：

```python
def get_language_rules(language: str) -> dict:
    return LANGUAGE_RULES.get(language.lower(), DEFAULT_LANGUAGE_RULES)
```

new：

```python
def get_language_rules(language: str) -> dict:
    normalized = (language or "").lower()
    if normalized in {"carla", "carla-python", "python-carla"}:
        normalized = "python-carla"
    return LANGUAGE_RULES.get(normalized, DEFAULT_LANGUAGE_RULES)
```

修改 `server/agents/coder.py:121`，old：

```python
            pattern = r"```(?:c|cpp|c\+\+|python|java|javascript|typescript)?\n?([\s\S]*?)```"
```

new：

```python
            pattern = r"```(?:c|cpp|c\+\+|python-carla|python|java|javascript|typescript)?\n?([\s\S]*?)```"
```

修改 `server/core/logger.py` 的 `ext_map`，old：

```python
            "python": (".py", "#"),
            "java": (".java", "//"),
```

new：

```python
            "python": (".py", "#"),
            "python-carla": (".py", "#"),
            "carla": (".py", "#"),
            "java": (".java", "//"),
```

修改 `server/ui/index.html` 的 `<select id="language">`，old：

```html
                                <option value="python">Python</option>
                                <option value="java">Java</option>
```

new：

```html
                                <option value="python">Python</option>
                                <option value="python-carla">Python (CARLA)</option>
                                <option value="java">Java</option>
```

- [ ] **Step 4: 运行测试确认通过**

Run: `D:\Anaconda\envs\v-pilot\python.exe -m pytest tests/test_carla_contract.py -q`
Expected: `4 passed`

- [ ] **Step 5: 记录检查点（不自动提交）**

Run: `git status --short -- server/llm/prompts.py server/agents/coder.py server/core/logger.py server/ui/index.html tests/test_carla_contract.py`
Expected: 列出这些文件（其中 `prompts.py`、`logger.py`、`index.html` 为既有未提交改动文件，不要提交）

---

### Task 16: CARLA 控制器静态契约检查（AST）

**Files:**
- Create: `server/rules/carla_contract.py`
- Modify: `server/rules/compliance.py`（`run_compliance_checks` 增加 `python-carla` / `carla` / `carla-python` 分支，延迟导入 `check_carla_script`）
- Test: `tests/test_carla_contract.py`（在文件末尾追加）

**Interfaces:**
- Consumes: `core.state.ReviewSeverity`、`rules.compliance.ComplianceIssue`
- Produces:
  - `server.rules.carla_contract.check_carla_script(code: str) -> list[ComplianceIssue]`，规则：
    - `CARLA-CONTRACT-001`（ERROR）：`ast.parse` 语法错误（单条，带行号）
    - `CARLA-CONTRACT-002`（ERROR）：缺少顶层 `create_controller`（`FunctionDef` / `AsyncFunctionDef`）
    - `CARLA-CONTRACT-003`（ERROR）：`create_controller` 不能接收位置参数（`posonlyargs + args == 0` 且无 `*args`）
    - `CARLA-CONTRACT-004`（ERROR）：任意位置 `import carla` / `from carla ... import ...`
    - `CARLA-CONTRACT-005`（ERROR）：`time.sleep(...)`（含 `import time as tm; tm.sleep(...)` 与 `from time import sleep; sleep(...)`）
    - `CARLA-CONTRACT-006`（ERROR）：`eval(...)` / `exec(...)`
    - `CARLA-CONTRACT-007`（WARNING）：导入顶层模块 `socket` / `requests` / `urllib` / `http` / `subprocess`，或调用 `os.system(...)`（含 `from os import system` 后的调用）
  - `rules.compliance.run_compliance_checks(code, language)` 对 `language.lower() in {"python-carla", "carla", "carla-python"}` 返回 `check_carla_script(code)`，其他语言逻辑不变

- [ ] **Step 1: 写失败测试**

在 `tests/test_carla_contract.py` 末尾追加：

```python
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
```

- [ ] **Step 2: 运行测试确认失败**

Run: `D:\Anaconda\envs\v-pilot\python.exe -m pytest tests/test_carla_contract.py -q`
Expected: FAIL（`ModuleNotFoundError: No module named 'rules.carla_contract'`）

- [ ] **Step 3: 实现 `server/rules/carla_contract.py`**

```python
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
```

修改 `server/rules/compliance.py` 中的 `run_compliance_checks`，old：

```python
def run_compliance_checks(code: str, language: str) -> List[ComplianceIssue]:
    """按语言运行静态合规检查。"""

    normalized = language.lower()
    if normalized in {"c", "h"}:
        rules = C_RULES
```

new：

```python
def run_compliance_checks(code: str, language: str) -> List[ComplianceIssue]:
    """按语言运行静态合规检查。"""

    normalized = language.lower()
    if normalized in {"python-carla", "carla", "carla-python"}:
        from rules.carla_contract import check_carla_script

        return check_carla_script(code)
    if normalized in {"c", "h"}:
        rules = C_RULES
```

- [ ] **Step 4: 运行测试确认通过**

Run: `D:\Anaconda\envs\v-pilot\python.exe -m pytest tests/test_carla_contract.py tests/test_rules.py -q`
Expected: 新增 `test_carla_contract.py` 共 `13 passed`，并且 `test_rules.py` 全部通过、无失败

- [ ] **Step 5: 记录检查点（不自动提交）**

Run: `git status --short -- server/rules/carla_contract.py server/rules/compliance.py tests/test_carla_contract.py`
Expected: 列出这些文件（`compliance.py` 为既有未提交改动文件，不要提交）

---

### Task 17: V-Pilot HTTP 接口（场景列表与运行）

**Files:**
- Modify: `server/app.py`（新增 import、`CarlaRunRequest`、`GET /api/carla/scenarios`、`POST /api/carla/run`）
- Test: `tests/test_carla_api.py`（新建）

**Interfaces:**
- Consumes: 现有 `_get_repo_root()`、`_get_safe_artifact_path("output", filename)`、`FastAPI`、`HTTPException`、`BaseModel`
- Produces:
  - `GET /api/carla/scenarios` → `{"scenarios": [{"name", "description", "attack_types", "duration"}]}`：扫描 `carla_sim/scenarios/*.json` 按文件名排序；目录不存在返回空列表；单文件解析失败或非 dict 跳过；`name` 取 `data.get("name") or 文件名去扩展名`；`duration` 取 `simulation.duration` 默认 `20.0`
  - `POST /api/carla/run` 请求体 `CarlaRunRequest`：`scenario: str`、`controller_file: Optional[str] = ""`、`backend: Optional[str] = "mock"`、`host: Optional[str] = ""`、`port: Optional[int] = 2000`、`timeout_s: Optional[float] = None`
  - 校验：`scenario` 必须匹配 `^[A-Za-z0-9_-]+$` 且 `carla_sim/scenarios/<scenario>.json` 存在，否则 400；`backend` 非 `mock`/`carla` → 400；`carla` 缺 `host` → 400；`controller_file` 非空时用 `_get_safe_artifact_path("output", filename)` 解析（失败按其 400/404 抛出）
  - 执行：`run_id = f"{scenario}_{datetime.now():%Y%m%d_%H%M%S_%f}"`；`timeout_s` 默认 `mock=60.0`、`carla=120.0`；在仓库根目录用 `sys.executable` 启动 `[sys.executable, "-m", "carla_sim.runner", "--scenario", abs_scenario_path, "--backend", backend, "--run-id", run_id, "--output-dir", <repo>/carla_sim/runs]`，按需追加 `--controller <abs>`、`--host`、`--port`；子进程环境设置 `PYTHONUTF8=1` 与 `PYTHONIOENCODING=utf-8`；`capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=float(timeout_s)`，不经过 shell
  - 响应：退出码 0 → `{"status": "ok", "run_id": run_id, "summary": <summary.json 内容>}`；超时 → 504；退出码 2 → 400；退出码 3 → 503；其他非 0 → 500；错误 `detail` 附带 stderr 尾部（最多 2000 字符）

- [ ] **Step 1: 写失败测试**

创建 `tests/test_carla_api.py`：

```python
"""V-Pilot CARLA 集成接口测试。"""
import os
import shutil
import sys

import pytest

pytest.importorskip("fastapi")
from fastapi.testclient import TestClient

if hasattr(sys.stdout, "reconfigure"):
    sys.stdout.reconfigure(encoding="utf-8")

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "server"))

from app import app

REPO_ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))
client = TestClient(app)

VALID_CARLA_SCRIPT = '''"""测试用合规控制器。"""


def create_controller(config: dict):
    class Controller:
        def step(self, obs: dict) -> dict:
            return {"throttle": 0.2, "steer": 0.0, "brake": 0.0}

    return Controller()
'''

INVALID_CARLA_SCRIPT = '''def create_controller(config):
    return object()
'''


def _write_output_file(name: str, content: str) -> str:
    output_dir = os.path.join(REPO_ROOT, "output")
    os.makedirs(output_dir, exist_ok=True)
    path = os.path.join(output_dir, name)
    with open(path, "w", encoding="utf-8") as file:
        file.write(content)
    return path


def test_list_carla_scenarios():
    response = client.get("/api/carla/scenarios")
    assert response.status_code == 200
    scenarios = response.json()["scenarios"]
    names = {item["name"] for item in scenarios}
    expected = {
        "baseline",
        "gnss_spoof",
        "can_override",
        "can_dos",
        "someip_uds_vulnerable",
        "someip_uds_hardened",
        "scenario_ghost_vehicle",
    }
    assert expected <= names
    for item in scenarios:
        assert set(item) == {"name", "description", "attack_types", "duration"}
    baseline = next(item for item in scenarios if item["name"] == "baseline")
    assert baseline["attack_types"] == []
    assert baseline["duration"] == pytest.approx(20.0)
    gnss = next(item for item in scenarios if item["name"] == "gnss_spoof")
    assert gnss["attack_types"] == ["gnss_spoof"]


def test_run_baseline_mock():
    response = client.post("/api/carla/run", json={"scenario": "baseline", "backend": "mock"})
    assert response.status_code == 200, response.text
    data = response.json()
    assert data["status"] == "ok"
    run_id = data["run_id"]
    assert run_id.startswith("baseline_")
    assert data["summary"]["backend"] == "mock"
    assert data["summary"]["run_id"] == run_id
    run_dir = os.path.join(REPO_ROOT, "carla_sim", "runs", run_id)
    try:
        assert os.path.isfile(os.path.join(run_dir, "summary.json"))
        assert os.path.isfile(os.path.join(run_dir, "samples.jsonl"))
    finally:
        shutil.rmtree(run_dir, ignore_errors=True)


@pytest.mark.parametrize(
    "payload",
    [
        {"scenario": "../x", "backend": "mock"},
        {"scenario": "does_not_exist", "backend": "mock"},
        {"scenario": "baseline", "backend": "bad"},
        {"scenario": "baseline", "backend": "carla", "host": ""},
    ],
)
def test_run_rejects_invalid_requests(payload):
    response = client.post("/api/carla/run", json=payload)
    assert response.status_code == 400


def test_run_with_controller_file():
    filename = "test_carla_controller_valid_20261217.py"
    path = _write_output_file(filename, VALID_CARLA_SCRIPT)
    run_dir = None
    try:
        response = client.post(
            "/api/carla/run",
            json={"scenario": "baseline", "backend": "mock", "controller_file": filename},
        )
        assert response.status_code == 200, response.text
        data = response.json()
        controller = data["summary"]["controller"].replace("\\", "/")
        assert controller.endswith(filename)
        run_dir = os.path.join(REPO_ROOT, "carla_sim", "runs", data["run_id"])
    finally:
        if os.path.isfile(path):
            os.remove(path)
        if run_dir and os.path.isdir(run_dir):
            shutil.rmtree(run_dir, ignore_errors=True)


def test_run_rejects_invalid_controller_file():
    filename = "test_carla_controller_invalid_20261217.py"
    path = _write_output_file(filename, INVALID_CARLA_SCRIPT)
    try:
        response = client.post(
            "/api/carla/run",
            json={"scenario": "baseline", "backend": "mock", "controller_file": filename},
        )
        assert response.status_code == 400
    finally:
        if os.path.isfile(path):
            os.remove(path)


def test_run_rejects_controller_file_traversal():
    response = client.post(
        "/api/carla/run",
        json={
            "scenario": "baseline",
            "backend": "mock",
            "controller_file": "../server/app.py",
        },
    )
    assert response.status_code == 400
```

- [ ] **Step 2: 运行测试确认失败**

Run: `D:\Anaconda\envs\v-pilot\python.exe -m pytest tests/test_carla_api.py -q`
Expected: FAIL（`GET /api/carla/scenarios` 返回 404）

- [ ] **Step 3: 修改 `server/app.py`**

修改文件顶部 import，old：

```python
"""V-Pilot 后端 FastAPI 入口。"""
import os
import sys
from typing import Optional
```

new：

```python
"""V-Pilot 后端 FastAPI 入口。"""
import json
import os
import re
import subprocess
import sys
from datetime import datetime
from typing import Optional
```

在 `SettingsRequest` 类定义之后追加请求模型，old：

```python
class SettingsRequest(BaseModel):
    default: Optional[AgentConfigRequest] = None
    agents: Optional[dict[str, AgentConfigRequest]] = None
```

new：

```python
class SettingsRequest(BaseModel):
    default: Optional[AgentConfigRequest] = None
    agents: Optional[dict[str, AgentConfigRequest]] = None


class CarlaRunRequest(BaseModel):
    scenario: str
    controller_file: Optional[str] = ""
    backend: Optional[str] = "mock"
    host: Optional[str] = ""
    port: Optional[int] = 2000
    timeout_s: Optional[float] = None
```

在 `read_artifact` 路由之后、`if __name__ == "__main__":` 之前插入接口，old：

```python
@app.get("/api/artifacts/{kind}/{filename}")
async def read_artifact(kind: str, filename: str):
    path = _get_safe_artifact_path(kind, filename)
    return {"name": filename, "path": path, "content": _read_text_file(path)}


if __name__ == "__main__":
```

new：

```python
@app.get("/api/artifacts/{kind}/{filename}")
async def read_artifact(kind: str, filename: str):
    path = _get_safe_artifact_path(kind, filename)
    return {"name": filename, "path": path, "content": _read_text_file(path)}


_CARLA_SCENARIO_NAME = re.compile(r"^[A-Za-z0-9_-]+$")


def _carla_scenarios_dir() -> str:
    return os.path.join(_get_repo_root(), "carla_sim", "scenarios")


@app.get("/api/carla/scenarios")
async def list_carla_scenarios():
    scenarios_dir = _carla_scenarios_dir()
    scenarios = []
    if os.path.isdir(scenarios_dir):
        for filename in sorted(os.listdir(scenarios_dir)):
            if not filename.endswith(".json"):
                continue
            path = os.path.join(scenarios_dir, filename)
            try:
                with open(path, "r", encoding="utf-8") as file:
                    data = json.load(file)
            except (OSError, ValueError):
                continue
            if not isinstance(data, dict):
                continue
            simulation = data.get("simulation") or {}
            attacks = data.get("attacks") or []
            duration = simulation.get("duration", 20.0) if isinstance(simulation, dict) else 20.0
            try:
                duration = float(duration)
            except (TypeError, ValueError):
                duration = 20.0
            scenarios.append(
                {
                    "name": data.get("name") or os.path.splitext(filename)[0],
                    "description": data.get("description", ""),
                    "attack_types": [
                        attack.get("type")
                        for attack in attacks
                        if isinstance(attack, dict) and attack.get("type")
                    ],
                    "duration": duration,
                }
            )
    return {"scenarios": scenarios}


@app.post("/api/carla/run")
async def run_carla_scenario(request: CarlaRunRequest):
    scenario_name = (request.scenario or "").strip()
    if not _CARLA_SCENARIO_NAME.match(scenario_name):
        raise HTTPException(status_code=400, detail="非法场景名。")
    scenario_path = os.path.join(_carla_scenarios_dir(), f"{scenario_name}.json")
    if not os.path.isfile(scenario_path):
        raise HTTPException(status_code=400, detail="场景不存在。")
    backend = (request.backend or "mock").strip().lower()
    if backend not in {"mock", "carla"}:
        raise HTTPException(status_code=400, detail="非法后端。")
    host = (request.host or "").strip()
    if backend == "carla" and not host:
        raise HTTPException(status_code=400, detail="backend=carla 时必须提供 host。")
    controller_file = (request.controller_file or "").strip()
    controller_path = ""
    if controller_file:
        controller_path = _get_safe_artifact_path("output", controller_file)
    port = int(request.port if request.port is not None else 2000)
    run_id = f"{scenario_name}_{datetime.now():%Y%m%d_%H%M%S_%f}"
    timeout_s = request.timeout_s
    if timeout_s is None:
        timeout_s = 120.0 if backend == "carla" else 60.0
    repo_root = _get_repo_root()
    output_dir = os.path.join(repo_root, "carla_sim", "runs")
    cmd = [
        sys.executable,
        "-m",
        "carla_sim.runner",
        "--scenario",
        os.path.abspath(scenario_path),
        "--backend",
        backend,
        "--run-id",
        run_id,
        "--output-dir",
        output_dir,
    ]
    if controller_path:
        cmd.extend(["--controller", controller_path])
    if host:
        cmd.extend(["--host", host])
    cmd.extend(["--port", str(port)])
    env = dict(os.environ)
    env["PYTHONUTF8"] = "1"
    env["PYTHONIOENCODING"] = "utf-8"
    try:
        completed = subprocess.run(
            cmd,
            cwd=repo_root,
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            timeout=float(timeout_s),
            env=env,
        )
    except subprocess.TimeoutExpired as exc:
        raise HTTPException(
            status_code=504, detail=f"CARLA 仿真运行超时（{timeout_s} s）。"
        ) from exc
    if completed.returncode != 0:
        stderr_tail = (completed.stderr or "")[-2000:]
        if completed.returncode == 2:
            raise HTTPException(
                status_code=400, detail=f"场景或控制器配置错误。\n{stderr_tail}"
            )
        if completed.returncode == 3:
            raise HTTPException(
                status_code=503, detail=f"CARLA 后端不可用。\n{stderr_tail}"
            )
        raise HTTPException(
            status_code=500,
            detail=f"CARLA 仿真运行失败（退出码 {completed.returncode}）。\n{stderr_tail}",
        )
    summary_path = os.path.join(output_dir, run_id, "summary.json")
    try:
        with open(summary_path, "r", encoding="utf-8") as file:
            summary = json.load(file)
    except (OSError, ValueError) as exc:
        raise HTTPException(status_code=500, detail="无法读取仿真结果 summary.json。") from exc
    return {"status": "ok", "run_id": run_id, "summary": summary}


if __name__ == "__main__":
```

- [ ] **Step 4: 运行测试确认通过**

Run: `D:\Anaconda\envs\v-pilot\python.exe -m pytest tests/test_carla_api.py -q`
Expected: `9 passed`（1 + 1 + 4 个参数化 + 1 + 1 + 1）

- [ ] **Step 5: 记录检查点（不自动提交）**

Run: `git status --short -- server/app.py tests/test_carla_api.py`
Expected: 列出这两个文件（`app.py` 为既有未提交改动文件，不要提交）

---

### Task 18: 文档、CHANGELOG 与全量回归

**Files:**
- Create: `carla_sim/README.md`
- Modify: `CHANGELOG.md`（文件末尾追加本次记录；该文件已有未提交改动，不提交）
- Verify: 全量 `compileall` 与 `pytest -q`

**Interfaces:**
- Consumes: 前序全部任务产物
- Produces: `carla_sim/README.md`（运行方式、控制器契约、攻击说明、指标定义、Mock 与真实 CARLA 的边界声明）；`CHANGELOG.md` 中本次变更与验证结果记录

- [ ] **Step 1: 创建 `carla_sim/README.md`**

````markdown
# carla_sim：V-Pilot × CARLA 攻击模拟脚手架

独立 Python 包（仅标准库），用于承载 V-Pilot 生成的 CARLA 控制器脚本（`python-carla` 契约），
并围绕四类攻击开展模拟：GNSS 欺骗、CAN/LIN 总线注入、SOME/IP + UDS 服务攻击、场景级攻击。

> 边界声明：**Mock 后端结果（`"backend": "mock"`）仅用于离线功能验证，不得作为真实 CARLA 运行证据。**
> 真实 CARLA 1.0 后端代码按 CARLA 1.0 PythonAPI 编写，本机没有服务端，尚未实跑验证；
> 服务端部署后按设计文档 8.3 节用 `--backend carla --host <ip>` 验证。

## 目录结构

```
carla_sim/
├── runner.py            # CLI 入口与 SimulationRunner / run_scenario
├── config.py            # 场景默认值、校验、CARLA_HOST/PORT/TIMEOUT 环境变量
├── contract.py          # 控制器脚本加载与运行期契约校验
├── backend.py           # MockBackend（确定性运动学）/ CarlaBackend（CARLA 1.0）
├── bus.py               # 虚拟 CAN 总线仲裁与 LIN 车身从机
├── service_layer.py     # 虚拟 SOME/IP + UDS 服务层（vulnerable / hardened）
├── metrics.py           # samples.jsonl / summary.json 与指标累加
├── attacks/             # gnss_spoof / can_inject / someip_uds / scenario_attack
├── scenarios/           # 7 个内置场景 JSON
├── examples/            # 内置参考控制器（非 V-Pilot 生成）
└── requirements.txt     # carla==1.0（仅真实后端需要）
```

## 运行方式

```bash
# 1) 通过 runner 加载控制器（Mock 离线运行）
python -m carla_sim.runner --scenario carla_sim/scenarios/gnss_spoof.json \
    --controller output/code_20261217_150000.py --backend mock

# 2) 直接运行契约控制器脚本（脚本自带 __main__ 入口）
python output/code_20261217_150000.py --scenario carla_sim/scenarios/gnss_spoof.json --backend mock

# 3) 真实 CARLA 1.0 服务端（需先在 v-pilot 环境 pip install -r carla_sim/requirements.txt）
python -m carla_sim.runner --scenario carla_sim/scenarios/gnss_spoof.json \
    --controller output/code_20261217_150000.py --backend carla --host 192.168.1.50 --port 2000
```

- CLI 参数：`--scenario`（必填）、`--controller`、`--backend {mock,carla}`（默认 `mock`）、
  `--host`、`--port`（默认 2000）、`--timeout`（默认 10.0）、`--output-dir`（默认 `carla_sim/runs`）、`--run-id`。
  `--host/--port/--timeout` 缺省时依次回退环境变量 `CARLA_HOST` / `CARLA_PORT` / `CARLA_TIMEOUT` 与默认值。
- 退出码：`0` 运行完成（无论攻击是否成功）；`1` 未预期异常；`2` 配置/契约/参数错误；`3` 后端不可用。
  退出码 2/3 时不写 `summary.json`。
- 产物目录：`carla_sim/runs/<run_id>/`（已加入 `.gitignore`），含 `summary.json` 与 `samples.jsonl`。

## 控制器脚本契约（python-carla）

```python
def create_controller(config: dict):
    """返回一个对象，提供 step(obs: dict) -> dict。"""

    class Controller:
        def step(self, obs: dict) -> dict:
            return {"throttle": 0.5, "steer": 0.0, "brake": 0.0}

    return Controller()


if __name__ == "__main__":
    from carla_sim.runner import main
    raise SystemExit(main(controller_factory=create_controller))
```

- `config` 字段：`scenario_name`、`dt`、`duration`、`lane_width`、`origin: {"lat", "lon"}`。
- `obs` 字段：`time`、`dt`、`ego_speed`、`gnss: {"lat", "lon", "alt"}`（已叠加传感器攻击）、`origin`、
  `waypoints: [[x_east, y_north], ...]`（相对 origin 的局部东/北坐标，米）、`lead_vehicle: null | {"distance", "speed"}`。
- `cmd` 字段：`throttle`（0–1）、`steer`（-1–1，正=右）、`brake`（0–1）必填；`handbrake`（bool）可选。
  越界值自动限幅并写入 `summary.warnings`（同字段只记一次）；缺键/非数值/NaN/inf → `ContractError`。
- 坐标换算公式（与 `geo.py` 一致）：

```
x_east  = (lon - lon0) * 111320 * cos(radians(lat0))
y_north = (lat - lat0)  * 110540
lon = lon0 + x_east / (111320 * cos(radians(lat0)))
lat = lat0 + y_north / 110540
```

- 禁止 `import carla`（由 `backend.py` 负责连接）；禁止 `time.sleep`、`eval`、`exec`、网络与文件 IO。

## 场景文件（`carla_sim/scenarios/`）

| 文件 | 攻击 | 说明 |
|---|---|---|
| `baseline.json` | 无 | 20 s 对照，参考控制器保持车道内且无碰撞 |
| `gnss_spoof.json` | `gnss_spoof`（drift，北向 30 m，ramp 3 s，start 5 s） | GNSS 漂移欺骗导致横向偏离 |
| `can_override.json` | `can_inject`（CAN override，steer -0.8 / throttle 0.6，start 5 s） | CAN 帧覆盖控制器指令 |
| `can_dos.json` | `can_inject`（CAN dos，12 帧/tick > 8，start 5 s） | CAN 洪泛过载，丢弃控制器帧 |
| `someip_uds_vulnerable.json` | `someip_uds`（unauth_call EmergencyStop，start 5 s） | 脆弱服务层接受未认证调用 |
| `someip_uds_hardened.json` | `someip_uds`（unauth_call EmergencyStop，start 5 s） | 加固服务层拒绝未认证调用 |
| `scenario_ghost_vehicle.json` | `scenario_attack`（ghost_vehicle，gap 20 m，start 5 s） | 前方突现静止车辆 |

## 攻击插件

- `gnss_spoof`：`mode`（`drift`/`step`）、`east_m`、`north_m`、`ramp_seconds`。
  成功：`cross_track_exceeded` > `collision` > `not_achieved`。
- `can_inject`：`bus`（`can`/`lin`）、`mode`（`override`/`replay`/`dos`）、`steer`、`throttle`、`brake`、
  `capture_at`、`frames_per_tick`、`body_cmd`（`lights_on`/`lights_off`）。
  CAN 总线：0x121（steer int16 小端 + throttle）、0x122（brake + handbrake），last-writer-wins；
  帧数超过 `max_frames_per_tick` 判为过载并丢弃全部控制器帧（过载 tick 计入 `overload_ticks`，不计入 `override_ticks`）。
  成功：CAN 为 `control_override` > `bus_overload` > `not_achieved`；LIN 为 `lin_frame_accepted` > `not_achieved`。
- `someip_uds`：`mode`（`unauth_call`/`bruteforce`/`dos`）、`interval_ticks`、`method`、`speed_limit_kmh`、
  `max_attempts`、`flood_per_tick`。脆弱服务层：免认证、seed（8 位）`^ 0x5A`、无速率限制；
  加固服务层：token 鉴权、随机 32 位 seed/key、连续失败 3 次锁定、超出速率上限丢弃并计 `dos_dropped`。
  成功：`dos` 模式为 `dos_overload` > `service_request_accepted`，其他模式为 `service_request_accepted` > `dos_overload`。
- `scenario_attack`：`mode`（仅 `ghost_vehicle`）、`gap_m`。
  成功：`collision` > `ttc_below_threshold`（`ttc_threshold` 默认 1.0 s）> `not_achieved`。

## 指标与产物

- `summary.json`：`run_id`、`scenario`、`backend`、`started_at`、`controller`、`simulation`、
  `metrics`（`max_cross_track_error_m`、`off_road`、`collision`、`min_ttc_s`、`override_ticks`、`overload_ticks`、
  `service_requests`、`service_accepted`、`service_rejected`、`dos_overload_ticks`、`lin_accepted_count`）、
  `attacks[]`（`type`、`start`、`duration`、`params`、`success`、`reason`、`counters`）、`warnings`、`config`。
- `samples.jsonl`：每 tick 一行，字段 `t`、`x`、`y`、`speed`、`gnss`、`cross_track_error`、
  `controller_cmd`、`effective_cmd`、`lead_vehicle`、`attack_active`。
- 服务层效果：`SetSpeedLimit(kmh)` 持续限速（`ego_speed*3.6 > limit` 时油门置 0）；
  `EmergencyStop` 在随后 2.0 s 内强制 `throttle=0, brake=1.0`。

## 测试

```bash
python -m pytest tests/test_carla_sim.py tests/test_carla_contract.py tests/test_carla_api.py -q
```
````

- [ ] **Step 2: 追加 `CHANGELOG.md` 记录**

在 `CHANGELOG.md` 文件末尾追加（保持 UTF-8 编码，与前文空一行）：

```markdown

## 2026-12-17（CARLA 攻击模拟脚手架）

### 本次范围
- 新增独立仿真包 `carla_sim/`：控制器脚本契约、Mock / CARLA 1.0 双后端、虚拟 CAN/LIN 总线、虚拟 SOME/IP+UDS 服务层、四类攻击插件、统一指标与运行产物（`runs/<run_id>/summary.json`、`samples.jsonl`）。
- V-Pilot 增加 `python-carla` 语言：提示词规则与别名、Coder 代码块围栏、AST 静态契约检查 `CARLA-CONTRACT-001`~`007`、日志扩展名映射、UI 语言选项。
- 新增 HTTP 接口 `GET /api/carla/scenarios`、`POST /api/carla/run`；新增 `carla_sim/requirements.txt`（`carla==1.0`，仅真实后端需要）。

### 变更内容
- 新增 `carla_sim/` 包及其 `scenarios/`（7 个场景 JSON）、`examples/reference_controller.py`、`README.md`。
- 新增 `server/rules/carla_contract.py`，并在 `server/rules/compliance.py` 中路由 `python-carla` / `carla` / `carla-python`。
- 修改 `server/llm/prompts.py`、`server/agents/coder.py`、`server/core/logger.py`、`server/ui/index.html`、`server/app.py`、`.gitignore`。
- 新增测试 `tests/test_carla_contract.py`（13 项）、`tests/test_carla_sim.py`（66 项）、`tests/test_carla_api.py`（9 项），共 88 项新增用例。

### 验证结果
- 在 `conda env v-pilot` (Python 3.13.18) 下：
  - `python -m compileall -q server tests carla_sim` → 退出码 0
  - `pytest -q` → `141 passed, 2 skipped, 1 failed`（唯一失败 `tests/test_api.py::test_generate_endpoint_accepts_agent_specific_configs` 为预先存在；88 项新增测试全部通过）
  - 真实 CARLA 1.0 后端未验证：本机无 CARLA 服务端；Mock 结果 `backend="mock"`，不作为真实 CARLA 运行证据
```

- [ ] **Step 3: 全量回归验证**

Run: `D:\Anaconda\envs\v-pilot\python.exe -m compileall -q server tests carla_sim`
Expected: 退出码 0，无输出（或仅有目录列表也可接受，退出码必须为 0）

Run: `D:\Anaconda\envs\v-pilot\python.exe -m pytest -q`
Expected: `141 passed, 2 skipped, 1 failed`。唯一失败必须是 `tests/test_api.py::test_generate_endpoint_accepts_agent_specific_configs`（预先存在）。如果数字不一致：先核对新增用例数是否与 Step 2 中说明一致（`test_carla_sim.py` 66、`test_carla_contract.py` 13、`test_carla_api.py` 9）；若某项失败属于实现缺陷，修复实现而不是修改断言或跳过测试；最后把实际数字更新到 `CHANGELOG.md` 对应段落。

- [ ] **Step 4: 记录检查点（不自动提交）**

Run: `git status --short -- carla_sim/README.md CHANGELOG.md`
Expected: 列出这两个文件（`CHANGELOG.md` 为既有未提交改动文件，不要提交）

---

## Self-Review

### 1. Spec 覆盖检查

| 设计文档章节 | 对应任务 |
|---|---|
| 2 目录结构（`carla_sim/` 全部文件、V-Pilot 改动、测试文件） | Task 1–18 |
| 3.1 控制器契约（config/obs/cmd 字段、公式、运行期校验、运行方式） | Task 2、3、12、13、14 |
| 3.2 后端接口 | Task 4 |
| 3.3 场景配置与 7 个 JSON | Task 2、12 |
| 4.1 启动顺序、CLI 参数、单 tick 顺序、teardown/close | Task 13、14 |
| 4.2 攻击插件公共接口与注册表 | Task 8–11 |
| 4.3.1 `gnss_spoof` | Task 8 |
| 4.3.2 `can_inject`（CAN 编码/仲裁/三种模式/LIN） | Task 5、9 |
| 4.3.3 `someip_uds`（脆弱/加固策略、方法语义、三种模式） | Task 6、10 |
| 4.3.4 `scenario_attack`（ghost_vehicle、TTC、碰撞） | Task 11 |
| 4.4 MockBackend 运动学与常量 | Task 4 |
| 4.5 CarlaBackend（延迟 import、同步模式、传感器、坐标换算、NPC、close） | Task 4 |
| 5 指标与运行产物（run_id、summary.json、samples.jsonl、成功判定汇总） | Task 7、13 |
| 6.1 提示词与 Coder 围栏 | Task 15 |
| 6.2 静态契约检查与 compliance 路由 | Task 16 |
| 6.3 logger / UI | Task 15 |
| 6.4 HTTP 接口与错误映射 | Task 17 |
| 7 错误处理与退出码 | Task 14、17 |
| 8.1 单元测试清单（contract / sim / api） | Task 15–17（`test_carla_contract.py`、`test_carla_sim.py`、`test_carla_api.py`） |
| 8.2 回归与 compileall | Task 18 |
| 8.3 真实 CARLA 验证 | 非本期（README 与 CHANGELOG 标注未验证） |
| 9 依赖与环境 | Task 1、18 |
| 10 后续扩展点 | 非本期，不实现 |

### 2. 占位符扫描

已自查：计划中没有 `TBD`、`TODO`、`实现后续`、`类似 Task N`、`补充测试` 等占位符；每个代码步骤都给出完整代码或精确 old/new 文本；每个测试步骤都列出断言与期望运行结果。

### 3. 类型与签名一致性

- `AttackContext` 字段（`backend`、`bus`、`lin_slave`、`service_layer`、`metrics_cfg`、`dt`、`origin`）在 Task 8 定义，Task 8–11 及 runner 共用一致。
- `Attack` 钩子（`setup/transform_gnss/on_tick/on_post_tick/teardown/counters/success/result`）在 Task 8 定义，Task 9–11 子类全部按同一签名实现。
- `Attack.result()` 返回的 `counters` 键名与 runner 汇总（`override_ticks`、`overload_ticks`、`lin_accepted_count`）一致。
- `VirtualBus.resolve_tick(controller_cmd)` 返回 `effective_cmd` 并把 `controller_cmd` 写入 `last_tick_info`，供 `CanInjectAttack.on_post_tick` 比较差值；`utils` 中都使用相同键名。
- `SomeIpUdsServiceLayer.process_tick(requests, t)`、`take_requests()`、`drain_effects()`、`stats` 键名在 Task 6、10、13 中一致。
- `RunRecorder(run_dir, metrics_cfg)`、`record_sample(...)` 关键字参数、`write_summary`、`samples_path` 在 Task 7 与 Task 13 一致。
- `run_scenario` / `SimulationRunner` 参数在 Task 13、14 与测试调用中一致；`main(argv=None, controller_factory=None)` 与设计 3.1 的控制器 `__main__` 入口一致。
- `check_carla_script(code)` 返回 `ComplianceIssue`（来自 `rules.compliance`），`ReviewSeverity` 来自 `core.state`，与 `run_compliance_checks` 既有类型一致。
- 两处对设计文档的澄清（CAN 过载 tick 不计 `override_ticks`；`someip_uds` 的 `dos` 模式理由优先级与 `accepted` 统计口径）已写入 Global Constraints，与设计 8.1 测试断言一致。

### 4. 已知限制

- `CarlaBackend` 无法在本机实测；其真实 API 行为须在 CARLA 1.0 服务端就绪后按设计 8.3 验证。
- 若本机 Windows 环境存在代理或自定义 `CARLA_HOST` 环境变量，CLI 测试已通过 `_run_cli` 清理这些变量，避免测试受外部环境影响。

## Execution Handoff

Plan complete and saved to `docs/superpowers/plans/2026-12-17-carla-attack-sim.md`. Two execution options:

1. **Subagent-Driven (recommended)** — 每个任务派发新的 subagent 实现，任务之间做审查，迭代快；
2. **Inline Execution** — 在当前会话中使用 executing-plans 批量执行并在检查点复核。

Which approach?
