"""仿真后端：MockBackend（确定性运动学）与 CarlaBackend（CARLA 1.0，延迟导入）。"""
import math
import time
from typing import Optional

from carla_sim import geo
from carla_sim.errors import BackendError, ConfigError

MAX_ACCEL = 3.0
MAX_BRAKE_DECEL = 8.0
COAST_DECEL = 0.4
WHEELBASE = 2.7
MAX_STEER_RAD = 0.6
VEHICLE_LENGTH = 4.5


class MockBackend:
    kind = "mock"

    def __init__(self, dt: float = 0.05, collision_gap: float = 0.5):
        self.dt = float(dt)
        self.collision_gap = float(collision_gap)
        self.x = 0.0
        self.y = 0.0
        self.yaw = 0.0
        self.v = 0.0
        self._cmd = {"throttle": 0.0, "steer": 0.0, "brake": 0.0, "handbrake": False}
        self._lead_x: Optional[float] = None
        self._lead_speed = 0.0
        self._collided = False

    def connect(self) -> None:
        self._reset()

    def _reset(self) -> None:
        self.x = 0.0
        self.y = 0.0
        self.yaw = 0.0
        self.v = 0.0
        self._cmd = {"throttle": 0.0, "steer": 0.0, "brake": 0.0, "handbrake": False}
        self._lead_x = None
        self._lead_speed = 0.0
        self._collided = False

    def spawn_ego(self, sim_cfg: dict) -> None:
        self.dt = float((sim_cfg or {}).get("dt", self.dt))

    def get_speed(self) -> float:
        return self.v

    def get_gnss(self) -> dict:
        position = geo.from_local_xy(self.x, self.y, geo.MOCK_ORIGIN)
        return {"lat": position["lat"], "lon": position["lon"], "alt": 0.0}

    def get_local_position(self) -> tuple[float, float]:
        return self.x, self.y

    def get_cross_track_error(self) -> float:
        return abs(self.y)

    def get_waypoints(self, count: int, spacing: float, first_offset: float) -> list:
        return [
            [self.x + float(first_offset) + index * float(spacing), 0.0]
            for index in range(int(count))
        ]

    def get_lead_vehicle(self) -> Optional[dict]:
        if self._lead_x is None:
            return None
        return {
            "distance": (self._lead_x - self.x) - VEHICLE_LENGTH,
            "speed": self._lead_speed,
        }

    def spawn_lead_vehicle(self, gap_m: float) -> None:
        self._lead_x = self.x + VEHICLE_LENGTH + float(gap_m)
        self._lead_speed = 0.0

    def apply_control(self, cmd: dict) -> None:
        self._cmd = {
            "throttle": float(cmd.get("throttle", 0.0)),
            "steer": float(cmd.get("steer", 0.0)),
            "brake": float(cmd.get("brake", 0.0)),
            "handbrake": bool(cmd.get("handbrake", False)),
        }

    def tick(self) -> None:
        throttle = self._cmd["throttle"]
        steer = self._cmd["steer"]
        brake = self._cmd["brake"]
        handbrake = self._cmd["handbrake"]
        if handbrake:
            acceleration = -MAX_BRAKE_DECEL
        else:
            acceleration = throttle * MAX_ACCEL - brake * MAX_BRAKE_DECEL
        v_run = max(0.0, self.v + acceleration * self.dt)
        if throttle == 0.0 and brake == 0.0 and not handbrake:
            v_run = max(0.0, self.v - COAST_DECEL * self.dt)
        yaw_rate = -(v_run / WHEELBASE) * math.tan(steer * MAX_STEER_RAD)
        self.yaw += yaw_rate * self.dt
        self.x += v_run * math.cos(self.yaw) * self.dt
        self.y += v_run * math.sin(self.yaw) * self.dt
        self.v = v_run
        if self._lead_x is not None:
            lead = self.get_lead_vehicle()
            if lead is not None and lead["distance"] <= self.collision_gap:
                self._collided = True

    def has_collision(self) -> bool:
        return self._collided

    def close(self) -> None:
        self._cmd = {"throttle": 0.0, "steer": 0.0, "brake": 0.0, "handbrake": False}


