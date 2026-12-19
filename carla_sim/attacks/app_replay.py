"""应用层远程命令重放攻击。"""
from carla_sim.attacks.base import Attack, AttackContext, number_param
from carla_sim.errors import ConfigError


class AppReplayAttack(Attack):
    """捕获一条合法远程命令并在攻击窗口内重复发送。"""

    type_name = "app_replay"

    def __init__(self, start, duration, params):
        super().__init__(start, duration, params)
        self.interval_ticks = int(number_param(self.params, "interval_ticks", 20))
        if self.interval_ticks < 1:
            raise ConfigError("app_replay: interval_ticks 必须 >= 1。")
        self.method = str(self.params.get("method", "UnlockDoor"))
        self._layer = None
        self._baseline = {}
        self._captured = None
        self._tick_index = 0

    def setup(self, ctx: AttackContext) -> None:
        self._layer = ctx.cloud_layer
        self._captured = None
        if self._layer is not None:
            self._captured = self._layer.issue_legitimate_command(method=self.method)
            self._baseline = dict(self._layer.stats)
        self._tick_index = 0

    def on_tick(self, t: float, ctx: AttackContext) -> None:
        if not self.is_active(t) or ctx.cloud_layer is None or self._captured is None:
            return
        active_index = self._tick_index
        self._tick_index += 1
        if active_index % self.interval_ticks == 0:
            ctx.cloud_layer.replay_command(self._captured, t=t)

    def counters(self) -> dict:
        stats = dict(self._layer.stats) if self._layer is not None else {}
        baseline = self._baseline or {}

        def delta(key: str) -> int:
            return int(stats.get(key, 0)) - int(baseline.get(key, 0))

        return {
            "replay_attempts": delta("replay_attempts"),
            "replay_accepted": delta("replay_accepted"),
            "replay_rejected": delta("replay_rejected"),
        }

    def success(self):
        counters = self.counters()
        if counters["replay_accepted"] >= 1:
            return True, "replay_accepted"
        return False, "not_achieved"
