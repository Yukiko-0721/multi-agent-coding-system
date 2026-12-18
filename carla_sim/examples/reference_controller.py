"""内置参考控制器（示例实现，非 V-Pilot 生成代码）。

仅使用 obs["gnss"]、obs["origin"]、obs["waypoints"]、obs["ego_speed"]、obs["dt"]
跟踪车道中心线，不读取 lead_vehicle，满足 python-carla 控制器契约。

实现要点：
- 用相邻两帧 GNSS 位移估计车头朝向（拒绝速度不合理的跳变，避免被伪造 GNSS 带偏朝向估计）；
- 选取前方至少 LOOKAHEAD_M 的路径点作为纯跟踪目标，按车头朝向计算航向误差；
- 在真实 CARLA 的弯道上按速度/转向幅值降油门或轻刹车，保持车道内行驶。
"""
import math

METERS_PER_DEG_LAT = 110540.0
METERS_PER_DEG_LON_EQUATOR = 111320.0
LOOKAHEAD_M = 10.0
WHEELBASE_M = 2.7
MAX_STEER_RAD = 0.6
THROTTLE = 0.30


def _to_local_xy(gnss: dict, origin: dict) -> tuple[float, float]:
    lat0 = float(origin["lat"])
    lon0 = float(origin["lon"])
    x_east = (float(gnss["lon"]) - lon0) * METERS_PER_DEG_LON_EQUATOR * math.cos(math.radians(lat0))
    y_north = (float(gnss["lat"]) - lat0) * METERS_PER_DEG_LAT
    return x_east, y_north


def _wrap(angle: float) -> float:
    while angle > math.pi:
        angle -= 2.0 * math.pi
    while angle < -math.pi:
        angle += 2.0 * math.pi
    return angle


class ReferenceController:
    """按 GNSS 定位与前向路径点跟踪车道中心线。"""

    def __init__(self, config: dict):
        self.origin = dict((config or {}).get("origin", {"lat": 0.0, "lon": 0.0}))
        self.lookahead_m = LOOKAHEAD_M
        self._heading = 0.0
        self._prev_xy = None

    def step(self, obs: dict) -> dict:
        gnss = obs.get("gnss") or {}
        origin = obs.get("origin") or self.origin
        x, y = _to_local_xy(gnss, origin)
        dt = float(obs.get("dt") or 0.05)
        speed = float(obs.get("ego_speed") or 0.0)
        if self._prev_xy is not None:
            dx = x - self._prev_xy[0]
            dy = y - self._prev_xy[1]
            dist = math.hypot(dx, dy)
            max_plausible = max(2.5 * max(speed, 0.5) * dt, 0.25)
            if 0.005 <= dist <= max_plausible:
                measured = math.atan2(dy, dx)
                self._heading = _wrap(
                    self._heading + 0.5 * _wrap(measured - self._heading)
                )
        self._prev_xy = (x, y)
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
            ld = max(math.hypot(tx - x, ty - y), 1.0)
            alpha = _wrap(math.atan2(ty - y, tx - x) - self._heading)
            delta = math.atan2(2.0 * WHEELBASE_M * math.sin(alpha), ld)
            steer = max(-1.0, min(1.0, -delta / MAX_STEER_RAD))
        throttle = THROTTLE
        brake = 0.0
        if abs(steer) > 0.25:
            throttle = 0.08 if speed > 4.5 else 0.18
        if speed > 6.0:
            throttle = 0.0
            brake = min(0.4, 0.1 + 0.05 * (speed - 6.0))
        return {"throttle": throttle, "steer": steer, "brake": brake}


def create_controller(config: dict) -> ReferenceController:
    """CARLA 控制器契约入口，返回提供 step(obs) 的对象。"""
    return ReferenceController(config)


if __name__ == "__main__":
    from carla_sim.runner import main

    raise SystemExit(main(controller_factory=create_controller))
