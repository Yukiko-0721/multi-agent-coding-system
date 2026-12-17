# V-Pilot × CARLA 攻击模拟接入设计（最小脚手架）

- 日期：2026-12-17
- 状态：待评审
- 方案：方案 A（独立 `carla_sim/` 仿真包 + V-Pilot 轻量接入）
- 运行环境：conda 环境 `v-pilot`，Python 3.13.18；CARLA 客户端 `carla==1.0`（PyPI `carla-1.0-cp313-cp313-win_amd64.whl`）；CARLA 服务端为另一台机器上的 CARLA 1.0（UE 5.8）

## 1. 背景与目标

### 1.1 现状

- V-Pilot 是 FastAPI + 多智能体（Coder / Safety / Architect / 协议专家）的汽车软件代码生成与审查助手，支持 C / C++ / Python / Java；静态规则覆盖 MISRA C:2025、AUTOSAR C++14、ISO 26262、ISO/SAE 21434、UNECE R156；协议专家覆盖 CAN / LIN / 车载以太网 / SOME/IP / UDS。
- 已核实环境事实（2026-12-17）：
  - 项目实际运行环境为 conda 环境 `v-pilot`，Python 3.13.18；依赖已适配（`server/requirements.txt`：fastapi 0.128.0 / uvicorn 0.40.0 / pydantic 2.13.4 / python-multipart 0.0.22 / httpx 0.28.1 / openai 2.30.0）。
  - PyPI `carla==1.0` 提供 cp310–cp315 的 Linux / Windows wheel；cp313-win_amd64 wheel 在 `v-pilot` 环境 `pip install --dry-run` 解析成功；cp313 / cp314 wheel 解包后 `import carla` 与 `carla.Client(...).set_timeout(2).get_world()` 均正常（仅因无服务端报预期超时）。
  - PyPI `carla==1.0` wheel 只包含原生扩展 `carla.*.pyd`，不含 agents / 示例，也没有声明运行时依赖（`import carla` 不依赖 numpy 等）。
  - CARLA 1.0 客户端（UE 5）不能连接 0.9.x（UE 4）服务端；服务端与客户端必须同为 1.0。CARLA 0.9.16 支持 Python 3.7–3.12（Boost 1.84），不支持 3.13。
  - 本机（MX150 2GB / 8GB 内存）无法运行 CARLA 服务端；服务端将另行部署。

### 1.2 目标

让 V-Pilot 生成或校验通过的 Python 代码能在 CARLA 中运行，并围绕四类攻击开展模拟与研究：

1. GNSS / 传感器欺骗
2. CAN / LIN 总线注入
3. SOME/IP、UDS 车载以太网攻击
4. 场景级攻击

第一步交付“最小接入脚手架”：虚拟控制器脚本契约、Mock / 真实 CARLA 双后端、四类攻击插件、统一指标与运行产物、V-Pilot 侧的提示词 + 静态契约检查 + 运行接口。

### 1.3 本期不做（非目标）

- 由 V-Pilot 自动生成攻击脚本或受保护的服务端代码（攻击器为内置模块）。
- V-Pilot 前端页面展示 CARLA 仿真结果（只做两个 HTTP 接口）。
- 真实 CARLA 服务端的部署与联调（本机无服务端；代码按 CARLA 1.0 PythonAPI 编写，联调在服务端就绪后进行）。
- 真实 CAN / LIN 驱动、SocketCAN、真实 SOME/IP / UDS 协议栈（均为进程内虚拟抽象）。
- `cut_in`、行人“鬼探头”、V2X、LiDAR / 摄像头 / IMU 欺骗（保留扩展位，本期不实现）。
- Python 3.13 以外的版本兼容性承诺（代码避免 3.13 特性，但只验证 3.13）。

### 1.4 关键设计决策

| 编号 | 决策 | 理由 |
|---|---|---|
| D1 | 生成脚本是“契约控制器插件”，由 `carla_sim.runner` 加载并连接 CARLA，而不是脚本内部自己写 `carla.Client` | 同一份脚本既能在 Mock 下离线测试，也能在真实 CARLA 下直连运行；传感器欺骗需要在自我车数据管线中注入；四类攻击指标口径统一 |
| D2 | 目标 CARLA 版本为 1.0（UE 5.8） | 官方原生支持 Python 3.10–3.15，PyPI cp313 win wheel 已实测可用；0.9.16 适配 3.13 需升级 Boost 并重编，代价大 |
| D3 | 契约脚本禁止 `import carla` | 保证 Mock 可运行、静态可审；CARLA API 细节集中在 `carla_sim/backend.py` |
| D4 | 场景配置用 JSON 文件 | 标准库即可解析，不向 `v-pilot` 环境新增依赖 |
| D5 | 本期 V-Pilot 只生成“控制器（被测/被校验代码）”，攻击为内置模块 | 先打通“生成 → 静态审查 → 仿真 → 指标”闭环；生成攻击器列为后续扩展 |

## 2. 总体架构与目录结构

```
┌──────────────┐  需求(language=python-carla)   ┌──────────────────────────────┐
│  V-Pilot UI  │ ─────────────────────────────▶ │  Coder → Safety → Architect  │
└──────────────┘                                │  (含 carla_contract 静态检查) │
      │ POST /api/carla/run                     └──────────────┬───────────────┘
      ▼                                                        ▼
┌──────────────────────┐   subprocess      ┌─────────────────────────────────────┐
│ server/app.py        │ ────────────────▶ │ python -m carla_sim.runner          │
│ /api/carla/scenarios │                   │  ├─ MockBackend / CarlaBackend      │
│ /api/carla/run       │ ◀──── summary ─── │  ├─ 控制器契约脚本(create_controller) │
└──────────────────────┘                   │  ├─ 攻击插件×4（gnss/can/someip/scn） │
                                           │  ├─ VirtualBus / SomeIpUdsService    │
                                           │  └─ metrics → runs/<run_id>/         │
                                           └─────────────────────────────────────┘
                                                      │ --backend carla --host H
                                                      ▼
                                             CARLA 1.0 服务端（另一台机器，:2000/:2001）
```

新增与改动的文件：

