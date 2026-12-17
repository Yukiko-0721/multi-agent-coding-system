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
