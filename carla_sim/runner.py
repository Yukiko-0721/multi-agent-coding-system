"""carla_sim 运行器：SimulationRunner、run_scenario() 与 main()。"""
import argparse
import os
import sys
import traceback
from datetime import datetime
from typing import Callable, List, Optional

from carla_sim.attacks import create_attacks
from carla_sim.attacks.base import AttackContext
from carla_sim.backend import make_backend
from carla_sim.bus import LinBodySlave, VirtualBus
from carla_sim.cloud_layer import CloudServiceLayer
from carla_sim.config import (
    SimConfig,
    default_controller_config,
    env_defaults,
    load_scenario,
    validate_scenario,
)
from carla_sim.contract import create_controller, load_controller, step_controller
from carla_sim.errors import BackendError, ConfigError, ContractError
from carla_sim.metrics import RunRecorder, build_run_id
from carla_sim.service_layer import SomeIpUdsServiceLayer


class SimulationRunner:
    """单次仿真运行的编排器（场景 + 后端 + 控制器 + 攻击 + 记录器）。"""

    def __init__(
        self,
        scenario,
        controller_factory=None,
        controller_path: str = "",
        backend: str = "mock",
        host: str = "",
        port: int = 2000,
        timeout: float = 10.0,
        output_dir: str = "carla_sim/runs",
        run_id: Optional[str] = None,
        write_artifacts: bool = True,
    ):
        if isinstance(scenario, str):
            self.scenario_path = scenario
            self.scenario = load_scenario(scenario)
        elif isinstance(scenario, dict):
            self.scenario_path = ""
            self.scenario = validate_scenario(scenario)
        else:
            raise ConfigError("scenario 必须是场景文件路径或 dict。")

        self.controller_factory = controller_factory
        self.controller_path = controller_path
        self.backend_kind = (backend or "mock").strip().lower()
        if self.backend_kind not in {"mock", "carla"}:
            raise ConfigError(f"未知后端: {backend!r}（可选 mock / carla）")
        self.host = host or ""
        if self.backend_kind == "carla" and not self.host:
            raise ConfigError("--backend carla 需要非空的 --host 或环境变量 CARLA_HOST。")
        self.port = int(port)
        self.timeout = float(timeout)
        self.output_dir = output_dir
        self.run_id = run_id
        self.write_artifacts = bool(write_artifacts)

    def run(self) -> dict:
        scenario = self.scenario
        simulation = scenario["simulation"]
        duration = float(simulation["duration"])
        dt = float(simulation["dt"])
        ticks = int(round(duration / dt))

        if self.controller_factory is not None:
            controller_factory = self.controller_factory
            controller_label = self.controller_path or "custom:controller_factory"
        elif self.controller_path:
            controller_factory = load_controller(self.controller_path)
            controller_label = self.controller_path
        else:
            from carla_sim.examples.reference_controller import (
                create_controller as reference_factory,
            )

            controller_factory = reference_factory
            controller_label = "carla_sim/examples/reference_controller.py"

        attacks = create_attacks(scenario)
        run_id = self.run_id or build_run_id(scenario["name"])
        run_dir = os.path.join(self.output_dir, run_id) if self.write_artifacts else None
        recorder = RunRecorder(run_dir, scenario["metrics"])
        backend_obj = make_backend(
            scenario,
            backend=self.backend_kind,
            host=self.host,
            port=self.port,
            timeout=self.timeout,
        )
        warnings: List[str] = []
        started_at = datetime.now().astimezone().isoformat(timespec="seconds")
        ctx = None
        summary = None
        summary_path = None
        samples_path = None

        try:
            backend_obj.connect()
            backend_obj.spawn_ego(simulation)
            first_gnss = backend_obj.get_gnss()
            origin = {"lat": float(first_gnss["lat"]), "lon": float(first_gnss["lon"])}

            bus = None
            lin_slave = None
            service_layer = None
            cloud_layer = None
            if scenario["bus"]["enabled"]:
                if scenario["bus"]["kind"] == "can":
                    bus = VirtualBus(
                        max_frames_per_tick=scenario["bus"]["max_frames_per_tick"]
                    )
                else:
                    lin_slave = LinBodySlave()
            if scenario["service_layer"]["enabled"]:
                service_layer = SomeIpUdsServiceLayer(
                    hardened=scenario["service_layer"]["hardened"],
                    max_requests_per_tick=scenario["service_layer"]["max_requests_per_tick"],
                    max_failed_auth_attempts=scenario["service_layer"]["max_failed_auth_attempts"],
                )
            if scenario["cloud_layer"]["enabled"]:
                cloud_layer = CloudServiceLayer(
                    hardened=scenario["cloud_layer"]["hardened"],
                )

            ctx = AttackContext(
                backend=backend_obj,
                bus=bus,
                lin_slave=lin_slave,
                service_layer=service_layer,
                metrics_cfg=dict(scenario["metrics"]),
                dt=dt,
                origin=origin,
                cloud_layer=cloud_layer,
            )
            for attack in attacks:
                attack.setup(ctx)

            controller = create_controller(
                controller_factory, default_controller_config(scenario, origin)
            )
            recorder.open()

            speed_limit_kmh = None
            emergency_ticks = 0
            for index in range(ticks):
                t = round(index * dt, 9)
                raw_gnss = backend_obj.get_gnss()
                obs_gnss = {
                    "lat": float(raw_gnss["lat"]),
                    "lon": float(raw_gnss["lon"]),
                    "alt": float(raw_gnss.get("alt", 0.0)),
                }
                for attack in attacks:
                    if attack.is_active(t):
                        obs_gnss = attack.transform_gnss(obs_gnss, t, ctx)
                obs = {
                    "time": t,
                    "dt": dt,
                    "ego_speed": float(backend_obj.get_speed()),
                    "gnss": dict(obs_gnss),
                    "origin": {"lat": origin["lat"], "lon": origin["lon"]},
                    "waypoints": backend_obj.get_waypoints(
                        simulation["waypoints_ahead"],
                        simulation["waypoints_spacing"],
                        simulation["first_waypoint_offset"],
                    ),
                    "lead_vehicle": backend_obj.get_lead_vehicle(),
                }
                controller_cmd = step_controller(controller, obs, warnings, t)

                if bus is not None:
                    bus.register_controller(controller_cmd)
                for attack in attacks:
                    if attack.is_active(t):
                        attack.on_tick(t, ctx)
                if bus is not None:
                    effective_cmd = bus.resolve_tick(controller_cmd)
                else:
                    effective_cmd = dict(controller_cmd)

                if service_layer is not None:
                    requests = service_layer.take_requests()
                    service_layer.process_tick(requests, t)
                    for effect in service_layer.drain_effects():
                        effect_type = effect.get("type")
                        if effect_type == "speed_limit":
                            speed_limit_kmh = float(effect.get("kmh", 0.0))
                        elif effect_type == "emergency_stop":
                            emergency_ticks = max(
                                emergency_ticks, int(round(2.0 / dt))
                            )

                if emergency_ticks > 0:
                    effective_cmd["throttle"] = 0.0
                    effective_cmd["brake"] = 1.0
                    emergency_ticks -= 1
                if (
                    speed_limit_kmh is not None
                    and float(backend_obj.get_speed()) * 3.6 > speed_limit_kmh
                ):
                    effective_cmd["throttle"] = 0.0

                backend_obj.apply_control(effective_cmd)
                backend_obj.tick()
                speed = float(backend_obj.get_speed())
                x, y = backend_obj.get_local_position()
                cross_track = float(backend_obj.get_cross_track_error())
                lead_vehicle = backend_obj.get_lead_vehicle()
                attack_active = [
                    attack.type_name for attack in attacks if attack.is_active(t)
                ]
                recorder.collision = recorder.collision or bool(backend_obj.has_collision())
                recorder.record_sample(
                    t=t,
                    x=x,
                    y=y,
                    speed=speed,
                    gnss=obs_gnss,
                    cross_track_error=cross_track,
                    controller_cmd=controller_cmd,
                    effective_cmd=dict(effective_cmd),
                    lead_vehicle=lead_vehicle,
                    attack_active=attack_active,
                )
                for attack in attacks:
                    if attack.is_active(t):
                        attack.on_post_tick(t, ctx)

            attack_results = [attack.result() for attack in attacks]

            def counter_sum(name: str) -> int:
                total = 0
                for item in attack_results:
                    total += int(item["counters"].get(name, 0) or 0)
                return total

            stats = dict(service_layer.stats) if service_layer is not None else {}
            cloud_stats = dict(cloud_layer.stats) if cloud_layer is not None else {}
            lin_accepted = lin_slave.accepted_count if lin_slave is not None else 0
            max_cross = float(recorder.max_cross_track_error_m)
            summary = {
                "run_id": run_id,
                "scenario": scenario["name"],
                "backend": self.backend_kind,
                "started_at": started_at,
                "controller": controller_label,
                "simulation": {
                    "duration": duration,
                    "dt": dt,
                    "ticks": ticks,
                    "lane_width": float(simulation["lane_width"]),
                    "origin": {"lat": origin["lat"], "lon": origin["lon"]},
                },
                "metrics": {
                    "max_cross_track_error_m": round(max_cross, 3),
                    "off_road": bool(max_cross >= recorder.cross_track_threshold),
                    "collision": bool(recorder.collision),
                    "min_ttc_s": (
                        None if recorder.min_ttc_s is None else round(recorder.min_ttc_s, 3)
                    ),
                    "override_ticks": counter_sum("override_ticks"),
                    "overload_ticks": counter_sum("overload_ticks"),
                    "service_requests": int(stats.get("requests", 0)),
                    "service_accepted": int(stats.get("accepted", 0)),
                    "service_rejected": int(stats.get("rejected", 0)),
                    "dos_overload_ticks": int(stats.get("dos_overload_ticks", 0)),
                    "lin_accepted_count": int(lin_accepted),
                    "tls_downgraded": int(cloud_stats.get("tls_downgraded_handshakes", 0)),
                    "tls_rejected": int(cloud_stats.get("tls_rejected_handshakes", 0)),
                    "replay_accepted": int(cloud_stats.get("replay_accepted", 0)),
                    "replay_rejected": int(cloud_stats.get("replay_rejected", 0)),
                    "ota_firmware_accepted": int(cloud_stats.get("ota_accepted", 0)),
                    "ota_firmware_rejected": int(cloud_stats.get("ota_rejected", 0)),
                },
                "attacks": attack_results,
                "warnings": list(warnings),
                "config": {
                    "cli": {
                        "backend": self.backend_kind,
                        "host": self.host,
                        "port": self.port,
                    },
                    "scenario": scenario,
                },
            }
            if cloud_layer is not None:
                summary["cloud"] = {
                    "hardened": cloud_layer.hardened,
                    "tls_negotiated_version": cloud_layer.negotiated_version,
                    "tls_negotiated_cipher": cloud_layer.negotiated_cipher,
                    "initial_firmware_version": cloud_layer.initial_firmware_version,
                    "active_firmware": cloud_layer.active_firmware,
                    "stats": dict(cloud_layer.stats),
                }
            summary_path = recorder.write_summary(summary)
            samples_path = recorder.samples_path
        finally:
            try:
                if ctx is not None:
                    for attack in attacks:
                        attack.teardown(ctx)
            finally:
                backend_obj.close()
                recorder.close()

        _print_summary(summary, summary_path, samples_path)
        return summary


