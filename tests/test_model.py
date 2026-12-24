import copy
import json
import math
import unittest
from pathlib import Path

from jumpfit import ConfigError, JumpConfig, evaluate, sweep_gap

ROOT = Path(__file__).resolve().parents[1]


def level_config(**changes):
    base = {
        "gravity_px_s2": 2400,
        "jump_velocity_px_s": 760,
        "run_speed_px_s": 300,
        "player_width_px": 28,
        "player_height_px": 44,
        "start_platform_width_px": 200,
        "landing_platform_width_px": 180,
        "gap_px": 96,
        "rise_px": 0,
        "short_hop_ratio": 1.0,
        "coyote_ms": 100,
        "buffer_ms": 120,
        "min_margin_px": 8,
    }
    base.update(changes)
    return base


def analytic_config(**changes):
    """Clean numbers: g=2000, vy=400, vx=300 -> apex 40 px, apex time 0.2 s."""
    base = {
        "gravity_px_s2": 2000,
        "jump_velocity_px_s": 400,
        "run_speed_px_s": 300,
        "player_width_px": 20,
        "player_height_px": 30,
        "start_platform_width_px": 100,
        "landing_platform_width_px": 100,
        "gap_px": 60,
        "rise_px": 30,
        "short_hop_ratio": 1.0,
        "coyote_ms": 0,
        "buffer_ms": 0,
        "min_margin_px": 10,
    }
    base.update(changes)
    return base


class KinematicsTests(unittest.TestCase):
    def test_apex_times_and_level_distance_match_closed_form(self):
        result = evaluate(level_config())
        kin = result["kinematics"]
        # u=760 px/s, g=2400 px/s^2, vx=300 px/s.
        self.assertAlmostEqual(kin["apex_height_px"], 760**2 / (2 * 2400), places=5)
        self.assertAlmostEqual(kin["apex_time_ms"], 760 / 2400 * 1000, places=4)
        self.assertAlmostEqual(kin["level_airtime_ms"], 2 * 760 / 2400 * 1000, places=4)
        self.assertAlmostEqual(
            kin["level_max_distance_px"], 300 * 2 * 760 / 2400, places=5
        )
        self.assertEqual(
            kin["head_apex_height_px"], round(kin["apex_height_px"] + 44, 6)
        )
        # Free fall from the apex covers exactly the apex height in apex_time.
        t_apex = kin["apex_time_ms"] / 1000
        self.assertAlmostEqual(0.5 * 2400 * t_apex**2, kin["apex_height_px"], places=5)

    def test_short_hop_ratio_scales_effective_launch_velocity(self):
        result = evaluate(level_config(short_hop_ratio=0.5))
        kin = result["kinematics"]
        self.assertEqual(kin["effective_jump_velocity_px_s"], 380.0)
        self.assertAlmostEqual(kin["apex_height_px"], 380**2 / (2 * 2400), places=5)
        self.assertAlmostEqual(kin["level_airtime_ms"], 380 / 1200 * 1000, places=4)
        self.assertAlmostEqual(
            kin["level_max_distance_px"], 300 * 2 * 380 / 2400, places=5
        )

    def test_exact_target_height_crossings_and_landing_time(self):
        result = evaluate(analytic_config())
        kin = result["kinematics"]
        # 30 = 400 t - 1000 t^2 -> t = 0.1 s (up) and 0.3 s (down).
        self.assertEqual(kin["target_height_crossing_times_s"], [0.1, 0.3])
        self.assertAlmostEqual(kin["target_landing_time_s"], 0.3, places=9)
        self.assertAlmostEqual(kin["target_max_distance_px"], 90.0, places=6)
        self.assertAlmostEqual(kin["apex_height_px"], 40.0, places=6)
        self.assertAlmostEqual(kin["level_max_distance_px"], 120.0, places=6)

    def test_target_above_apex_has_no_height_crossing(self):
        result = evaluate(level_config(rise_px=140))
        self.assertEqual(result["kinematics"]["target_height_crossing_times_s"], [])
        self.assertIsNone(result["kinematics"]["target_landing_time_s"])
        self.assertIsNone(result["kinematics"]["target_max_distance_px"])
        self.assertIsNone(result["nominal_launch"])
        self.assertFalse(result["verdict"]["pass"])
        for name in ("none", "coyote", "buffer", "both"):
            self.assertFalse(result["modes"][name]["reachable"])
            self.assertEqual(result["modes"][name]["reason"], "target_above_apex")

    def test_lower_target_increases_airtime_and_horizontal_reach(self):
        # y=-60: t=(400+sqrt(400^2+2*2000*60))/2000 = 0.516227766 s
        t_land = (400 + math.sqrt(400**2 + 2 * 2000 * 60)) / 2000
        result = evaluate(analytic_config(rise_px=-60, gap_px=134.8, min_margin_px=0))
        kin = result["kinematics"]
        self.assertAlmostEqual(kin["target_landing_time_s"], t_land, places=9)
        self.assertEqual(len(kin["target_height_crossing_times_s"]), 1)
        self.assertGreater(kin["target_max_distance_px"], kin["level_max_distance_px"])
        self.assertTrue(result["modes"]["none"]["reachable"])
        self.assertEqual(result["verdict"]["exit_code"], 0)
        # The farthest fully supported anchor is gap + w/2 = 154.86833.
        # One tenth of a pixel beyond the analytic reach must fail.
        too_far = evaluate(analytic_config(rise_px=-60, gap_px=134.9, min_margin_px=0))
        self.assertFalse(too_far["modes"]["none"]["reachable"])
        self.assertEqual(too_far["verdict"]["exit_code"], 1)


