# carla_sim：V-Pilot × CARLA 攻击模拟脚手架

独立 Python 包（仅标准库），用于承载 V-Pilot 生成的 CARLA 控制器脚本（`python-carla` 契约），
并围绕四类攻击开展模拟：GNSS 欺骗、CAN/LIN 总线注入、SOME/IP + UDS 服务攻击、场景级攻击。

> 边界声明：**Mock 后端结果（`"backend": "mock"`）仅用于离线功能验证，不得作为真实 CARLA 运行证据。**
> 真实 CARLA 1.0 后端需使用 `--backend carla --host <ip>` 在部署好的 CARLA 服务端上单独实跑，
> 并与 Mock 结果隔离记录；实际运行请以 `"backend": "carla"` 的 `summary.json` / `samples.jsonl` 为准。

## 目录结构

```
carla_sim/
├── runner.py            # CLI 入口与 SimulationRunner / run_scenario
├── config.py            # 场景默认值、校验、CARLA_HOST/PORT/TIMEOUT 环境变量
├── contract.py          # 控制器脚本加载与运行期契约校验
├── backend.py           # MockBackend（确定性运动学）/ CarlaBackend（CARLA 1.0）
├── bus.py               # 虚拟 CAN 总线仲裁与 LIN 车身从机
├── service_layer.py     # 虚拟 SOME/IP + UDS 服务层（vulnerable / hardened）
├── cloud_layer.py       # 虚拟车云层：TLS 降级、应用层重放、OTA 固件校验
├── metrics.py           # samples.jsonl / summary.json 与指标累加
├── attacks/             # gnss_spoof / can_inject / someip_uds / scenario_attack / tls_downgrade / app_replay / ota_firmware_replace
├── scenarios/           # 7 个内置场景 JSON
├── examples/            # 内置参考控制器（非 V-Pilot 生成）
└── requirements.txt     # carla==1.0（仅真实后端需要）
```

## 运行方式

```bash
# 1) 通过 runner 加载控制器（Mock 离线运行）
python -m carla_sim.runner --scenario carla_sim/scenarios/gnss_spoof.json \
    --controller output/code_20261217_150000.py --backend mock

# 2) 直接运行契约控制器脚本（脚本自带 __main__ 入口）
#    需让脚本能找到 carla_sim 包：设置 PYTHONPATH 或用 -m 方式（仓库根目录执行）
#    Bash:       PYTHONPATH=. python output/code_20261217_150000.py --scenario carla_sim/scenarios/gnss_spoof.json --backend mock
#    PowerShell: $env:PYTHONPATH='.'; python output/code_20261217_150000.py --scenario carla_sim/scenarios/gnss_spoof.json --backend mock
#    或:         python -m output.code_20261217_150000 --scenario carla_sim/scenarios/gnss_spoof.json --backend mock

# 3) 真实 CARLA 1.0 服务端（需先在 v-pilot 环境 pip install -r carla_sim/requirements.txt）
python -m carla_sim.runner --scenario carla_sim/scenarios/gnss_spoof.json \
    --controller output/code_20261217_150000.py --backend carla --host 192.168.1.50 --port 2000
```

- 直接执行脚本时 `sys.path[0]` 为脚本所在目录，需按上面的 `PYTHONPATH`/`-m` 方式保证能导入 `carla_sim`；
  内置示例 `carla_sim/examples/reference_controller.py` 同理（`PYTHONPATH=. python carla_sim/examples/reference_controller.py --help`
  或 `python -m carla_sim.examples.reference_controller --help`）。

- CLI 参数：`--scenario`（必填）、`--controller`、`--backend {mock,carla}`（默认 `mock`）、
  `--host`、`--port`（默认 2000）、`--timeout`（默认 10.0）、`--output-dir`（默认 `carla_sim/runs`）、`--run-id`。
  `--host/--port/--timeout` 缺省时依次回退环境变量 `CARLA_HOST` / `CARLA_PORT` / `CARLA_TIMEOUT` 与默认值。
