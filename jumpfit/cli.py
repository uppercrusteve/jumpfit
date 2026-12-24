"""Command-line interface for jumpfit."""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path
from typing import Any, Sequence

from .model import (
    ConfigError,
    JumpConfig,
    MODEL_ID,
    MODES,
    VERSION,
    evaluate,
    sweep_gap,
)

_OVERRIDE_FLAGS = (
    ("--gravity-px-s2", "gravity_px_s2"),
    ("--jump-velocity-px-s", "jump_velocity_px_s"),
    ("--run-speed-px-s", "run_speed_px_s"),
    ("--player-width-px", "player_width_px"),
    ("--player-height-px", "player_height_px"),
    ("--start-platform-width-px", "start_platform_width_px"),
    ("--landing-platform-width-px", "landing_platform_width_px"),
    ("--gap-px", "gap_px"),
    ("--rise-px", "rise_px"),
    ("--short-hop-ratio", "short_hop_ratio"),
    ("--coyote-ms", "coyote_ms"),
    ("--buffer-ms", "buffer_ms"),
    ("--min-margin-px", "min_margin_px"),
)


def _reconfigure_streams() -> None:
    for stream in (sys.stdout, sys.stderr):
        try:
            stream.reconfigure(encoding="utf-8")
        except (AttributeError, ValueError, OSError):
            pass


def _build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="jumpfit",
        description=(
            "2D 平台跳跃缺口评估：初等运动学、确定性输入时序窗、四种辅助策略。"
            "退出码 0=选中模式安全通过；1=不可达或裕量不足；2=输入错误。"
        ),
    )
    parser.add_argument(
        "--config",
        required=True,
        metavar="PATH",
        help="JSON 配置路径；传 - 从标准输入读取。",
    )
    parser.add_argument(
        "--mode",
        choices=("auto",) + MODES,
        default="auto",
        help="auto（默认，至少一种策略通过）或只检查 none/coyote/buffer/both。",
    )
    parser.add_argument(
        "--json",
        action="store_true",
        dest="json_output",
        help="输出稳定键名的 JSON 而不是中文报告。",
    )
    parser.add_argument(
        "--sweep-gap",
        metavar="START:END:STEPS",
        default=None,
        help="在 gap_px 的闭区间上等距采样 STEPS 个点（1..200），至少一个通过则退出 0。",
    )
    parser.add_argument("--version", action="version", version=f"%(prog)s {VERSION}")
    for flag, field in _OVERRIDE_FLAGS:
        parser.add_argument(
            flag,
            dest=field,
            type=float,
            default=argparse.SUPPRESS,
            metavar="FLOAT",
            help=f"覆盖配置字段 {field}（单位见字段名）。",
        )
    return parser


def _read_mapping(path: str) -> dict[str, Any]:
    try:
        if path == "-":
            raw = sys.stdin.read()
        else:
            raw = Path(path).read_text(encoding="utf-8-sig")
    except OSError as exc:
        raise ConfigError(f"无法读取配置 {path!r}: {exc}") from exc
    try:
        data = json.loads(raw)
    except json.JSONDecodeError as exc:
        raise ConfigError(
            f"配置不是合法 JSON：{exc.msg}（第 {exc.lineno} 行，第 {exc.colno} 列）。"
        ) from exc
    if not isinstance(data, dict):
        raise ConfigError("配置 JSON 顶层必须是对象。")
    return data


def _parse_sweep(text: str) -> tuple[float, float, int]:
    parts = text.split(":")
    if len(parts) != 3:
        raise ConfigError("--sweep-gap 格式必须为 START:END:STEPS，例如 140:190:11。")
    try:
        start = float(parts[0])
        end = float(parts[1])
        steps = int(parts[2])
    except ValueError as exc:
        raise ConfigError(
            "--sweep-gap 的 START/END 必须是数值，STEPS 必须是整数。"
        ) from exc
    return start, end, steps


