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