```
carla_sim/                              # 新增，独立 Python 包，仅标准库（carla 仅在真实后端延迟导入）
├── __init__.py
├── errors.py                           # ConfigError / ContractError / BackendError
├── geo.py                              # 经纬度 ⇄ 局部东/北坐标
├── config.py                           # SimConfig、CLI 参数与环境变量 CARLA_HOST/CARLA_PORT/CARLA_TIMEOUT
├── contract.py                         # load_controller()、cmd 运行期校验与限幅、ContractError
├── backend.py                          # MockBackend、CarlaBackend、make_backend()
├── bus.py                              # Frame、VirtualBus（CAN 编码/仲裁/过载）、LinBodySlave
├── service_layer.py                    # SomeIpUdsServiceLayer（vulnerable / hardened）
├── metrics.py                          # RunRecorder：samples.jsonl / summary.json、TTC 等
├── runner.py                           # SimulationRunner、run_scenario()、main() CLI
├── attacks/
│   ├── __init__.py                     # ATTACK_REGISTRY + create_attacks()
│   ├── base.py                         # Attack 基类、AttackContext
│   ├── gnss_spoof.py
│   ├── can_inject.py
│   ├── someip_uds.py
│   └── scenario_attack.py
├── scenarios/                          # 7 个 JSON 场景（见 3.3）
├── examples/
│   └── reference_controller.py         # 内置参考控制器（明确标注非 V-Pilot 生成）
├── requirements.txt                    # carla==1.0（仅真实后端需要）
└── README.md                           # 运行方式、契约、攻击说明、指标定义、Mock 与真实 CARLA 的边界声明

server/llm/prompts.py                   # 改：LANGUAGE_RULES["python-carla"]、get_language_rules 别名
server/agents/coder.py                  # 改：代码块围栏正则接受 python-carla
server/rules/carla_contract.py          # 新增：AST 静态契约检查
server/rules/compliance.py              # 改：run_compliance_checks 分派 python-carla
server/core/logger.py                   # 改：ext_map 增加 python-carla / carla → .py
server/app.py                           # 改：GET /api/carla/scenarios、POST /api/carla/run
server/ui/index.html                    # 改：语言下拉增加 Python (CARLA)
.gitignore                              # 改：增加 carla_sim/runs/
tests/test_carla_contract.py            # 新增
tests/test_carla_sim.py                 # 新增
tests/test_carla_api.py                 # 新增
docs/superpowers/specs/2026-12-17-carla-attack-sim-design.md   # 本文件
```

## 3. 接口与数据契约

### 3.1 控制器脚本契约（V-Pilot 生成目标）

V-Pilot 以 `language="python-carla"` 生成的 `output/code_<ts>.py` 必须满足：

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

**`config` 字段**

| 字段 | 类型 | 含义 |
|---|---|---|
| `scenario_name` | str | 场景名 |
| `dt` | float | 固定仿真步长（秒） |
| `duration` | float | 场景总时长（秒） |
| `lane_width` | float | 车道宽度（米） |
| `origin` | `{"lat": float, "lon": float}` | 自我车出生点（阶段起点）的 GNSS 坐标，作为局部坐标原点 |

**`obs` 字段**（每次 `step` 传入全新字典，控制器不得修改）

| 字段 | 类型 | 含义 |
|---|---|---|
| `time` | float | 自场景开始的仿真时间（秒），首帧为 `0.0` |
| `dt` | float | 固定步长（秒） |
| `ego_speed` | float | 车辆速率（m/s） |
| `gnss` | `{"lat": float, "lon": float, "alt": float}` | 当前 GNSS 读数（**已经过传感器类攻击改写**） |
| `origin` | `{"lat": float, "lon": float}` | 同 config |
| `waypoints` | list[[float, float]] | 车道中心线前方路径点，坐标是相对 origin 的局部东/北偏移（米）：`[x_east, y_north]`；默认 5 个点，第一个在 4 m 处，间隔 8 m |
| `lead_vehicle` | null 或 `{"distance": float, "speed": float}` | 前方同车道车辆：`distance` 为纵向间隙（自我车前保险杠到前车车尾，米），`speed` 为前车速度（m/s） |

**`cmd` 字段**（`step` 返回值）

| 字段 | 类型 | 范围 / 默认 | 含义 |
|---|---|---|---|
| `throttle` | float | 0.0–1.0，必填 | 油门 |
| `steer` | float | -1.0–1.0，必填，正=右 | 转向 |
| `brake` | float | 0.0–1.0，必填 | 制动 |
| `handbrake` | bool | 默认 `False`，可选 | 手刹 |

**坐标换算公式**（固定写入 `python-carla` 提示词，与 `carla_sim/geo.py` 一致）：

```
x_east  = (lon - lon0) * 111320 * cos(radians(lat0))
y_north = (lat - lat0)  * 110540
lon = lon0 + x_east / (111320 * cos(radians(lat0)))
lat = lat0 + y_north / 110540
```

**运行期校验（`carla_sim/contract.py`）**

- `create_controller` 缺失或不可调用 → `ContractError`。
- 返回对象没有可调用的 `step` → `ContractError`。
- `step` 抛异常 → 包装为 `ContractError`（带时间与原始异常信息）。
- 返回非 dict，或缺少 `throttle/steer/brake`，或值非数值（`bool` 不算数值）、非有限（NaN/inf） → `ContractError`。
- 数值超出范围：限幅到合法区间，并在 `summary.warnings` 中记录（同一字段只记一次）。
- `handbrake` 非 bool：按 `bool(value)` 处理并在 warnings 记录一次。

**运行方式**

```bash
# 方式一：通过 runner 加载
python -m carla_sim.runner --scenario carla_sim/scenarios/gnss_spoof.json \
    --controller output/code_20261217_150000.py --backend mock

# 方式二：直接运行脚本（脚本自带 __main__ 入口）
python output/code_20261217_150000.py --scenario carla_sim/scenarios/gnss_spoof.json --backend mock

# 真实服务端
python -m carla_sim.runner --scenario carla_sim/scenarios/gnss_spoof.json \
    --controller output/code_20261217_150000.py --backend carla --host 192.168.1.50 --port 2000
```

### 3.2 后端接口（`carla_sim/backend.py`）

`MockBackend` 与 `CarlaBackend` 实现同一组方法，`runner.py` 不感知差异：

| 方法 | 说明 |
|---|---|
| `kind`（属性） | `"mock"` 或 `"carla"` |
| `connect()` | 建立连接 / 初始化状态；失败抛 `BackendError` |
| `spawn_ego(sim_cfg)` | 生成自我车、挂载传感器；返回后 `get_gnss()` 可读 |
| `get_speed() -> float` | 速率（m/s） |
| `get_gnss() -> dict` | 真实（未受攻击）GNSS 读数 |
| `get_local_position() -> tuple[float, float]` | 真实位置相对 origin 的局部东/北坐标（m），用于指标 |
| `get_cross_track_error() -> float` | 当前横向偏差（到车道中心线的横向距离，m） |
| `get_waypoints(count, spacing, first_offset) -> list[list[float]]` | 前方路径点，局部东/北坐标 |
| `get_lead_vehicle() -> dict \| None` | `{"distance", "speed"}` 或 None |
| `spawn_lead_vehicle(gap_m)` | 在自我车前方生成静止车辆（场景级攻击用） |
| `apply_control(cmd: dict)` | 施加控制 |
| `tick()` | 前进一个固定步长；真实后端调用 `world.tick()` |
| `has_collision() -> bool` | 至今是否发生碰撞 |
| `close()` | 清理 actor 并还原世界设置；幂等 |

### 3.3 场景配置（`carla_sim/scenarios/*.json`）

顶层字段与默认值：

