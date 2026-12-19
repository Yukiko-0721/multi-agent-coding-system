"""攻击插件注册表与工厂。"""
from carla_sim.attacks.app_replay import AppReplayAttack
from carla_sim.attacks.base import Attack, AttackContext, number_param
from carla_sim.attacks.can_inject import CanInjectAttack
from carla_sim.attacks.gnss_spoof import GnssSpoofAttack
from carla_sim.attacks.ota_firmware import OtaFirmwareReplaceAttack
from carla_sim.attacks.scenario_attack import ScenarioAttack
from carla_sim.attacks.someip_uds import SomeIpUdsAttack
from carla_sim.attacks.tls_downgrade import TlsDowngradeAttack
from carla_sim.errors import ConfigError

ATTACK_REGISTRY = {
    "gnss_spoof": GnssSpoofAttack,
    "can_inject": CanInjectAttack,
    "someip_uds": SomeIpUdsAttack,
    "scenario_attack": ScenarioAttack,
    "tls_downgrade": TlsDowngradeAttack,
    "app_replay": AppReplayAttack,
    "ota_firmware_replace": OtaFirmwareReplaceAttack,
}


def create_attacks(scenario: dict) -> list:
    """按场景 attacks 数组构造攻击实例并校验参数。"""
    attacks = []
    for entry in scenario.get("attacks", []):
        attack_type = entry.get("type")
        attack_class = ATTACK_REGISTRY.get(attack_type)
        if attack_class is None:
            raise ConfigError(f"未知攻击类型: {attack_type!r}")
        attacks.append(
            attack_class(entry.get("start", 0.0), entry.get("duration"), entry.get("params", {}))
        )
    return attacks