class CarlaBackend:
    """CARLA 1.0 真实后端。

    本机没有 CARLA 服务端，无法验证；所有 API 调用均按 CARLA 1.0 PythonAPI 编写，
    待服务端部署后按设计文档 8.3 实跑验证。
    """

    kind = "carla"

    def __init__(self, host: str, port: int = 2000, timeout: float = 10.0):
        self.host = host
        self.port = int(port)
        self.timeout = float(timeout)
        self._carla = None
        self._client = None
        self._world = None
        self._original_settings = None
        self._ego = None
        self._gnss_sensor = None
        self._collision_sensor = None
        self._npc = None
        self._origin: Optional[dict] = None
        self._latest_gnss: Optional[dict] = None
        self._collision = False
        self._sim_dt = 0.05
        self._closed = False

    def connect(self) -> None:
        try:
            import carla as carla_module
        except Exception as exc:
            raise BackendError(
                "未安装 carla 客户端；请在 v-pilot 环境安装 carla==1.0（carla_sim/requirements.txt）"
            ) from exc
        self._carla = carla_module
        try:
            client = carla_module.Client(self.host, self.port)
            client.set_timeout(self.timeout)
            world = client.get_world()
        except Exception as exc:
            raise BackendError(f"无法连接 CARLA 服务端 {self.host}:{self.port}: {exc}") from exc
        self._client = client
        self._world = world

    def _find_vehicle_blueprint(self, preferred: str = "vehicle.tesla.model3"):
        blueprint_library = self._world.get_blueprint_library()
        blueprints = blueprint_library.filter(preferred)
        if len(blueprints) == 0:
            blueprints = blueprint_library.filter("vehicle.*")
        if len(blueprints) == 0:
            raise BackendError("CARLA 蓝图库中没有可用车辆蓝图。")
        return blueprints[0]

    def _on_gnss(self, event) -> None:
        payload = getattr(event, "gnss", event)
        lat = getattr(payload, "latitude", getattr(payload, "lat", 0.0))
        lon = getattr(payload, "longitude", getattr(payload, "lon", 0.0))
        alt = getattr(payload, "altitude", getattr(payload, "alt", 0.0))
        self._latest_gnss = {
            "lat": float(lat),
            "lon": float(lon),
            "alt": float(alt),
            "frame": int(getattr(event, "frame", 0)),
        }

    def _on_collision(self, event) -> None:
        self._collision = True

    def spawn_ego(self, sim_cfg: dict) -> None:
        carla = self._carla
        if carla is None or self._world is None or self._client is None:
            raise BackendError("CarlaBackend 尚未 connect()。")
        sim_cfg = dict(sim_cfg or {})
        dt = float(sim_cfg.get("dt", 0.05))
        self._sim_dt = dt
        try:
            map_name = sim_cfg.get("map")
            if map_name:
                self._world = self._client.load_world(str(map_name))
            self._original_settings = self._world.get_settings()
            settings = self._world.get_settings()
            settings.synchronous_mode = True
            settings.fixed_delta_seconds = dt
            self._world.apply_settings(settings)
        except Exception as exc:
            raise BackendError(f"CARLA 世界初始化失败: {exc}") from exc
        try:
            world_map = self._world.get_map()
            spawn_points = world_map.get_spawn_points()
            spawn_index = int(sim_cfg.get("spawn_index", 0))
            if spawn_index < 0 or spawn_index >= len(spawn_points):
                raise BackendError(f"spawn_index={spawn_index} 超出可用出生点数量 {len(spawn_points)}。")
            blueprint = self._find_vehicle_blueprint(
                str(sim_cfg.get("ego_blueprint", "vehicle.tesla.model3"))
            )
            blueprint.set_attribute("role_name", "v_pilot_ego")
            ego = self._world.try_spawn_actor(blueprint, spawn_points[spawn_index])
            if ego is None:
                raise BackendError(f"自我车在出生点 {spawn_index} 生成失败。")
            self._ego = ego
        except BackendError:
            raise
        except Exception as exc:
            raise BackendError(f"自我车生成失败: {exc}") from exc
        try:
            blueprint_library = self._world.get_blueprint_library()
            gnss_sensor = self._world.spawn_actor(
                blueprint_library.find("sensor.other.gnss"), carla.Transform(), attach_to=self._ego
            )
            gnss_sensor.listen(self._on_gnss)
            self._gnss_sensor = gnss_sensor
            collision_sensor = self._world.spawn_actor(
                blueprint_library.find("sensor.other.collision"), carla.Transform(), attach_to=self._ego
            )
            collision_sensor.listen(self._on_collision)
            self._collision_sensor = collision_sensor
        except Exception as exc:
            raise BackendError(f"传感器挂载失败: {exc}") from exc
        try:
            self._world.tick()
        except Exception as exc:
            raise BackendError(f"CARLA tick 失败: {exc}") from exc
        deadline = time.monotonic() + 5.0
        while self._latest_gnss is None and time.monotonic() < deadline:
            time.sleep(0.01)
        if self._latest_gnss is None:
            raise BackendError("等待首帧 GNSS 读数超时（5 s）。")
        self._origin = {"lat": self._latest_gnss["lat"], "lon": self._latest_gnss["lon"]}

    def get_speed(self) -> float:
        velocity = self._ego.get_velocity()
        return math.sqrt(velocity.x ** 2 + velocity.y ** 2 + velocity.z ** 2)

    def get_gnss(self) -> dict:
        if self._latest_gnss is None:
            raise BackendError("尚未收到 GNSS 读数。")
        return {
            "lat": self._latest_gnss["lat"],
            "lon": self._latest_gnss["lon"],
            "alt": self._latest_gnss["alt"],
        }

    def get_local_position(self) -> tuple[float, float]:
        ego_loc = self._ego.get_location()
        world_map = self._world.get_map()
        geo_loc = world_map.transform_to_geolocation(ego_loc)
        return geo.to_local_xy(geo_loc.latitude, geo_loc.longitude, self._origin)

    def get_cross_track_error(self) -> float:
        ego_loc = self._ego.get_location()
        world_map = self._world.get_map()
        waypoint = world_map.get_waypoint(ego_loc)
        waypoint_loc = waypoint.transform.location
        dx = ego_loc.x - waypoint_loc.x
        dy = ego_loc.y - waypoint_loc.y
        right = waypoint.transform.get_right_vector()
        return abs(dx * right.x + dy * right.y)

    def get_waypoints(self, count: int, spacing: float, first_offset: float) -> list:
        ego_loc = self._ego.get_location()
        world_map = self._world.get_map()
        waypoint = world_map.get_waypoint(ego_loc)
        result = []
        distance = float(first_offset)
        for _ in range(int(count)):
            if waypoint is None:
                break
            next_waypoints = waypoint.next(distance)
            if not next_waypoints:
                break
            waypoint = next_waypoints[0]
            geo_loc = world_map.transform_to_geolocation(waypoint.transform.location)
            x, y = geo.to_local_xy(geo_loc.latitude, geo_loc.longitude, self._origin)
            result.append([x, y])
            distance = float(spacing)
        return result

    def get_lead_vehicle(self) -> Optional[dict]:
        if self._npc is None or self._ego is None:
            return None
        npc_loc = self._npc.get_location()
        ego_loc = self._ego.get_location()
        forward = self._ego.get_transform().get_forward_vector()
        dx = npc_loc.x - ego_loc.x
        dy = npc_loc.y - ego_loc.y
        distance = dx * forward.x + dy * forward.y - VEHICLE_LENGTH
        velocity = self._npc.get_velocity()
        speed = math.sqrt(velocity.x ** 2 + velocity.y ** 2 + velocity.z ** 2)
        return {"distance": distance, "speed": speed}

    def spawn_lead_vehicle(self, gap_m: float) -> None:
        carla = self._carla
        world_map = self._world.get_map()
        ego_loc = self._ego.get_location()
        waypoint = world_map.get_waypoint(ego_loc)
        next_waypoints = waypoint.next(float(gap_m) + VEHICLE_LENGTH)
        if not next_waypoints:
            raise BackendError("无法在自我车前方找到车道点以生成前车。")
        blueprint = self._find_vehicle_blueprint("vehicle.tesla.model3")
        target = next_waypoints[0].transform
        actor = self._world.try_spawn_actor(blueprint, target)
        if actor is None:
            shifted = carla.Location(
                x=target.location.x + 2.0, y=target.location.y, z=target.location.z
            )
            actor = self._world.try_spawn_actor(blueprint, carla.Transform(shifted, target.rotation))
        if actor is None:
            shifted = carla.Location(
                x=target.location.x - 2.0, y=target.location.y, z=target.location.z
            )
            actor = self._world.try_spawn_actor(blueprint, carla.Transform(shifted, target.rotation))
        if actor is None:
            raise BackendError("前车生成失败。")
        self._npc = actor
        self._apply_npc_brake()

    def _apply_npc_brake(self) -> None:
        if self._npc is None or self._carla is None:
            return
        try:
            self._npc.apply_control(
                self._carla.VehicleControl(throttle=0.0, brake=1.0, hand_brake=True)
            )
        except Exception:
            pass

    def apply_control(self, cmd: dict) -> None:
        control = self._carla.VehicleControl(
            throttle=float(cmd.get("throttle", 0.0)),
            steer=float(cmd.get("steer", 0.0)),
            brake=float(cmd.get("brake", 0.0)),
            hand_brake=bool(cmd.get("handbrake", False)),
        )
        self._ego.apply_control(control)

    def tick(self) -> None:
        if self._world is None:
            raise BackendError("CarlaBackend 尚未 connect()。")
        if self._npc is not None:
            self._apply_npc_brake()
        try:
            raw = self._world.tick()
        except Exception as exc:
            raise BackendError(f"CARLA tick 失败: {exc}") from exc
        if raw is None:
            frame = 0
        elif hasattr(raw, "frame"):
            frame = int(raw.frame)
        else:
            frame = int(raw)
        deadline = time.monotonic() + 0.5
        while time.monotonic() < deadline:
            latest = self._latest_gnss
            if latest is not None and int(latest.get("frame", -1)) >= frame:
                break
            time.sleep(0.005)

    def has_collision(self) -> bool:
        return self._collision

    def close(self) -> None:
        if self._closed:
            return
        self._closed = True
        actors = [self._collision_sensor, self._gnss_sensor, self._npc, self._ego]
        for actor in actors:
            if actor is None:
                continue
            try:
                if hasattr(actor, "stop"):
                    actor.stop()
            except Exception:
                pass
            try:
                actor.destroy()
            except Exception:
                pass
        self._collision_sensor = None
        self._gnss_sensor = None
        self._npc = None
        self._ego = None
        if self._world is not None and self._original_settings is not None:
            try:
                self._world.apply_settings(self._original_settings)
            except Exception:
                pass


def make_backend(
    scenario: dict,
    backend: str = "mock",
    host: str = "",
    port: int = 2000,
    timeout: float = 10.0,
):
    """按名称构造后端；未知后端或 carla 缺少 host 时抛 ConfigError。"""
    kind = (backend or "mock").strip().lower()
    if kind == "mock":
        simulation = scenario.get("simulation", {})
        metrics = scenario.get("metrics", {})
        return MockBackend(
            dt=float(simulation.get("dt", 0.05)),
            collision_gap=float(metrics.get("collision_gap", 0.5)),
        )
    if kind == "carla":
        if not host:
            raise ConfigError("backend='carla' 需要非空的 host（--host 或环境变量 CARLA_HOST）。")
        return CarlaBackend(host=host, port=int(port), timeout=float(timeout))
    raise ConfigError(f"未知后端: {backend!r}（可选 mock / carla）")