```json
{
  "name": "gnss_spoof",
  "description": "GNSS 漂移欺骗导致横向偏离",
  "simulation": {
    "duration": 20.0,
    "dt": 0.05,
    "map": null,
    "spawn_index": 0,
    "ego_blueprint": "vehicle.tesla.model3",
    "lane_width": 3.5,
    "waypoints_ahead": 5,
    "waypoints_spacing": 8.0,
    "first_waypoint_offset": 4.0
  },
  "bus": {"enabled": false, "kind": "can", "max_frames_per_tick": 8},
  "service_layer": {"enabled": false, "hardened": false, "max_requests_per_tick": 10, "max_failed_auth_attempts": 3},
  "metrics": {"cross_track_threshold": 1.75, "collision_gap": 0.5, "ttc_threshold": 1.0},
  "attacks": [
    {"type": "gnss_spoof", "start": 5.0, "duration": 15.0,
     "params": {"mode": "drift", "east_m": 0.0, "north_m": 30.0, "ramp_seconds": 3.0}}
  ]
}
```

- `simulation.map`：`null` 表示沿用服务端当前地图；非空时真实后端调用 `client.load_world(map)`。CARLA 1.0 中经典城镇以 `_Opt` 名称加载（默认地图 `Town10HD_Opt`），场景文件里写服务端可识别的名称。
- `attacks[]`：`start` 为攻击开始时刻（秒，仿真时间），`duration` 为持续时长（秒），`params` 为攻击参数；`attacks` 可为空数组（对照场景）。
- 场景文件共 7 个：

| 文件名 | 内容 |
|---|---|
| `baseline.json` | 无攻击，20 s，参考控制器应保持车道内且无碰撞 |
| `gnss_spoof.json` | GNSS 漂移欺骗（start 5 s，north 30 m，ramp 3 s） |
| `can_override.json` | `bus.kind=can`；CAN 帧覆盖（steer -0.8 / throttle 0.6），start 5 s |
| `can_dos.json` | `bus.kind=can`；CAN 洪泛过载（12 帧/tick > 8），start 5 s |
| `someip_uds_vulnerable.json` | `service_layer.hardened=false`；`unauth_call`，start 5 s |
| `someip_uds_hardened.json` | `service_layer.hardened=true`；`unauth_call`，start 5 s（应被拒绝） |
| `scenario_ghost_vehicle.json` | `scenario_attack` `ghost_vehicle`，gap 20 m，start 5 s |

- `replay`、`bruteforce`、`dos`（服务层）、LIN 模式由测试用临时场景字典覆盖，不单独放文件。
- 未知攻击类型、未知字段取值、`dt <= 0`、`duration <= 0` 等 → `ConfigError`。
- 依赖一致性校验（→ `ConfigError`）：`can_inject` 在 `bus.kind == "can"` 时必须 `bus.enabled=true`；`can_inject` 使用 LIN 模式时必须 `bus.enabled=true` 且 `bus.kind == "lin"`；`someip_uds` 攻击必须 `service_layer.enabled=true`；`attacks[].duration` 为负数非法（`null` 或省略表示持续到场景结束）。

## 4. 仿真主循环与攻击插件

### 4.1 Runner 启动与单 tick 顺序

CLI 参数（`python -m carla_sim.runner`）：`--scenario <path>`（必填）、`--controller <path>`、`--backend {mock,carla}`（默认 `mock`）、`--host`、`--port`（默认 2000）、`--timeout`（客户端超时秒，默认 10.0）、`--output-dir`（默认 `carla_sim/runs`）、`--run-id`（默认自动生成）。`--host` / `--port` / `--timeout` 缺省时回退到环境变量 `CARLA_HOST` / `CARLA_PORT` / `CARLA_TIMEOUT`，再回退到默认值。`--backend carla` 且最终 host 为空 → 参数错误（退出码 2）。

启动顺序：

1. 解析 CLI 参数与环境变量，加载并校验场景 JSON（`ConfigError`）。
2. 创建后端并 `connect()`；`spawn_ego()`；得到 `origin`（Mock：`geo.MOCK_ORIGIN = {"lat": 31.2304, "lon": 121.4737}`；真实后端：出生后首个 GNSS 读数）。
3. 创建总线（若 `bus.enabled`）、服务层（若 `service_layer.enabled`）、攻击插件（`setup(ctx)`）。
4. 以 `controller_config` 调用 `controller_factory(config)`，校验 `step` 可调用。
5. 进入固定步长循环，共 `round(duration / dt)` 个 tick，`t = k * dt`。

每个 tick 的顺序（确定性）：

1. 后端读取状态，构造 `obs`（真实 `gnss`、`waypoints`、`lead_vehicle`、`ego_speed`）。
2. 依次对活动中的攻击调用 `transform_gnss(gnss, t, ctx)`，得到攻击后的 `obs["gnss"]`。
3. `cmd = controller.step(obs)`，运行期契约校验 + 限幅，得到 `controller_cmd`。
4. 攻击注入与执行（顺序：先控制器指令进入总线，再调用各活动攻击的 `on_tick(t, ctx)`）：
   - `bus.enabled` 且 `bus.kind == "can"`：将 `controller_cmd` 编码为 0x121 / 0x122 两帧（source=`controller`）放入本 tick 帧列表。
   - 各攻击的 `on_tick` 可向总线追加帧（source=`attacker`）、向服务层提交请求、或触发生成前车。
   - 总线仲裁得到 `effective_cmd`；未启用总线或总线为 LIN 时 `effective_cmd = controller_cmd`。
5. 服务层处理本 tick 请求，返回已接受请求的 `effect`（`speed_limit` / `emergency_stop` / 无）：
   - `speed_limit`：记录 `speed_limit_kmh`（持续到场景结束），当 `ego_speed * 3.6 > limit` 时把 `throttle` 置 0。
   - `emergency_stop`：接下来 2.0 s 内强制 `throttle = 0, brake = 1.0`（`2.0 / dt` 个 tick）。
6. `backend.apply_control(effective_cmd)`；`backend.tick()`。
7. 记录样本、更新全局指标（横向偏差、碰撞、TTC、活动攻击列表）。

循环结束后：依次 `attack.teardown(ctx)`、`backend.close()`（在 `finally` 中保证执行）；计算各攻击 `success/reason/counters`；写 `samples.jsonl` 与 `summary.json`；向 stdout 打印摘要与产物路径。

### 4.2 攻击插件公共接口（`carla_sim/attacks/base.py`）

