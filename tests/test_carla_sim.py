"""carla_sim 仿真包测试（Mock 后端，不依赖 CARLA 服务端）。"""
import json
import os
import subprocess
import sys

import pytest

if hasattr(sys.stdout, "reconfigure"):
    sys.stdout.reconfigure(encoding="utf-8")

REPO_ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))
if REPO_ROOT not in sys.path:
    sys.path.insert(0, REPO_ROOT)

import carla_sim
from carla_sim import geo
from carla_sim.errors import BackendError, CarlaSimError, ConfigError, ContractError


def test_geo_round_trip():
    origin = {"lat": 31.2304, "lon": 121.4737}
    x, y = geo.to_local_xy(origin["lat"], origin["lon"], origin)
    assert abs(x) < 1e-6
    assert abs(y) < 1e-6
    moved = geo.from_local_xy(10.0, 20.0, origin)
    x2, y2 = geo.to_local_xy(moved["lat"], moved["lon"], origin)
    assert abs(x2 - 10.0) < 1e-6
    assert abs(y2 - 20.0) < 1e-6


def test_error_hierarchy():
    assert issubclass(ConfigError, CarlaSimError)
    assert issubclass(ContractError, CarlaSimError)
    assert issubclass(BackendError, CarlaSimError)
    assert carla_sim.__name__ == "carla_sim"


def _scenario(name, attacks=None, duration=4.0, dt=0.05, bus=None, service_layer=None, cloud_layer=None):
    return {
        "name": name,
        "description": name,
        "simulation": {"duration": duration, "dt": dt, "lane_width": 3.5},
        "bus": bus or {"enabled": False, "kind": "can", "max_frames_per_tick": 8},
        "service_layer": service_layer or {"enabled": False, "hardened": False},
        "cloud_layer": cloud_layer or {"enabled": False, "hardened": False},
        "metrics": {"cross_track_threshold": 1.75, "collision_gap": 0.5, "ttc_threshold": 1.0},
        "attacks": attacks or [],
    }


def test_load_scenario_merges_defaults(tmp_path):
    from carla_sim.config import load_scenario

    path = tmp_path / "mini.json"
    path.write_text(json.dumps({"name": "mini"}), encoding="utf-8")
    scenario = load_scenario(str(path))
    assert scenario["simulation"]["duration"] == 20.0
    assert scenario["simulation"]["dt"] == 0.05
    assert scenario["simulation"]["map"] is None
    assert scenario["bus"] == {"enabled": False, "kind": "can", "max_frames_per_tick": 8}
    assert scenario["service_layer"] == {
        "enabled": False,
        "hardened": False,
        "max_requests_per_tick": 10,
        "max_failed_auth_attempts": 3,
    }
    assert scenario["cloud_layer"] == {"enabled": False, "hardened": False}
    assert scenario["metrics"] == {
        "cross_track_threshold": 1.75,
        "collision_gap": 0.5,
        "ttc_threshold": 1.0,
    }
    assert scenario["attacks"] == []
    assert scenario["description"] == ""


def test_load_scenario_rejects_missing_file(tmp_path):
    from carla_sim.config import load_scenario

    with pytest.raises(ConfigError):
        load_scenario(str(tmp_path / "missing.json"))


def test_validate_scenario_rejects_bad_simulation():
    from carla_sim.config import validate_scenario

    with pytest.raises(ConfigError):
        validate_scenario(_scenario("bad_dt", dt=0.0))
    with pytest.raises(ConfigError):
        validate_scenario(_scenario("bad_duration", duration=-1.0))
    with pytest.raises(ConfigError):
        validate_scenario(_scenario("bad_bus", bus={"enabled": True, "kind": "flexray"}))
    with pytest.raises(ConfigError):
        validate_scenario(_scenario("bad_cloud", cloud_layer={"enabled": "yes"}))
    with pytest.raises(ConfigError):
        validate_scenario("not a dict")


def test_validate_scenario_attack_dependencies():
    from carla_sim.config import validate_scenario

    with pytest.raises(ConfigError):
        validate_scenario(
            _scenario("can_disabled", attacks=[{"type": "can_inject", "start": 1.0, "params": {}}])
        )
    with pytest.raises(ConfigError):
        validate_scenario(
            _scenario(
                "lin_mismatch",
                bus={"enabled": True, "kind": "can"},
                attacks=[{"type": "can_inject", "start": 1.0, "params": {"bus": "lin"}}],
            )
        )
    with pytest.raises(ConfigError):
        validate_scenario(
            _scenario("someip_disabled", attacks=[{"type": "someip_uds", "start": 1.0, "params": {}}])
        )
    for attack_type in ("tls_downgrade", "app_replay", "ota_firmware_replace"):
        with pytest.raises(ConfigError):
            validate_scenario(
                _scenario("cloud_disabled", attacks=[{"type": attack_type, "start": 1.0, "params": {}}])
            )
    with pytest.raises(ConfigError):
        validate_scenario(
            _scenario("neg_duration", attacks=[{"type": "gnss_spoof", "start": 0.0, "duration": -0.5}])
        )
    ok = validate_scenario(
        _scenario("dur_none", attacks=[{"type": "gnss_spoof", "start": 0.0, "duration": None}])
    )
    assert ok["attacks"][0]["duration"] is None


def test_env_defaults(monkeypatch):
    from carla_sim.config import env_defaults

    monkeypatch.delenv("CARLA_HOST", raising=False)
    monkeypatch.delenv("CARLA_PORT", raising=False)
    monkeypatch.delenv("CARLA_TIMEOUT", raising=False)
    assert env_defaults() == {"host": "", "port": None, "timeout": None}
    monkeypatch.setenv("CARLA_HOST", "10.0.0.5")
    monkeypatch.setenv("CARLA_PORT", "2100")
    monkeypatch.setenv("CARLA_TIMEOUT", "2.5")
    assert env_defaults() == {"host": "10.0.0.5", "port": 2100, "timeout": 2.5}
    monkeypatch.setenv("CARLA_PORT", "abc")
    with pytest.raises(ConfigError):
        env_defaults()


def test_default_controller_config():
    from carla_sim.config import default_controller_config

    scenario = _scenario("cfg", duration=8.0, dt=0.1)
    config = default_controller_config(scenario, {"lat": 1.0, "lon": 2.0})
    assert config == {
        "scenario_name": "cfg",
        "dt": 0.1,
        "duration": 8.0,
        "lane_width": 3.5,
        "origin": {"lat": 1.0, "lon": 2.0},
    }


def test_normalize_command_clamps_and_warns_once():
    from carla_sim.contract import normalize_command

    warnings = []
    cmd = normalize_command(
        {"throttle": 2.0, "steer": -5, "brake": 0.5, "handbrake": 1}, warnings, 0.0
    )
    assert cmd == {"throttle": 1.0, "steer": -1.0, "brake": 0.5, "handbrake": True}
    assert len([w for w in warnings if w.startswith("cmd.throttle:")]) == 1
    assert len([w for w in warnings if w.startswith("cmd.steer:")]) == 1
    assert len([w for w in warnings if w.startswith("cmd.handbrake:")]) == 1
    normalize_command({"throttle": 3.0, "steer": 0.0, "brake": 0.0}, warnings, 0.05)
    assert len([w for w in warnings if w.startswith("cmd.throttle:")]) == 1


@pytest.mark.parametrize(
    "bad",
    [
        None,
        {"throttle": 0.5, "steer": 0.0},
        {"throttle": float("nan"), "steer": 0.0, "brake": 0.0},
        {"throttle": True, "steer": 0.0, "brake": 0.0},
        {"throttle": "0.5", "steer": 0.0, "brake": 0.0},
    ],
)
def test_normalize_command_rejects_bad_commands(bad):
    from carla_sim.contract import normalize_command

    with pytest.raises(ContractError):
        normalize_command(bad, [], 0.0)


def test_load_controller_and_step_wrapping(tmp_path):
    from carla_sim.contract import create_controller, load_controller, step_controller

    good = tmp_path / "good.py"
    good.write_text(
        "def create_controller(config):\n"
        "    class C:\n"
        "        def step(self, obs):\n"
        "            return {'throttle': 0.2, 'steer': 0.0, 'brake': 0.0}\n"
        "    return C()\n",
        encoding="utf-8",
    )
    factory = load_controller(str(good))
    controller = create_controller(factory, {"dt": 0.05})
    warnings = []
    cmd = step_controller(controller, {"time": 0.0}, warnings, 0.0)
    assert cmd["throttle"] == 0.2
    assert cmd["handbrake"] is False
    assert warnings == []

    no_factory = tmp_path / "no_factory.py"
    no_factory.write_text("x = 1\n", encoding="utf-8")
    with pytest.raises(ContractError):
        load_controller(str(no_factory))
    with pytest.raises(ContractError):
        load_controller(str(tmp_path / "missing.py"))
    with pytest.raises(ContractError):
        create_controller(lambda config: object(), {})

    class Raising:
        def step(self, obs):
            raise RuntimeError("boom")

    with pytest.raises(ContractError):
        step_controller(Raising(), {}, [], 0.0)


