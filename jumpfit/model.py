"""Deterministic, dependency-free kinematics for a single 2D platform-jump gap.

The model is deliberately small: point-foot ballistic motion in a uniform
gravity field, instant horizontal speed, a finite collision box for full-support
checks, and an explicit input-timing convention for ledge buffer and coyote
time.  It is a design-time screen, not a reproduction of any game engine.
"""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass, fields, replace
from math import isfinite, sqrt
from typing import Any

MODEL_ID = "jumpfit-ballistics-v1"
VERSION = "0.1.0"
MODES = ("none", "coyote", "buffer", "both")

# Geometry / timing tolerances used only for floating-point boundary equality.
_GEO_EPS = 1e-9  # px
_TIME_EPS = 1e-12  # s
_MAX_LENGTH = 1_000_000.0
_MAX_GRAVITY = 100_000_000.0
_MAX_SPEED = 10_000_000.0
_MAX_TIME_MS = 600_000.0
MAX_SWEEP_SAMPLES = 200

DISCLAIMER_ZH = (
    "这是初等运动学筛选模型，不是 Unity、Godot 等商业引擎的实测或逐帧碰撞复现；"
    "结果只对下列假设负责。"
)


class ConfigError(ValueError):
    """Raised when a configuration or mode is invalid (CLI exit code 2)."""


_REQUIRED_FIELDS = (
    "gravity_px_s2",
    "jump_velocity_px_s",
    "run_speed_px_s",
    "player_width_px",
    "player_height_px",
    "start_platform_width_px",
    "landing_platform_width_px",
    "gap_px",
)

_OPTIONAL_FIELDS = {
    "rise_px": 0.0,
    "short_hop_ratio": 1.0,
    "coyote_ms": 0.0,
    "buffer_ms": 0.0,
    "min_margin_px": 0.0,
}

_ALLOWED_FIELDS = set(_REQUIRED_FIELDS) | set(_OPTIONAL_FIELDS)


@dataclass(frozen=True)
class JumpConfig:
    """Validated configuration for :func:`evaluate`.

    Field names carry their units: px, px/s, px/s^2, ms, or a dimensionless
    ratio.  Positive ``rise_px`` means the landing top is above the takeoff top.
    """

    gravity_px_s2: float
    jump_velocity_px_s: float
    run_speed_px_s: float
    player_width_px: float
    player_height_px: float
    start_platform_width_px: float
    landing_platform_width_px: float
    gap_px: float
    rise_px: float = 0.0
    short_hop_ratio: float = 1.0
    coyote_ms: float = 0.0
    buffer_ms: float = 0.0
    min_margin_px: float = 0.0

    @classmethod
    def from_mapping(cls, data: Mapping[str, Any]) -> "JumpConfig":
        """Validate a JSON-like mapping and return a normalized config.

        Unknown keys, missing required keys, booleans, strings, NaN and
        infinity are rejected with :class:`ConfigError`.
        """
        if not isinstance(data, Mapping):
            raise ConfigError("配置必须是 JSON 对象（键值映射）。")
        unknown = sorted(str(key) for key in data if key not in _ALLOWED_FIELDS)
        if unknown:
            raise ConfigError(f"未知配置字段: {', '.join(unknown)}")
        missing = [name for name in _REQUIRED_FIELDS if name not in data]
        if missing:
            raise ConfigError(f"缺少必填配置字段: {', '.join(missing)}")

        values: dict[str, float] = {}
        for name in _REQUIRED_FIELDS:
            values[name] = _number(name, data[name])
        for name, default in _OPTIONAL_FIELDS.items():
            values[name] = _number(name, data.get(name, default))
        _validate_values(values)
        return cls(**values)

    def to_dict(self) -> dict[str, float]:
        return {item.name: float(getattr(self, item.name)) for item in fields(self)}


def _number(name: str, value: Any) -> float:
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        raise ConfigError(f"{name} 必须是数值，得到 {value!r}。")
    result = float(value)
    if not isfinite(result):
        raise ConfigError(f"{name} 必须是有限数值。")
    return result


def _coerce_config(config: JumpConfig | Mapping[str, Any]) -> JumpConfig:
    if isinstance(config, JumpConfig):
        data = {item.name: getattr(config, item.name) for item in fields(JumpConfig)}
        return JumpConfig.from_mapping(data)
    if isinstance(config, Mapping):
        return JumpConfig.from_mapping(config)
    raise ConfigError("配置必须是 JumpConfig 或键值映射。")