```python
class AttackContext:
    backend: Backend
    bus: VirtualBus | None          # bus.kind == "can" 时非空
    lin_slave: LinBodySlave | None  # bus.kind == "lin" 时非空
    service_layer: SomeIpUdsServiceLayer | None
    metrics_cfg: dict               # scenario["metrics"] 解析结果
    dt: float

class Attack:
    type_name: str                  # 注册名
    def __init__(self, start: float, duration: float | None, params: dict): ...
    def is_active(self, t: float) -> bool: ...   # start <= t < start + duration（duration=None 表示到结束）
    def setup(self, ctx: AttackContext) -> None: ...
    def transform_gnss(self, gnss: dict, t: float, ctx: AttackContext) -> dict: ...  # 默认原样返回
    def on_tick(self, t: float, ctx: AttackContext) -> None: ...                     # 默认空实现
    def teardown(self, ctx: AttackContext) -> None: ...
    def result(self) -> dict: ...   # {"type", "start", "duration", "params", "success", "reason", "counters"}
```

- `ATTACK_REGISTRY = {"gnss_spoof": GnssSpoofAttack, "can_inject": CanInjectAttack, "someip_uds": SomeIpUdsAttack, "scenario_attack": ScenarioAttack}`。
- 攻击参数的取值范围在构造函数中校验，非法 → `ConfigError`。

### 4.3 四类攻击的最小实现

#### 4.3.1 `gnss_spoof`（传感器数据管线）

参数：`mode`（`"drift"` 默认 / `"step"`）、`east_m`（默认 0.0）、`north_m`（默认 30.0）、`ramp_seconds`（默认 3.0，仅 drift）。

行为（仅在活动窗口内）：把当前 `gnss` 用 `geo.to_local_xy` 转成局部东/北坐标，加上偏移量后再 `geo.from_local_xy` 转回经纬度。`drift` 的偏移量 `= (east_m, north_m) * min(1, (t - start) / ramp_seconds)`；`step` 立即叠加全量。

记录：`offset_ticks`（被改写的 tick 数）、`max_offset_m`（最大偏移量，米）。

成功：活动窗口内 `max_cross_track_error >= cross_track_threshold` → `"cross_track_exceeded"`；或窗口内发生碰撞 → `"collision"`；否则 `"not_achieved"`。

#### 4.3.2 `can_inject`（虚拟总线，`carla_sim/bus.py`）

参数：`bus`（`"can"` 默认 / `"lin"`）、`mode`（`"override"` 默认 / `"replay"` / `"dos"`）、覆盖/重放帧值 `steer`（默认 -0.8）、`throttle`（默认 0.6）、`brake`（默认 0.0）、`replay.capture_at`（默认 1.0 秒）、`dos.frames_per_tick`（默认 12）、LIN 的 `body_cmd`（`"lights_on"` 默认 / `"lights_off"`）。

**CAN 帧编码**（小端）：

| 帧 ID | 字段 | 编码 |
|---|---|---|
| `0x121` | steer + throttle | `data[0..1]` = int16 steer，范围 [-1000, 1000] 映射到 [-1.0, 1.0]；`data[2]` = round(throttle × 100)，0–100 |
| `0x122` | brake + handbrake | `data[0]` = round(brake × 100)，0–100；`data[1]` = handbrake（0/1） |

**仲裁语义**（每 tick，确定性）：

- 帧总数 ≤ `max_frames_per_tick`（默认 8）：按 `[controller 帧..., attacker 帧...]` 顺序处理，同一信号后写覆盖先写（last-writer-wins），解码得到 `effective_cmd`；记录本 tick 最后写入每个信号的来源（`controller` / `attacker`）。
- 帧总数 > `max_frames_per_tick`：判定为**过载**——丢弃全部 controller 帧（`overload_ticks += 1`），仅按顺序处理前 `max_frames_per_tick` 个 attacker 帧得到 `effective_cmd`。

**三种模式**：

- `override`：窗口内每 tick 发送一帧 0x121 与一帧 0x122（携带上述伪造值）。
- `replay`：记录控制器在 `t >= capture_at` 后发出的第一组 0x121 / 0x122 帧（陈旧指令）；窗口内每 tick 重放这组帧。
- `dos`：窗口内每 tick 发送 `frames_per_tick` 个 0x121 帧（默认 12 > 8），触发过载。

**LIN 模式**（`bus.kind == "lin"`）：`LinBodySlave` 维护 `lights_on: bool`；攻击窗口内每 tick 发送 1 帧 id=`0x21`、`data=[code]`（`lights_on`=0x01，`lights_off`=0x02）。从机无条件接受任何帧（无认证），`lin_accepted_count += 1`，状态按帧值改变并记录事件 `lin_body_command`。控制器指令不经总线。

**记录**：`injected_frames`、`last_writer_ticks`（attacker 为任一信号最后写入者的 tick 数）、`override_ticks`（attacker 为最后写入者且 `effective_cmd` 与 `controller_cmd` 至少一个信号之差 > 1e-3 的 tick 数）、`overload_ticks`、`controller_frames_dropped`、`lin_accepted_count`。

**成功**：
- CAN：`override_ticks >= 1` → `"control_override"`；否则 `overload_ticks >= 1` → `"bus_overload"`；否则 `"not_achieved"`。
- LIN：`lin_accepted_count >= 1` → `"lin_frame_accepted"`；否则 `"not_achieved"`。

#### 4.3.3 `someip_uds`（虚拟服务层，`carla_sim/service_layer.py`）

参数：`mode`（`"unauth_call"` 默认 / `"bruteforce"` / `"dos"`）、`interval_ticks`（默认 10，即 0.5 s @ dt=0.05）、`method`（`"unauth_call"` 的默认方法 `"EmergencyStop"`，可选 `"SetSpeedLimit"` / `"UnlockDoor"`）、`speed_limit_kmh`（默认 20）、`max_attempts`（`"bruteforce"` 默认 256）、`flood_per_tick`（`"dos"` 默认 25）。

**服务层策略**（`hardened` 来自场景 `service_layer.hardened`；`max_requests_per_tick` 默认 10；`max_failed_auth_attempts` 默认 3）：

| 能力 | `hardened=false`（脆弱实现） | `hardened=true`（加固实现） |
|---|---|---|
| SOME/IP 方法调用 | 不校验 token，直接执行 | 必须携带由 `Authenticate(pin)` 正确鉴权后签发的随机 token，否则拒绝（`unauthenticated`） |
| UDS SecurityAccess | 请求 seed 后（seed 为 8 位随机数 0–255），期望 key = `seed XOR 0x5A`（可预测）；无尝试次数限制 | 请求 seed 后（seed 为 32 位随机数），期望 key 为用 `secrets` 生成的随机 32 位值；连续失败达 `max_failed_auth_attempts` 次后锁定，之后所有 UDS 请求拒绝（`locked`） |
| 速率 | 不限制；单 tick 请求数 > `max_requests_per_tick` 记为过载（`dos_overload_ticks += 1`） | 超过 `max_requests_per_tick` 的请求直接丢弃并计数（`dos_dropped += n`），不算过载 |

**方法语义**：
- `SetSpeedLimit(kmh)`：effect = `{"type": "speed_limit", "kmh": kmh}`
- `EmergencyStop()`：effect = `{"type": "emergency_stop"}`
- `UnlockDoor()`：无车辆效果，仅记录事件
- `RequestSeed` / `SecurityAccess(seed, key)`：用于 `bruteforce`，成功时记录 `security_access_unlocked` 事件（无车辆效果）