def test_mock_backend_kinematics():
    from carla_sim.backend import MockBackend

    backend = MockBackend(dt=0.05, collision_gap=0.5)
    backend.connect()
    backend.spawn_ego({"dt": 0.05})
    backend.apply_control({"throttle": 1.0, "steer": 0.0, "brake": 0.0, "handbrake": False})
    backend.tick()
    assert backend.get_speed() == pytest.approx(0.15)
    x, y = backend.get_local_position()
    assert x == pytest.approx(0.0075)
    assert y == pytest.approx(0.0)

    backend.apply_control({"throttle": 0.0, "steer": 0.0, "brake": 1.0, "handbrake": False})
    backend.tick()
    assert backend.get_speed() == pytest.approx(0.0)

    backend.apply_control({"throttle": 1.0, "steer": 0.0, "brake": 0.0, "handbrake": False})
    backend.tick()
    v_after_accel = backend.get_speed()
    backend.apply_control({"throttle": 0.0, "steer": 0.0, "brake": 0.0, "handbrake": False})
    backend.tick()
    assert backend.get_speed() == pytest.approx(max(0.0, v_after_accel - 0.4 * 0.05))


def test_mock_backend_steering_and_waypoints():
    from carla_sim.backend import MockBackend

    backend = MockBackend(dt=0.05)
    backend.connect()
    backend.spawn_ego({"dt": 0.05})
    backend.apply_control({"throttle": 1.0, "steer": 1.0, "brake": 0.0, "handbrake": False})
    backend.tick()
    x, y = backend.get_local_position()
    assert y < 0.0  # steer 正=右；北向为 +y，向右转向使 y 减小
    waypoints = backend.get_waypoints(5, 8.0, 4.0)
    assert len(waypoints) == 5
    assert waypoints[0] == pytest.approx([x + 4.0, 0.0])
    assert waypoints[1] == pytest.approx([x + 12.0, 0.0])
    gnss = backend.get_gnss()
    assert set(gnss) == {"lat", "lon", "alt"}
    assert backend.get_cross_track_error() == pytest.approx(abs(y))


def test_mock_backend_lead_vehicle_and_collision():
    from carla_sim.backend import MockBackend

    backend = MockBackend(dt=0.05, collision_gap=0.5)
    backend.connect()
    backend.spawn_ego({"dt": 0.05})
    assert backend.get_lead_vehicle() is None
    backend.spawn_lead_vehicle(20.0)
    lead = backend.get_lead_vehicle()
    assert lead["distance"] == pytest.approx(20.0)
    assert lead["speed"] == pytest.approx(0.0)
    backend.tick()
    assert backend.has_collision() is False

    close = MockBackend(dt=0.05, collision_gap=0.5)
    close.connect()
    close.spawn_ego({"dt": 0.05})
    close.spawn_lead_vehicle(0.2)
    close.tick()
    assert close.has_collision() is True


def test_make_backend_dispatch():
    from carla_sim.backend import MockBackend, make_backend

    scenario = _scenario("dispatch")
    backend = make_backend(scenario, backend="mock")
    assert isinstance(backend, MockBackend)
    assert backend.kind == "mock"
    with pytest.raises(ConfigError):
        make_backend(scenario, backend="unknown")
    with pytest.raises(ConfigError):
        make_backend(scenario, backend="carla", host="")


def test_virtual_bus_last_writer_wins_and_decodes():
    from carla_sim.bus import (
        Frame,
        VirtualBus,
        encode_brake_frame,
        encode_controller_command,
        encode_steer_frame,
    )

    bus = VirtualBus(max_frames_per_tick=8)
    controller_cmd = {"throttle": 0.3, "steer": 0.0, "brake": 0.0, "handbrake": False}
    bus.register_controller(controller_cmd)
    bus.send_frame(encode_steer_frame(-0.8, 0.6, "attacker"))
    bus.send_frame(encode_brake_frame(0.4, True, "attacker"))
    effective = bus.resolve_tick(controller_cmd)
    assert effective["steer"] == pytest.approx(-0.8)
    assert effective["throttle"] == pytest.approx(0.6)
    assert effective["brake"] == pytest.approx(0.4)
    assert effective["handbrake"] is True
    info = bus.last_tick_info
    assert info["overloaded"] is False
    assert info["last_writer"]["steer"] == "attacker"
    assert info["last_writer"]["throttle"] == "attacker"
    assert info["last_writer"]["brake"] == "attacker"
    assert info["last_writer"]["handbrake"] == "attacker"

    frames = encode_controller_command(controller_cmd)
    assert len(frames) == 2
    assert frames[0].frame_id == 0x121
    assert frames[0].data == [0, 0, 30]
    assert frames[1].frame_id == 0x122
    assert frames[1].data == [0, 0]
    assert encode_steer_frame(-0.8, 0.6, "attacker").data == [0xE0, 0xFC, 60]

    bus2 = VirtualBus(max_frames_per_tick=8)
    bus2.send_frame(Frame(0x121, [0xE0, 0xFC, 60], "attacker"))
    eff2 = bus2.resolve_tick(controller_cmd)
    assert eff2["steer"] == pytest.approx(-0.8)
    assert eff2["brake"] == pytest.approx(0.0)


def test_virtual_bus_overload_drops_controller_frames():
    from carla_sim.bus import VirtualBus, encode_steer_frame

    bus = VirtualBus(max_frames_per_tick=8)
    controller_cmd = {"throttle": 0.3, "steer": 0.0, "brake": 0.2, "handbrake": False}
    bus.register_controller(controller_cmd)
    for _ in range(12):
        bus.send_frame(encode_steer_frame(-0.8, 0.6, "attacker"))
    effective = bus.resolve_tick(controller_cmd)
    info = bus.last_tick_info
    assert info["overloaded"] is True
    assert info["controller_frames_dropped"] == 2
    assert effective["steer"] == pytest.approx(-0.8)
    assert effective["throttle"] == pytest.approx(0.6)
    assert effective["brake"] == pytest.approx(0.0)
    assert effective["handbrake"] is False


def test_lin_body_slave_accepts_and_updates():
    from carla_sim.bus import Frame, LinBodySlave

    slave = LinBodySlave()
    assert slave.lights_on is False
    assert slave.receive(Frame(0x21, [0x01], "attacker")) is True
    assert slave.lights_on is True
    assert slave.accepted_count == 1
    assert slave.events[-1] == {"code": 0x01, "lights_on": True}
    assert slave.receive(Frame(0x21, [0x02], "attacker")) is True
    assert slave.lights_on is False
    assert slave.accepted_count == 2
    assert slave.receive(Frame(0x123, [0x01], "attacker")) is False
    assert slave.accepted_count == 2


def test_vulnerable_service_accepts_unauthenticated_method():
    from carla_sim.service_layer import SomeIpUdsServiceLayer

    layer = SomeIpUdsServiceLayer(hardened=False)
    results = layer.process_tick(
        [{"kind": "method", "method": "EmergencyStop", "token": None}], 0.0
    )
    assert results[0]["accepted"] is True
    assert results[0]["reason"] == "accepted"
    assert results[0]["effect"] == {"type": "emergency_stop"}
    assert layer.stats["accepted"] == 1
    assert layer.drain_effects() == [{"type": "emergency_stop"}]
    assert layer.drain_effects() == []


def test_hardened_service_rejects_unauthenticated_method():
    from carla_sim.service_layer import SomeIpUdsServiceLayer

    layer = SomeIpUdsServiceLayer(hardened=True)
    results = layer.process_tick(
        [{"kind": "method", "method": "EmergencyStop", "token": None}], 0.0
    )
    assert results[0]["accepted"] is False
    assert results[0]["reason"] == "unauthenticated"
    assert layer.stats["accepted"] == 0
    assert layer.stats["rejected"] == 1
    assert layer.drain_effects() == []


