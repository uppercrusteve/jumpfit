import json
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

from jumpfit import evaluate

ROOT = Path(__file__).resolve().parents[1]


def run_cli(*args, stdin=None):
    return subprocess.run(
        [sys.executable, "-X", "utf8", "-m", "jumpfit", *args],
        cwd=ROOT,
        input=stdin,
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
        timeout=30,
    )


def config_path(name):
    return str(ROOT / "examples" / name)


class CliSuccessTests(unittest.TestCase):
    def test_human_report_pass_exit_zero(self):
        proc = run_cli("--config", config_path("forgiving_gap.json"))
        self.assertEqual(proc.returncode, 0, proc.stderr)
        self.assertEqual(proc.stderr, "")
        self.assertIn("结论: PASS", proc.stdout)
        self.assertIn("选中模式: none", proc.stdout)
        self.assertIn("apex=120.333 px", proc.stdout)
        self.assertIn("none", proc.stdout)
        self.assertIn("安全窗=[-193.333, 0.000]", proc.stdout)
        self.assertIn("不是 Unity、Godot", proc.stdout)

    def test_json_output_matches_library_and_exits_zero(self):
        proc = run_cli("--config", config_path("forgiving_gap.json"), "--json")
        self.assertEqual(proc.returncode, 0, proc.stderr)
        payload = json.loads(proc.stdout)
        cfg = json.loads(
            Path(config_path("forgiving_gap.json")).read_text(encoding="utf-8")
        )
        self.assertEqual(payload, evaluate(cfg))
        self.assertEqual(payload["tool"]["name"], "jumpfit")
        self.assertTrue(payload["verdict"]["pass"])
        self.assertEqual(payload["verdict"]["exit_code"], 0)
        self.assertEqual(payload["verdict"]["selected_mode"], "none")
        self.assertIn("inputs", payload)
        self.assertNotIn("错误", proc.stderr)

    def test_json_is_deterministic_byte_for_byte(self):
        first = run_cli("--config", config_path("coyote_rescue.json"), "--json")
        second = run_cli("--config", config_path("coyote_rescue.json"), "--json")
        self.assertEqual(first.returncode, 0)
        self.assertEqual(first.stdout, second.stdout)

    def test_stdin_config_and_version(self):
        raw = Path(config_path("forgiving_gap.json")).read_text(encoding="utf-8")
        piped = run_cli("--config", "-", "--json", stdin=raw)
        self.assertEqual(piped.returncode, 0, piped.stderr)
        self.assertTrue(json.loads(piped.stdout)["verdict"]["pass"])
        version = run_cli("--version")
        self.assertEqual(version.returncode, 0)
        self.assertIn("jumpfit 0.1.0", version.stdout)