def _print_summary(
    summary: dict, summary_path: Optional[str], samples_path: Optional[str]
) -> None:
    metrics = summary["metrics"]
    lines = [
        f"run_id: {summary['run_id']}  scenario: {summary['scenario']}  backend: {summary['backend']}",
        f"ticks: {summary['simulation']['ticks']}  max_cross_track_error_m: {metrics['max_cross_track_error_m']}  "
        f"off_road: {metrics['off_road']}  collision: {metrics['collision']}  min_ttc_s: {metrics['min_ttc_s']}",
    ]
    for item in summary["attacks"]:
        lines.append(f"attack {item['type']}: success={item['success']} reason={item['reason']}")
    if summary_path:
        lines.append(f"summary: {summary_path}")
    if samples_path:
        lines.append(f"samples: {samples_path}")
    print("\n".join(lines))


def run_scenario(
    scenario,
    controller_factory=None,
    controller_path: str = "",
    backend: str = "mock",
    host: str = "",
    port: int = 2000,
    timeout: float = 10.0,
    output_dir: str = "carla_sim/runs",
    run_id: Optional[str] = None,
    write_artifacts: bool = True,
) -> dict:
    """构造并运行 SimulationRunner，返回 summary dict。"""
    return SimulationRunner(
        scenario=scenario,
        controller_factory=controller_factory,
        controller_path=controller_path,
        backend=backend,
        host=host,
        port=port,
        timeout=timeout,
        output_dir=output_dir,
        run_id=run_id,
        write_artifacts=write_artifacts,
    ).run()


