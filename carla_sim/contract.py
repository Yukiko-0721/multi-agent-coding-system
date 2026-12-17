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