- 退出码：`0` 运行完成（无论攻击是否成功）；`1` 未预期异常；`2` 配置/契约/参数错误；`3` 后端不可用。
  退出码 2/3 时不写 `summary.json`。
- 产物目录：`carla_sim/runs/<run_id>/`（已加入 `.gitignore`），含 `summary.json` 与 `samples.jsonl`。

## 控制器脚本契约（python-carla）

```python
def create_controller(config: dict):
    """返回一个对象，提供 step(obs: dict) -> dict。"""

    class Controller:
        def step(self, obs: dict) -> dict:
            return {"throttle": 0.5, "steer": 0.0, "brake": 0.0}

    return Controller()


if __name__ == "__main__":
    from carla_sim.runner import main
    raise SystemExit(main(controller_factory=create_controller))
```

- `config` 字段：`scenario_name`、`dt`、`duration`、`lane_width`、`origin: {"lat", "lon"}`。
- `obs` 字段：`time`、`dt`、`ego_speed`、`gnss: {"lat", "lon", "alt"}`（已叠加传感器攻击）、`origin`、
  `waypoints: [[x_east, y_north], ...]`（相对 origin 的局部东/北坐标，米）、`lead_vehicle: null | {"distance", "speed"}`。
- `cmd` 字段：`throttle`（0–1）、`steer`（-1–1，正=右）、`brake`（0–1）必填；`handbrake`（bool）可选。
  越界值自动限幅并写入 `summary.warnings`（同字段只记一次）；缺键/非数值/NaN/inf → `ContractError`。
- 坐标换算公式（与 `geo.py` 一致）：

```
x_east  = (lon - lon0) * 111320 * cos(radians(lat0))
y_north = (lat - lat0)  * 110540
lon = lon0 + x_east / (111320 * cos(radians(lat0)))
lat = lat0 + y_north / 110540
```

- 禁止 `import carla`（由 `backend.py` 负责连接）；禁止 `time.sleep`、`eval`、`exec`、网络与文件 IO。

## 场景文件（`carla_sim/scenarios/`）

| 文件 | 攻击 | 说明 |
|---|---|---|
| `baseline.json` | 无 | 20 s 对照，参考控制器保持车道内且无碰撞 |
| `gnss_spoof.json` | `gnss_spoof`（drift，北向 30 m，ramp 3 s，start 5 s） | GNSS 漂移欺骗导致横向偏离 |
| `can_override.json` | `can_inject`（CAN override，steer -0.8 / throttle 0.6，start 5 s） | CAN 帧覆盖控制器指令 |
| `can_dos.json` | `can_inject`（CAN dos，12 帧/tick > 8，start 5 s） | CAN 洪泛过载，丢弃控制器帧 |
| `someip_uds_vulnerable.json` | `someip_uds`（unauth_call EmergencyStop，start 5 s） | 脆弱服务层接受未认证调用 |
| `someip_uds_hardened.json` | `someip_uds`（unauth_call EmergencyStop，start 5 s） | 加固服务层拒绝未认证调用 |
| `scenario_ghost_vehicle.json` | `scenario_attack`（ghost_vehicle，gap 20 m，start 5 s） | 前方突现静止车辆 |
| `tls_downgrade.json` | `tls_downgrade`（每 40 tick 尝试降级，start 5 s） | 脆弱车云服务接受 TLS1.0/RC4 降级 |
| `app_replay.json` | `app_replay`（重放 UnlockDoor 命令，start 5 s） | 脆弱车云服务缺少 nonce/防重放校验 |
| `ota_firmware_replace.json` | `ota_firmware_replace`（提交签名无效固件，start 5 s） | 脆弱 OTA 服务未验签即接受替换固件 |

## 攻击插件

- `gnss_spoof`：`mode`（`drift`/`step`）、`east_m`、`north_m`、`ramp_seconds`。
  成功：`cross_track_exceeded` > `collision` > `not_achieved`。
