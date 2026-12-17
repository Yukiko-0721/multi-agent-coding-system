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