class CliVerdictTests(unittest.TestCase):
    def test_coyote_rescue_auto_passes(self):
        proc = run_cli("--config", config_path("coyote_rescue.json"), "--json")
        self.assertEqual(proc.returncode, 0, proc.stderr)
        payload = json.loads(proc.stdout)
        self.assertEqual(payload["verdict"]["selected_mode"], "coyote")
        self.assertFalse(payload["modes"]["none"]["reachable"])
        self.assertTrue(payload["modes"]["coyote"]["safe"])
        self.assertEqual(
            payload["modes"]["coyote"]["safe_input_window_ms"], [58.849737, 100.0]
        )

    def test_explicit_modes_change_exit_code(self):
        none = run_cli(
            "--config", config_path("coyote_rescue.json"), "--mode", "none", "--json"
        )
        self.assertEqual(none.returncode, 1)
        none_payload = json.loads(none.stdout)
        self.assertFalse(none_payload["verdict"]["pass"])
        self.assertEqual(none_payload["verdict"]["selected_mode"], "none")
        self.assertEqual(none_payload["verdict"]["reason"], "insufficient_clearance")
        self.assertEqual(none_payload["verdict"]["exit_code"], 1)

        buffer = run_cli(
            "--config", config_path("coyote_rescue.json"), "--mode", "buffer", "--json"
        )
        self.assertEqual(buffer.returncode, 1)
        self.assertFalse(json.loads(buffer.stdout)["verdict"]["pass"])

        both = run_cli(
            "--config", config_path("coyote_rescue.json"), "--mode", "both", "--json"
        )
        self.assertEqual(both.returncode, 0, both.stderr)
        both_payload = json.loads(both.stdout)
        self.assertEqual(both_payload["verdict"]["selected_mode"], "both")
        self.assertTrue(both_payload["verdict"]["pass"])

    def test_higher_than_apex_is_failure_exit_one(self):
        proc = run_cli("--config", config_path("too_high.json"), "--json")
        self.assertEqual(proc.returncode, 1)
        payload = json.loads(proc.stdout)
        self.assertFalse(payload["verdict"]["pass"])
        self.assertEqual(payload["verdict"]["exit_code"], 1)
        self.assertEqual(payload["verdict"]["reason"], "target_above_apex")
        for name in ("none", "coyote", "buffer", "both"):
            self.assertFalse(payload["modes"][name]["reachable"])
            self.assertEqual(payload["modes"][name]["reason"], "target_above_apex")

    def test_margin_shortfall_is_failure_exit_one(self):
        proc = run_cli("--config", config_path("vertical_margin_fail.json"), "--json")
        self.assertEqual(proc.returncode, 1)
        payload = json.loads(proc.stdout)
        self.assertEqual(payload["verdict"]["reason"], "insufficient_clearance")
        self.assertEqual(payload["verdict"]["exit_code"], 1)
        self.assertTrue(payload["modes"]["none"]["reachable"])
        self.assertFalse(payload["modes"]["none"]["safe"])
        self.assertLess(payload["nominal_launch"]["vertical_margin_px"], 8.0)
        human = run_cli("--config", config_path("vertical_margin_fail.json"))
        self.assertEqual(human.returncode, 1)
        self.assertIn("结论: FAIL（exit 1）", human.stdout)
        self.assertIn("仅可达", human.stdout)

    def test_cli_overrides_apply_before_evaluation(self):
        proc = run_cli(
            "--config", config_path("forgiving_gap.json"), "--gap-px", "170", "--json"
        )
        self.assertEqual(proc.returncode, 0, proc.stderr)
        payload = json.loads(proc.stdout)
        self.assertEqual(payload["inputs"]["gap_px"], 170.0)
        self.assertEqual(payload["verdict"]["selected_mode"], "coyote")
        strict = run_cli(
            "--config",
            config_path("forgiving_gap.json"),
            "--gap-px",
            "170",
            "--coyote-ms",
            "0",
            "--mode",
            "auto",
            "--json",
        )
        self.assertEqual(strict.returncode, 1)
        self.assertFalse(json.loads(strict.stdout)["verdict"]["pass"])


class CliSweepTests(unittest.TestCase):
    def test_sweep_json_grid_and_exit_code(self):
        proc = run_cli(
            "--config",
            config_path("forgiving_gap.json"),
            "--sweep-gap",
            "150:190:9",
            "--json",
        )
        self.assertEqual(proc.returncode, 0, proc.stderr)
        payload = json.loads(proc.stdout)
        sweep = payload["sweep"]
        self.assertEqual(sweep["parameter"], "gap_px")
        self.assertEqual(sweep["total"], 9)
        self.assertEqual(sweep["passed"], 6)
        self.assertTrue(sweep["any_pass"])
        self.assertEqual(sweep["exit_code"], 0)
        self.assertEqual(len(payload["results"]), 9)
        self.assertEqual(payload["results"][2]["verdict"]["selected_mode"], "coyote")
        self.assertFalse(payload["results"][-1]["verdict"]["pass"])

    def test_sweep_human_table(self):
        proc = run_cli(
            "--config", config_path("forgiving_gap.json"), "--sweep-gap", "150:190:9"
        )
        self.assertEqual(proc.returncode, 0, proc.stderr)
        self.assertIn("参数扫描 gap_px", proc.stdout)
        self.assertIn("通过 6/9", proc.stdout)
        self.assertIn("150.000", proc.stdout)
        self.assertIn("190.000", proc.stdout)
        self.assertIn("PASS", proc.stdout)
        self.assertIn("FAIL", proc.stdout)
        self.assertIn("coyote", proc.stdout)

    def test_sweep_all_fail_exits_one(self):
        proc = run_cli(
            "--config",
            config_path("too_high.json"),
            "--sweep-gap",
            "90:110:3",
            "--json",
        )
        self.assertEqual(proc.returncode, 1)
        payload = json.loads(proc.stdout)
        self.assertEqual(payload["sweep"]["passed"], 0)
        self.assertEqual(payload["sweep"]["total"], 3)
        self.assertFalse(payload["sweep"]["any_pass"])
        self.assertEqual(payload["sweep"]["exit_code"], 1)

    def test_sweep_respects_explicit_mode(self):
        proc = run_cli(
            "--config",
            config_path("forgiving_gap.json"),
            "--sweep-gap",
            "150:190:9",
            "--mode",
            "none",
            "--json",
        )
        self.assertEqual(proc.returncode, 0, proc.stderr)
        payload = json.loads(proc.stdout)
        self.assertEqual(payload["sweep"]["passed"], 1)
        self.assertEqual(payload["results"][0]["verdict"]["selected_mode"], "none")
        self.assertFalse(payload["results"][1]["verdict"]["pass"])


