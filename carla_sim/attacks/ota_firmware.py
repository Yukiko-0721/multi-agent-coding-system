"""OTA 固件替换/篡改攻击。"""
from carla_sim.attacks.base import Attack, AttackContext, number_param
from carla_sim.errors import ConfigError


class OtaFirmwareReplaceAttack(Attack):
    """向虚拟 OTA 服务提交签名无效的替换固件。"""

    type_name = "ota_firmware_replace"

    def __init__(self, start, duration, params):
        super().__init__(start, duration, params)
        self.interval_ticks = int(number_param(self.params, "interval_ticks", 40))
        if self.interval_ticks < 1:
            raise ConfigError("ota_firmware_replace: interval_ticks 必须 >= 1。")
        self.firmware_version = str(
            self.params.get("firmware_version", "attacker-1.0.0")
        )
        signature_valid = self.params.get("signature_valid", False)
        if not isinstance(signature_valid, bool):
            raise ConfigError("ota_firmware_replace: signature_valid 必须是布尔值。")
        self.signature_valid = signature_valid
        self._layer = None
        self._baseline = {}
        self._tick_index = 0

    def setup(self, ctx: AttackContext) -> None:
        self._layer = ctx.cloud_layer
        self._baseline = dict(self._layer.stats) if self._layer is not None else {}
        self._tick_index = 0

    def on_tick(self, t: float, ctx: AttackContext) -> None:
        if not self.is_active(t) or ctx.cloud_layer is None:
            return
        active_index = self._tick_index
        self._tick_index += 1
        if active_index % self.interval_ticks == 0:
            ctx.cloud_layer.ota_update(
                self.firmware_version,
                signature_valid=self.signature_valid,
                t=t,
            )

    def counters(self) -> dict:
        stats = dict(self._layer.stats) if self._layer is not None else {}
        baseline = self._baseline or {}

        def delta(key: str) -> int:
            return int(stats.get(key, 0)) - int(baseline.get(key, 0))

        return {
            "update_attempts": delta("ota_attempts"),
            "firmware_accepted": delta("ota_accepted"),
            "firmware_rejected": delta("ota_rejected"),
            "signature_failures": delta("ota_signature_failures"),
        }

    def success(self):
        counters = self.counters()
        if counters["firmware_accepted"] >= 1:
            return True, "firmware_accepted"
        return False, "not_achieved"
