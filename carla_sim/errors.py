"""carla_sim 运行时异常类型。"""


class CarlaSimError(Exception):
    """carla_sim 所有可预期错误的基类。"""


class ConfigError(CarlaSimError):
    """场景配置、命令行参数或攻击参数非法。"""


class ContractError(CarlaSimError):
    """控制器脚本违反契约。"""


class BackendError(CarlaSimError):
    """仿真后端（Mock 或 CARLA）不可用或初始化失败。"""