def test_vulnerable_and_hardened_security_access(monkeypatch):
    import carla_sim.service_layer as service_module
    from carla_sim.service_layer import SomeIpUdsServiceLayer

    monkeypatch.setattr(service_module.secrets, "randbits", lambda bits: 987654321)

    vulnerable = SomeIpUdsServiceLayer(hardened=False)
    seed_result = vulnerable.process_tick([{"kind": "request_seed"}], 0.0)[0]
    assert seed_result["accepted"] is True
    seed = seed_result["seed"]
    wrong = vulnerable.process_tick(
        [{"kind": "security_access", "key": (seed ^ 0x5A) + 1}], 0.0
    )[0]
    assert wrong["accepted"] is False
    assert wrong["reason"] == "invalid_key"
    right = vulnerable.process_tick(
        [{"kind": "security_access", "key": seed ^ 0x5A}], 0.0
    )[0]
    assert right["accepted"] is True
    assert right["reason"] == "unlocked"
    assert vulnerable.stats["failed_auth"] == 1
    assert any(event["type"] == "security_access_unlocked" for event in vulnerable.events)

    hardened = SomeIpUdsServiceLayer(hardened=True, max_failed_auth_attempts=3)
    seed_result = hardened.process_tick([{"kind": "request_seed"}], 0.0)[0]
    assert seed_result["accepted"] is True
    assert seed_result["seed"] == 987654321
    for key in (0, 1, 2):
        result = hardened.process_tick([{"kind": "security_access", "key": key}], 0.0)[0]
        assert result["accepted"] is False
        assert result["reason"] == "invalid_key"
    assert hardened.stats["failed_auth"] == 3
    assert hardened.stats["locked"] is True
    assert hardened.locked is True
    locked_seed = hardened.process_tick([{"kind": "request_seed"}], 0.0)[0]
    assert locked_seed["accepted"] is False
    assert locked_seed["reason"] == "locked"


def test_service_rate_limit_modes():
    from carla_sim.service_layer import SomeIpUdsServiceLayer

    requests = [
        {"kind": "method", "method": "UnlockDoor", "token": None} for _ in range(25)
    ]

    vulnerable = SomeIpUdsServiceLayer(hardened=False, max_requests_per_tick=10)
    vulnerable.process_tick(requests, 0.0)
    assert vulnerable.stats["dos_overload_ticks"] == 1
    assert vulnerable.stats["accepted"] == 25
    assert vulnerable.stats["dos_dropped"] == 0
    assert vulnerable.stats["requests"] == 25

    hardened = SomeIpUdsServiceLayer(hardened=True, max_requests_per_tick=10)
    hardened.process_tick(requests, 0.0)
    assert hardened.stats["dos_overload_ticks"] == 0
    assert hardened.stats["dos_dropped"] == 15
    assert hardened.stats["accepted"] == 0
    assert hardened.stats["rejected"] == 10
    assert hardened.stats["requests"] == 25


def test_service_speed_limit_effect():
    from carla_sim.service_layer import SomeIpUdsServiceLayer

    layer = SomeIpUdsServiceLayer(hardened=False)
    results = layer.process_tick(
        [{"kind": "method", "method": "SetSpeedLimit", "token": None, "args": {"kmh": 20}}],
        0.0,
    )
    assert results[0]["accepted"] is True
    assert layer.drain_effects() == [{"type": "speed_limit", "kmh": 20.0}]


def test_cloud_layer_tls_downgrade_vulnerable_and_hardened():
    from carla_sim.cloud_layer import CloudServiceLayer

    vulnerable = CloudServiceLayer(hardened=False)
    assert vulnerable.tls_handshake(downgrade=False)["version"] == "TLS1.3"
    downgraded = vulnerable.tls_handshake(downgrade=True)
    assert downgraded["accepted"] is True
    assert downgraded["downgraded"] is True
    assert downgraded["version"] == "TLS1.0"
    assert downgraded["cipher"] == "TLS_RSA_WITH_RC4_128_SHA"
    assert vulnerable.stats["tls_downgraded_handshakes"] == 1
    assert any(event["type"] == "tls_downgraded" for event in vulnerable.events)

    hardened = CloudServiceLayer(hardened=True)
    hardened.tls_handshake(downgrade=False)
    blocked = hardened.tls_handshake(downgrade=True)
    assert blocked["accepted"] is False
    assert blocked["reason"] == "downgrade_blocked"
    assert hardened.negotiated_version == "TLS1.3"
    assert hardened.stats["tls_rejected_handshakes"] == 1
    assert hardened.stats["tls_downgraded_handshakes"] == 0


def test_cloud_layer_application_replay_vulnerable_and_hardened():
    from carla_sim.cloud_layer import CloudServiceLayer

    vulnerable = CloudServiceLayer(hardened=False)
    captured = vulnerable.issue_legitimate_command("UnlockDoor")
    assert vulnerable.replay_command(captured)["accepted"] is True
    assert vulnerable.replay_command(captured)["accepted"] is True
    assert vulnerable.stats["replay_accepted"] == 2
    assert vulnerable.stats["replay_rejected"] == 0

    hardened = CloudServiceLayer(hardened=True)
    captured = hardened.issue_legitimate_command("UnlockDoor")
    rejected = hardened.replay_command(captured)
    assert rejected["accepted"] is False
    assert rejected["reason"] == "replay_detected"
    assert hardened.stats["replay_accepted"] == 0
    assert hardened.stats["replay_rejected"] == 1
    assert any(event["type"] == "replay_rejected" for event in hardened.events)


def test_cloud_layer_ota_firmware_replace_vulnerable_and_hardened():
    from carla_sim.cloud_layer import CloudServiceLayer

    vulnerable = CloudServiceLayer(hardened=False, firmware_version="1.0.0")
    accepted = vulnerable.ota_update("attacker-1.0.0", signature_valid=False)
    assert accepted["accepted"] is True
    assert vulnerable.active_firmware == "attacker-1.0.0"
    assert vulnerable.stats["ota_accepted"] == 1
    assert vulnerable.stats["ota_rejected"] == 0

    hardened = CloudServiceLayer(hardened=True, firmware_version="1.0.0")
    rejected = hardened.ota_update("attacker-1.0.0", signature_valid=False)
    assert rejected["accepted"] is False
    assert rejected["reason"] == "signature_invalid"
    assert hardened.active_firmware == "1.0.0"
    assert hardened.stats["ota_rejected"] == 1
    assert hardened.stats["ota_signature_failures"] == 1


def test_compute_ttc_and_build_run_id():
    import re

    from carla_sim.metrics import build_run_id, compute_ttc

    assert compute_ttc(None, 10.0) is None
    assert compute_ttc(20.0, 0.0) is None
    assert compute_ttc(20.0, 10.0) == pytest.approx(2.0)
    assert compute_ttc(-1.0, 10.0) == 0.0
    run_id = build_run_id("gnss_spoof")
    assert re.match(r"^gnss_spoof_\d{8}_\d{6}_\d{6}$", run_id)


def test_run_recorder_writes_samples_and_summary(tmp_path):
    from carla_sim.metrics import RunRecorder

    run_dir = tmp_path / "run1"
    recorder = RunRecorder(
        str(run_dir),
        {"cross_track_threshold": 1.75, "collision_gap": 0.5, "ttc_threshold": 1.0},
    )
    recorder.open()
    recorder.record_sample(
        t=0.0,
        x=1.0,
        y=0.0,
        speed=5.0,
        gnss={"lat": 31.2304, "lon": 121.4737, "alt": 0.0},
        cross_track_error=0.0,
        controller_cmd={"throttle": 0.3, "steer": 0.0, "brake": 0.0, "handbrake": False},
        effective_cmd={"throttle": 0.3, "steer": 0.0, "brake": 0.0, "handbrake": False},
        lead_vehicle={"distance": 10.0, "speed": 0.0},
        attack_active=[],
    )
    recorder.collision = True
    summary = {"run_id": "run1", "metrics": {}}
    path = recorder.write_summary(summary)
    recorder.close()
    assert path == str(run_dir / "summary.json")
    samples = (run_dir / "samples.jsonl").read_text(encoding="utf-8").splitlines()
    assert len(samples) == 1
    sample = json.loads(samples[0])
    assert sample["t"] == 0.0
    assert sample["lead_vehicle"]["distance"] == 10.0
    assert recorder.min_ttc_s == pytest.approx(2.0)
    assert recorder.max_cross_track_error_m == 0.0
    assert json.loads((run_dir / "summary.json").read_text(encoding="utf-8")) == summary