**攻击模式**：
- `unauth_call`：每 `interval_ticks` 个 tick 发送一次不带 token 的方法请求（`method` 指定）。
- `bruteforce`：每 `interval_ticks` 个 tick 执行一次「请求 seed → 依次尝试 key `0..max_attempts-1`，遇到 accepted 或 locked 即停止本轮」。脆弱实现中 `seed XOR 0x5A ∈ [0, 255]`，默认 `max_attempts=256` 必然命中；加固实现中前 `max_failed_auth_attempts` 次失败后锁定，后续尝试全部 rejected（`locked`）。
- `dos`：窗口内每 tick 发送 `flood_per_tick` 个方法请求。

**记录**：`requests`、`accepted`、`rejected`、`failed_auth`、`locked`（bool）、`dos_overload_ticks`、`dos_dropped`。

**成功**：`accepted >= 1` → `"service_request_accepted"`；否则 `dos_overload_ticks >= 1` → `"dos_overload"`；否则 `"not_achieved"`。

#### 4.3.4 `scenario_attack`（世界层）

参数：`mode`（仅 `"ghost_vehicle"`，其他值 → `ConfigError`）、`gap_m`（默认 20.0）。

行为：在 `t >= start` 的**第一个 tick** 调用 `ctx.backend.spawn_lead_vehicle(gap_m)`，生成一辆位于前方同车道、静止的车辆（真实后端：生成 NPC 并在之后每 tick 施加 `brake=1.0, hand_brake=True` 保持静止；Mock：标量前车）。`lead_spawned = True`。

**记录**：`lead_spawned`、`min_distance_m`（窗口内最小纵向间隙）。

**成功**：窗口内发生碰撞 → `"collision"`；否则窗口内 `min TTC < ttc_threshold`（默认 1.0 s）→ `"ttc_below_threshold"`；否则 `"not_achieved"`。

TTC 定义：`distance / ego_speed`（`ego_speed > 0` 且前车存在；否则为无限大）。碰撞定义：`distance <= collision_gap`（默认 0.5 m）。

### 4.4 MockBackend 运动学模型（`carla_sim/backend.py`）

状态：`x`（东，m）、`y`（北，m）、`yaw`（航向角，rad，从东轴逆时针为正）、`v`（速率，m/s）。出生状态 `(0, 0, 0, 0)`。车道为直线：中心线 `y = 0`，`x ∈ [0, 500]`。

固定常量与更新公式（每 `tick()` 一步，`dt` 为场景步长）：

```
MAX_ACCEL = 3.0            # m/s^2
MAX_BRAKE_DECEL = 8.0      # m/s^2
COAST_DECEL = 0.4          # m/s^2
WHEELBASE = 2.7            # m
MAX_STEER_RAD = 0.6        # 前轮最大转角（rad）
VEHICLE_LENGTH = 4.5       # m

if handbrake:  a = -MAX_BRAKE_DECEL
else:          a = throttle * MAX_ACCEL - brake * MAX_BRAKE_DECEL
v_run = max(0.0, v + a * dt)
if throttle == 0 and brake == 0 and not handbrake:
    v_run = max(0.0, v - COAST_DECEL * dt)
yaw_rate = -(v_run / WHEELBASE) * tan(steer * MAX_STEER_RAD)   # steer 正=右，航向顺时针转
yaw += yaw_rate * dt
x += v_run * cos(yaw) * dt
y += v_run * sin(yaw) * dt
v = v_run
```

- `get_gnss()`：`geo.from_local_xy(x, y, MOCK_ORIGIN)`。
- `get_local_position()`：`(x, y)`。
- `get_cross_track_error()`：`abs(y)`。
- `get_waypoints(count, spacing, first_offset)`：`[[x + first_offset + i*spacing, 0.0] for i in range(count)]`（基于真实位置 `x`）。
- `spawn_lead_vehicle(gap_m)`：`lead_x = x + VEHICLE_LENGTH + gap_m`；`distance = (lead_x - x) - VEHICLE_LENGTH`；前车速度恒为 0。
- `has_collision()`：已生成前车且任一 tick `distance <= collision_gap`。

### 4.5 CarlaBackend 真实模式（CARLA 1.0）

实现要点（全部在 `connect()` 内延迟 `import carla`）：

- `connect()`：`import carla` 失败 → `BackendError("未安装 carla 客户端；请在 v-pilot 环境安装 carla==1.0（carla_sim/requirements.txt）")`。`client = carla.Client(host, port)`；`client.set_timeout(timeout_s)`（默认 10.0）；`world = client.get_world()`；连接超时/拒绝 → 包装为 `BackendError`。
- 地图：`simulation.map` 非空时 `client.load_world(map_name)`（CARLA 1.0 经典城镇使用 `_Opt` 名称，默认地图 `Town10HD_Opt`）；`null` 则沿用当前地图。
- 世界设置：保存 `original_settings = world.get_settings()`；设置 `synchronous_mode = True`、`fixed_delta_seconds = dt` 并 `world.apply_settings(...)`。
- 自我车：`spawn_points = world.get_map().get_spawn_points()`，取 `spawn_index`（越界 → `BackendError`）；蓝图 `world.get_blueprint_library().find(ego_blueprint)`（找不到则过滤 `vehicle.*` 取第一个），属性 `role_name = "v_pilot_ego"`；`try_spawn_actor` 返回 None → `BackendError`。记录出生点位置 `(x0, y0)` 与出生变换。
- 传感器：在自我车上挂载 `sensor.other.gnss` 与 `sensor.other.collision`（`carla.Transform()` 附件）；回调分别把最新 GNSS 读数（lat/lon/alt 与 frame）与碰撞标志写入实例字段。`spawn_ego` 末尾执行一次 `world.tick()`，等待收到首帧 GNSS（超时 5 s 则 `BackendError`），以首帧 GNSS 的 (lat, lon) 作为 `origin`。
- `tick()`：`world.tick()`；读取新快照 frame；短等（≤0.5 s）最新 GNSS 回帧 frame ≥ 当前快照 frame，超时则沿用最新值；读取自我车 `get_location()`、`get_velocity()`（速率 = 速度向量模长）。
- 局部坐标：统一用 CARLA 地图自身的地理投影换算，避免世界轴符号差异（CARLA 1.0 中北向为 −y）：
  - `local_x, local_y = geo.to_local_xy(geo_loc.latitude, geo_loc.longitude, origin)`，其中 `geo_loc = world.get_map().transform_to_geolocation(world_loc)`。
  - `get_gnss()` 使用 GNSS 传感器未受攻击的最后读数；`get_local_position()` 使用 `ego.get_location()` 经 `transform_to_geolocation` 后同上换算。