class BoundaryAndGeometryTests(unittest.TestCase):
    def test_exact_landing_at_higher_platform_edge_is_reachable(self):
        # gap=70 at this height puts the anchor on the leftmost fully
        # supported point: x_end = -10 + 300*0.3 = 80 = gap + w/2.
        result = evaluate(analytic_config(gap_px=70, min_margin_px=0))
        nominal = result["nominal_launch"]
        self.assertTrue(nominal["raw_reachable"])
        self.assertTrue(nominal["landing_supported"])
        self.assertTrue(nominal["lip_clear"])
        self.assertAlmostEqual(nominal["left_margin_px"], 0.0, places=9)
        self.assertEqual(
            result["modes"]["none"]["reachable_input_window_ms"], [0.0, 0.0]
        )
        self.assertTrue(result["verdict"]["pass"])

    def test_one_tenth_pixel_beyond_full_support_is_unreachable(self):
        result = evaluate(analytic_config(gap_px=70.1, min_margin_px=0))
        nominal = result["nominal_launch"]
        self.assertAlmostEqual(nominal["left_margin_px"], -0.1, places=9)
        self.assertFalse(nominal["landing_supported"])
        self.assertFalse(nominal["raw_reachable"])
        self.assertIsNone(result["modes"]["none"]["reachable_input_window_ms"])
        self.assertEqual(result["verdict"]["exit_code"], 1)

    def test_margin_exactly_met_at_higher_platform(self):
        result = evaluate(analytic_config(gap_px=60, min_margin_px=10))
        nominal = result["nominal_launch"]
        self.assertAlmostEqual(nominal["lateral_margin_px"], 10.0, places=6)
        self.assertAlmostEqual(nominal["vertical_margin_px"], 10.0, places=6)
        self.assertTrue(nominal["margin_met"])
        self.assertTrue(result["modes"]["none"]["reachable"])
        self.assertTrue(result["modes"]["none"]["safe"])
        self.assertEqual(result["modes"]["none"]["safe_input_window_ms"], [0.0, 0.0])
        # Requiring 0.1 px more than both clearances must flip only safety.
        stricter = evaluate(analytic_config(gap_px=60, min_margin_px=10.1))
        self.assertTrue(stricter["modes"]["none"]["reachable"])
        self.assertFalse(stricter["modes"]["none"]["safe"])
        self.assertEqual(stricter["verdict"]["exit_code"], 1)
        self.assertEqual(stricter["verdict"]["reason"], "insufficient_clearance")

    def test_flat_level_horizontal_reach_boundary(self):
        # Max anchor displacement on the level is 190 px.  A full-support
        # landing needs displacement gap + w, hence max gap = 162 px.
        at_edge = evaluate(
            level_config(gap_px=162, coyote_ms=0, buffer_ms=0, min_margin_px=0)
        )
        self.assertTrue(at_edge["modes"]["none"]["safe"])
        self.assertEqual(at_edge["modes"]["none"]["safe_input_window_ms"], [0.0, 0.0])
        beyond = evaluate(
            level_config(gap_px=162.1, coyote_ms=0, buffer_ms=0, min_margin_px=0)
        )
        self.assertFalse(beyond["modes"]["none"]["reachable"])
        self.assertEqual(beyond["verdict"]["exit_code"], 1)

    def test_landing_width_must_hold_player_plus_two_margins(self):
        cfg = dict(
            gravity_px_s2=2000,
            jump_velocity_px_s=500,
            run_speed_px_s=100,
            player_width_px=20,
            player_height_px=30,
            start_platform_width_px=100,
            landing_platform_width_px=40,
            gap_px=20,
            rise_px=0,
            short_hop_ratio=1.0,
            coyote_ms=0,
            buffer_ms=0,
            min_margin_px=10,
        )
        # x_end = -10 + 100*0.5 = 40 with margins (10, 10) inside [30, 50].
        exact = evaluate(cfg)
        self.assertEqual(exact["modes"]["none"]["reachable_input_window_ms"][1], 0.0)
        self.assertTrue(exact["modes"]["none"]["reachable"])
        self.assertTrue(exact["modes"]["none"]["safe"])
        too_narrow = evaluate(cfg | {"landing_platform_width_px": 39.99})
        self.assertTrue(too_narrow["modes"]["none"]["reachable"])
        self.assertFalse(too_narrow["modes"]["none"]["safe"])
        self.assertEqual(too_narrow["verdict"]["reason"], "insufficient_clearance")

    def test_too_narrow_start_platform_is_unreachable_not_invalid(self):
        result = evaluate(level_config(start_platform_width_px=20))
        self.assertIsNone(result["nominal_launch"])
        self.assertFalse(result["verdict"]["pass"])
        self.assertEqual(result["verdict"]["exit_code"], 1)
        for name in ("none", "coyote", "buffer", "both"):
            self.assertFalse(result["modes"][name]["reachable"])
            self.assertEqual(
                result["modes"][name]["reason"], "start_platform_too_narrow"
            )

    def test_too_narrow_landing_platform_is_unreachable_not_invalid(self):
        result = evaluate(level_config(landing_platform_width_px=20))
        self.assertFalse(result["verdict"]["pass"])
        self.assertEqual(result["verdict"]["exit_code"], 1)
        for name in ("none", "coyote", "buffer", "both"):
            self.assertFalse(result["modes"][name]["reachable"])
            self.assertEqual(
                result["modes"][name]["reason"], "landing_platform_too_narrow"
            )

    def test_high_platform_lip_blocks_tangent_apex(self):
        # Target top equals the apex, gap=40: landing support alone would fit,
        # but the box meets the lip at t=40/300 s, below the top.  The solid
        # left face blocks it in this model.
        result = evaluate(
            analytic_config(
                rise_px=40, gap_px=40, landing_platform_width_px=100, min_margin_px=0
            )
        )
        nominal = result["nominal_launch"]
        self.assertTrue(nominal["landing_supported"])
        self.assertFalse(nominal["lip_clear"])
        self.assertLess(nominal["lip_clearance_px"], 0.0)
        self.assertFalse(nominal["raw_reachable"])
        self.assertFalse(result["modes"]["none"]["reachable"])

    def test_vertical_margin_failure_keeps_reachability(self):
        result = evaluate(level_config(gap_px=76, rise_px=115, min_margin_px=8))
        nominal = result["nominal_launch"]
        self.assertAlmostEqual(
            nominal["vertical_margin_px"], 120.333333 - 115, places=5
        )
        self.assertLess(nominal["vertical_margin_px"], 8)
        self.assertGreater(nominal["lateral_margin_px"], 8)
        self.assertTrue(nominal["raw_reachable"])
        self.assertFalse(nominal["margin_met"])
        self.assertTrue(result["modes"]["none"]["reachable"])
        self.assertFalse(result["modes"]["none"]["safe"])
        self.assertFalse(result["verdict"]["pass"])
        self.assertEqual(result["verdict"]["exit_code"], 1)
        self.assertEqual(result["verdict"]["reason"], "insufficient_clearance")

    def test_margin_insets_raw_windows_on_forgiving_gap(self):
        result = evaluate(level_config())
        none = result["modes"]["none"]
        self.assertEqual(none["reason"], "safe")
        self.assertAlmostEqual(none["reachable_input_window_ms"][0], -220.0, delta=0.02)
        self.assertAlmostEqual(none["safe_input_window_ms"][0], -193.333333, delta=0.02)
        self.assertEqual(none["safe_input_window_ms"][1], 0.0)
        self.assertAlmostEqual(
            result["nominal_launch"]["lateral_margin_px"], 66.0, places=6
        )
        self.assertEqual(result["verdict"]["selected_mode"], "none")