def _validate_values(values: dict[str, float]) -> None:
    def require(condition: bool, message: str) -> None:
        if not condition:
            raise ConfigError(message)

    g = values["gravity_px_s2"]
    launch = values["jump_velocity_px_s"]
    speed = values["run_speed_px_s"]
    require(0.0 < g <= _MAX_GRAVITY, f"gravity_px_s2 必须在 (0, {_MAX_GRAVITY:g}] 内。")
    require(
        0.0 < launch <= _MAX_SPEED,
        f"jump_velocity_px_s 必须在 (0, {_MAX_SPEED:g}] 内。",
    )
    require(
        0.0 < speed <= _MAX_SPEED, f"run_speed_px_s 必须在 (0, {_MAX_SPEED:g}] 内。"
    )

    for name in (
        "player_width_px",
        "player_height_px",
        "start_platform_width_px",
        "landing_platform_width_px",
    ):
        require(
            0.0 < values[name] <= _MAX_LENGTH,
            f"{name} 必须在 (0, {_MAX_LENGTH:g}] px 内。",
        )
    require(
        0.0 <= values["gap_px"] <= _MAX_LENGTH,
        f"gap_px 必须在 [0, {_MAX_LENGTH:g}] px 内。",
    )
    require(
        abs(values["rise_px"]) <= _MAX_LENGTH,
        f"rise_px 的绝对值不能超过 {_MAX_LENGTH:g} px。",
    )
    require(
        0.0 <= values["min_margin_px"] <= _MAX_LENGTH,
        f"min_margin_px 必须在 [0, {_MAX_LENGTH:g}] px 内。",
    )

    ratio = values["short_hop_ratio"]
    require(0.0 < ratio <= 1.0, "short_hop_ratio 必须在 (0, 1] 内。")
    for name in ("coyote_ms", "buffer_ms"):
        require(
            0.0 <= values[name] <= _MAX_TIME_MS,
            f"{name} 必须在 [0, {_MAX_TIME_MS:g}] ms 内。",
        )


def _clean(value: float, digits: int = 6) -> float:
    result = round(float(value), digits)
    return 0.0 if result == 0 else result