def _fmt(value: float | None, digits: int = 3) -> str:
    if value is None:
        return "—"
    rounded = round(float(value), digits)
    if rounded == 0:
        rounded = 0.0
    return f"{rounded:.{digits}f}"


def _fmt_ms_window(window: list[float] | None) -> str:
    if window is None:
        return "—"
    lo = window[0]
    hi = window[1]
    if abs(lo) < 0.0005:
        lo = 0.0
    if abs(hi) < 0.0005:
        hi = 0.0
    return f"[{lo:.3f}, {hi:.3f}]"


def format_human_report(result: dict[str, Any]) -> str:
    verdict = result["verdict"]
    kin = result["kinematics"]
    nominal = result["nominal_launch"]
    cfg = result["inputs"]
    status = "PASS" if verdict["pass"] else "FAIL"
    lines: list[str] = [
        f"jumpfit {VERSION} | 模型 {MODEL_ID} | 结论: {status}（exit {verdict['exit_code']}）",
        f"请求模式: {verdict['mode_requested']} | 选中模式: {verdict['selected_mode'] or '—'}",
        verdict["summary_zh"],
        f"边界提醒: {result['tool']['disclaimer_zh']}",
        "",
        "输入（长度 px，速度 px/s，加速度 px/s²，时间 ms，比例无量纲）:",
        f"  重力 g={cfg['gravity_px_s2']:g} px/s²；起跳速度 vy={cfg['jump_velocity_px_s']:g} px/s；"
        f"水平速度 vx={cfg['run_speed_px_s']:g} px/s；短按比例 r={cfg['short_hop_ratio']:g}",
        f"  碰撞盒 {cfg['player_width_px']:g}×{cfg['player_height_px']:g} px；"
        f"起跳台宽 {cfg['start_platform_width_px']:g} px；落点台宽 {cfg['landing_platform_width_px']:g} px",
        f"  净间隙 gap={cfg['gap_px']:g} px；落点高度差 rise={cfg['rise_px']:g} px（正=更高）；"
        f"coyote={cfg['coyote_ms']:g} ms；buffer={cfg['buffer_ms']:g} ms；要求裕量={cfg['min_margin_px']:g} px",
        "",
        "名义满跳弹道（从起跳台面 y=0 起算，短按按起跳速度比例缩放；不是延迟起跳的弹道）:",
        f"  脚底最高点 apex={_fmt(kin['apex_height_px'])} px；头顶最高点（仅报告）={_fmt(kin['head_apex_height_px'])} px",
        f"  到最高点时间={_fmt(kin['apex_time_ms'])} ms；回到起跳面高度滞空时间={_fmt(kin['level_airtime_ms'])} ms",
        f"  回到起跳面高度理论最大水平位移={_fmt(kin['level_max_distance_px'])} px（脚底锚点，水平匀速假设）",
        f"  落到目标高度 rise={_fmt(kin['target_rise_px'])} px：高度交点时刻(s)="
        f"{kin['target_height_crossing_times_s']}；下降落地时刻(s)={kin['target_landing_time_s']}；"
        f"目标高度最大水平位移={_fmt(kin['target_max_distance_px'])} px",
    ]
    if nominal is None:
        lines.append(
            "  名义边缘起跳（τ=0 ms）: 无（平台没有可站立的完全支撑位置，或目标高度不可达）"
        )
    else:
        lines += [
            "  名义边缘起跳（τ=0 ms，脚底锚点坐标相对起跳台右沿）:",
            f"    落地锚点 x={_fmt(nominal['landing_anchor_x_px'])} px；落地时刻={_fmt(nominal['landing_time_ms'])} ms；"
            f"左/右横向裕量={_fmt(nominal['left_margin_px'])}/{_fmt(nominal['right_margin_px'])} px",
            f"    最小横向裕量={_fmt(nominal['lateral_margin_px'])} px；顶点竖向裕量={_fmt(nominal['vertical_margin_px'])} px；"
            f"台沿净空={_fmt(nominal['lip_clearance_px'])} px",
            f"    完全支撑={nominal['landing_supported']}；台沿不侧碰={nominal['lip_clear']}；"
            f"原始可达={nominal['raw_reachable']}；满足裕量={nominal['margin_met']}",
        ]

    lines += [
        "",
        "输入时机窗（τ 以 ms 计，相对最后一个完全支撑瞬间 T0；负=提前，正=离台后延迟）:",
    ]
    for name in MODES:
        item = result["modes"][name]
        state = (
            "安全" if item["safe"] else ("仅可达" if item["reachable"] else "不可达")
        )
        lines.append(
            f"  {name:<6} {state} | 原因={item['reason']} | "
            f"可达窗={_fmt_ms_window(item['reachable_input_window_ms'])} | "
            f"安全窗={_fmt_ms_window(item['safe_input_window_ms'])}"
        )
    lines += [
        "  注: none=无辅助；coyote=仅土狼时间；buffer=仅边缘缓冲；both=两者。",
        "      buffer 的约定是“在 [-B,0) 内按键先排队，到 T0 才触发”，不是通用落地缓冲。",
        "      安全窗同时要求：完全支撑、不撞台沿、最小横向裕量与最小顶点竖向裕量；详见 README。",
        "",
    ]
    return "\n".join(lines)