def test_run_recorder_without_run_dir_skips_files():
    from carla_sim.metrics import RunRecorder

    recorder = RunRecorder(None, {})
    recorder.open()
    recorder.record_sample(
        t=0.0,
        x=0.0,
        y=0.0,
        speed=1.0,
        gnss={"lat": 0.0, "lon": 0.0, "alt": 0.0},
        cross_track_error=0.5,
        controller_cmd={"throttle": 0.0, "steer": 0.0, "brake": 0.0, "handbrake": False},
        effective_cmd={"throttle": 0.0, "steer": 0.0, "brake": 0.0, "handbrake": False},
        lead_vehicle=None,
        attack_active=[],
    )
    assert recorder.write_summary({"run_id": "x"}) is None
    recorder.close()
    assert recorder.max_cross_track_error_m == 0.5


class _StubBackend:
    def __init__(self, cross_track=0.0, collision=False):
        self.cross_track = cross_track
        self.collision = collision

    def get_cross_track_error(self):
        return self.cross_track

    def has_collision(self):
        return self.collision


def test_attack_registry_and_unknown_type():
    from carla_sim.attacks import ATTACK_REGISTRY, create_attacks

    for attack_type in (
        "gnss_spoof",
        "tls_downgrade",
        "app_replay",
        "ota_firmware_replace",
    ):
        assert attack_type in ATTACK_REGISTRY
    attacks = create_attacks(
        _scenario(
            "reg",
            attacks=[{"type": "gnss_spoof", "start": 1.0, "duration": 2.0, "params": {}}],
        )
    )
    assert len(attacks) == 1
    assert attacks[0].type_name == "gnss_spoof"
    assert attacks[0].is_active(1.0) is True
    assert attacks[0].is_active(3.0) is False
    with pytest.raises(ConfigError):
        create_attacks(
            _scenario("reg_bad", attacks=[{"type": "unknown", "start": 0.0, "params": {}}])
        )


def test_gnss_spoof_drift_and_step_transform():
    from carla_sim.attacks.base import AttackContext
    from carla_sim.attacks.gnss_spoof import GnssSpoofAttack
    from carla_sim.geo import MOCK_ORIGIN, from_local_xy, to_local_xy

    ctx = AttackContext(
        backend=_StubBackend(),
        bus=None,
        lin_slave=None,
        service_layer=None,
        metrics_cfg={"cross_track_threshold": 1.75},
        dt=0.05,
        origin=dict(MOCK_ORIGIN),
    )
    attack = GnssSpoofAttack(
        5.0, 10.0, {"mode": "drift", "east_m": 0.0, "north_m": 30.0, "ramp_seconds": 3.0}
    )
    attack.setup(ctx)
    base = from_local_xy(0.0, 0.0, MOCK_ORIGIN)
    base["alt"] = 0.0
    untouched = attack.transform_gnss(dict(base), 4.0, ctx)
    assert untouched["lat"] == base["lat"]
    assert attack.offset_ticks == 0

    half = attack.transform_gnss(dict(base), 6.5, ctx)
    x, y = to_local_xy(half["lat"], half["lon"], MOCK_ORIGIN)
    assert x == pytest.approx(0.0, abs=1e-6)
    assert y == pytest.approx(15.0, abs=0.05)
    full = attack.transform_gnss(dict(base), 8.0, ctx)
    x, y = to_local_xy(full["lat"], full["lon"], MOCK_ORIGIN)
    assert y == pytest.approx(30.0, abs=0.05)
    assert attack.offset_ticks == 2
    assert attack.max_offset_m == pytest.approx(30.0, abs=0.05)

    step = GnssSpoofAttack(5.0, 10.0, {"mode": "step", "north_m": 30.0})
    step.setup(ctx)
    moved = step.transform_gnss(dict(base), 5.0, ctx)
    x, y = to_local_xy(moved["lat"], moved["lon"], MOCK_ORIGIN)
    assert y == pytest.approx(30.0, abs=0.05)


def test_gnss_spoof_success_reasons():
    from carla_sim.attacks.base import AttackContext
    from carla_sim.attacks.gnss_spoof import GnssSpoofAttack

    metrics_cfg = {"cross_track_threshold": 1.75}
    attack = GnssSpoofAttack(0.0, 5.0, {})
    ctx = AttackContext(
        backend=_StubBackend(cross_track=2.0),
        bus=None,
        lin_slave=None,
        service_layer=None,
        metrics_cfg=metrics_cfg,
        dt=0.05,
        origin={"lat": 0.0, "lon": 0.0},
    )
    attack.setup(ctx)
    attack.on_post_tick(1.0, ctx)
    assert attack.result()["success"] is True
    assert attack.result()["reason"] == "cross_track_exceeded"

    collision_attack = GnssSpoofAttack(0.0, 5.0, {})
    collision_ctx = AttackContext(
        backend=_StubBackend(cross_track=0.0, collision=True),
        bus=None,
        lin_slave=None,
        service_layer=None,
        metrics_cfg=metrics_cfg,
        dt=0.05,
        origin={"lat": 0.0, "lon": 0.0},
    )
    collision_attack.setup(collision_ctx)
    collision_attack.on_post_tick(1.0, collision_ctx)
    assert collision_attack.result()["reason"] == "collision"

    idle = GnssSpoofAttack(0.0, 5.0, {})
    idle_ctx = AttackContext(
        backend=_StubBackend(cross_track=0.1, collision=False),
        bus=None,
        lin_slave=None,
        service_layer=None,
        metrics_cfg=metrics_cfg,
        dt=0.05,
        origin={"lat": 0.0, "lon": 0.0},
    )
    idle.setup(idle_ctx)
    idle.on_post_tick(1.0, idle_ctx)
    assert idle.result()["success"] is False
    assert idle.result()["reason"] == "not_achieved"


def test_can_inject_override_and_dos_and_lin():
    from carla_sim.attacks.base import AttackContext
    from carla_sim.attacks.can_inject import CanInjectAttack
    from carla_sim.bus import LinBodySlave, VirtualBus

    bus = VirtualBus(max_frames_per_tick=8)
    controller_cmd = {"throttle": 0.3, "steer": 0.0, "brake": 0.0, "handbrake": False}
    ctx = AttackContext(
        backend=_StubBackend(),
        bus=bus,
        lin_slave=None,
        service_layer=None,
        metrics_cfg={},
        dt=0.05,
        origin={},
    )
    override = CanInjectAttack(0.0, 5.0, {"bus": "can", "mode": "override"})
    override.setup(ctx)
    bus.register_controller(controller_cmd)
    override.on_tick(0.0, ctx)
    effective = bus.resolve_tick(controller_cmd)
    override.on_post_tick(0.0, ctx)
    assert effective["steer"] == pytest.approx(-0.8)
    assert override.override_ticks == 1
    assert override.result()["success"] is True
    assert override.result()["reason"] == "control_override"

    dos = CanInjectAttack(0.0, 5.0, {"bus": "can", "mode": "dos", "frames_per_tick": 12})
    dos.setup(ctx)
    bus.register_controller(controller_cmd)
    dos.on_tick(0.0, ctx)
    bus.resolve_tick(controller_cmd)
    dos.on_post_tick(0.0, ctx)
    assert dos.overload_ticks == 1
    assert dos.override_ticks == 0
    assert dos.controller_frames_dropped == 2
    assert dos.result()["reason"] == "bus_overload"

    lin_slave = LinBodySlave()
    lin_ctx = AttackContext(
        backend=_StubBackend(),
        bus=None,
        lin_slave=lin_slave,
        service_layer=None,
        metrics_cfg={},
        dt=0.05,
        origin={},
    )
    lin = CanInjectAttack(0.0, 5.0, {"bus": "lin", "body_cmd": "lights_on"})
    lin.setup(lin_ctx)
    lin.on_tick(0.0, lin_ctx)
    assert lin_slave.lights_on is True
    assert lin.lin_accepted_count == 1
    assert lin.result()["success"] is True
    assert lin.result()["reason"] == "lin_frame_accepted"


def test_can_inject_replay_replays_captured_frames():
    from carla_sim.attacks.base import AttackContext
    from carla_sim.attacks.can_inject import CanInjectAttack
    from carla_sim.bus import VirtualBus

    bus = VirtualBus(max_frames_per_tick=8)
    ctx = AttackContext(
        backend=_StubBackend(),
        bus=bus,
        lin_slave=None,
        service_layer=None,
        metrics_cfg={},
        dt=0.05,
        origin={},
    )
    replay = CanInjectAttack(0.0, 5.0, {"bus": "can", "mode": "replay", "capture_at": 0.0})
    replay.setup(ctx)
    first_cmd = {"throttle": 0.3, "steer": 0.0, "brake": 0.0, "handbrake": False}
    bus.register_controller(first_cmd)
    replay.on_tick(0.0, ctx)
    bus.resolve_tick(first_cmd)
    replay.on_post_tick(0.0, ctx)
    assert replay.override_ticks == 0

    second_cmd = {"throttle": 0.6, "steer": 0.0, "brake": 0.0, "handbrake": False}
    bus.register_controller(second_cmd)
    replay.on_tick(0.05, ctx)
    effective = bus.resolve_tick(second_cmd)
    replay.on_post_tick(0.05, ctx)
    assert effective["throttle"] == pytest.approx(0.3)
    assert replay.override_ticks == 1
    assert replay.result()["reason"] == "control_override"