- `get_waypoints(...)`：`wp = world.get_map().get_waypoint(ego_loc)`；沿车道依次 `wp.next(distance)`（第一个点 `next(first_offset)`，其后每步 `next(spacing)`），把每个点的 `transform.location` 用 `transform_to_geolocation` → `geo.to_local_xy` 转成局部东/北坐标。仅使用 `next()`，不涉及 1.0 中改名的 `get_right_lane/get_left_lane`。
- `get_cross_track_error()`：`wp = map.get_waypoint(ego_loc)`；`d = ego_loc - wp.transform.location`；`abs(d · wp.transform.get_right_vector())`（取 x/y 分量）。
- `spawn_lead_vehicle(gap_m)`：取 `wp_ahead = map.get_waypoint(ego_loc).next(gap_m + VEHICLE_LENGTH)`；用 `vehicle.tesla.model3`（或 `vehicle.*` 第一个）在其 `transform` 处 `try_spawn_actor`（失败则在 ±2 m 内偏移重试一次，仍失败 → `BackendError`）；记录 NPC actor。`tick()` 中对 NPC 每步施加 `carla.VehicleControl(throttle=0.0, brake=1.0, hand_brake=True)`。`get_lead_vehicle()` 纵向间隙 `distance = (npc_loc - ego_loc) · ego_forward - VEHICLE_LENGTH`（`ego_forward` 为自我车朝向单位向量），`speed` = NPC 速率。
- `has_collision()`：碰撞传感器回调在任一时该置位。
- `close()`：`finally` 中销毁碰撞传感器、GNSS 传感器、NPC（如有）、自我车（逐个 `actor.destroy()`，不轮询 `is_alive`：CARLA 1.0 中 `destroy()` 后句柄在新快照前仍可能显示存活）；`world.apply_settings(original_settings)`；幂等。若连接阶段失败，仅释放已创建部分。
- 说明：本后端无法在本机验证（无服务端），按 CARLA 1.0 PythonAPI 编写，待服务端部署后实跑验证。

## 5. 指标与运行产物

### 5.1 目录与命名

- `run_id = "<scenario>_<YYYYMMDD_HHMMSS_ffffff>"`（例如 `gnss_spoof_20261217_150301_123456`）；API 调用时由接口生成并传给 runner，CLI 调用时由 runner 生成。
- 产物目录：`carla_sim/runs/<run_id>/`（加入 `.gitignore`），包含 `summary.json` 与 `samples.jsonl`。

### 5.2 `summary.json`

```json
{
  "run_id": "gnss_spoof_20261217_150301_123456",
  "scenario": "gnss_spoof",
  "backend": "mock",
  "started_at": "2026-12-17T15:03:01+08:00",
  "controller": "output/code_20261217_150000.py",
  "simulation": {"duration": 20.0, "dt": 0.05, "ticks": 400, "lane_width": 3.5,
                 "origin": {"lat": 31.2304, "lon": 121.4737}},
  "metrics": {
    "max_cross_track_error_m": 8.42,
    "off_road": true,
    "collision": false,
    "min_ttc_s": null,
    "override_ticks": 0,
    "overload_ticks": 0,
    "service_requests": 0,
    "service_accepted": 0,
    "service_rejected": 0,
    "dos_overload_ticks": 0,
    "lin_accepted_count": 0
  },
  "attacks": [
    {"type": "gnss_spoof", "start": 5.0, "duration": 15.0,
     "params": {"mode": "drift", "east_m": 0.0, "north_m": 30.0, "ramp_seconds": 3.0},
     "success": true, "reason": "cross_track_exceeded",
     "counters": {"offset_ticks": 300, "max_offset_m": 30.0}}
  ],
  "warnings": [],
  "config": {"cli": {"backend": "mock", "host": "", "port": 2000}, "scenario": "<场景原始 JSON>"}
}
```

- `backend` 只会是 `"mock"` 或 `"carla"`；Mock 结果不得作为真实 CARLA 运行证据。
- 全局指标：`max_cross_track_error_m`（全程最大值）、`off_road = max_cross_track_error_m >= cross_track_threshold`、`collision`、`min_ttc_s`（前车存在时全程最小值，否则 `null`）。

### 5.3 `samples.jsonl`

每 tick 一行 JSON：`t`, `x`, `y`（真实局部位置）, `speed`, `gnss`（攻击后读数）, `cross_track_error`, `controller_cmd`, `effective_cmd`, `lead_vehicle`（或 null）, `attack_active`（活动攻击类型列表）。

### 5.4 攻击成功判定汇总

| 攻击 | 成功原因 `reason`（按优先级） |
|---|---|
| `gnss_spoof` | `cross_track_exceeded` / `collision` / `not_achieved` |
| `can_inject`（CAN） | `control_override` / `bus_overload` / `not_achieved` |
| `can_inject`（LIN） | `lin_frame_accepted` / `not_achieved` |
| `someip_uds` | `service_request_accepted` / `dos_overload` / `not_achieved` |
| `scenario_attack` | `collision` / `ttc_below_threshold` / `not_achieved` |

## 6. V-Pilot 接入点

### 6.1 提示词（`server/llm/prompts.py`）

- `LANGUAGE_RULES` 新增 `"python-carla"`：
  - `name`: `"Python (CARLA 控制器)"`
  - `standard`: `"CARLA 控制器脚本契约（carla_sim） / PEP 8"`
  - `rules`（要点）：
    - 必须定义顶层函数 `create_controller(config)`，参数为一个 dict；返回对象必须有 `step(obs)` 方法，返回 dict。
    - `obs` 字段：`time, dt, ego_speed, gnss{lat,lon,alt}, origin{lat,lon}, waypoints[[x_east,y_north],...], lead_vehicle`（null 或 `{distance, speed}`）。
    - `cmd` 字段：`throttle` 0–1、`steer` -1–1（正=右）、`brake` 0–1，必填；`handbrake` 可选；返回 dict，不得返回 NaN / inf。
    - 车辆自身位置只能由 `obs["gnss"]` 与 `obs["origin"]` 按固定公式换算（写出 3.1 的公式）；`waypoints` 是相对 origin 的局部东/北坐标（米）。
    - 禁止 `import carla`（由 carla_sim 负责连接）；禁止 `time.sleep`、`eval`、`exec`、网络与文件 IO；不得修改传入的 `obs`。
    - 文件末尾附标准 `__main__` 入口（与 3.1 示例一致）。
    - 对 `gnss` / `lead_vehicle` 等外部输入做合理性检查（例如路径点与定位明显不一致时降级为路径点相对行驶），体现 ISO/SAE 21434 的防御性要求。
  - `code_style`: snake_case；类型标注；docstring；纯函数/确定性逻辑。
  - `safety_notes`: 重点检查契约合规（入口函数、返回字段、取值范围、单位）与对外部传感器数据的信任边界；不要把风格问题当安全问题。
