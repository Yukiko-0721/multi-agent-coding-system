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