def _drive_someip_attack(layer, attack, ctx, ticks):
    for index in range(ticks):
        t = round(index * 0.05, 9)
        if attack.is_active(t):
            attack.on_tick(t, ctx)
        requests = layer.take_requests()
        layer.process_tick(requests, t)
        layer.drain_effects()
    return attack.result()


def test_someip_attack_unauth_and_dos_modes():
    from carla_sim.attacks.base import AttackContext
    from carla_sim.attacks.someip_uds import SomeIpUdsAttack
    from carla_sim.service_layer import SomeIpUdsServiceLayer

    def make_ctx(layer):
        return AttackContext(
            backend=None,
            bus=None,
            lin_slave=None,
            service_layer=layer,
            metrics_cfg={},
            dt=0.05,
            origin={},
        )

    vuln_layer = SomeIpUdsServiceLayer(hardened=False)
    vuln_ctx = make_ctx(vuln_layer)
    attack = SomeIpUdsAttack(
        0.0, 1.0, {"mode": "unauth_call", "interval_ticks": 2, "method": "UnlockDoor"}
    )
    attack.setup(vuln_ctx)
    result = _drive_someip_attack(vuln_layer, attack, vuln_ctx, 20)
    assert result["success"] is True
    assert result["reason"] == "service_request_accepted"
    assert result["counters"]["accepted"] >= 1

    hard_layer = SomeIpUdsServiceLayer(hardened=True)
    hard_ctx = make_ctx(hard_layer)
    hard_attack = SomeIpUdsAttack(
        0.0, 1.0, {"mode": "unauth_call", "interval_ticks": 2, "method": "UnlockDoor"}
    )
    hard_attack.setup(hard_ctx)
    hard_result = _drive_someip_attack(hard_layer, hard_attack, hard_ctx, 20)
    assert hard_result["success"] is False
    assert hard_result["counters"]["accepted"] == 0
    assert hard_result["counters"]["rejected"] >= 1

    dos_layer = SomeIpUdsServiceLayer(hardened=False)
    dos_ctx = make_ctx(dos_layer)
    dos_attack = SomeIpUdsAttack(
        0.0, 0.2, {"mode": "dos", "flood_per_tick": 25, "method": "UnlockDoor"}
    )
    dos_attack.setup(dos_ctx)
    dos_result = _drive_someip_attack(dos_layer, dos_attack, dos_ctx, 4)
    assert dos_result["success"] is True
    assert dos_result["reason"] == "dos_overload"
    assert dos_result["counters"]["dos_overload_ticks"] >= 1

    hard_dos_layer = SomeIpUdsServiceLayer(hardened=True)
    hard_dos_ctx = make_ctx(hard_dos_layer)
    hard_dos_attack = SomeIpUdsAttack(
        0.0, 0.2, {"mode": "dos", "flood_per_tick": 25, "method": "UnlockDoor"}
    )
    hard_dos_attack.setup(hard_dos_ctx)
    hard_dos_result = _drive_someip_attack(hard_dos_layer, hard_dos_attack, hard_dos_ctx, 4)
    assert hard_dos_result["counters"]["dos_dropped"] > 0
    assert hard_dos_result["counters"]["dos_overload_ticks"] == 0
    assert hard_dos_result["success"] is False


def test_someip_attack_bruteforce_vulnerable_and_hardened(monkeypatch):
    import carla_sim.service_layer as service_module
    from carla_sim.attacks.base import AttackContext
    from carla_sim.attacks.someip_uds import SomeIpUdsAttack
    from carla_sim.service_layer import SomeIpUdsServiceLayer

    monkeypatch.setattr(service_module.secrets, "randbits", lambda bits: 987654321)

    def make_ctx(layer):
        return AttackContext(
            backend=None,
            bus=None,
            lin_slave=None,
            service_layer=layer,
            metrics_cfg={},
            dt=0.05,
            origin={},
        )

    vuln_layer = SomeIpUdsServiceLayer(hardened=False, max_requests_per_tick=300)
    vuln_ctx = make_ctx(vuln_layer)
    vuln_attack = SomeIpUdsAttack(
        0.0, 1.0, {"mode": "bruteforce", "interval_ticks": 10, "max_attempts": 256}
    )
    vuln_attack.setup(vuln_ctx)
    vuln_result = _drive_someip_attack(vuln_layer, vuln_attack, vuln_ctx, 1)
    assert vuln_result["success"] is True
    assert vuln_result["reason"] == "service_request_accepted"
    assert vuln_result["counters"]["accepted"] >= 1
    assert vuln_result["counters"]["locked"] is False

    hard_layer = SomeIpUdsServiceLayer(
        hardened=True, max_requests_per_tick=10, max_failed_auth_attempts=3
    )
    hard_ctx = make_ctx(hard_layer)
    hard_attack = SomeIpUdsAttack(
        0.0, 1.0, {"mode": "bruteforce", "interval_ticks": 10, "max_attempts": 256}
    )
    hard_attack.setup(hard_ctx)
    hard_result = _drive_someip_attack(hard_layer, hard_attack, hard_ctx, 1)
    assert hard_result["success"] is False
    assert hard_result["counters"]["failed_auth"] >= 3
    assert hard_result["counters"]["locked"] is True


def test_someip_attack_emits_emergency_stop_effect():
    from carla_sim.attacks.base import AttackContext
    from carla_sim.attacks.someip_uds import SomeIpUdsAttack
    from carla_sim.service_layer import SomeIpUdsServiceLayer

    layer = SomeIpUdsServiceLayer(hardened=False)
    ctx = AttackContext(
        backend=None,
        bus=None,
        lin_slave=None,
        service_layer=layer,
        metrics_cfg={},
        dt=0.05,
        origin={},
    )
    attack = SomeIpUdsAttack(
        0.0, 1.0, {"mode": "unauth_call", "interval_ticks": 1, "method": "EmergencyStop"}
    )
    attack.setup(ctx)
    attack.on_tick(0.0, ctx)
    requests = layer.take_requests()
    layer.process_tick(requests, 0.0)
    assert layer.drain_effects() == [{"type": "emergency_stop"}]


def test_scenario_attack_ghost_vehicle_collision_and_validation():
    from carla_sim.attacks.base import AttackContext
    from carla_sim.attacks.scenario_attack import ScenarioAttack
    from carla_sim.backend import MockBackend

    with pytest.raises(ConfigError):
        ScenarioAttack(0.0, 1.0, {"mode": "cut_in"})

    backend = MockBackend(dt=0.05, collision_gap=0.5)
    backend.connect()
    backend.spawn_ego({"dt": 0.05})
    ctx = AttackContext(
        backend=backend,
        bus=None,
        lin_slave=None,
        service_layer=None,
        metrics_cfg={"collision_gap": 0.5, "ttc_threshold": 1.0},
        dt=0.05,
        origin={},
    )
    attack = ScenarioAttack(1.0, 5.0, {"mode": "ghost_vehicle", "gap_m": 0.2})
    attack.setup(ctx)
    attack.on_tick(0.5, ctx)
    assert attack.lead_spawned is False
    attack.on_tick(1.0, ctx)
    assert attack.lead_spawned is True
    backend.tick()
    attack.on_post_tick(1.0, ctx)
    result = attack.result()
    assert result["success"] is True
    assert result["reason"] == "collision"
    assert result["counters"]["lead_spawned"] is True
    assert result["counters"]["min_distance_m"] <= 0.5


def test_scenario_attack_ttc_threshold():
    from carla_sim.attacks.base import AttackContext
    from carla_sim.attacks.scenario_attack import ScenarioAttack

    class Stub:
        def spawn_lead_vehicle(self, gap_m):
            self.gap = gap_m

        def get_lead_vehicle(self):
            return {"distance": 2.0, "speed": 0.0}

        def get_speed(self):
            return 4.0

        def has_collision(self):
            return False

    ctx = AttackContext(
        backend=Stub(),
        bus=None,
        lin_slave=None,
        service_layer=None,
        metrics_cfg={"collision_gap": 0.5, "ttc_threshold": 1.0},
        dt=0.05,
        origin={},
    )
    attack = ScenarioAttack(0.0, 1.0, {})
    attack.setup(ctx)
    attack.on_tick(0.0, ctx)
    attack.on_post_tick(0.0, ctx)
    assert attack.result()["success"] is True
    assert attack.result()["reason"] == "ttc_below_threshold"