class _Solver:
    """Closed-form helpers for one validated configuration.

    Absolute time t is measured from T0, the instant the fully supported
    stance ends at the right edge of the start platform.  A trigger time tau
    maps to launch time max(tau, 0) for immediate-trigger policies.
    """

    def __init__(self, cfg: JumpConfig) -> None:
        self.cfg = cfg
        self.g = cfg.gravity_px_s2
        self.launch = cfg.jump_velocity_px_s
        self.u = cfg.jump_velocity_px_s * cfg.short_hop_ratio
        self.v = cfg.run_speed_px_s
        self.w = cfg.player_width_px
        self.h = cfg.player_height_px
        self.S = cfg.start_platform_width_px
        self.W = cfg.landing_platform_width_px
        self.gap = cfg.gap_px
        self.rise = cfg.rise_px
        self.margin = cfg.min_margin_px
        self.coyote = cfg.coyote_ms / 1000.0
        self.buffer = cfg.buffer_ms / 1000.0

        self.apex = self.u * self.u / (2.0 * self.g)
        self.u_entry = self.gap / self.v
        self.s0 = self._descending_time(0.0)
        self.stance = max(0.0, (self.S - self.w) / self.v)
        self.can_stance = self.S + _GEO_EPS >= self.w

    # ---- free-flight algebra ------------------------------------------------
    def _descending_time(self, y0: float) -> float | None:
        """Local time from launch height y0 to descend to the target top."""
        # R - y0 = u*t - g*t^2/2  =>  t = (u + sqrt(u^2 - 2*g*(R-y0))) / g
        drop = self.rise - y0
        rad = self.u * self.u - 2.0 * self.g * drop
        tol = 1e-9 * max(1.0, self.u * self.u, abs(2.0 * self.g * drop))
        if rad < -tol:
            return None
        return (self.u + sqrt(max(0.0, rad))) / self.g

    def _x_end(self, tau: float) -> float | None:
        """Anchor x at the descending target-height crossing.

        For tau <= 0 the press happens while fully supported, so the jump
        starts immediately at x = -w/2 + v*tau.  For tau > 0 the character
        first falls for tau seconds, then jumps from that lower position.
        """
        if tau <= 0.0:
            if self.s0 is None:
                return None
            return -self.w / 2.0 + self.v * (tau + self.s0)
        # Launch height is y0 = -g*tau^2/2.
        rad = self.u * self.u - 2.0 * self.g * (self.rise + 0.5 * self.g * tau * tau)
        tol = 1e-9 * max(
            1.0,
            self.u * self.u,
            abs(2.0 * self.g * self.rise),
            self.g * self.g * tau * tau,
        )
        if rad < -tol:
            return None
        s = (self.u + sqrt(max(0.0, rad))) / self.g
        return -self.w / 2.0 + self.v * (tau + s)

    def _peak(self, tau: float) -> float:
        """Maximum foot height above the takeoff top for a trigger at tau."""
        if tau <= 0.0:
            return self.apex
        return self.apex - 0.5 * self.g * tau * tau

    def _peak_margin(self, tau: float) -> float:
        return self._peak(tau) - self.rise

    def _wall_height(self, tau: float) -> float:
        """Lowest foot height from first lip contact through launch.

        The box's right edge first reaches x = gap at absolute time gap/v.
        If the jump fires later than that (tau > gap/v), the box overlaps the
        landing platform's span while still walking/falling, so the launch
        height itself must also be at or above the landing top.
        """
        u = self.u_entry
        if tau > u:
            return -0.5 * self.g * tau * tau
        dt = u - tau
        if tau <= 0.0:
            return self.u * dt - 0.5 * self.g * dt * dt
        return -0.5 * self.g * tau * tau + self.u * dt - 0.5 * self.g * dt * dt

    def _lip_margin(self, tau: float) -> float:
        return self._wall_height(tau) - self.rise

    # ---- feasible input-time intervals ------------------------------------
    def _cap_by_vertical_clearance(
        self, lo: float, hi: float, m: float
    ) -> float | None:
        """Return the upper trigger bound allowed by peak_y - rise >= m."""
        base_margin = self.apex - self.rise
        if base_margin + _GEO_EPS < m:
            return None
        if hi <= 0.0:
            return hi
        slack = max(0.0, base_margin - m)
        tau_v = sqrt(2.0 * slack / self.g)
        return min(hi, tau_v)

    def _solve_x(self, target: float, lo: float, hi: float) -> float:
        """Solve increasing x_end(tau) == target on [lo, hi] by bisection."""
        a, b = lo, hi
        for _ in range(90):
            mid = 0.5 * (a + b)
            value = self._x_end(mid)
            # hi is capped so a real descending crossing always exists.
            if value is None or value < target:
                a = mid
            else:
                b = mid
        return 0.5 * (a + b)

    def _cap_by_lip_clearance(self, a: float, b: float) -> tuple[float, float] | None:
        """Intersect [a, b] with the boolean lip-clearance constraint.

        Feet must reach the landing top before the box first overlaps the
        landing platform horizontally.  The apex-based safety margin is
        handled separately by the caller.
        """

        def ok(tau: float) -> bool:
            return self._wall_height(tau) + _GEO_EPS >= self.rise

        # The lip height is unimodal in tau: rises to a peak, then falls.
        u = self.u_entry
        if u <= self.u / self.g:
            tau_peak = u - self.u / self.g
        else:
            tau_peak = (self.g * u - self.u) / (2.0 * self.g)
        p = min(max(tau_peak, a), b)
        if not ok(p):
            return None

        if ok(a):
            left = a
        else:
            lo_i, hi_i = a, p
            for _ in range(90):
                mid = 0.5 * (lo_i + hi_i)
                if ok(mid):
                    hi_i = mid
                else:
                    lo_i = mid
            left = 0.5 * (lo_i + hi_i)

        if ok(b):
            right = b
        else:
            lo_i, hi_i = p, b
            for _ in range(90):
                mid = 0.5 * (lo_i + hi_i)
                if ok(mid):
                    lo_i = mid
                else:
                    hi_i = mid
            right = 0.5 * (lo_i + hi_i)

        if left > right + _TIME_EPS:
            return None
        return (left, right)

    def immediate_window(
        self, lo: float, hi: float, m: float
    ) -> tuple[float, float] | None:
        """Trigger-time interval on [lo, hi] meeting all constraints.

        ``m = 0`` yields raw reachability; ``m = min_margin_px`` yields the
        safe window.  The feasible set is an interval because x_end is strictly
        increasing in tau, peak height is non-increasing for tau > 0, and lip
        height is unimodal.
        """
        if not self.can_stance or lo > hi + _TIME_EPS:
            return None
        if hi < lo:
            hi = lo
        capped_hi = self._cap_by_vertical_clearance(lo, hi, m)
        if capped_hi is None:
            return None
        hi = max(lo, capped_hi)
        if hi + _TIME_EPS < lo:
            return None

        # Full-box support on landing, optionally inset by m.
        if self.W + _GEO_EPS < self.w + 2.0 * m:
            return None
        left_edge = self.gap + self.w / 2.0 + m
        right_edge = self.gap + self.W - self.w / 2.0 - m

        x_lo = self._x_end(lo)
        x_hi = self._x_end(hi)
        if x_lo is None or x_hi is None:
            return None
        if x_lo > right_edge + _GEO_EPS or x_hi < left_edge - _GEO_EPS:
            return None

        a = lo if x_lo >= left_edge - _GEO_EPS else self._solve_x(left_edge, lo, hi)
        b = hi if x_hi <= right_edge + _GEO_EPS else self._solve_x(right_edge, lo, hi)
        if a > b + _TIME_EPS:
            return None
        if a > b:
            a = b

        wall = self._cap_by_lip_clearance(a, b)
        if wall is None:
            return None
        a, b = max(a, lo), min(b, hi)
        if a > b + _TIME_EPS:
            return None
        if a > b:
            a = b
        return (a, b)

    # ---- result helpers ----------------------------------------------------
    def _window_ms(self, window: tuple[float, float] | None) -> list[float] | None:
        if window is None:
            return None
        lo = _clean(window[0] * 1000.0)
        hi = _clean(window[1] * 1000.0)
        if hi < lo:
            if lo - hi <= 1e-5:
                hi = lo
            else:
                return None
        return [lo, hi]

    def _base_unreachable_reason(self) -> str:
        if not self.can_stance:
            return "start_platform_too_narrow"
        if self.W + _GEO_EPS < self.w:
            return "landing_platform_too_narrow"
        if self.apex + _GEO_EPS < self.rise:
            return "target_above_apex"
        return "no_feasible_timing"

    def _mode_result(
        self,
        raw_window: tuple[float, float] | None,
        safe_window: tuple[float, float] | None,
    ) -> dict[str, Any]:
        reachable = raw_window is not None
        safe = safe_window is not None
        if safe:
            reason = "safe"
        elif reachable:
            reason = "margin_too_small"
        else:
            reason = self._base_unreachable_reason()
        return {
            "reachable": reachable,
            "safe": safe,
            "reason": reason,
            "reachable_input_window_ms": self._window_ms(raw_window),
            "safe_input_window_ms": self._window_ms(safe_window),
        }

    def _buffered_bucket(self, m: float) -> tuple[float, float] | None:
        """Window for presses queued in [-B_eff, 0) and fired at tau = 0."""
        b_eff = min(self.buffer, self.stance)
        if self.immediate_window(0.0, 0.0, m) is None:
            return None
        # Keep a full-precision tuple; this is internal and rounded at output.
        return (-b_eff, 0.0)

    def _combine_buffered(
        self,
        buffer_window: tuple[float, float] | None,
        positive_window: tuple[float, float] | None,
        m: float,
    ) -> tuple[float, float] | None:
        """Union the buffered bucket with the non-negative immediate window."""
        b_eff = min(self.buffer, self.stance)
        if buffer_window is None:
            return positive_window
        if positive_window is None:
            return buffer_window
        a, b = positive_window
        if a <= _TIME_EPS:
            # Both buckets pass at tau = 0; they join into one interval.
            return (-b_eff, max(0.0, b))
        # Nominal launch is not feasible (typically a short landing), but a
        # later coyote-triggered launch may enter the feasible band.
        if self.immediate_window(0.0, 0.0, m) is None:
            return (a, b)
        return (min(-b_eff, a), b)

    def _frames(self) -> dict[str, float | list[float] | None]:
        """Nominal full jump quantities, independent of platform edges."""
        t_land = self.s0
        disc = self.u * self.u - 2.0 * self.g * self.rise
        tol = 1e-9 * max(1.0, self.u * self.u, abs(2.0 * self.g * self.rise))
        if disc >= -tol:
            root = sqrt(max(0.0, disc))
            crossings = [
                t
                for t in ((self.u - root) / self.g, (self.u + root) / self.g)
                if t >= -_TIME_EPS
            ]
            crossings_s = [_clean(max(0.0, t), 9) for t in crossings]
        else:
            crossings_s = []
        return {
            "effective_jump_velocity_px_s": _clean(self.u),
            "apex_height_px": _clean(self.apex),
            "head_apex_height_px": _clean(self.apex + self.h),
            "apex_time_ms": _clean(self.u / self.g * 1000.0),
            "level_airtime_ms": _clean(2.0 * self.u / self.g * 1000.0),
            "level_max_distance_px": _clean(self.v * 2.0 * self.u / self.g),
            "target_rise_px": _clean(self.rise),
            "target_height_crossing_times_s": crossings_s,
            "target_landing_time_s": _clean(t_land, 9) if t_land is not None else None,
            "target_max_distance_px": _clean(self.v * t_land)
            if t_land is not None
            else None,
        }

    def _nominal(self) -> dict[str, Any] | None:
        """Reference launch at tau = 0 (last fully supported edge stance)."""
        if self.s0 is None or not self.can_stance:
            return None
        x_end = -self.w / 2.0 + self.v * self.s0
        left = self.gap + self.w / 2.0
        right = self.gap + self.W - self.w / 2.0
        left_margin = x_end - left
        right_margin = right - x_end
        lateral_margin = min(left_margin, right_margin)
        lip_margin = self._lip_margin(0.0)
        supported = left - _GEO_EPS <= x_end <= right + _GEO_EPS
        lip_clear = lip_margin >= -_GEO_EPS
        raw = supported and lip_clear
        margin_met = (
            raw
            and lateral_margin + _GEO_EPS >= self.margin
            and (self.apex - self.rise) + _GEO_EPS >= self.margin
        )
        return {
            "landing_anchor_x_px": _clean(x_end),
            "landing_time_ms": _clean(self.s0 * 1000.0),
            "left_margin_px": _clean(left_margin),
            "right_margin_px": _clean(right_margin),
            "lateral_margin_px": _clean(lateral_margin),
            "vertical_margin_px": _clean(self.apex - self.rise),
            "lip_clearance_px": _clean(lip_margin),
            "landing_supported": bool(supported),
            "lip_clear": bool(lip_clear),
            "raw_reachable": bool(raw),
            "margin_met": bool(margin_met),
        }

    def solve(self, requested_mode: str) -> dict[str, Any]:
        if requested_mode not in ("auto",) + MODES:
            raise ConfigError(
                f"mode 必须是 auto 或 {', '.join(MODES)} 之一，得到 {requested_mode!r}。"
            )

        raw: dict[str, tuple[float, float] | None] = {m: None for m in MODES}
        safe: dict[str, tuple[float, float] | None] = {m: None for m in MODES}
        if self.can_stance:
            lo = -self.stance
            c = max(0.0, self.coyote)
            b = max(0.0, self.buffer)
            m = self.margin

            # none: only an immediate press while fully supported is accepted.
            raw["none"] = self.immediate_window(lo, 0.0, 0.0)
            safe["none"] = self.immediate_window(lo, 0.0, m)

            # coyote: immediate press while supported, or a delayed launch
            # within C seconds after losing full support.
            raw["coyote"] = self.immediate_window(lo, c, 0.0)
            safe["coyote"] = self.immediate_window(lo, c, m)

            if b > 0.0:
                buf_raw = self._buffered_bucket(0.0)
                buf_safe = self._buffered_bucket(m)
                raw["buffer"] = buf_raw
                safe["buffer"] = buf_safe

                pos_raw = self.immediate_window(0.0, c, 0.0)
                pos_safe = self.immediate_window(0.0, c, m)
                raw["both"] = self._combine_buffered(buf_raw, pos_raw, 0.0)
                safe["both"] = self._combine_buffered(buf_safe, pos_safe, m)
            else:
                # With B = 0, buffer is a no-op and "both" equals coyote.
                raw["buffer"] = raw["none"]
                safe["buffer"] = safe["none"]
                raw["both"] = raw["coyote"]
                safe["both"] = safe["coyote"]

        modes = {name: self._mode_result(raw[name], safe[name]) for name in MODES}

        if requested_mode == "auto":
            selected = next(
                (
                    name
                    for name in ("none", "coyote", "both", "buffer")
                    if modes[name]["safe"]
                ),
                None,
            )
            passed = selected is not None
        else:
            selected = requested_mode
            passed = bool(modes[selected]["safe"])

        any_reachable = any(item["reachable"] for item in modes.values())
        if passed:
            reason = "safe"
            summary = (
                f"PASS：模式 {selected} 在模型内可达，且存在满足最小裕量 "
                f"{self.margin:g} px 的输入时机。"
            )
        elif any_reachable:
            reason = "insufficient_clearance"
            summary = (
                "FAIL：模型内存在可达轨迹，但没有输入时机能同时满足"
                f"最小裕量 {self.margin:g} px 与碰撞盒/平台边界约束。"
            )
        else:
            reason = self._base_unreachable_reason()
            if reason == "no_feasible_timing":
                reason = "unreachable"
            summary = (
                "FAIL：在模型允许的输入时序内不可达；请检查高度、间隙、"
                "平台宽度或辅助时间。"
            )

        return {
            "tool": {
                "name": "jumpfit",
                "version": VERSION,
                "model": MODEL_ID,
                "disclaimer_zh": DISCLAIMER_ZH,
            },
            "inputs": self.cfg.to_dict(),
            "kinematics": self._frames(),
            "nominal_launch": self._nominal(),
            "modes": modes,
            "verdict": {
                "mode_requested": requested_mode,
                "selected_mode": selected,
                "pass": bool(passed),
                "exit_code": 0 if passed else 1,
                "reason": reason,
                "summary_zh": summary,
            },
        }


