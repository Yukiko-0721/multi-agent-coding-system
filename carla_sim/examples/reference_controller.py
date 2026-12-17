"""内置参考控制器（示例实现，非 V-Pilot 生成代码）。

只使用 obs["gnss"]、obs["origin"] 与 obs["waypoints"] 计算转向，
不读取 lead_vehicle，满足 python-carla 控制器契约。
"""
import math

METERS_PER_DEG_LAT = 110540.0
METERS_PER_DEG_LON_EQUATOR = 111320.0
LOOKAHEAD_M = 4.0
MAX_STEER_RAD = 0.6
THROTTLE = 0.35


def _to_local_xy(gnss: dict, origin: dict) -> tuple[float, float]:
    lat0 = float(origin["lat"])
    lon0 = float(origin["lon"])
    x_east = (float(gnss["lon"]) - lon0) * METERS_PER_DEG_LON_EQUATOR * math.cos(math.radians(lat0))
    y_north = (float(gnss["lat"]) - lat0) * METERS_PER_DEG_LAT
    return x_east, y_north


class ReferenceController:
    """按 GNSS 定位与前视 4 m 路径点跟踪车道中心线。"""

    def __init__(self, config: dict):
        self.origin = dict((config or {}).get("origin", {"lat": 0.0, "lon": 0.0}))
        self.lookahead_m = LOOKAHEAD_M

    def step(self, obs: dict) -> dict:
        gnss = obs.get("gnss") or {}
        origin = obs.get("origin") or self.origin
        x, y = _to_local_xy(gnss, origin)
        waypoints = obs.get("waypoints") or []
        steer = 0.0
        if waypoints:
            target = waypoints[-1]
            for point in waypoints:
                wx = float(point[0])
                wy = float(point[1])
                if math.hypot(wx - x, wy - y) >= self.lookahead_m:
                    target = point
                    break
            tx = float(target[0])
            ty = float(target[1])
            heading = math.atan2(ty - y, tx - x)
            steer = max(-1.0, min(1.0, -heading / MAX_STEER_RAD))
        return {"throttle": THROTTLE, "steer": steer, "brake": 0.0}


def create_controller(config: dict) -> ReferenceController:
    """CARLA 控制器契约入口，返回提供 step(obs) 的对象。"""
    return ReferenceController(config)


if __name__ == "__main__":
    from carla_sim.runner import main

    raise SystemExit(main(controller_factory=create_controller))