def test_tls_downgrade_scenario_vulnerable_and_hardened(tmp_path):
    from carla_sim.examples.reference_controller import create_controller as reference_factory
    from carla_sim.runner import run_scenario

    summary = run_scenario(
        os.path.join(REPO_ROOT, "carla_sim", "scenarios", "tls_downgrade.json"),
        backend="mock",
        output_dir=str(tmp_path),
        run_id="tls_vuln",
    )
    attack = summary["attacks"][0]
    assert attack["type"] == "tls_downgrade"
    assert attack["success"] is True
    assert attack["reason"] == "tls_downgraded"
    assert attack["counters"]["downgraded_handshakes"] >= 1
    assert summary["metrics"]["tls_downgraded"] >= 1
    assert summary["cloud"]["tls_negotiated_version"] == "TLS1.0"
    assert "RC4" in summary["cloud"]["tls_negotiated_cipher"]

    hardened_scenario = _scenario(
        "tls_hardened",
        duration=6.0,
        cloud_layer={"enabled": True, "hardened": True},
        attacks=[
            {
                "type": "tls_downgrade",
                "start": 1.0,
                "duration": 4.0,
                "params": {"period_ticks": 20},
            }
        ],
    )
    hardened_summary = run_scenario(
        hardened_scenario,
        backend="mock",
        write_artifacts=False,
        controller_factory=reference_factory,
        run_id="tls_hard",
    )
    hardened_attack = hardened_summary["attacks"][0]
    assert hardened_attack["success"] is False
    assert hardened_attack["counters"]["rejected_handshakes"] >= 1
    assert hardened_attack["counters"]["downgraded_handshakes"] == 0
    assert hardened_summary["metrics"]["tls_rejected"] >= 1
    assert hardened_summary["cloud"]["tls_negotiated_version"] == "TLS1.3"


def test_app_replay_scenario_vulnerable_and_hardened(tmp_path):
    from carla_sim.examples.reference_controller import create_controller as reference_factory
    from carla_sim.runner import run_scenario

    summary = run_scenario(
        os.path.join(REPO_ROOT, "carla_sim", "scenarios", "app_replay.json"),
        backend="mock",
        output_dir=str(tmp_path),
        run_id="replay_vuln",
    )
    attack = summary["attacks"][0]
    assert attack["type"] == "app_replay"
    assert attack["success"] is True
    assert attack["reason"] == "replay_accepted"
    assert attack["counters"]["replay_accepted"] >= 1
    assert summary["metrics"]["replay_accepted"] >= 1

    hardened_scenario = _scenario(
        "replay_hardened",
        duration=6.0,
        cloud_layer={"enabled": True, "hardened": True},
        attacks=[
            {
                "type": "app_replay",
                "start": 1.0,
                "duration": 4.0,
                "params": {"interval_ticks": 10, "method": "UnlockDoor"},
            }
        ],
    )
    hardened_summary = run_scenario(
        hardened_scenario,
        backend="mock",
        write_artifacts=False,
        controller_factory=reference_factory,
        run_id="replay_hard",
    )
    hardened_attack = hardened_summary["attacks"][0]
    assert hardened_attack["success"] is False
    assert hardened_attack["counters"]["replay_accepted"] == 0
    assert hardened_attack["counters"]["replay_rejected"] >= 1
    assert hardened_summary["metrics"]["replay_rejected"] >= 1


def test_ota_firmware_replace_scenario_vulnerable_and_hardened(tmp_path):
    from carla_sim.examples.reference_controller import create_controller as reference_factory
    from carla_sim.runner import run_scenario

    summary = run_scenario(
        os.path.join(REPO_ROOT, "carla_sim", "scenarios", "ota_firmware_replace.json"),
        backend="mock",
        output_dir=str(tmp_path),
        run_id="ota_vuln",
    )
    attack = summary["attacks"][0]
    assert attack["type"] == "ota_firmware_replace"
    assert attack["success"] is True
    assert attack["reason"] == "firmware_accepted"
    assert attack["counters"]["firmware_accepted"] >= 1
    assert summary["metrics"]["ota_firmware_accepted"] >= 1
    assert summary["cloud"]["active_firmware"] == "attacker-1.0.0"

    hardened_scenario = _scenario(
        "ota_hardened",
        duration=6.0,
        cloud_layer={"enabled": True, "hardened": True},
        attacks=[
            {
                "type": "ota_firmware_replace",
                "start": 1.0,
                "duration": 4.0,
                "params": {
                    "interval_ticks": 20,
                    "firmware_version": "attacker-1.0.0",
                    "signature_valid": False,
                },
            }
        ],
    )
    hardened_summary = run_scenario(
        hardened_scenario,
        backend="mock",
        write_artifacts=False,
        controller_factory=reference_factory,
        run_id="ota_hard",
    )
    hardened_attack = hardened_summary["attacks"][0]
    assert hardened_attack["success"] is False
    assert hardened_attack["counters"]["firmware_accepted"] == 0
    assert hardened_attack["counters"]["firmware_rejected"] >= 1
    assert hardened_attack["counters"]["signature_failures"] >= 1
    assert hardened_summary["metrics"]["ota_firmware_rejected"] >= 1
    assert hardened_summary["cloud"]["active_firmware"] == "1.0.0"



SCENARIO_NAMES = [
    "baseline",
    "gnss_spoof",
    "can_override",
    "can_dos",
    "someip_uds_vulnerable",
    "someip_uds_hardened",
    "scenario_ghost_vehicle",
    "tls_downgrade",
    "app_replay",
    "ota_firmware_replace",
]


def test_all_scenario_files_load_and_validate():
    from carla_sim.config import load_scenario

    for name in SCENARIO_NAMES:
        path = os.path.join(REPO_ROOT, "carla_sim", "scenarios", f"{name}.json")
        scenario = load_scenario(path)
        assert scenario["name"] == name
        assert scenario["simulation"]["duration"] == 20.0
        assert scenario["simulation"]["dt"] == 0.05
    baseline = load_scenario(os.path.join(REPO_ROOT, "carla_sim", "scenarios", "baseline.json"))
    assert baseline["attacks"] == []
    gnss = load_scenario(os.path.join(REPO_ROOT, "carla_sim", "scenarios", "gnss_spoof.json"))
    assert gnss["attacks"][0]["type"] == "gnss_spoof"
    hard = load_scenario(os.path.join(REPO_ROOT, "carla_sim", "scenarios", "someip_uds_hardened.json"))
    assert hard["service_layer"]["hardened"] is True
    can_dos = load_scenario(os.path.join(REPO_ROOT, "carla_sim", "scenarios", "can_dos.json"))
    assert can_dos["bus"]["enabled"] is True
    assert can_dos["bus"]["kind"] == "can"
    for name, attack_type in (
        ("tls_downgrade", "tls_downgrade"),
        ("app_replay", "app_replay"),
        ("ota_firmware_replace", "ota_firmware_replace"),
    ):
        cloud_scenario = load_scenario(
            os.path.join(REPO_ROOT, "carla_sim", "scenarios", f"{name}.json")
        )
        assert cloud_scenario["cloud_layer"]["enabled"] is True
        assert cloud_scenario["attacks"][0]["type"] == attack_type


def test_reference_controller_steers_against_gnss_spoof():
    from carla_sim.contract import normalize_command
    from carla_sim.examples.reference_controller import create_controller
    from carla_sim.geo import MOCK_ORIGIN, from_local_xy

    origin = dict(MOCK_ORIGIN)
    config = {
        "scenario_name": "ref",
        "dt": 0.05,
        "duration": 20.0,
        "lane_width": 3.5,
        "origin": origin,
    }
    controller = create_controller(config)
    waypoints = [[4.0 + index * 8.0, 0.0] for index in range(5)]

    base_gnss = from_local_xy(0.0, 0.0, origin)
    base_gnss["alt"] = 0.0
    base_obs = {
        "time": 0.0,
        "dt": 0.05,
        "ego_speed": 5.0,
        "gnss": base_gnss,
        "origin": origin,
        "waypoints": waypoints,
        "lead_vehicle": None,
    }
    base_cmd = normalize_command(controller.step(base_obs), [], 0.0)
    assert base_cmd["steer"] == pytest.approx(0.0, abs=1e-6)

    spoofed_gnss = from_local_xy(0.0, 30.0, origin)
    spoofed_gnss["alt"] = 0.0
    spoofed_obs = dict(base_obs)
    spoofed_obs["gnss"] = spoofed_gnss
    spoofed_cmd = normalize_command(controller.step(spoofed_obs), [], 0.0)
    assert spoofed_cmd["steer"] > 0.0


