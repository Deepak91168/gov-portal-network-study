import json
import logging
import os
import sys
import tempfile
import time
import unittest
import urllib.error
from pathlib import Path
from unittest.mock import MagicMock, patch

from playwright.sync_api import Error as PlaywrightError
from playwright.sync_api import TimeoutError as PlaywrightTimeoutError

from framework.controlled import failed_payload, supervise, write_json
from framework.mahimahi import child_environment, command, load_scenarios, prepare_network, write_trace
from framework.metrics import WorkflowMeasurements
from framework.portals import PORTALS
from portals.my_gov_schemes.flows.main import _start_discovery
from scripts.run_controlled_experiment import (
    portal_reachable, save_batch, scenario_directory, selected_identity,
    selected_scenarios, should_stop_after_zero_successes,
)
from scripts.run_experiment import (
    create_summary, load_profile, log_final_summary, run_once, run_payload,
)


ROOT = Path(__file__).resolve().parents[1]


class NetworkTests(unittest.TestCase):
    def setUp(self):
        self.scenarios = load_scenarios(ROOT / "config/network_conditions.csv", ROOT / "config/network_scenarios.csv")

    def test_matrix_and_aliases(self):
        self.assertEqual(len(self.scenarios), 32)
        self.assertEqual(sum(len(s.aliases) for s in self.scenarios), 36)
        extreme = {s.family: s for s in self.scenarios if s.condition == "Extreme"}
        self.assertEqual(extreme["D-TR"].config_key(), (0.03, 6.04, 301, 0.6))
        self.assertEqual(extreme["D-TL"].config_key(), (0.03, 6.04, 24, 33.3))
        self.assertEqual(extreme["U-ALL"].config_key(), (30.25, 0.01, 302, 0.6))
        self.assertEqual(extreme["DU-ALL"].config_key(), (0.03, 0.01, 302, 33.3))
        self.assertEqual([s.rtt_ms for s in self.scenarios if s.condition == "Average"], [24, 34])

    def test_kmeans_profiles_are_direct_static_configurations(self):
        scenarios = load_scenarios(
            ROOT / "config/kmeans_network_profiles.csv",
            ROOT / "config/kmeans_profile_scenario.csv",
        )
        self.assertEqual([scenario.condition for scenario in scenarios], ["D1", "D2", "D3", "U1", "U2"])
        profiles = {scenario.condition: scenario.config_key() for scenario in scenarios}
        self.assertEqual(profiles["D1"], (88.81, 0.82, 14.28, 0.39))
        self.assertEqual(profiles["D3"], (19.96, 0.82, 31.29, 15.85))
        self.assertEqual(profiles["U1"], (88.81, 30.35, 23.8, 5.0))
        self.assertEqual(profiles["U2"], (88.81, 0.82, 44.56, 5.0))

    def test_family_selection_deduplicates_average_aliases(self):
        args = MagicMock(all=False, family=["D-ALL", "U-ALL", "DU-ALL"], scenario=None)
        selected = selected_scenarios(args, self.scenarios)
        self.assertEqual(len(selected), 17)
        self.assertEqual(sum(len(s.aliases) for s in selected), 21)
        self.assertEqual(selected[0].condition, "Average")
        self.assertEqual(selected[-1].condition, "Extreme")
        self.assertTrue(any("average-D-ALL" in s.aliases for s in selected))
        self.assertTrue(any("average-DU-ALL" in s.aliases for s in selected))

    def test_single_requested_alias_controls_average_identity_and_directory(self):
        average = next(s for s in self.scenarios if "average-DU-ALL" in s.aliases)
        requested = ["average-DU-ALL"]
        self.assertEqual(selected_identity(average, requested), ("average-DU-ALL", "DU-ALL"))
        self.assertEqual(
            scenario_directory(average, 1, family="DU-ALL", requested_aliases=requested),
            Path("conditions/01_average/DU-ALL"),
        )

    def test_shared_average_profiles_keep_reference_directory(self):
        average = next(s for s in self.scenarios if "average-DU-ALL" in s.aliases)
        self.assertEqual(
            scenario_directory(average, 1, requested_aliases=average.aliases),
            Path("conditions/01_average/upload-bidirectional-reference"),
        )

    def test_zero_success_early_stop_requires_more_than_thirty_requested_runs(self):
        failed = [{"workflow_summary": {"success": False}} for _ in range(30)]
        self.assertFalse(should_stop_after_zero_successes(30, failed))
        self.assertFalse(should_stop_after_zero_successes(100, failed[:29]))
        self.assertTrue(should_stop_after_zero_successes(100, failed))
        failed[-1]["workflow_summary"]["success"] = True
        self.assertFalse(should_stop_after_zero_successes(100, failed))

    def test_unshaped_portal_probe_distinguishes_response_from_outage(self):
        response = MagicMock(status=200)
        response.__enter__.return_value = response
        with patch("scripts.run_controlled_experiment.urllib.request.urlopen", return_value=response):
            self.assertEqual(portal_reachable("https://example.test"), (True, "HTTP 200"))
        with patch(
            "scripts.run_controlled_experiment.urllib.request.urlopen",
            side_effect=urllib.error.URLError("proxy disconnected"),
        ):
            reachable, detail = portal_reachable("https://example.test")
        self.assertFalse(reachable)
        self.assertIn("proxy disconnected", detail)

    def test_batch_summary_accepts_a_valid_early_stop(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            relative = "conditions/01_extreme/DU-ALL"
            directory = root / relative
            directory.mkdir(parents=True)
            network = {
                "download_mbps": 0.03, "upload_mbps": 0.01,
                "rtt_ms": 302, "download_loss_pct": 33.3,
            }
            write_json(directory / "summary.json", {
                "runs": {"requested": 100, "completed": 30, "successful": 0,
                         "failed": 30, "success_rate": 0},
                "workflow": {"duration_ms": {}},
                "status": "completed", "invalid_attempts": 0,
                "early_stopping": {
                    "enabled": True, "zero_success_threshold_valid_runs": 30,
                    "stopped_early": True,
                    "stopping_reason": "zero_successes_after_30_valid_runs",
                    "approximate_95pct_upper_success_rate": 0.1,
                },
            })
            manifest = {
                "batch_id": "test", "portal": "myscheme", "status": "completed",
                "runs": 100, "planned_workflows": 100, "preflight_only": False,
                "scenarios": [{
                    "name": "extreme-DU-ALL", "condition": "Extreme", "family": "DU-ALL",
                    "aliases": ["extreme-DU-ALL"], "requested_runs": 100,
                    "relative_directory": relative, "network": network,
                }],
            }
            aggregate = save_batch(root, manifest)
            self.assertEqual(aggregate["executed_valid_workflows"], 30)
            self.assertEqual(aggregate["conditions_stopped_early"], 1)
            self.assertEqual(aggregate["conditions_completed_fully"], 0)
            row = aggregate["scenarios"][0]
            self.assertTrue(row["stopped_early"])
            self.assertEqual(row["approximate_95pct_upper_success_rate"], 0.1)

    def test_exact_trace_rates_and_wrap_spacing(self):
        with tempfile.TemporaryDirectory() as temp:
            path = Path(temp) / "trace"
            for speed in {v for s in self.scenarios for v in (s.download_mbps, s.upload_mbps)}:
                meta = write_trace(path, speed, 1504)
                stamps = [int(line) for line in path.read_text().splitlines()]
                self.assertGreater(stamps[0], 0)
                self.assertEqual(sorted(stamps), stamps)
                self.assertAlmostEqual(len(stamps) * 1504 * 8 / (stamps[-1] / 1000) / 1e6, speed)
                intervals = [stamps[0]] + [b - a for a, b in zip(stamps, stamps[1:])]
                self.assertLessEqual(max(intervals) - min(intervals), 1)
                self.assertEqual(meta["period_ms"], stamps[-1])

    def test_delay_rounding_and_command_directions(self):
        with tempfile.TemporaryDirectory() as temp:
            network = prepare_network(self.scenarios[0], Path(temp), 20, delivery_bytes=1500)
            self.assertEqual(network["one_way_delay_ms"], 141)
            self.assertEqual(network["reference_plus_added_rtt_ms"], 302)
            args = command(network, {n: n for n in ("mm-link", "mm-delay", "mm-loss")},
                           ["python", "a file.py"], Path(temp) / "run")
            self.assertEqual(args[:5], ["mm-delay", "141", "mm-loss", "downlink", "0.006"])
            index = args.index("mm-link")
            self.assertTrue(args[index + 1].endswith("uplink.trace"))
            self.assertTrue(args[index + 2].endswith("downlink.trace"))
            self.assertEqual(args[-3:], ["--", "python", "a file.py"])

    def test_standard_and_custom_builds_need_different_traces(self):
        with tempfile.TemporaryDirectory() as temp:
            path = Path(temp) / "trace"
            standard = write_trace(path, 1.2, 1500)
            custom = write_trace(path, 1.2, 1504)
            self.assertEqual(standard["capacity_mbps"], custom["capacity_mbps"])
            self.assertNotEqual(standard["sha256"], custom["sha256"])
            self.assertEqual(custom["delivery_opportunity_bytes"], 1504)

    def test_invalid_csv_fails_before_execution(self):
        source = (ROOT / "config/network_conditions.csv").read_text()
        with tempfile.TemporaryDirectory() as temp:
            path = Path(temp) / "conditions.csv"
            for invalid in (source.replace("0.03", "nan"), source.replace("0.03", "-1"),
                            source.replace("33.3,0", "33.3,2"), source.replace("Average", "Other")):
                path.write_text(invalid)
                with self.assertRaises(ValueError):
                    load_scenarios(path, ROOT / "config/network_scenarios.csv")

    def test_passthrough_flag_cannot_disable_shaping(self):
        with patch.dict(os.environ, {"MAHIMAHI_PASSTHROUGH_UNTIL_SIGNAL": "1", "HTTPS_PROXY": "http://example"}):
            env = child_environment()
            self.assertNotIn("MAHIMAHI_PASSTHROUGH_UNTIL_SIGNAL", env)
            self.assertNotIn("HTTPS_PROXY", env)


class SupervisorTests(unittest.TestCase):
    def test_hard_timeout_preserves_step_and_kills_child(self):
        with tempfile.TemporaryDirectory() as temp:
            directory = Path(temp)
            checkpoint = directory / "state.json"
            source = (
                "import subprocess, sys, time\n"
                "from pathlib import Path\n"
                "from framework.controlled import write_json\n"
                "child = subprocess.Popen([sys.executable, '-c', 'import time; time.sleep(60)'])\n"
                "now = time.monotonic()\n"
                "write_json(Path(sys.argv[1]), {'workflow_started_monotonic': now, 'child_pid': child.pid, "
                "'active_step': {'step_id': 1, 'step_name': 'stuck_step', 'started_monotonic': now}})\n"
                "time.sleep(60)\n"
            )
            started = time.monotonic()
            state, reason, _ = supervise([sys.executable, "-c", source, str(checkpoint)], checkpoint,
                                        directory / "log", cwd=ROOT, env=child_environment(), limit_seconds=0.3)
            self.assertEqual(reason, "WorkflowTimeout")
            self.assertLess(time.monotonic() - started, 5)
            pid_path = Path(f"/proc/{state['child_pid']}/stat")
            self.assertTrue(not pid_path.exists() or pid_path.read_text().rsplit(")", 1)[1].split()[0] == "Z")
            payload = failed_payload(state, "run_001", "WorkflowTimeout", 300)
            self.assertFalse(payload["workflow_summary"]["success"])
            self.assertEqual(payload["workflow_summary"]["failure_step"], "stuck_step")
            self.assertTrue(payload["steps"][0]["metrics_incomplete"])
            summary = create_summary("test", [payload])
            self.assertEqual(summary["runs"]["failed"], 1)

    def test_fast_exit_reads_final_checkpoint(self):
        with tempfile.TemporaryDirectory() as temp:
            directory = Path(temp)
            path = directory / "state.json"
            source = "from framework.controlled import write_json; from pathlib import Path; import sys; write_json(Path(sys.argv[1]), {'probe_success': True})"
            state, reason, code = supervise([sys.executable, "-c", source, str(path)], path,
                                           directory / "log", cwd=ROOT, env=child_environment())
            self.assertEqual(code, 0)
            self.assertIsNone(reason)
            self.assertTrue(state["probe_success"])

    def test_empty_summary_can_be_logged_after_preflight_failure(self):
        log_final_summary(logging.getLogger("test"), "test", create_summary("test", []), [])


class SharedWorkflowTests(unittest.TestCase):
    def test_portal_registry_keeps_browser_modes_independent(self):
        for name in ("myscheme", "agmarknet", "jjm_citizen_corner", "pmfby", "diksha"):
            self.assertIn(name, PORTALS)
            self.assertTrue(callable(PORTALS[name].flow))
        for name in ("myscheme", "agmarknet", "jjm_citizen_corner", "pmfby"):
            self.assertTrue(PORTALS[name].headless)
        self.assertEqual(PORTALS["myscheme"].engine, "firefox")
        self.assertIsNone(PORTALS["myscheme"].persistent_profile)
        self.assertEqual(PORTALS["agmarknet"].profile, "config/profiles/agmarknet.yaml")
        self.assertEqual(PORTALS["diksha"].engine, "chromium")
        # DIKSHA needs a real, already-authenticated session; it runs headed
        # so that login can be completed and saved interactively.
        self.assertFalse(PORTALS["diksha"].headless)
        self.assertIsNotNone(PORTALS["diksha"].persistent_profile)

    def test_registered_flows_run_their_measured_steps_against_a_profile(self):
        for name, portal in PORTALS.items():
            measurements = MagicMock()
            profile = load_profile(str(ROOT / portal.profile))
            portal.flow(MagicMock(), profile, measurements)
            self.assertGreater(
                measurements.measure_step.call_count, 0,
                f"{name} flow recorded no measured steps",
            )

    def test_summary_accepts_portal_metadata(self):
        summary = create_summary(
            "agmarknet-test", [], portal_name="agmarknet",
            portal_url=PORTALS["agmarknet"].url, requested_runs=3,
        )
        self.assertEqual(summary["portal"], "agmarknet")
        self.assertEqual(summary["runs"]["requested"], 3)

    def test_discovery_load_grace_is_nonfatal_and_second_click_can_succeed(self):
        page = MagicMock()
        page.wait_for_load_state.side_effect = PlaywrightTimeoutError("optional load timed out")
        button = MagicMock()
        button.is_visible.return_value = True
        gender = MagicMock()
        gender.is_visible.side_effect = [False, False, True]
        gender.wait_for.side_effect = [PlaywrightTimeoutError("not ready"), None]
        diagnostics = {}

        _start_discovery(page, button, gender, diagnostics)

        self.assertEqual(button.click.call_count, 2)
        self.assertFalse(diagnostics["load_grace_reached"])
        self.assertTrue(diagnostics["transition_observed"])
        self.assertEqual(diagnostics["click_attempts"], 2)

    def test_action_diagnostics_and_page_errors_are_saved(self):
        page = MagicMock()
        measurements = WorkflowMeasurements(page, "run_001")
        pageerror_handler = next(
            call.args[1] for call in page.on.call_args_list
            if call.args[0] == "pageerror"
        )
        diagnostics = {"click_attempts": 2}
        measurements.measure_step(
            2, "start_discovery",
            lambda: pageerror_handler("hydration failed"), MagicMock(),
            action_metadata=diagnostics,
        )
        step = measurements.steps[0]
        self.assertEqual(step["action_metadata"], diagnostics)
        self.assertEqual(step["page_errors"], ["hydration failed"])

    def test_navigation_metric_race_is_a_warning_not_a_step_failure(self):
        page = MagicMock()
        page.evaluate.side_effect = [
            1.0,
            PlaywrightError("Execution context was destroyed"),
            PlaywrightError("Execution context was destroyed"),
            PlaywrightError("Execution context was destroyed"),
        ]
        expected = MagicMock()
        measurements = WorkflowMeasurements(page, "run_001")
        measurements.measure_step(1, "navigation", MagicMock(), expected, navigation=True)
        step = measurements.steps[0]
        self.assertTrue(step["success"])
        self.assertIsNone(step["error"])
        self.assertEqual(len(step["measurement_warnings"]), 3)
        self.assertIsNone(step["ttfb_ms"])
        self.assertIsNone(step["lcp_ms"])

    def test_same_document_navigation_does_not_reuse_old_page_metrics(self):
        page = MagicMock()
        page.evaluate.side_effect = [7.0, 7.0]
        logger = MagicMock()
        measurements = WorkflowMeasurements(page, "run_001", logger)
        measurements.measure_step(
            13, "spa_navigation", MagicMock(), MagicMock(), navigation=True
        )
        step = measurements.steps[0]
        self.assertTrue(step["success"])
        self.assertEqual(
            step["measurement_warnings"],
            ["navigation_metrics_not_applicable: no new document navigation"],
        )
        self.assertIsNone(step["page_load_ms"])
        self.assertTrue(
            any(
                "navigation_metrics_not_applicable" in str(call)
                for call in logger.info.call_args_list
            )
        )
        self.assertFalse(
            any(
                "navigation_metrics_not_applicable" in str(call)
                for call in logger.warning.call_args_list
            )
        )

    def test_five_run_aggregation_excludes_failed_durations(self):
        runs = [run_payload(f"run_{n:03d}", duration, success,
                            None if success else "test failure", None, None)
                for n, (duration, success) in enumerate(
                    [(1000, True), (2000, True), (3000, True), (600000, False), (4000, True)], 1)]
        summary = create_summary("n5", runs)
        self.assertEqual(summary["runs"]["completed"], 5)
        self.assertEqual(summary["runs"]["successful"], 4)
        self.assertEqual(summary["runs"]["failed"], 1)
        self.assertEqual(summary["runs"]["success_rate"], 0.8)
        self.assertEqual(summary["workflow"]["duration_ms"],
                         {"mean": 2500.0, "median": 2500.0, "stddev": 1290.99,
                          "min": 1000.0, "max": 4000.0})

    def test_existing_failure_propagates_to_run_and_browser_closes(self):
        browser = MagicMock()
        measurements = MagicMock(steps=[])
        measurements.workflow_network_totals.return_value = {}
        flow = MagicMock(side_effect=RuntimeError("step failed"))
        playwright = MagicMock()
        with patch("scripts.run_experiment.create_browser", return_value=browser) as launch:
            result = run_once(playwright, {}, "run_001", MagicMock(), flow=flow,
                              headless=False,
                              measurement_factory=MagicMock(return_value=measurements))
        self.assertFalse(result["workflow_summary"]["success"])
        self.assertEqual(result["workflow_summary"]["error"], "RuntimeError: step failed")
        launch.assert_called_once_with(playwright, headless=False)
        browser.new_context.return_value.close.assert_called_once()
        browser.close.assert_called_once()


if __name__ == "__main__":
    unittest.main()