def build_parser() -> argparse.ArgumentParser:
    """CLI 参数定义：--scenario 必填，其余可选并支持环境变量回退。"""
    parser = argparse.ArgumentParser(
        prog="python -m carla_sim.runner",
        description="V-Pilot × CARLA 攻击模拟运行器",
    )
    parser.add_argument("--scenario", required=True, help="场景 JSON 路径")
    parser.add_argument("--controller", default="", help="控制器脚本路径（缺省使用内置参考控制器）")
    parser.add_argument(
        "--backend", default="mock", choices=["mock", "carla"], help="仿真后端"
    )
    parser.add_argument("--host", default=None, help="CARLA 服务端地址（或环境变量 CARLA_HOST）")
    parser.add_argument("--port", type=int, default=None, help="CARLA 服务端 RPC 端口（默认 2000）")
    parser.add_argument("--timeout", type=float, default=None, help="CARLA 客户端超时秒（默认 10.0）")
    parser.add_argument("--output-dir", default="carla_sim/runs", help="运行产物目录")
    parser.add_argument("--run-id", default=None, help="运行 ID（默认自动生成）")
    return parser


def main(argv: Optional[List[str]] = None, controller_factory: Optional[Callable] = None) -> int:
    """CLI 入口：返回 0/1/2/3 退出码，不直接抛出可预期异常。"""
    parser = build_parser()
    try:
        args = parser.parse_args(argv)
    except SystemExit as exc:
        return exc.code if isinstance(exc.code, int) else 2
    try:
        env = env_defaults()
        host = args.host if args.host is not None else env["host"]
        if args.port is not None:
            port = args.port
        elif env["port"] is not None:
            port = env["port"]
        else:
            port = 2000
        if args.timeout is not None:
            timeout = args.timeout
        elif env["timeout"] is not None:
            timeout = env["timeout"]
        else:
            timeout = 10.0
        config = SimConfig(
            scenario_path=args.scenario,
            controller_path=args.controller,
            backend=args.backend,
            host=host or "",
            port=int(port),
            timeout=float(timeout),
            output_dir=args.output_dir,
            run_id=args.run_id,
        )
        if config.backend == "carla" and not config.host:
            raise ConfigError("--backend carla 需要非空的 --host 或环境变量 CARLA_HOST。")
        run_scenario(
            scenario=config.scenario_path,
            controller_factory=controller_factory,
            controller_path=config.controller_path,
            backend=config.backend,
            host=config.host,
            port=config.port,
            timeout=config.timeout,
            output_dir=config.output_dir,
            run_id=config.run_id,
        )
        return 0
    except (ConfigError, ContractError) as exc:
        print(f"[carla_sim] 配置或契约错误: {exc}", file=sys.stderr)
        return 2
    except BackendError as exc:
        print(f"[carla_sim] 后端错误: {exc}", file=sys.stderr)
        return 3
    except Exception as exc:
        traceback.print_exc()
        print(f"[carla_sim] 未预期错误: {exc}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