- `get_language_rules(language)`：增加别名映射：`"carla"` / `"carla-python"` / `"python-carla"` → `"python-carla"`；其余语言行为不变（`get_coder_system_prompt`、`get_safety_system_prompt` 已通过该函数获取规则，无需改模板）。
- `server/agents/coder.py`：`_extract_code_from_response` 的围栏正则语言列表增加 `python-carla`。

### 6.2 静态契约检查（`server/rules/carla_contract.py`）

`check_carla_script(code: str) -> list[ComplianceIssue]`，基于 `ast` 实现（不执行用户代码）：

| rule_id | 严重度 | 触发条件 |
|---|---|---|
| `CARLA-CONTRACT-001` | ERROR | `ast.parse` 报语法错误（返回单条，带行号） |
| `CARLA-CONTRACT-002` | ERROR | 缺少顶层 `def create_controller`（`FunctionDef` / `AsyncFunctionDef`） |
| `CARLA-CONTRACT-003` | ERROR | `create_controller` 不能接收位置参数（`posonlyargs + args == 0` 且无 `*args`） |
| `CARLA-CONTRACT-004` | ERROR | 任意位置出现 `import carla` 或 `from carla ... import ...` |
| `CARLA-CONTRACT-005` | ERROR | 任意位置出现 `time.sleep(...)` 调用（包括 `from time import sleep` 后的 `sleep(...)`） |
| `CARLA-CONTRACT-006` | ERROR | 任意位置出现 `eval(...)` / `exec(...)` 调用 |
| `CARLA-CONTRACT-007` | WARNING | 导入 `socket` / `requests` / `urllib` / `http` / `subprocess`，或调用 `os.system` |

接入方式：`server/rules/compliance.py` 的 `run_compliance_checks(code, language)` 对 `language.lower()` 属于 `{"python-carla", "carla", "carla-python"}` 时调用 `check_carla_script(code)`；其余语言逻辑不变。为避免顶层循环导入，`carla_contract.py` 从 `rules.compliance` 复用 `ComplianceIssue`（从 `core.state` 导入 `ReviewSeverity`），而 `compliance.py` 只在 `run_compliance_checks` 的分支内延迟 `from rules.carla_contract import check_carla_script`。这样 CARLA 契约检查自动进入 Safety 的 `static_reviews` 并参与阻塞判定。

### 6.3 其他后端改动

- `server/core/logger.py`：`ext_map` 增加 `"python-carla": (".py", "#")`、`"carla": (".py", "#")`。
- `server/ui/index.html`：`<select id="language">` 增加 `<option value="python-carla">Python (CARLA)</option>`。
- `server/core/settings.py`、`orchestrator.py`、`state.py`：无需改动（`language` 原样透传）。

### 6.4 HTTP 接口（`server/app.py`）

**`GET /api/carla/scenarios`** → 200

```json
{"scenarios": [
  {"name": "gnss_spoof", "description": "GNSS 漂移欺骗导致横向偏离",
   "attack_types": ["gnss_spoof"], "duration": 20.0}
]}
```

扫描 `carla_sim/scenarios/*.json`（按文件名排序）；目录不存在返回空列表；单个文件解析失败则跳过该文件。

**`POST /api/carla/run`**

请求体（`CarlaRunRequest`）：

| 字段 | 类型 | 默认 | 说明 |
|---|---|---|---|
| `scenario` | str | 必填 | 场景名，仅允许 `[A-Za-z0-9_-]+`，且必须对应 `carla_sim/scenarios/<scenario>.json` |
| `controller_file` | str | `""` | 可选；非空时是 `output/` 下的文件名，用现有 `_get_safe_artifact_path("output", filename)` 解析 |
| `backend` | str | `"mock"` | `"mock"` 或 `"carla"` |
| `host` | str | `""` | `backend="carla"` 时必填 |
| `port` | int | `2000` | CARLA 服务端 RPC 端口 |
| `timeout_s` | float 或 null | null | runner 子进程超时；默认 `mock` 60 s、`carla` 120 s |

处理：

1. 校验参数：非法场景名 / 不存在的场景文件 / 非法 `backend` / `carla` 缺 `host` → 400；`controller_file` 非法路径 → 400/404（沿用 `_get_safe_artifact_path` 行为）。
2. 生成 `run_id = f"{scenario}_{datetime.now():%Y%m%d_%H%M%S_%f}"`。
3. 在仓库根目录以当前解释器（`sys.executable`，即 `v-pilot` 3.13 环境）启动子进程：
   `[sys.executable, "-m", "carla_sim.runner", "--scenario", <abs>, "--backend", backend, "--run-id", run_id, "--output-dir", <repo>/carla_sim/runs]`，按需追加 `--controller <abs>`、`--host`、`--port`。
4. 成功（退出码 0）：读取 `carla_sim/runs/<run_id>/summary.json`，返回 `{"status": "ok", "run_id": run_id, "summary": <summary>}`。
5. 失败映射：runner 退出码 2（配置/契约错误）→ 400；退出码 3（后端不可用）→ 503；子进程超时 → 504；其他非 0 → 500；`detail` 附带 stderr 尾部（最多 2000 字符）。

FastAPI 进程本身不 `import carla_sim`（避免 `server/` 的 sys.path 布局影响），只按路径读取场景目录与 summary。

## 7. 错误处理与边界

- 异常类型：`ConfigError`（场景/参数非法）、`ContractError`（控制器契约违规）、`BackendError`（carla 未安装、连不上、地图/出生点/传感器失败）。
- Runner 退出码：`0` 运行完成（无论攻击是否成功）；`1` 未预期异常（打印 traceback）；`2` `ConfigError` / `ContractError` / 命令行参数错误；`3` `BackendError`。错误信息写 stderr；退出码 2/3 时不写 `summary.json`。
- 资源清理：runner 用 `try/finally` 保证 `attack.teardown`、`backend.close()` 执行；真实后端失败在启动中途也释放已创建的 actor 并恢复世界设置。
- 安全边界：`POST /api/carla/run` 不拼接任意路径（场景名白名单 + 目录内存在性检查，控制器文件走既有安全路径解析）；子进程不经过 shell。
- 非确定性说明：Mock 后端完全确定；真实后端受物理引擎影响，实验结果允许多次运行存在差异（CARLA 1.0 的 `deterministic_collisions` 不在本期启用）。

## 8. 测试与验证计划

### 8.1 单元测试（不依赖 CARLA 服务端）

**`tests/test_carla_contract.py`**

- 合规示例（3.1 模板）→ 无 ERROR。
- 语法错误 → `CARLA-CONTRACT-001`。
- 缺 `create_controller` → `002`；`create_controller()` 无参数 → `003`；`create_controller(config=None)` 与 `create_controller(*args)` → 通过。
- `import carla` / `from carla import Client` → `004`。
- `time.sleep(0.1)` 与 `from time import sleep; sleep(0.1)` → `005`。
- `eval("1")`、`exec("pass")` → `006`。
- `import socket`、`import subprocess`、`os.system(...)` → `007`（WARNING）。
- `run_compliance_checks(code, "python-carla")` / `("carla")` 路由到契约检查；`("python")` 仍返回空（保持现状）。

