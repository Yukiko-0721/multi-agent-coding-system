"""车云 TLS 会话降级攻击。"""
from carla_sim.attacks.base import Attack, AttackContext, number_param
from carla_sim.errors import ConfigError


class TlsDowngradeAttack(Attack):
    """在攻击窗口内周期性尝试把车云 TLS 会话降级到旧版本/弱套件。"""

    type_name = "tls_downgrade"

    def __init__(self, start, duration, params):
        super().__init__(start, duration, params)
        self.period_ticks = int(number_param(self.params, "period_ticks", 40))
        if self.period_ticks < 1:
            raise ConfigError("tls_downgrade: period_ticks 必须 >= 1。")
        self._layer = None
        self._baseline = {}
        self._tick_index = 0

    def setup(self, ctx: AttackContext) -> None:
        self._layer = ctx.cloud_layer
        if self._layer is not None:
            # 攻击前先建立正常的 TLS1.3 会话，攻击期间再尝试降级。
            self._layer.tls_handshake(downgrade=False)
            self._baseline = dict(self._layer.stats)
        self._tick_index = 0

    def on_tick(self, t: float, ctx: AttackContext) -> None:
        if not self.is_active(t) or ctx.cloud_layer is None:
            return
        active_index = self._tick_index
        self._tick_index += 1
        if active_index % self.period_ticks == 0:
            ctx.cloud_layer.tls_handshake(downgrade=True, t=t)

    def counters(self) -> dict:
        stats = dict(self._layer.stats) if self._layer is not None else {}
        baseline = self._baseline or {}

        def delta(key: str) -> int:
            return int(stats.get(key, 0)) - int(baseline.get(key, 0))

        return {
            "handshakes": delta("tls_handshakes"),
            "downgrade_attempts": delta("tls_downgrade_attempts"),
            "downgraded_handshakes": delta("tls_downgraded_handshakes"),
            "rejected_handshakes": delta("tls_rejected_handshakes"),
        }

    def success(self):
        counters = self.counters()
        if counters["downgraded_handshakes"] >= 1:
            return True, "tls_downgraded"
        return False, "not_achieved"