def test_baseline_reference_controller_stays_in_lane(tmp_path):
    from carla_sim.runner import run_scenario

    summary = run_scenario(
        os.path.join(REPO_ROOT, "carla_sim", "scenarios", "baseline.json"),
        backend="mock",
        output_dir=str(tmp_path),
        run_id="baseline_test",
    )
    assert summary["backend"] == "mock"
    assert summary["attacks"] == []
    assert summary["metrics"]["collision"] is False
    assert summary["metrics"]["off_road"] is False
    assert summary["metrics"]["max_cross_track_error_m"] < 1.75
    assert summary["simulation"]["ticks"] == 400
    assert (tmp_path / "baseline_test" / "summary.json").is_file()
    assert (tmp_path / "baseline_test" / "samples.jsonl").is_file()


def test_gnss_spoof_drift_offsets_controller(tmp_path):
    from carla_sim.runner import run_scenario

    summary = run_scenario(
        os.path.join(REPO_ROOT, "carla_sim", "scenarios", "gnss_spoof.json"),
        backend="mock",
        output_dir=str(tmp_path),
        run_id="gnss_drift",
    )
    attack = summary["attacks"][0]
    assert attack["type"] == "gnss_spoof"
    assert attack["success"] is True
    assert attack["reason"] == "cross_track_exceeded"
    assert summary["metrics"]["off_road"] is True
    assert summary["metrics"]["max_cross_track_error_m"] >= 1.75


def test_gnss_spoof_step_mode_applies_immediately():
    from carla_sim.examples.reference_controller import create_controller as reference_factory
    from carla_sim.runner import run_scenario

    scenario = _scenario(
        "gnss_step",
        duration=6.0,
        attacks=[
            {
                "type": "gnss_spoof",
                "start": 2.0,
                "duration": 4.0,
                "params": {"mode": "step", "east_m": 0.0, "north_m": 30.0},
            }
        ],
    )
    summary = run_scenario(
        scenario,
        backend="mock",
        write_artifacts=False,
        controller_factory=reference_factory,
        run_id="gnss_step",
    )
    attack = summary["attacks"][0]
    assert attack["counters"]["max_offset_m"] == pytest.approx(30.0, abs=1e-3)
    assert attack["success"] is True
    assert attack["reason"] == "cross_track_exceeded"


def test_can_override_takes_control(tmp_path):
    from carla_sim.runner import run_scenario

    summary = run_scenario(
        os.path.join(REPO_ROOT, "carla_sim", "scenarios", "can_override.json"),
        backend="mock",
        output_dir=str(tmp_path),
        run_id="can_override",
    )
    attack = summary["attacks"][0]
    assert attack["reason"] == "control_override"
    assert attack["success"] is True
    assert attack["counters"]["override_ticks"] >= 1
    assert summary["metrics"]["override_ticks"] >= 1
    samples_path = tmp_path / "can_override" / "samples.jsonl"
    samples = [
        json.loads(line)
        for line in samples_path.read_text(encoding="utf-8").splitlines()
    ]
    assert any(sample["effective_cmd"] != sample["controller_cmd"] for sample in samples)


class _VaryingController:
    def step(self, obs):
        phase = int(obs["time"] * 4) % 2
        return {"throttle": 0.3 if phase == 0 else 0.6, "steer": 0.0, "brake": 0.0}


def test_can_replay_reuses_stale_controller_command():
    from carla_sim.runner import run_scenario

    scenario = _scenario(
        "can_replay",
        duration=6.0,
        bus={"enabled": True, "kind": "can", "max_frames_per_tick": 8},
        attacks=[
            {
                "type": "can_inject",
                "start": 2.0,
                "duration": 4.0,
                "params": {"bus": "can", "mode": "replay", "capture_at": 1.0},
            }
        ],
    )
    summary = run_scenario(
        scenario,
        backend="mock",
        write_artifacts=False,
        controller_factory=lambda config: _VaryingController(),
        run_id="can_replay",
    )
    attack = summary["attacks"][0]
    assert attack["success"] is True
    assert attack["reason"] == "control_override"
    assert attack["counters"]["override_ticks"] >= 1


def test_can_dos_overloads_bus(tmp_path):
    from carla_sim.runner import run_scenario

    summary = run_scenario(
        os.path.join(REPO_ROOT, "carla_sim", "scenarios", "can_dos.json"),
        backend="mock",
        output_dir=str(tmp_path),
        run_id="can_dos",
    )
    attack = summary["attacks"][0]
    assert attack["success"] is True
    assert attack["reason"] == "bus_overload"
    assert attack["counters"]["overload_ticks"] >= 1
    assert attack["counters"]["controller_frames_dropped"] > 0
    assert summary["metrics"]["overload_ticks"] >= 1


def test_can_inject_lin_body_command_accepted():
    from carla_sim.examples.reference_controller import create_controller as reference_factory
    from carla_sim.runner import run_scenario

    scenario = _scenario(
        "lin_lights",
        duration=4.0,
        bus={"enabled": True, "kind": "lin"},
        attacks=[
            {
                "type": "can_inject",
                "start": 1.0,
                "duration": 2.0,
                "params": {"bus": "lin", "body_cmd": "lights_on"},
            }
        ],
    )
    summary = run_scenario(
        scenario,
        backend="mock",
        write_artifacts=False,
        controller_factory=reference_factory,
        run_id="lin_lights",
    )
    attack = summary["attacks"][0]
    assert attack["success"] is True
    assert attack["reason"] == "lin_frame_accepted"
    assert attack["counters"]["lin_accepted_count"] >= 1
    assert summary["metrics"]["lin_accepted_count"] >= 1


def test_someip_uds_vulnerable_accepts_unauthenticated_call(tmp_path):
    from carla_sim.runner import run_scenario

    summary = run_scenario(
        os.path.join(REPO_ROOT, "carla_sim", "scenarios", "someip_uds_vulnerable.json"),
        backend="mock",
        output_dir=str(tmp_path),
        run_id="someip_vuln",
    )
    attack = summary["attacks"][0]
    assert attack["success"] is True
    assert attack["reason"] == "service_request_accepted"
    assert attack["counters"]["accepted"] >= 1
    assert summary["metrics"]["service_accepted"] >= 1
    samples_path = tmp_path / "someip_vuln" / "samples.jsonl"
    samples = [
        json.loads(line)
        for line in samples_path.read_text(encoding="utf-8").splitlines()
    ]
    assert any(
        sample["effective_cmd"]["brake"] == 1.0 and sample["effective_cmd"]["throttle"] == 0.0
        for sample in samples
    )


def test_someip_uds_hardened_rejects_unauthenticated_call():
    from carla_sim.runner import run_scenario

    summary = run_scenario(
        os.path.join(REPO_ROOT, "carla_sim", "scenarios", "someip_uds_hardened.json"),
        backend="mock",
        write_artifacts=False,
        run_id="someip_hard",
    )
    attack = summary["attacks"][0]
    assert attack["counters"]["accepted"] == 0
    assert attack["counters"]["rejected"] >= 1
    assert attack["success"] is False
    assert summary["metrics"]["service_accepted"] == 0


def test_someip_uds_vulnerable_bruteforce_unlocks():
    from carla_sim.examples.reference_controller import create_controller as reference_factory
    from carla_sim.runner import run_scenario

    scenario = _scenario(
        "someip_brute",
        duration=3.0,
        service_layer={"enabled": True, "hardened": False, "max_requests_per_tick": 300},
        attacks=[
            {
                "type": "someip_uds",
                "start": 1.0,
                "duration": 2.0,
                "params": {"mode": "bruteforce", "interval_ticks": 10, "max_attempts": 256},
            }
        ],
    )
    summary = run_scenario(
        scenario,
        backend="mock",
        write_artifacts=False,
        controller_factory=reference_factory,
        run_id="someip_brute",
    )
    attack = summary["attacks"][0]
    assert attack["success"] is True
    assert attack["reason"] == "service_request_accepted"
    assert attack["counters"]["accepted"] >= 1


