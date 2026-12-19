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
    cloud_layer: Optional[object] = None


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