def evaluate(
    config: JumpConfig | Mapping[str, Any], mode: str = "auto"
) -> dict[str, Any]:
    """Evaluate one gap and return a JSON-serialisable result dictionary.

    ``mode='auto'`` passes when at least one of ``none``, ``coyote``, ``both``
    or ``buffer`` has a non-empty safe input window; the least-assistance
    passing mode is selected (priority none > coyote > both > buffer).  An
    explicit mode checks only that policy.  Missing/invalid values raise
    :class:`ConfigError`.
    """
    cfg = _coerce_config(config)
    return _Solver(cfg).solve(mode)


def sweep_gap(
    config: JumpConfig | Mapping[str, Any],
    start_px: float,
    end_px: float,
    steps: int,
    mode: str = "auto",
) -> dict[str, Any]:
    """Evaluate ``steps`` evenly spaced gaps on [start_px, end_px] inclusive."""
    cfg = _coerce_config(config)
    if mode not in ("auto",) + MODES:
        raise ConfigError(
            f"mode 必须是 auto 或 {', '.join(MODES)} 之一，得到 {mode!r}。"
        )
    start = _number("sweep.start_px", start_px)
    end = _number("sweep.end_px", end_px)
    if not (0.0 <= start <= _MAX_LENGTH and 0.0 <= end <= _MAX_LENGTH):
        raise ConfigError(f"扫描 gap 必须位于 [0, {_MAX_LENGTH:g}] px 内。")
    if end + 1e-12 < start:
        raise ConfigError("扫描终点必须不小于起点。")
    if isinstance(steps, bool) or not isinstance(steps, int):
        raise ConfigError("扫描步数 steps 必须是整数。")
    if not 1 <= steps <= MAX_SWEEP_SAMPLES:
        raise ConfigError(f"扫描步数 steps 必须在 [1, {MAX_SWEEP_SAMPLES}] 内。")

    if steps == 1:
        gaps = [start]
    else:
        gaps = [start + (end - start) * index / (steps - 1) for index in range(steps)]

    results = []
    for gap in gaps:
        row_cfg = replace(cfg, gap_px=min(max(gap, 0.0), _MAX_LENGTH))
        results.append(evaluate(row_cfg, mode=mode))

    passed = sum(1 for item in results if item["verdict"]["pass"])
    any_pass = passed > 0
    return {
        "tool": {
            "name": "jumpfit",
            "version": VERSION,
            "model": MODEL_ID,
            "disclaimer_zh": DISCLAIMER_ZH,
        },
        "sweep": {
            "parameter": "gap_px",
            "start_px": _clean(start),
            "end_px": _clean(end),
            "steps": steps,
            "samples_px": [_clean(gap) for gap in gaps],
            "mode_requested": mode,
            "passed": passed,
            "total": len(results),
            "any_pass": any_pass,
            "exit_code": 0 if any_pass else 1,
        },
        "results": results,
    }