class AssistTimingTests(unittest.TestCase):
    def test_coyote_delayed_press_rescues_raw_miss(self):
        result = evaluate(level_config(gap_px=170))
        modes = result["modes"]
        self.assertFalse(modes["none"]["reachable"])
        self.assertFalse(modes["none"]["safe"])
        self.assertIsNone(modes["none"]["reachable_input_window_ms"])
        self.assertTrue(modes["coyote"]["reachable"])
        self.assertTrue(modes["coyote"]["safe"])
        raw = modes["coyote"]["reachable_input_window_ms"]
        safe = modes["coyote"]["safe_input_window_ms"]
        self.assertAlmostEqual(raw[0], 27.897948, delta=0.03)
        self.assertAlmostEqual(safe[0], 58.849737, delta=0.03)
        self.assertEqual(raw[1], 100.0)
        self.assertEqual(safe[1], 100.0)
        self.assertGreater(safe[0], 0.0)  # only after leaving the ledge
        self.assertEqual(result["verdict"]["selected_mode"], "coyote")
        self.assertTrue(result["verdict"]["pass"])
        self.assertEqual(result["verdict"]["exit_code"], 0)

    def test_coyote_window_is_bounded_by_coyote_ms(self):
        too_early = evaluate(level_config(gap_px=170, coyote_ms=27.8))
        just_enough_raw = evaluate(level_config(gap_px=170, coyote_ms=28.0))
        self.assertFalse(too_early["modes"]["coyote"]["reachable"])
        self.assertTrue(just_enough_raw["modes"]["coyote"]["reachable"])
        self.assertFalse(just_enough_raw["modes"]["coyote"]["safe"])
        not_safe_yet = evaluate(level_config(gap_px=170, coyote_ms=58.8))
        safe_now = evaluate(level_config(gap_px=170, coyote_ms=59.0))
        self.assertTrue(not_safe_yet["modes"]["coyote"]["reachable"])
        self.assertFalse(not_safe_yet["modes"]["coyote"]["safe"])
        self.assertTrue(safe_now["modes"]["coyote"]["safe"])
        self.assertEqual(safe_now["modes"]["coyote"]["safe_input_window_ms"][1], 59.0)

    def test_zero_coyote_matches_unassisted_windows(self):
        result = evaluate(level_config(coyote_ms=0, buffer_ms=0))
        self.assertEqual(result["modes"]["coyote"], result["modes"]["none"])
        self.assertEqual(result["modes"]["both"], result["modes"]["none"])
        self.assertEqual(result["modes"]["buffer"], result["modes"]["none"])

    def test_coyote_trajectory_includes_pre_jump_fall(self):
        # At gap=170, tau=100 ms, the delayed jump launches from 12 px below
        # the takeoff top.  The descending landing time from there is
        # s = (760 + sqrt(760^2 - 2*2400*(0 + 12))) / 2400 = 0.617129... s
        # and x_end = -14 + 300*(0.1 + s) = 201.138782 px.  That is 17.1388 px
        # past the raw left support edge (184 px), leaving 9.1388 px beyond
        # the 8 px safety inset (192 px), so the upper window end at C=100 ms
        # is accepted.
        s = (760 + math.sqrt(760**2 - 2 * 2400 * 12)) / 2400
        x_end = -14 + 300 * (0.1 + s)
        self.assertAlmostEqual(x_end, 201.138782, places=5)
        dropped_peak = 760**2 / (2 * 2400) - 12
        self.assertAlmostEqual(dropped_peak, 108.333333, places=5)
        accepted = evaluate(level_config(gap_px=170, coyote_ms=100.0))
        self.assertEqual(accepted["modes"]["coyote"]["safe_input_window_ms"][1], 100.0)
        rejected = evaluate(
            level_config(gap_px=170, coyote_ms=100.0, min_margin_px=17.2)
        )
        self.assertFalse(rejected["modes"]["coyote"]["safe"])

    def test_buffer_queues_early_press_and_widens_safe_window(self):
        # gap=150: an immediate early jump misses the 8 px inset until -13.33 ms,
        # while a buffered press fires at T0 (nominal lateral margin 12 px).
        result = evaluate(level_config(gap_px=150))
        none = result["modes"]["none"]
        buffered = result["modes"]["buffer"]
        self.assertEqual(none["safe_input_window_ms"], [-13.333333, 0.0])
        self.assertEqual(buffered["safe_input_window_ms"], [-120.0, 0.0])
        self.assertEqual(buffered["reachable_input_window_ms"], [-120.0, 0.0])
        self.assertTrue(none["reachable"])
        self.assertTrue(buffered["safe"])
        self.assertLess(
            buffered["safe_input_window_ms"][0], none["safe_input_window_ms"][0]
        )

    def test_buffer_horizon_is_clipped_to_available_stance(self):
        result = evaluate(level_config(buffer_ms=900, coyote_ms=0))
        stance_ms = (200 - 28) / 300 * 1000  # 573.333... ms
        self.assertEqual(
            result["modes"]["buffer"]["safe_input_window_ms"][0], round(-stance_ms, 6)
        )
        self.assertEqual(result["modes"]["buffer"]["safe_input_window_ms"][1], 0.0)
        self.assertEqual(
            result["modes"]["both"]["safe_input_window_ms"],
            result["modes"]["buffer"]["safe_input_window_ms"],
        )
        # Start width equals player width -> zero fully supported stance time.
        zero_stance = evaluate(
            level_config(
                start_platform_width_px=28,
                gap_px=0,
                landing_platform_width_px=200,
                min_margin_px=0,
                buffer_ms=120,
            )
        )
        self.assertEqual(
            zero_stance["modes"]["none"]["reachable_input_window_ms"], [0.0, 0.0]
        )
        self.assertEqual(
            zero_stance["modes"]["buffer"]["reachable_input_window_ms"], [0.0, 0.0]
        )

    def test_buffer_zero_is_noop_and_both_equals_coyote(self):
        result = evaluate(level_config(gap_px=170, buffer_ms=0))
        self.assertEqual(result["modes"]["buffer"], result["modes"]["none"])
        self.assertEqual(result["modes"]["both"], result["modes"]["coyote"])
        self.assertTrue(result["modes"]["coyote"]["safe"])

    def test_buffer_only_cannot_extend_horizontal_reach(self):
        result = evaluate(level_config(gap_px=170))
        self.assertFalse(result["modes"]["buffer"]["reachable"])
        self.assertIsNone(result["modes"]["buffer"]["safe_input_window_ms"])
        both = result["modes"]["both"]
        coyote = result["modes"]["coyote"]
        self.assertTrue(both["safe"])
        self.assertEqual(both["safe_input_window_ms"], coyote["safe_input_window_ms"])

    def test_both_mode_combines_buffer_and_coyote_windows(self):
        forgiving = evaluate(level_config())
        both = forgiving["modes"]["both"]
        self.assertEqual(both["safe_input_window_ms"], [-120.0, 100.0])
        self.assertEqual(
            forgiving["modes"]["buffer"]["safe_input_window_ms"], [-120.0, 0.0]
        )
        self.assertEqual(
            forgiving["modes"]["coyote"]["safe_input_window_ms"], [-193.333333, 100.0]
        )
        # Explicit mode selection reports that mode, not the auto preference.
        explicit = evaluate(level_config(), mode="both")
        self.assertEqual(explicit["verdict"]["selected_mode"], "both")
        self.assertTrue(explicit["verdict"]["pass"])

    def test_auto_prefers_least_assistance_and_explicit_mode_can_fail(self):
        forgiving = evaluate(level_config())
        self.assertEqual(forgiving["verdict"]["selected_mode"], "none")
        explicit_buffer = evaluate(level_config(), mode="buffer")
        self.assertEqual(explicit_buffer["verdict"]["selected_mode"], "buffer")
        self.assertEqual(explicit_buffer["verdict"]["exit_code"], 0)
        rescue = evaluate(level_config(gap_px=160))
        self.assertFalse(rescue["modes"]["none"]["safe"])
        self.assertTrue(rescue["modes"]["none"]["reachable"])
        self.assertEqual(rescue["verdict"]["selected_mode"], "coyote")
        self.assertTrue(rescue["verdict"]["pass"])
        strict = evaluate(level_config(gap_px=160), mode="none")
        self.assertEqual(strict["verdict"]["selected_mode"], "none")
        self.assertFalse(strict["verdict"]["pass"])
        self.assertEqual(strict["verdict"]["exit_code"], 1)
        self.assertEqual(strict["verdict"]["reason"], "insufficient_clearance")