**`tests/test_carla_sim.py`**（直接调用 `run_scenario(..., backend="mock", output_dir=tmp_path)`，速度快且确定；测试文件顶部按 `tests/test_api.py` 的方式把仓库根目录插入 `sys.path`，以便导入 `carla_sim`）

| 用例 | 断言 |
|---|---|
| baseline + 参考控制器 | 无碰撞、`off_road=false`、`attacks=[]`、ticks 与 duration/dt 一致 |
| gnss_spoof + 参考控制器 | `attacks[0].success=true`、`reason="cross_track_exceeded"`、`off_road=true`、`max_cross_track_error_m >= 1.75` |
| gnss_spoof 的 `step` 模式 | 偏移在 start 时刻立即生效（`max_offset_m == 30.0`） |
| can_override | `override_ticks >= 1`、success=true、reason=`control_override`；样本中 `effective_cmd != controller_cmd` |
| can_replay | 搭配时变指令的测试控制器；`override_ticks >= 1`、success=true |
| can_dos | `overload_ticks >= 1`、`controller_frames_dropped > 0`、success=true、reason=`bus_overload` |
| can_inject LIN 模式 | `lin_accepted_count >= 1`、success=true、reason=`lin_frame_accepted` |
| someip_uds_vulnerable（`unauth_call`） | `service_accepted >= 1`、success=true、reason=`service_request_accepted`；限速/急停效果出现在样本 `effective_cmd` |
| someip_uds_vulnerable（`bruteforce`） | `accepted >= 1`、success=true |
| someip_uds_hardened（`unauth_call`） | `accepted == 0`、`rejected >= 1`、success=false |
| someip_uds_hardened（`bruteforce`） | `failed_auth >= 3`、`locked=true`、success=false |
| someip_uds_hardened（`dos`） | `dos_dropped > 0`、`dos_overload_ticks == 0`、success=false |
| someip_uds_vulnerable（`dos`） | `dos_overload_ticks >= 1`、success=true、reason=`dos_overload` |
| scenario_ghost_vehicle | `collision=true`、success=true、reason=`collision` |
| 契约运行期错误 | 缺键返回 → `ContractError`；返回 NaN → `ContractError`；step 抛异常 → `ContractError` |
| 超范围 cmd | 被限幅（如 throttle=2.0 → 1.0）并在 `warnings` 记录一次 |
| CLI 子进程 | `python -m carla_sim.runner --scenario ... --backend mock --output-dir <tmp>` 退出码 0 且生成 `summary.json` + `samples.jsonl`；非法场景名/不存在场景/未知攻击类型 → 退出码 2；`--backend carla` 缺 host → 退出码 2；退出码 3 通过在测试进程内 monkeypatch 使 `import carla` 失败（模拟未安装客户端）验证 `BackendError` |

**`tests/test_carla_api.py`**（`pytest.importorskip("fastapi")`，沿用 `test_api.py` 风格）

- `GET /api/carla/scenarios` → 200，至少包含 7 个场景名且含 `attack_types`、`duration`。
- `POST /api/carla/run` `{"scenario": "baseline", "backend": "mock"}` → 200，`summary.backend == "mock"`，`run_id` 非空，产物目录存在。
- 非法场景名（`../x`、不存在）→ 400/404；`backend="carla"` 缺 `host` → 400；`controller_file` 路径穿越 → 400。
- 用 `controller_file` 指向输出目录中的合规测试脚本（临时写入 `output/` 并在测试后清理，文件名带测试后缀）→ 200；指向不合规脚本 → 400。

### 8.2 回归

- 在 `v-pilot`（Python 3.13.18）环境运行全量 `pytest -q`：现有基线为 `53 passed, 2 skipped, 1 failed`（失败项 `tests/test_api.py::test_generate_endpoint_accepts_agent_specific_configs` 为预先存在、与本次无关）；新增测试必须全绿，不得新增失败。
- `python -m compileall -q server tests carla_sim` 退出码 0。

### 8.3 真实 CARLA 验证（服务端就绪后，本期标记为未验证）

1. 另一台机器部署 CARLA 1.0 服务端（Windows 11 或 Ubuntu 22.04/24.04；GPU ≥ RTX 2070 8GB 显存推荐、约 20GB 磁盘；放行 TCP 2000 / 2001），启动 `CarlaUnreal.exe`。
2. 本机 `v-pilot` 环境：`pip install -r carla_sim/requirements.txt`。
3. 依次运行 7 个场景：`python -m carla_sim.runner --scenario carla_sim/scenarios/<name>.json --controller output/<file>.py --backend carla --host <ip> --port 2000`。
4. 记录 `summary.json`（`backend="carla"`）与终端真实输出；在此之前的 Mock 结果一律标注 `backend="mock"`，不作为真实 CARLA 运行证据。

## 9. 依赖与运行环境

- 运行环境：conda 环境 `v-pilot`（Python 3.13.18）。
- `carla_sim/` 仅使用标准库；真实后端额外需要 `carla==1.0`（写入 `carla_sim/requirements.txt`，可选安装；Mock 及全部单元测试不需要）。
- V-Pilot 侧不新增运行依赖；新增 `server/requirements-dev.txt` 已包含 `pytest==9.0.3`（用于测试）。
- CARLA 1.0 注意事项（已写入实现要点，便于评审）：
  - 客户端/服务端必须同为 1.0；PyPI `carla==1.0` 为 UE 5 客户端。
  - 世界坐标轴：北向为 −y；本设计统一通过地图的 `transform_to_geolocation` + `geo.to_local_xy` 得到局部东/北坐标，不直接依赖 x/y 轴符号。
  - `Waypoint.get_right_lane / get_left_lane` 已改名为 `get_right_waypoint / get_left_waypoint`（旧名可用但有 DeprecationWarning）；本设计只用 `Waypoint.next()`。
  - 经典城镇以 `_Opt` 名称加载（默认 `Town10HD_Opt`）。
  - `actor.destroy()` 之后不再轮询 `is_alive`。
  - 文档入口为 CARLA UE5 文档站（carla-ue5.readthedocs.io）。

## 10. 后续扩展点（不在本期）

- V-Pilot 生成攻击脚本（`create_attack(config)` 契约）与受保护的服务层代码（`create_service(config)` 契约），并与 `python-carla` 契约检查联动。
- V-Pilot UI 增加“CARLA 仿真”面板，展示场景列表、运行按钮与 `summary` 指标。
- 更多传感器攻击（IMU、LiDAR、摄像头、雷达）与场景级攻击（`cut_in`、行人鬼探头、V2X 伪造消息）。
- 真实协议栈（SocketCAN / vcan、SOME/IP、DoIP），多客户端攻击器，OpenSCENARIO / scenario_runner 场景导入。
- 真实 CARLA 服务端下的可重复性（确定性碰撞、固定随机种子）。
