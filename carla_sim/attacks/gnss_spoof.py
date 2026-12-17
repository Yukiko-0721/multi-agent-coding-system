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