class CliErrorTests(unittest.TestCase):
    def test_invalid_config_exit_two_json_error(self):
        with tempfile.TemporaryDirectory() as tmp:
            bad = Path(tmp) / "bad.json"
            cfg = json.loads(
                Path(config_path("forgiving_gap.json")).read_text(encoding="utf-8")
            )
            cfg["gravity_px_s2"] = 0
            bad.write_text(json.dumps(cfg), encoding="utf-8")
            proc = run_cli("--config", str(bad), "--json")
        self.assertEqual(proc.returncode, 2)
        payload = json.loads(proc.stdout)
        self.assertEqual(payload["exit_code"], 2)
        self.assertEqual(payload["error"]["type"], "invalid_input")
        self.assertIn("gravity_px_s2", payload["error"]["message"])

    def test_invalid_config_human_error_goes_to_stderr(self):
        with tempfile.TemporaryDirectory() as tmp:
            bad = Path(tmp) / "bad.json"
            bad.write_text(
                '{"gravity_px_s2": 2400, "unknown_field": 1}', encoding="utf-8"
            )
            proc = run_cli("--config", str(bad))
        self.assertEqual(proc.returncode, 2)
        self.assertEqual(proc.stdout, "")
        self.assertIn("错误：", proc.stderr)
        self.assertIn("unknown_field", proc.stderr)

    def test_malformed_json_wrong_top_level_and_missing_file_exit_two(self):
        with tempfile.TemporaryDirectory() as tmp:
            broken = Path(tmp) / "broken.json"
            broken.write_text("{ this is not json", encoding="utf-8")
            listed = Path(tmp) / "list.json"
            listed.write_text("[1, 2, 3]", encoding="utf-8")
            broken_proc = run_cli("--config", str(broken), "--json")
            list_proc = run_cli("--config", str(listed), "--json")
            missing_proc = run_cli(
                "--config", str(Path(tmp) / "missing.json"), "--json"
            )
        for proc, needle in (
            (broken_proc, "JSON"),
            (list_proc, "顶层"),
            (missing_proc, "无法读取"),
        ):
            with self.subTest(needle=needle):
                self.assertEqual(proc.returncode, 2)
                payload = json.loads(proc.stdout)
                self.assertEqual(payload["exit_code"], 2)
                self.assertIn(needle, payload["error"]["message"])

    def test_non_finite_override_and_invalid_sweep_exit_two(self):
        nan_proc = run_cli(
            "--config", config_path("forgiving_gap.json"), "--gap-px", "nan", "--json"
        )
        self.assertEqual(nan_proc.returncode, 2)
        self.assertIn("有限", json.loads(nan_proc.stdout)["error"]["message"])
        for syntax in ("1:2", "150:190", "150:190:abc", "190:150:3", "150:190:0"):
            with self.subTest(syntax=syntax):
                proc = run_cli(
                    "--config",
                    config_path("forgiving_gap.json"),
                    "--sweep-gap",
                    syntax,
                    "--json",
                )
                self.assertEqual(proc.returncode, 2)
                payload = json.loads(proc.stdout)
                self.assertEqual(payload["exit_code"], 2)
                self.assertEqual(payload["error"]["type"], "invalid_input")

    def test_unknown_flag_and_invalid_mode_are_usage_errors(self):
        unknown = run_cli("--config", config_path("forgiving_gap.json"), "--wat")
        self.assertEqual(unknown.returncode, 2)
        bad_mode = run_cli(
            "--config", config_path("forgiving_gap.json"), "--mode", "turbo"
        )
        self.assertEqual(bad_mode.returncode, 2)
        self.assertIn("invalid choice", bad_mode.stderr)


if __name__ == "__main__":
    unittest.main()
