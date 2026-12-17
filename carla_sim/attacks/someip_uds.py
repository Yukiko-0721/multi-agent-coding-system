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