class ValidationAndApiTests(unittest.TestCase):
    def test_invalid_values_raise_config_error(self):
        invalid = [
            ("gravity zero", {"gravity_px_s2": 0}),
            ("gravity huge", {"gravity_px_s2": 1e9}),
            ("jump negative", {"jump_velocity_px_s": -1}),
            ("run zero", {"run_speed_px_s": 0}),
            ("width zero", {"player_width_px": 0}),
            ("height negative", {"player_height_px": -3}),
            ("start zero", {"start_platform_width_px": 0}),
            ("landing zero", {"landing_platform_width_px": 0}),
            ("gap negative", {"gap_px": -0.1}),
            ("rise too large", {"rise_px": 1_000_001}),
            ("ratio zero", {"short_hop_ratio": 0}),
            ("ratio above one", {"short_hop_ratio": 1.01}),
            ("coyote negative", {"coyote_ms": -1}),
            ("buffer too large", {"buffer_ms": 600_001}),
            ("margin negative", {"min_margin_px": -1}),
            ("string number", {"gap_px": "96"}),
            ("boolean is not a number", {"gravity_px_s2": True}),
            ("nan", {"gap_px": float("nan")}),
            ("infinity", {"min_margin_px": float("inf")}),
        ]
        for label, changes in invalid:
            with self.subTest(case=label):
                with self.assertRaises(ConfigError):
                    evaluate(level_config(**changes))

    def test_missing_unknown_and_non_mapping_inputs_are_rejected(self):
        missing = level_config()
        del missing["gravity_px_s2"]
        with self.assertRaisesRegex(ConfigError, "gravity_px_s2"):
            evaluate(missing)
        with self.assertRaisesRegex(ConfigError, "未知配置字段"):
            evaluate(level_config(typo_gap_px=1))
        for bad in ([], None, "config", 42):
            with self.subTest(kind=type(bad).__name__):
                with self.assertRaises(ConfigError):
                    JumpConfig.from_mapping(bad)
        with self.assertRaisesRegex(ConfigError, "mode"):
            evaluate(level_config(), mode="turbo")

    def test_mapping_and_dataclass_inputs_are_deterministic_serializable(self):
        cfg = level_config()
        snapshot = copy.deepcopy(cfg)
        first = evaluate(cfg)
        second = evaluate(cfg)
        third = evaluate(JumpConfig.from_mapping(cfg))
        self.assertEqual(first, second)
        self.assertEqual(first, third)
        self.assertEqual(cfg, snapshot)
        encoded = json.dumps(first, ensure_ascii=False, allow_nan=False)
        self.assertEqual(json.loads(encoded), first)
        self.assertEqual(first["tool"]["model"], "jumpfit-ballistics-v1")
        self.assertEqual(first["verdict"]["mode_requested"], "auto")
        self.assertEqual(first["verdict"]["exit_code"], 0)

    def test_float_inputs_are_normalized(self):
        cfg = level_config(gravity_px_s2=2400, gap_px=96)
        result = evaluate(cfg)
        for value in result["inputs"].values():
            self.assertIsInstance(value, float)
        self.assertTrue(all(math.isfinite(v) for v in result["inputs"].values()))

    def test_sweep_gap_inclusive_grid(self):
        payload = sweep_gap(level_config(), 150, 190, 9, mode="auto")
        sweep = payload["sweep"]
        self.assertEqual(
            sweep["samples_px"],
            [150.0, 155.0, 160.0, 165.0, 170.0, 175.0, 180.0, 185.0, 190.0],
        )
        self.assertEqual(sweep["total"], 9)
        self.assertEqual(sweep["passed"], 6)
        self.assertTrue(sweep["any_pass"])
        self.assertEqual(sweep["exit_code"], 0)
        self.assertEqual(
            [row["inputs"]["gap_px"] for row in payload["results"]], sweep["samples_px"]
        )
        self.assertEqual(payload["results"][2]["verdict"]["selected_mode"], "coyote")
        self.assertFalse(payload["results"][-1]["verdict"]["pass"])

    def test_sweep_all_fail_and_invalid_sweep_arguments(self):
        payload = sweep_gap(level_config(), 180, 190, 2, mode="auto")
        self.assertEqual(payload["sweep"]["passed"], 0)
        self.assertFalse(payload["sweep"]["any_pass"])
        self.assertEqual(payload["sweep"]["exit_code"], 1)
        for args in [
            (190, 180, 3),
            (0, 10, 0),
            (0, 10, 201),
            (0, 10, True),
            (-1, 10, 3),
            (float("nan"), 10, 3),
        ]:
            with self.subTest(args=args):
                with self.assertRaises(ConfigError):
                    sweep_gap(level_config(), *args)
        with self.assertRaises(ConfigError):
            sweep_gap(level_config(), 100, 200, 3, mode="turbo")


if __name__ == "__main__":
    unittest.main()