def format_sweep_human(payload: dict[str, Any]) -> str:
    sweep = payload["sweep"]
    lines = [
        f"jumpfit {VERSION} | 参数扫描 gap_px | 模式 {sweep['mode_requested']} | "
        f"通过 {sweep['passed']}/{sweep['total']}（exit {sweep['exit_code']}）",
        f"范围 [{sweep['start_px']:g}, {sweep['end_px']:g}] px，{sweep['steps']} 个采样点；"
        "至少一个采样通过则 exit 0。",
        f"边界提醒: {payload['tool']['disclaimer_zh']}",
        "",
        "gap_px\t判定\t选中\t       none 安全窗(ms)\t     coyote 安全窗(ms)\t     buffer 安全窗(ms)\t       both 安全窗(ms)",
    ]
    for item in payload["results"]:
        verdict = item["verdict"]
        row = [
            f"{item['inputs']['gap_px']:.3f}",
            "PASS" if verdict["pass"] else "FAIL",
            verdict["selected_mode"] or "—",
        ]
        row.extend(
            _fmt_ms_window(item["modes"][name]["safe_input_window_ms"]).rjust(22)
            for name in MODES
        )
        lines.append("\t".join(row))
    lines += [
        "",
        "扫描只改变 gap_px；其余字段来自配置与命令行覆盖。",
        "",
    ]
    return "\n".join(lines)


def _emit_json(payload: dict[str, Any]) -> None:
    print(json.dumps(payload, ensure_ascii=False, indent=2, allow_nan=False))


def _emit_error(message: str, json_output: bool) -> None:
    if json_output:
        _emit_json(
            {
                "error": {"type": "invalid_input", "message": message},
                "exit_code": 2,
            }
        )
    else:
        print(f"错误：{message}", file=sys.stderr)


def main(argv: Sequence[str] | None = None) -> int:
    _reconfigure_streams()
    parser = _build_parser()
    args = parser.parse_args(argv)
    try:
        raw = _read_mapping(args.config)
        for _flag, field in _OVERRIDE_FLAGS:
            if hasattr(args, field):
                raw[field] = getattr(args, field)
        cfg = JumpConfig.from_mapping(raw)

        if args.sweep_gap is not None:
            start, end, steps = _parse_sweep(args.sweep_gap)
            payload = sweep_gap(cfg, start, end, steps, mode=args.mode)
            if args.json_output:
                _emit_json(payload)
            else:
                print(format_sweep_human(payload))
            return int(payload["sweep"]["exit_code"])

        result = evaluate(cfg, mode=args.mode)
        if args.json_output:
            _emit_json(result)
        else:
            print(format_human_report(result))
        return int(result["verdict"]["exit_code"])
    except ConfigError as exc:
        _emit_error(str(exc), args.json_output)
        return 2
