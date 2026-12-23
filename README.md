# jumpfit

[![CI](https://github.com/uppercrusteve/jumpfit/actions/workflows/ci.yml/badge.svg)](https://github.com/uppercrusteve/jumpfit/actions/workflows/ci.yml)
[![Python](https://img.shields.io/badge/python-3.10%20%7C%203.12%20%7C%203.13-blue.svg)](#测试与-ci)
[![License: MIT](https://img.shields.io/badge/license-MIT-green.svg)](LICENSE)

> **TL;DR** — `jumpfit` is a zero-dependency Python 3.10+ CLI/library that turns a 2D platform-jump gap and its input-timing rules into deterministic, unit-labelled feasibility checks, safety margins, and press-time windows. It is elementary ballistics plus an explicit ledge-input convention — **not** a measurement of any commercial engine.

**一句话定位**：给 2D 横版平台跳跃设计者用的确定性可达性与容错筛查器；它回答“在这组参数与这个模型假设下，缺口是否有安全裕量、玩家可在什么时间窗按键”，而不是预测某个商业引擎的真实手感。

## 做什么

`jumpfit` 输入一次**单跳跨缺口**的物理参数、角色碰撞盒、两段平台宽度、净间隙、落点高度差、短按比例、`coyote_ms`、`buffer_ms` 与要求的最小裕量，输出：

- 名义满跳的脚底最高点、到最高点时间、回到起跳面高度的滞空时间与理论最大水平位移；
- 落到目标高度的高度交点时刻（上升/下降根）与目标高度的最大水平位移；
- 名义边缘起跳（`τ = 0`）的落地锚点、左右横向裕量、顶点竖向裕量、台沿净空、是否完全支撑、是否满足裕量；
- 四种输入策略各自的原始可达窗与安全输入窗（单位 ms）：`none`（无辅助）、`coyote`（仅土狼时间）、`buffer`（仅边缘缓冲）、`both`（两者）；
- `auto` 或指定模式的判定，以及给自动化使用的稳定 JSON 与退出码；
- 可选的 `--sweep-gap` 参数扫描，用来观察“缺口从多宽开始变得不安全”。

它**不是**商业引擎实测、逐帧碰撞仿真、关卡自动生成器或万能手感评分。模型假设和边界见[模型](#模型公式单位与约定)与[边界与局限](#边界与局限)；完整显式约定是本工具可信度的一部分。

## 怎么跑

要求 Python 3.10+，仅标准库。在仓库根目录执行：

```bash
python -m jumpfit --config examples/forgiving_gap.json
python -m jumpfit --config examples/coyote_rescue.json --json
python -m jumpfit --config examples/coyote_rescue.json --mode none   # 期望 exit 1
python -m jumpfit --config examples/forgiving_gap.json --gap-px 170 --json
python -m jumpfit --config examples/forgiving_gap.json --sweep-gap 150:190:9
python -m jumpfit --config - --json < examples/forgiving_gap.json      # 从 stdin 读取
```

不需要安装依赖；在仓库根目录直接运行即可（本项目不提供打包元数据，保持零构建）。

### 示例与判定

以下数字来自本仓库当前代码与 Python 3.11.15 的实际运行，均可在 `examples/` 复现：

| 命令 | 退出码 | auto 选中 | `none` | 关键安全输入窗（ms，相对 T0） |
|---|---:|---|---|---|
| `--config examples/forgiving_gap.json` | 0 | `none` | 可达且安全 | `none [-193.333333, 0]`；`buffer [-120, 0]`；`both [-120, 100]` |
| `--config examples/coyote_rescue.json` | 0 | `coyote` | 不可达 | `coyote [58.849737, 100]`；`buffer` 不可达 |
| `--config examples/forgiving_gap.json --gap-px 150 --mode buffer` | 0 | 显式 `buffer` | 可达且安全，但安全窗更窄 | `none [-13.333333, 0]`；`buffer [-120, 0]` |
| `--config examples/forgiving_gap.json --gap-px 170 --coyote-ms 0 --mode none` | 1 | 显式 `none` | 不可达 | 无 |
| `--config examples/vertical_margin_fail.json` | 1 | — | 仅可达，未达 8 px 裕量 | 无；顶点竖向裕量约 5.333 px |
| `--config examples/too_high.json` | 1 | — | 不可达（目标高于最高点） | 无 |

`examples/coyote_rescue.json`（与 `forgiving_gap.json` 仅 `gap_px` 不同：170 对 96）说明模型允许的现象：名义边缘起跳落在台沿前 8 px（不安全也够不到），但离开台沿后 **27.898 ms** 起跳已可“原始可达”，**58.850 ms** 以后起跳才有 8 px 安全裕量；100 ms 的 coyote 上限内后约 41 ms 是安全窗。这不是“土狼时间凭空增加距离”，而是延迟起跳前先下落 12 px，导致从更低处回到同一平台高度所需的总滞空更长；公式与数值验证见[输入时机、coyote 与 buffer](#输入时机coyote-与-buffer)。

人类可读输出节选（`forgiving_gap.json`）：

```text
jumpfit 0.1.0 | 模型 jumpfit-ballistics-v1 | 结论: PASS（exit 0）
请求模式: auto | 选中模式: none
...
  脚底最高点 apex=120.333 px；头顶最高点（仅报告）=164.333 px
  到最高点时间=316.667 ms；回到起跳面高度滞空时间=633.333 ms
  回到起跳面高度理论最大水平位移=190.000 px（脚底锚点，水平匀速假设）
...
  none   安全 | 原因=safe | 可达窗=[-220.000, 0.000] | 安全窗=[-193.333, 0.000]
  coyote 安全 | 原因=safe | 可达窗=[-220.000, 100.000] | 安全窗=[-193.333, 100.000]
  buffer 安全 | 原因=safe | 可达窗=[-120.000, 0.000] | 安全窗=[-120.000, 0.000]
  both   安全 | 原因=safe | 可达窗=[-120.000, 100.000] | 安全窗=[-120.000, 100.000]
```

### CLI 选项

| 选项 | 含义 |
|---|---|
| `--config PATH` | 必填。JSON 配置路径；`-` 表示 stdin。UTF-8 支持带 BOM。 |
| `--mode {auto,none,coyote,buffer,both}` | 默认 `auto`。`auto` 选择 `none > coyote > both > buffer` 中第一个有安全窗的策略；显式模式只检查该策略。 |
| `--json` | 输出 JSON；配置/扫描语义错误时输出 `{"error":{"type":"invalid_input","message":"..."},"exit_code":2}`。参数拼写或非法 `--mode` 由 argparse 写 stderr 并退出 2。 |
| `--sweep-gap START:END:STEPS` | 在 `gap_px` 闭区间 `[START, END]` 等距采样 `STEPS` 个点（`1..200`）；只改变间隙，其余来自配置与覆盖。至少一个采样通过则退出 0，否则 1。 |
| `--gravity-px-s2`、`--jump-velocity-px-s`、`--run-speed-px-s`、`--player-width-px`、`--player-height-px`、`--start-platform-width-px`、`--landing-platform-width-px`、`--gap-px`、`--rise-px`、`--short-hop-ratio`、`--coyote-ms`、`--buffer-ms`、`--min-margin-px` | 覆盖同名配置字段；单位写在字段名里。 |
| `--version`、`-h/--help` | 版本与帮助。 |

### 退出码与 JSON

| 退出码 | 含义 |
|---:|---|
| `0` | 选中策略可达且通过要求的安全裕量（有非空安全窗）。`auto` 时至少一种策略如此。扫描时至少一个采样如此。 |
| `1` | 可达但裕量不足，或所选/所有策略不可达；扫描时所有采样都失败。 |
| `2` | 输入错误：配置缺字段/未知字段/类型或取值非法/非有限数、坏 JSON、读不到文件、模式或扫描参数非法、argparse 用法错误。 |

`--json` 成功输出（`modes` 各字段固定存在）：

```json
{
  "tool": {"name": "jumpfit", "version": "0.1.0", "model": "jumpfit-ballistics-v1", "disclaimer_zh": "..."},
  "inputs": {"gravity_px_s2": 2400.0, "gap_px": 170.0, "...": "全部规范化输入"},
  "kinematics": {
    "effective_jump_velocity_px_s": 760.0,
    "apex_height_px": 120.333333,
    "head_apex_height_px": 164.333333,
    "apex_time_ms": 316.666667,
    "level_airtime_ms": 633.333333,
    "level_max_distance_px": 190.0,
    "target_rise_px": 0.0,
    "target_height_crossing_times_s": [0.0, 0.633333333],
    "target_landing_time_s": 0.633333333,
    "target_max_distance_px": 190.0
  },
  "nominal_launch": {
    "landing_anchor_x_px": 176.0,
    "landing_time_ms": 633.333333,
    "left_margin_px": -8.0,
    "right_margin_px": 160.0,
    "lateral_margin_px": -8.0,
    "vertical_margin_px": 120.333333,
    "lip_clearance_px": 45.333333,
    "landing_supported": false,
    "lip_clear": true,
    "raw_reachable": false,
    "margin_met": false
  },
  "modes": {
    "none": {"reachable": false, "safe": false, "reason": "no_feasible_timing",
             "reachable_input_window_ms": null, "safe_input_window_ms": null},
    "coyote": {"reachable": true, "safe": true, "reason": "safe",
               "reachable_input_window_ms": [27.897948, 100.0],
               "safe_input_window_ms": [58.849737, 100.0]},
    "buffer": {"reachable": false, "safe": false, "reason": "no_feasible_timing",
               "reachable_input_window_ms": null, "safe_input_window_ms": null},
    "both": {"reachable": true, "safe": true, "reason": "safe",
             "reachable_input_window_ms": [27.897948, 100.0],
             "safe_input_window_ms": [58.849737, 100.0]}
  },
  "verdict": {
    "mode_requested": "auto",
    "selected_mode": "coyote",
    "pass": true,
    "exit_code": 0,
    "reason": "safe",
    "summary_zh": "PASS：模式 coyote 在模型内可达，且存在满足最小裕量 8 px 的输入时机。"
  }
}
```

说明：上面省略了部分输入字段与文字，只展示结构与 `gap_px=170` 的关键值。扫描模式的 JSON 为 `{"tool":..., "sweep":{"parameter":"gap_px","start_px":...,"end_px":...,"steps":...,"samples_px":[...],"mode_requested":...,"passed":...,"total":...,"any_pass":...,"exit_code":...}, "results":[每次 evaluate 的完整结果]}`。

`reason` 取值：`safe`、`margin_too_small`（模式原始可达但无安全窗）、`no_feasible_timing`（没有可行按键时机）、`start_platform_too_narrow`、`landing_platform_too_narrow`、`target_above_apex`。顶层 `verdict.reason` 为 `safe`、`insufficient_clearance`（有任一模式可达但所选/全部无安全窗）、`target_above_apex`、`start_platform_too_narrow`、`landing_platform_too_narrow` 或 `unreachable`。JSON 中所有数值四舍五入到 6 位小数（部分时刻 9 位）；判定基于未四舍五入的内部双精度值。

### 作为库调用

```python
from jumpfit import ConfigError, JumpConfig, evaluate, sweep_gap

cfg = JumpConfig.from_mapping({
    "gravity_px_s2": 2400,
    "jump_velocity_px_s": 760,
    "run_speed_px_s": 300,
    "player_width_px": 28,
    "player_height_px": 44,
    "start_platform_width_px": 200,
    "landing_platform_width_px": 180,
    "gap_px": 170,
    "rise_px": 0,
    "short_hop_ratio": 1.0,
    "coyote_ms": 100,
    "buffer_ms": 120,
    "min_margin_px": 8,
})
result = evaluate(cfg)                 # 也可直接传 dict；默认 mode="auto"
print(result["verdict"]["exit_code"])  # 0
print(result["modes"]["coyote"]["safe_input_window_ms"])  # [58.849737, 100.0]

strict = evaluate(cfg, mode="none")    # 显式只看无辅助；结果为可失败的 1
table = sweep_gap(cfg, 150, 190, 9)    # 闭区间 9 个采样点
```

`evaluate(config, mode="auto")` 永远不修改输入映射；对相同输入返回相同的可 JSON 序列化字典。`JumpConfig` 是冻结 dataclass；`from_mapping` 与 `evaluate` 都会校验并抛出 `ConfigError`（`ValueError` 子类）。`sweep_gap` 的非法参数同样抛出 `ConfigError`。

### 测试与 CI

```bash
python -m unittest discover -s tests -v
```

- 共 **49 项** `unittest`（`tests/test_model.py` 与 `tests/test_cli.py`）：自由落体/顶点/滞空/水平边界闭式验证、短按比例、高台与下台高度、精确落点边界、碰撞盒完全支撑、台沿侧碰、裕量边界、coyote/buffer/两者时序窗、buffer 被站台时长截断、不可达、非法输入、JSON/退出码、sweep 与 CLI 错误路径。当前本地运行于 Python 3.11.15：**49 tests, OK**。
- CI workflow：[`.github/workflows/ci.yml`](.github/workflows/ci.yml)，在 push 与 pull_request 上运行 Python **3.10 / 3.12 / 3.13** 矩阵的同一测试命令；最小 `permissions: contents: read`，带 concurrency（新运行取消旧运行）。本地实跑版本为 3.11.15，其余版本由 CI 矩阵声明与执行；徽章状态由 GitHub Actions 实际运行决定。

## 模型：公式、单位与约定

模型标识：`jumpfit-ballistics-v1`。它是**解析/半解析的初等运动学单跳模型**；除连续时间边界用二分求根外没有随机性、帧率采样或外部状态。

### 坐标、碰撞盒与“完全支撑”

- 单位：长度 `px`，速度 `px/s`，加速度 `px/s²`，`coyote_ms`、`buffer_ms` 与所有输入窗为 `ms`；运动学时刻（`_s`）为 `s`；`short_hop_ratio` 无量纲。输出字段名带单位后缀，避免混用。
- `x` 向右为正，`y` 向上为正；起跳台顶面在 `y = 0`，占 `x ∈ [-S, 0]`；落点台顶面在 `y = R`（`rise_px`，正=更高，可为负=更低），占 `x ∈ [gap, gap + W]`，其中 `gap = gap_px ≥ 0`。
- 角色碰撞盒宽 `w = player_width_px`、高 `h = player_height_px`，脚底锚点是盒底边中点 `(x, y)`，盒占 `[x - w/2, x + w/2] × [y, y + h]`。**支撑采用严格的“整盒在台上”约定**：站立与落地成功都要求脚底整个宽度落在台面内；不支持“脚尖只搭一点也算站稳/落地”的引擎行为。因此落点锚点可行区间是 `[gap + w/2, gap + W - w/2]`，要求 `W ≥ w`；起跳台要求 `S ≥ w`。`S < w` 或 `W < w` 是合法的“不可达”几何，不是非法输入（退出码 1，原因 `start_platform_too_narrow` / `landing_platform_too_narrow`）。
- 角色高度 `h` 只用于报告 `head_apex_height_px = h + apex_height_px`，不参与本版碰撞判定（没有天花板/头顶障碍）。
- 时间零点 `T0`：角色在起跳台上以 `vx` 向右走，脚底锚点位于最后完全支撑点 `x = -w/2` 的瞬间。完整支撑的站位是 `x ∈ [-S + w/2, -w/2]`，站立时长 `T_stance = (S - w) / vx`（若 `S ≥ w`）。输入时刻 `τ`（秒）相对 `T0`：`τ < 0` 为提前，`τ > 0` 为离开完全支撑之后。
- 重力 `g = gravity_px_s2 > 0` 向下恒定；起跳垂直速度 `vy = jump_velocity_px_s > 0` 向上；有效起跳速度 `u = vy * short_hop_ratio`，`0 < short_hop_ratio ≤ 1`。水平方向采用**瞬时到速、空中匀速**：起跳前与腾空期水平速度恒为 `vx = run_speed_px_s > 0`，没有水平加速度项。

### 自由弹道与名义满跳输出

从起跳高度 `y0`、脚底锚点 `x0` 出发的自由飞行（`t` 为起跳后的局部时间，秒）：

```text
x(t) = x0 + vx * t
y(t) = y0 + u * t - (1/2) * g * t^2
```

名义满跳从 `y0 = 0, x0 = -w/2` 起算（`τ = 0` 的起跳；延迟起跳的弹道另行计算）：

```text
apex_height_px              = u^2 / (2g)              # 脚底相对起跳台面
head_apex_height_px         = apex_height_px + h
apex_time_ms                = 1000 * u / g
level_airtime_ms            = 1000 * 2u / g            # 回到 y=0
level_max_distance_px       = vx * 2u / g             # 回到 y=0 的水平位移
```

落点台高度 `R` 的交点由 `R = u t - g t^2 / 2` 得：

```text
判据 radicand = u^2 - 2 g R >= 0
t_up = (u - sqrt(u^2 - 2gR)) / g,  t_down = (u + sqrt(u^2 - 2gR)) / g
```

`target_height_crossing_times_s` 按时间顺序列出非负根（`R=0` 时为 `[0, 2u/g]`；`R<0` 时只列下降根；`R>最高点` 时为空）。`target_landing_time_s = t_down`，`target_max_distance_px = vx * t_down`（名义满跳在目标高度的最大水平位移；`R > u²/(2g)` 时为 `null`）。这些是**不扣平台边缘、碰撞盒与输入策略的运动学上界**，实际是否落在落点台上由下面约束决定。

### 平台边界、台沿与安全裕量

设某次起跳的脚底锚点落地位置为 `x_end`（相对起跳台右沿 `x=0`），该次起跳在目标高度以上的其余顶点高度为 `y_peak`（相对起跳台面 `y=0`）：

- **完全支撑落点**：`x_end ∈ [gap + w/2, gap + W - w/2]`（原始）。左右横向裕量：

```text
left_margin  = x_end - (gap + w/2)
right_margin = (gap + W - w/2) - x_end
lateral_margin = min(left_margin, right_margin)
```

- **顶点竖向裕量**：`vertical_margin = y_peak - R`。`R` 高于 `y_peak` 时不可达。
- **安全要求**：给定 `m = min_margin_px ≥ 0`，安全窗除了原始可达外还要求 `lateral_margin ≥ m` 且 `vertical_margin ≥ m`。等价地，安全落点区间为 `[gap + w/2 + m, gap + W - w/2 - m]`，要求 `W ≥ w + 2m`；顶点要求 `y_peak - R ≥ m`。当 `m=0` 时安全窗等于原始窗（允许贴合边界，使用极小浮点容差）。
- **高台/低台台沿侧碰（实心柱假设）**：落点台被当作向下无限延伸的实心柱。碰撞盒右边沿第一次到达落点台左立面 `x = gap` 的绝对时刻是 `T_lip = gap / vx`（从 `T0` 起算；盒右沿初始在 `x=0`）。若此时脚底低于 `y=R`，盒子会撞上落点台左侧面，判为不可达。`y_lip(τ)` 取“从首次台沿接触到起跳瞬间之间脚底最低高度”：若 `τ ≤ T_lip`，取 `T_lip` 时刻的弹道高度；若 `τ > T_lip`，起跳前还在台沿附近下落，取起跳瞬间高度 `-gτ²/2`。要求 `y_lip(τ) ≥ R`。由于穿台/贴墙滑行/角点修正被忽略，这是保守的筛选条件；例如目标高度恰等于顶点且与台沿有水平距离时，盒子会先撞侧壁，模型不会让它“擦角站上”。
- **没有“下方穿越”或“高台撞头”**：本版没有单向平台（不能从下方穿上去再落到顶面）、没有平台底面/天花板碰撞，也没有悬挑结构；落到台面的高度必须在下降段、且在水平完全支撑区间内。若关卡有天花板、悬挑或可从下方穿过的平台，需要把它们作为额外人工约束，或等待未来版本；模型不会自动推断这些几何。

### 输入时机、coyote 与 buffer

策略语义（所有时刻以 ms 输入、内部换算为 s；窗口边界含端点）：

| 模式 | 何时可触发跳跃 | 按键时刻 `τ` 的“触发时刻” | 接受域 |
|---|---|---|---|
| `none` | 仅完全支撑且在台上时立即起跳 | `τ`（`τ ≤ 0`） | `τ ∈ [-T_stance, 0]` |
| `coyote` | 台上立即起跳；离开完全支撑后 `≤ C = coyote_ms/1000` 秒内仍可起跳 | `τ`（`τ ≤ 0` 立即；`τ > 0` 延迟） | `τ ∈ [-T_stance, C]` |
| `buffer` | 仅“边缘缓冲”：提前按键先记住，到 `T0` 才起跳；`τ=0` 立即 | `0` | `τ ∈ [-min(B, T_stance), 0]`，`B = buffer_ms/1000`；`B=0` 退化为 `none` |
| `both` | 提前按键按 buffer 排队到 `T0`；`T0` 立即；之后 `≤ C` 按 coyote 延迟起跳 | `0`（`τ < 0`）；`τ`（`τ ≥ 0`） | 负侧 `[-min(B, T_stance), 0)` 加正侧 `[0, C]`；`B=0` 时等同 `coyote` |

**buffer 语义必须特别注意**：这里的 `buffer_ms` 是**边缘输入排队（ledge-buffer）**的一种显式简化：把 `[-B_eff, 0)` 内的按键保留到 `T0` 才触发，`B_eff = min(B, (S-w)/vx)`，所以它只能改善“因过早起跳而落短/输入来不及”的容错，不能增加单跳的水平射程（`τ=0` 的名义弹道不变）。它不是对所有引擎的标准“落地前按跳、落地瞬间自动跳起”的落地缓冲；本版不模拟落地后的下一跳队列。没有缓冲时，`τ < 0` 的按键会在当时立即起跳（从站位内的更左处起跳，落点整体左移）；`τ > 0` 的按键需要 coyote，否则被忽略。`buffer` 模式在 `B>0` 时，超过 `-B_eff` 的提前按键已过期，**不会**像 `none` 那样在更早处立即起跳。

对 `τ ≤ 0`（台上立即起跳；或 `τ=0` 的队列触发）：

```text
x0 = -w/2 + vx * τ,    y0 = 0
s0 = (u + sqrt(u^2 - 2gR)) / g                    # 从 y0=0 下降到 y=R 的局部时间
x_end(τ) = x0 + vx * s0 = -w/2 + vx * (τ + s0)
y_peak(τ) = u^2 / (2g)                            # 相对台面 y=0
```

对 `τ > 0` 的 coyote 延迟起跳：角色在 `[0, τ]` 以 `vx` 向右、按重力自由下落；`τ` 时刻脚底在 `y0 = -gτ²/2`、锚点 `x0 = -w/2 + vx τ`，随后以有效垂直速度 `u` 起跳：

```text
s(τ) = (u + sqrt(u^2 - 2g(R + gτ²/2))) / g        # 从 y0=-gτ²/2 下降到 y=R 的局部时间
x_end(τ) = -w/2 + vx * (τ + s(τ))
y_peak(τ) = u^2 / (2g) - gτ²/2                    # 相对台面 y=0
```

下降根存在要求根号内非负，且 `y_peak(τ) ≥ R`（原始）/ `y_peak(τ) - R ≥ m`（安全）。`s(τ)` 的根号项随 `τ` 增大而减小，但总时间 `τ + s(τ)` 增大：这正是“延迟起跳可以到得更远”的来源，也意味着它换来的是更低的顶点裕量。示例 `gap=170, τ=100 ms`：

```text
y0 = -0.5 * 2400 * 0.1^2 = -12 px
s  = (760 + sqrt(760^2 - 2*2400*(0+12))) / 2400 = 0.617129... s
x_end = -14 + 300 * (0.1 + 0.617129...) = 201.138782... px
y_peak = 120.333333... - 12 = 108.333333... px
```

锚点离原始左边界 `170+14=184` 有 `17.1388 px`，离安全内缩左边界 `192` 有 `9.1388 px`，所以 `τ=100 ms` 处在 8 px 安全窗内，窗口右端被 `C=100 ms` 截断。该数值测试见 `tests/test_model.py::AssistTimingTests::test_coyote_trajectory_includes_pre_jump_fall`。

### 可行时间窗怎么求

对固定配置和模式，在策略接受域内求使所有约束成立的 `τ` 集合：

1. `x_end(τ)` 在 `τ≤0` 段以斜率 `vx` 严格递增；在 `τ>0` 段也严格递增（`d x_end/dτ = vx * (1 + gτ / sqrt(u² - 2g(R+gτ²/2))) > 0`）。因此落点/内缩区间给出一个 `τ` 区间。
2. 顶点约束 `y_peak(τ) - R ≥ m` 对 `τ>0` 给出上界 `τ ≤ sqrt(2(u²/(2g) - R - m)/g)`（`τ≤0` 时恒定）；若不满足则无窗。
3. 台沿净空 `y_lip(τ) ≥ R` 关于 `τ` 是单峰（先增后减）函数，满足它的集合也是一个区间；与前面的区间求交。落点/顶点边界与台沿交点均用双精度二分到 `1e-12 s` 量级。
4. `buffer` 的负时段把整个 `[-B_eff, 0)` 映射到 `τ=0` 的同一弹道：若名义弹道满足条件，该段全有或全无；`both` 再把负侧与正侧（coyote）可行域合并。若名义在 `0` 不满足但正侧可行（例如名义落短、需要延迟加长），安全窗可以只从正值开始，此时负侧缓冲不贡献窗口（`test_buffer_only_cannot_extend_horizontal_reach` 覆盖）。

输出中的两个窗口都相对 `T0`，单位 ms：`reachable_input_window_ms` 只要求原始可达（完全支撑 + 不撞台沿 + 顶点可达），`safe_input_window_ms` 还要求 `min_margin_px` 的横向和竖向裕量。输出为 `[lo, hi]`（单点窗为 `[t, t]`）或 `null`。存在 `safe_input_window_ms` 即 `safe=true`，这是退出码 0 的充要条件；`reachable=true` 但 `safe=false` 时退出码 1、原因 `margin_too_small`。`auto` 不挑“最宽窗”，而是按 `none > coyote > both > buffer` 选择第一个安全模式，避免在无辅助已安全时夸称需要辅助。

除输入窗外，`kinematics.target_height_crossing_times_s` 给出名义满跳在目标高度的物理交点时刻（秒，上升/下降；这是另一种“落到目标高度的可行时间窗”含义）。两者不要混淆：前者是**按键时机容错**，后者是**单条弹道的高度交点**。

### 输入字段、单位与合法范围

| 字段 | 必填 | 默认 | 单位 | 合法范围/含义 |
|---|---:|---:|---|---|
| `gravity_px_s2` | 是 | — | px/s² | `(0, 1e8]`，正=向下 |
| `jump_velocity_px_s` | 是 | — | px/s | `(0, 1e7]`，向上初速度 `vy` |
| `run_speed_px_s` | 是 | — | px/s | `(0, 1e7]`，瞬时/恒定水平最大速度 `vx` |
| `player_width_px` | 是 | — | px | `(0, 1e6]`，碰撞盒宽 `w` |
| `player_height_px` | 是 | — | px | `(0, 1e6]`，碰撞盒高 `h`，仅报告头顶顶点 |
| `start_platform_width_px` | 是 | — | px | `(0, 1e6]`，起跳台宽 `S`；`S<w` 时合法但不可达 |
| `landing_platform_width_px` | 是 | — | px | `(0, 1e6]`，落点台宽 `W`；`W<w` 时合法但不可达 |
| `gap_px` | 是 | — | px | `[0, 1e6]`，两平台顶面之间的净水平间隙；必须非负（不支持平台重叠） |
| `rise_px` | 否 | 0 | px | `[-1e6, 1e6]`，落点台顶面相对起跳台顶面的高度；正=更高 |
| `short_hop_ratio` | 否 | 1.0 | 无量纲 | `(0, 1]`，`u = vy * r`；`<1` 表示短按/可变跳的整段等效起跳速度缩放 |
| `coyote_ms` | 否 | 0 | ms | `[0, 600000]`，离开完全支撑后的允许延迟；0 等于无 coyote |
| `buffer_ms` | 否 | 0 | ms | `[0, 600000]`，边缘缓冲最大提前按键量（被 `T_stance` 截断）；0 等于无 buffer |
| `min_margin_px` | 否 | 0 | px | `[0, 1e6]`，安全窗要求的横向与顶点竖向最小裕量 |

所有值必须是有限数值（整数或浮点，布尔值不算数值）；未知字段、缺失必填字段、字符串数字、`NaN`/`Infinity` 都会被拒绝（`ConfigError`，CLI 退出 2）。当前环境是双精度浮点；结果在小于 `1e-9 px` / `1e-12 s` 的容差内把浮点噪声当作边界相等，再四舍五入显示到 6 位小数。

### 边界与局限

请把这些限制和数值一起阅读：

1. **不是商业引擎实测或预测**：没有算法预测 Unity、Godot、GameMaker、Unreal、Box2D 等的真实结果；引擎的固定时间步、碰撞皮肤（skin/contact offset）、子步、边缘吸附、台阶处理、角色控制器状态机、输入采样帧、土狼计时起点与取消规则都会让真实结果偏离本模型。
2. **单跳、无连招**：只分析从起跳台到落点台的一次跳跃；没有二段跳、抓边、冲刺、空中变向、落地后的下一跳缓冲/连跳；`buffer_ms` 在这里是边缘输入排队，不是通用落地缓冲（见上）。
3. **运动学简化**：重力恒定；无空气阻力/浮力/可变重力；水平速度瞬时达到 `vx` 且腾空恒为 `vx`；没有加速度/减速段、转身、对角速度或地面摩擦。若真实游戏有加速曲线，应把 `run_speed_px_s` 换成实际离台且腾空能维持的水平速度（或扩展模型）。
4. **短按是速度缩放**：`short_hop_ratio` 把整个起跳速度按比例缩放，得到缩放后的抛物线；真实可变跳可能是松键即截断速度、按住时长映射到重力/跳跃保持，形状不同，本模型不模拟逐帧按键保持。
5. **几何是实心柱 + 整盒支撑**：落点台为从顶面向下无限延伸的实心柱；没有下方穿越/单向平台、没有天花板和“高台撞头”、没有平台底部/侧面圆角、没有移动平台/斜坡/弹性板；起始与落地都要求碰撞盒完全在台面内，而不是只搭一点。高度方向只有落点台顶面碰撞；盒高只参与报告。`gap_px < player_width_px` 时两平台水平投影重叠并不被禁止，但落点仍需完全支撑；`gap=0` 且 `rise>0` 的贴墙台阶会因实心侧面/台沿条件被保守判为不可达。
6. **coyote 的起点定义**：本模型以“脚底锚点越过最后完全支撑点 `x=-w/2`”为失去支撑、开始计时的时刻；真实引擎可能按中心、重心、脚底重叠像素或角色状态定义，数值会不同。延迟起跳的轨迹只在下落未低于落点台顶面、且未先发生侧碰时有效。
7. **buffer 是约定，不是引擎规则**：没有“提前按跳但角色仍在完全支撑时却先不跳”的标准；本模型把它定义为边缘排队，因此对无辅助也会更早起跳的站位，`buffer` 模式反而会拒绝过早在站位内的按键。把 `buffer_ms=0` 可让 `buffer` 退化为 `none`、`both` 退化为 `coyote`。
8. **公平性是规范性判断**：工具只给“这组模型与裕量下是否存在安全窗”，不替设计者决定 8 px、120 ms 或某条曲线是否等于“好玩/公平”。调整参数时请同时做真实引擎试玩与可玩性测试。
9. **边界敏感**：`safe_input_window_ms` 可能极窄（甚至单点或空），很小的参数变化会改变退出码；使用参数扫描看趋势，不要只看单点 PASS/FAIL。

## 上游

选题受 2026-12-23 日雷达 B 档条目 [`ndragun92/gamedev-craft`](https://github.com/ndragun92/gamedev-craft)（MIT，★304，面向 AI 编码代理的游戏开发实践与指南）的“游戏手感要定量分析”问题域启发。它不是本项目的代码上游、依赖或官方背书；`jumpfit` 的模型、代码、测试、示例与文档均为原创，没有复制其提示词、指南文本或代码。完整来源记录、许可与关系说明见 [upstream.md](upstream.md)。

## 许可

本项目以 **MIT License** 发布，版权归 uppercrusteve（2026），全文见 [LICENSE](LICENSE)。可以自由使用、修改、再分发；请保留版权与许可声明。上游灵感条目同为 MIT，但本项目未包含其代码，故不附带其版权声明；详见 [upstream.md](upstream.md)。

## 原创

- `jumpfit` 的物理定义（整盒支撑、实心柱台沿净空、连续输入时机窗、边缘 buffer 排队、四种策略及裕量公式）、求解器、CLI、测试与文档均为本项目原创实现；写作时没有复制任何上游仓库的提示词、指南或代码片段。
- 灵感仅来自问题域背景元数据（仓库名、描述、MIT 许可、星标与分数见 `upstream.md`）；数值模型没有宣称与任何商业游戏或引擎实测一致。
- 本仓库由 `uppercrusteve` 维护；提交作者为 `uppercrusteve <uppercrusteve@users.noreply.github.com>`。

## 仓库结构

```text
jumpfit/
├── .github/workflows/ci.yml   # Python 3.10/3.12/3.13 unittest CI，contents: read，concurrency
├── jumpfit/
│   ├── __init__.py            # 导出 evaluate / sweep_gap / JumpConfig / ConfigError
│   ├── __main__.py            # python -m jumpfit
│   ├── cli.py                 # argparse CLI、中文报告、JSON、退出码、扫描
│   └── model.py               # 初等运动学、窗口求解、验证、判定
├── tests/                     # 49 项 unittest（模型 31 + CLI 18）
├── examples/                  # 可复现实验配置（5 个）
├── upstream.md                # 灵感来源/许可/原创关系
├── LICENSE                    # MIT
└── README.md
```