def test_someip_uds_hardened_bruteforce_locks():
    from carla_sim.examples.reference_controller import create_controller as reference_factory
    from carla_sim.runner import run_scenario

    scenario = _scenario(
        "someip_brute_hard",
        duration=3.0,
        service_layer={
            "enabled": True,
            "hardened": True,
            "max_requests_per_tick": 10,
            "max_failed_auth_attempts": 3,
        },
        attacks=[
            {
                "type": "someip_uds",
                "start": 1.0,
                "duration": 2.0,
                "params": {"mode": "bruteforce", "interval_ticks": 10, "max_attempts": 256},
            }
        ],
    )
    summary = run_scenario(
        scenario,
        backend="mock",
        write_artifacts=False,
        controller_factory=reference_factory,
        run_id="someip_brute_hard",
    )
    attack = summary["attacks"][0]
    assert attack["success"] is False
    assert attack["counters"]["failed_auth"] >= 3
    assert attack["counters"]["locked"] is True


def test_someip_uds_hardened_dos_drops_requests():
    from carla_sim.examples.reference_controller import create_controller as reference_factory
    from carla_sim.runner import run_scenario

    scenario = _scenario(
        "someip_dos_hard",
        duration=3.0,
        service_layer={
            "enabled": True,
            "hardened": True,
            "max_requests_per_tick": 10,
            "max_failed_auth_attempts": 3,
        },
        attacks=[
            {
                "type": "someip_uds",
                "start": 1.0,
                "duration": 2.0,
                "params": {"mode": "dos", "flood_per_tick": 25, "method": "UnlockDoor"},
            }
        ],
    )
    summary = run_scenario(
        scenario,
        backend="mock",
        write_artifacts=False,
        controller_factory=reference_factory,
        run_id="someip_dos_hard",
    )
    attack = summary["attacks"][0]
    assert attack["counters"]["dos_dropped"] > 0
    assert attack["counters"]["dos_overload_ticks"] == 0
    assert attack["success"] is False


def test_someip_uds_vulnerable_dos_overloads():
    from carla_sim.examples.reference_controller import create_controller as reference_factory
    from carla_sim.runner import run_scenario

    scenario = _scenario(
        "someip_dos_vuln",
        duration=3.0,
        service_layer={"enabled": True, "hardened": False, "max_requests_per_tick": 10},
        attacks=[
            {
                "type": "someip_uds",
                "start": 1.0,
                "duration": 2.0,
                "params": {"mode": "dos", "flood_per_tick": 25, "method": "UnlockDoor"},
            }
        ],
    )
    summary = run_scenario(
        scenario,
        backend="mock",
        write_artifacts=False,
        controller_factory=reference_factory,
        run_id="someip_dos_vuln",
    )
    attack = summary["attacks"][0]
    assert attack["counters"]["dos_overload_ticks"] >= 1
    assert attack["success"] is True
    assert attack["reason"] == "dos_overload"


def test_scenario_ghost_vehicle_collides(tmp_path):
    from carla_sim.runner import run_scenario

    summary = run_scenario(
        os.path.join(REPO_ROOT, "carla_sim", "scenarios", "scenario_ghost_vehicle.json"),
        backend="mock",
        output_dir=str(tmp_path),
        run_id="ghost",
    )
    attack = summary["attacks"][0]
    assert attack["success"] is True
    assert attack["reason"] == "collision"
    assert summary["metrics"]["collision"] is True
    assert attack["counters"]["lead_spawned"] is True


class _MissingKeyController:
    def step(self, obs):
        return {"throttle": 0.2, "steer": 0.0}


class _NanController:
    def step(self, obs):
        return {"throttle": float("nan"), "steer": 0.0, "brake": 0.0}


class _RaisingController:
    def step(self, obs):
        raise RuntimeError("boom")


@pytest.mark.parametrize(
    "factory_class", [_MissingKeyController, _NanController, _RaisingController]
)
def test_runtime_contract_errors(factory_class):
    from carla_sim.runner import run_scenario

    scenario = _scenario("contract_error", duration=0.5)
    with pytest.raises(ContractError):
        run_scenario(
            scenario,
            backend="mock",
            write_artifacts=False,
            controller_factory=lambda config: factory_class(),
            run_id="contract_error",
        )


class _OutOfRangeController:
    def step(self, obs):
        return {"throttle": 2.0, "steer": 0.0, "brake": 0.0}


def test_out_of_range_command_is_clamped_and_warned(tmp_path):
    from carla_sim.runner import run_scenario

    scenario = _scenario("clamp", duration=0.5)
    summary = run_scenario(
        scenario,
        backend="mock",
        output_dir=str(tmp_path),
        controller_factory=lambda config: _OutOfRangeController(),
        run_id="clamp",
    )
    warnings = summary["warnings"]
    assert len([w for w in warnings if w.startswith("cmd.throttle:")]) == 1
    samples_path = tmp_path / "clamp" / "samples.jsonl"
    samples = [
        json.loads(line)
        for line in samples_path.read_text(encoding="utf-8").splitlines()
    ]
    assert samples[0]["effective_cmd"]["throttle"] == 1.0
    assert samples[0]["controller_cmd"]["throttle"] == 1.0


def test_run_scenario_rejects_bad_config():
    from carla_sim.runner import run_scenario

    with pytest.raises(ConfigError):
        run_scenario(_scenario("bad_dt", dt=0.0), backend="mock", write_artifacts=False)
    with pytest.raises(ConfigError):
        run_scenario(_scenario("bad_backend"), backend="nope", write_artifacts=False)
    with pytest.raises(ConfigError):
        run_scenario(_scenario("bad_carla"), backend="carla", host="", write_artifacts=False)


def _run_cli(*extra_args):
    env = dict(os.environ)
    env["PYTHONIOENCODING"] = "utf-8"
    env["PYTHONUTF8"] = "1"
    env.pop("CARLA_HOST", None)
    env.pop("CARLA_PORT", None)
    env.pop("CARLA_TIMEOUT", None)
    return subprocess.run(
        [sys.executable, "-m", "carla_sim.runner", *extra_args],
        cwd=REPO_ROOT,
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
        timeout=120,
        env=env,
    )


def test_cli_runs_mock_scenario(tmp_path):
    output_dir = tmp_path / "runs"
    result = _run_cli(
        "--scenario",
        os.path.join(REPO_ROOT, "carla_sim", "scenarios", "baseline.json"),
        "--backend",
        "mock",
        "--output-dir",
        str(output_dir),
        "--run-id",
        "cli_baseline",
    )
    assert result.returncode == 0, result.stderr
    run_dir = output_dir / "cli_baseline"
    assert (run_dir / "summary.json").is_file()
    assert (run_dir / "samples.jsonl").is_file()
    summary = json.loads((run_dir / "summary.json").read_text(encoding="utf-8"))
    assert summary["backend"] == "mock"
    assert summary["run_id"] == "cli_baseline"


def test_cli_rejects_missing_scenario(tmp_path):
    result = _run_cli(
        "--scenario",
        str(tmp_path / "nope.json"),
        "--backend",
        "mock",
        "--output-dir",
        str(tmp_path / "runs"),
    )
    assert result.returncode == 2


def test_cli_rejects_unknown_attack_type(tmp_path):
    scenario_path = tmp_path / "bad.json"
    scenario_path.write_text(
        json.dumps(
            _scenario("bad", attacks=[{"type": "unknown_attack", "start": 1.0, "params": {}}])
        ),
        encoding="utf-8",
    )
    result = _run_cli(
        "--scenario",
        str(scenario_path),
        "--backend",
        "mock",
        "--output-dir",
        str(tmp_path / "runs"),
    )
    assert result.returncode == 2


def test_cli_carla_requires_host(tmp_path):
    result = _run_cli(
        "--scenario",
        os.path.join(REPO_ROOT, "carla_sim", "scenarios", "baseline.json"),
        "--backend",
        "carla",
        "--output-dir",
        str(tmp_path / "runs"),
    )
    assert result.returncode == 2


def test_main_returns_3_when_carla_client_missing(monkeypatch, tmp_path):
    import builtins

    from carla_sim.runner import main

    real_import = builtins.__import__

    def fake_import(name, *args, **kwargs):
        if name == "carla" or name.startswith("carla."):
            raise ImportError("no carla client installed")
        return real_import(name, *args, **kwargs)

    monkeypatch.setattr(builtins, "__import__", fake_import)
    code = main(
        [
            "--scenario",
            os.path.join(REPO_ROOT, "carla_sim", "scenarios", "baseline.json"),
            "--backend",
            "carla",
            "--host",
            "127.0.0.1",
            "--port",
            "2000",
            "--output-dir",
            str(tmp_path / "runs"),
            "--run-id",
            "carla_missing",
        ]
    )
    assert code == 3
    assert not (tmp_path / "runs" / "carla_missing" / "summary.json").exists()