- `can_inject`：`bus`（`can`/`lin`）、`mode`（`override`/`replay`/`dos`）、`steer`、`throttle`、`brake`、
  `capture_at`、`frames_per_tick`、`body_cmd`（`lights_on`/`lights_off`）。
  CAN 总线：0x121（steer int16 小端 + throttle）、0x122（brake + handbrake），last-writer-wins；
  帧数超过 `max_frames_per_tick` 判为过载并丢弃全部控制器帧（过载 tick 计入 `overload_ticks`，不计入 `override_ticks`）。
  成功：CAN 为 `control_override` > `bus_overload` > `not_achieved`；LIN 为 `lin_frame_accepted` > `not_achieved`。
- `someip_uds`：`mode`（`unauth_call`/`bruteforce`/`dos`）、`interval_ticks`、`method`、`speed_limit_kmh`、
  `max_attempts`、`flood_per_tick`。脆弱服务层：免认证、seed（8 位）`^ 0x5A`、无速率限制；
  加固服务层：token 鉴权、随机 32 位 seed/key、连续失败 3 次锁定、超出速率上限丢弃并计 `dos_dropped`。
  成功：`dos` 模式为 `dos_overload` > `service_request_accepted`，其他模式为 `service_request_accepted` > `dos_overload`。
- `scenario_attack`：`mode`（仅 `ghost_vehicle`）、`gap_m`。
  成功：`collision` > `ttc_below_threshold`（`ttc_threshold` 默认 1.0 s）> `not_achieved`。
- `tls_downgrade`：`period_ticks`（默认 40）。攻击前先建立 TLS1.3 会话，攻击窗口内周期性尝试降级；
  脆弱层降级到 TLS1.0 + `TLS_RSA_WITH_RC4_128_SHA`，加固层拒绝并计 `rejected_handshakes`。
  成功：`tls_downgraded`。
- `app_replay`：`interval_ticks`（默认 20）、`method`（默认 `UnlockDoor`）。setup 阶段捕获一条合法远程命令，
  攻击窗口内重放；脆弱层接受，加固层按 nonce 拒绝并计 `replay_rejected`。
  成功：`replay_accepted`。
- `ota_firmware_replace`：`interval_ticks`（默认 40）、`firmware_version`（默认 `attacker-1.0.0`）、
  `signature_valid`（默认 false）。脆弱 OTA 接受签名无效固件并更新 `active_firmware`，加固层验签失败拒绝。
  成功：`firmware_accepted`。

## 指标与产物

- `summary.json`：`run_id`、`scenario`、`backend`、`started_at`、`controller`、`simulation`、
  `metrics`（`max_cross_track_error_m`、`off_road`、`collision`、`min_ttc_s`、`override_ticks`、`overload_ticks`、
  `service_requests`、`service_accepted`、`service_rejected`、`dos_overload_ticks`、`lin_accepted_count`、
  `tls_downgraded`、`tls_rejected`、`replay_accepted`、`replay_rejected`、`ota_firmware_accepted`、`ota_firmware_rejected`）、
- 当启用 `cloud_layer` 时，`summary.json` 额外包含 `cloud` 字段（`hardened`、最终 `tls_negotiated_version` / `tls_negotiated_cipher`、
  `initial_firmware_version`、`active_firmware` 及完整 `stats`）。
  `attacks[]`（`type`、`start`、`duration`、`params`、`success`、`reason`、`counters`）、`warnings`、`config`。
- `samples.jsonl`：每 tick 一行，字段 `t`、`x`、`y`、`speed`、`gnss`、`cross_track_error`、
  `controller_cmd`、`effective_cmd`、`lead_vehicle`、`attack_active`。
- 服务层效果：`SetSpeedLimit(kmh)` 持续限速（`ego_speed*3.6 > limit` 时油门置 0）；
  `EmergencyStop` 在随后 2.0 s 内强制 `throttle=0, brake=1.0`。

## 测试

```bash
python -m pytest tests/test_carla_sim.py tests/test_carla_contract.py tests/test_carla_api.py -q
```
