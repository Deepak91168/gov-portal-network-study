import json
import logging
import math
import os
import shutil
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
from framework.timing import HOMEPAGE_TIMEOUT_ENV, homepage_timeout_ms
from portals.my_gov_schemes.flows.main import _start_discovery
from scripts.run_controlled_experiment import (
    concise_error, consecutive_outcome, order_threshold_scenarios, portal_reachable,
    save_batch, scenario_directory, selected_identity, selected_scenarios,
    should_stop_after_zero_successes,
)
from scripts.run_threshold_experiment import (
    majority_outcome, profile_identities, transition_interval,
)
from scripts.run_adaptive_threshold_experiment import (
    consolidate, create_study, geometric_midpoint, layer1_bounds, next_coarse_profile,
    outcome, profile_run_policy, run_unmeasured_coarse_profiles, worker_progress_message,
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

    def test_threshold_profiles_vary_one_direction_and_hold_medians(self):
        scenarios = load_scenarios(
            ROOT / "config/threshold_network_profiles.csv",
            ROOT / "config/threshold_scenarios.csv",
        )
        ordered = order_threshold_scenarios(scenarios)
        self.assertEqual(len(ordered), 13)
        self.assertEqual(
            {
                (alias.split("-", 1)[1], item.condition)
                for item in ordered
                for alias in item.aliases
            },
            {
                (family, name)
                for family in ("D-THRESH", "U-THRESH")
                for name in ("P50", "P1", "P5", "P10", "P15", "P20", "P25")
            },
        )
        self.assertEqual(sum(len(item.aliases) for item in ordered), 14)
        p50 = next(item for item in ordered if item.condition == "P50")
        self.assertEqual(
            profile_identities({
                "scenario": p50.name,
                "family": p50.family,
                "aliases": ";".join(p50.aliases),
            }),
            [("p50-D-THRESH", "D-THRESH"), ("p50-U-THRESH", "U-THRESH")],
        )
        download_p1 = next(
            item for item in scenarios
            if item.family == "D-THRESH" and item.condition == "P1"
        )
        upload_p1 = next(
            item for item in scenarios
            if item.family == "U-THRESH" and item.condition == "P1"
        )
        self.assertEqual(download_p1.config_key(), (0.172815, 7.113619, 0, 0.760459))
        self.assertEqual(upload_p1.config_key(), (31.995752, 0.023676, 0, 0.760459))
        self.assertEqual({scenario.rtt_ms for scenario in scenarios}, {0})
        self.assertEqual({scenario.download_loss_pct for scenario in scenarios}, {0.760459})

    def test_threshold_majority_requires_complete_odd_sample(self):
        row = {"requested_runs": 5, "completed_runs": 5, "successful_runs": 3}
        self.assertEqual(majority_outcome(row), "pass")
        row["successful_runs"] = 2
        self.assertEqual(majority_outcome(row), "fail")
        row["completed_runs"] = 4
        self.assertIsNone(majority_outcome(row))

    def test_adaptive_coarse_search_runs_best_to_worst_and_stops_on_failure(self):
        tested = {}
        self.assertEqual(next_coarse_profile(tested), "P50")
        tested["P50"] = "pass"
        self.assertEqual(next_coarse_profile(tested), "P25")
        tested["P25"] = "pass"
        self.assertEqual(next_coarse_profile(tested), "P20")
        tested["P20"] = "pass"
        self.assertEqual(next_coarse_profile(tested), "P10")
        tested["P10"] = "fail"
        self.assertIsNone(next_coarse_profile(tested))

    def test_adaptive_decision_and_geometric_refinement(self):
        self.assertEqual(outcome(3, 5, 5), "pass")
        self.assertEqual(outcome(2, 5, 5), "fail")
        self.assertEqual(outcome(2, 2, 3, stopped_early=True), "pass")
        self.assertEqual(outcome(0, 2, 3, stopped_early=True), "fail")
        self.assertEqual(outcome(2, 3, 3), "pass")
        self.assertEqual(outcome(1, 3, 3), "fail")
        with self.assertRaises(RuntimeError):
            outcome(2, 4, 5)
        self.assertTrue(math.isclose(geometric_midpoint(1.0, 4.0), 2.0))

    def test_portal_run_policy_is_scoped_and_validated(self):
        manifest = {
            "runs_per_profile": 5,
            "portal_run_policies": {
                "diksha": {"runs_per_profile": 3, "stop_after_consecutive": 2},
            },
        }
        self.assertEqual(profile_run_policy(manifest, "diksha"), (3, 2))
        self.assertEqual(profile_run_policy(manifest, "pmfby"), (5, None))
        manifest["portal_run_policies"]["diksha"]["runs_per_profile"] = 4
        with self.assertRaises(ValueError):
            profile_run_policy(manifest, "diksha")

    def test_new_study_can_configure_consecutive_stopping_for_selected_portal(self):
        with tempfile.TemporaryDirectory() as temporary:
            args = type("Args", (), {
                "all_portals": False,
                "portal": ["diksha"],
                "direction": ["download", "upload"],
                "runs": 3,
                "refinement_steps": 3,
                "homepage_timeout_seconds": 120,
                "headed": False,
                "results_dir": Path(temporary),
                "stop_after_consecutive": 2,
            })()
            _, manifest = create_study(args)
        self.assertEqual(
            manifest["portal_run_policies"],
            {
                "diksha": {
                    "runs_per_profile": 3,
                    "stop_after_consecutive": 2,
                    "decision_rule": (
                        "stop after 2 consecutive passes or failures; "
                        "otherwise decide by majority after 3"
                    ),
                }
            },
        )

    def test_consecutive_outcome_stops_only_on_matching_trailing_runs(self):
        runs = [
            {"workflow_summary": {"success": True}},
            {"workflow_summary": {"success": False}},
        ]
        self.assertIsNone(consecutive_outcome(runs, 2))
        runs.append({"workflow_summary": {"success": True}})
        self.assertIsNone(consecutive_outcome(runs, 2))
        runs.append({"workflow_summary": {"success": True}})
        self.assertEqual(consecutive_outcome(runs, 2), "pass")
        self.assertEqual(
            consecutive_outcome(
                [{"workflow_summary": {"success": False}}] * 2, 2,
            ),
            "fail",
        )

    def test_adaptive_consolidation_creates_unstarted_portal_directories(self):
        with tempfile.TemporaryDirectory() as temporary:
            study = Path(temporary)
            manifest = {
                "study_id": "test-study",
                "status": "running",
                "portals": ["myscheme", "agmarknet"],
            }
            consolidate(study, manifest, [])
            for portal in manifest["portals"]:
                directory = study / "portals" / portal
                self.assertTrue((directory / "portal_summary.json").is_file())
                self.assertTrue((directory / "portal_summary.csv").is_file())
                self.assertTrue((directory / "threshold_bounds.json").is_file())
                self.assertTrue((directory / "threshold_bounds.csv").is_file())

    def test_unmeasured_diksha_profiles_run_once_and_completed_profiles_are_skipped(self):
        with tempfile.TemporaryDirectory() as temporary:
            study = Path(temporary)
            (study / "inputs").mkdir()
            conditions = study / "inputs/threshold_network_profiles.csv"
            shutil.copyfile(ROOT / "config/threshold_network_profiles.csv", conditions)
            manifest = {
                "study_id": "test-study",
                "status": "completed",
                "portals": ["diksha"],
                "directions": ["download"],
                "runs_per_profile": 3,
                "portal_run_policies": {
                    "diksha": {"runs_per_profile": 3, "stop_after_consecutive": 2},
                },
                "inputs": {
                    "conditions": "inputs/threshold_network_profiles.csv",
                    "families": "inputs/threshold_scenarios.csv",
                },
            }
            existing = study / "portals/diksha/download/layer_1/P50"
            existing.mkdir(parents=True)
            write_json(existing / "result.json", {
                "status": "completed", "portal": "diksha", "direction": "download",
                "layer": 1, "profile": "P50", "throughput_mbps": 31.995752,
            })
            logger = logging.getLogger("test-unmeasured-diksha")
            with patch("scripts.run_adaptive_threshold_experiment.execute_profile") as execute:
                run_unmeasured_coarse_profiles(study, manifest, logger)
            self.assertEqual(execute.call_count, 5)
            self.assertEqual(
                [call.args[5] for call in execute.call_args_list],
                ["P25", "P20", "P10", "P5", "P1"],
            )
            for call in execute.call_args_list:
                self.assertEqual(profile_run_policy(call.args[1], "diksha"), (1, None))
                self.assertNotEqual(call.args[5], "P50")
            self.assertEqual(
                manifest["supplemental_runs"]["policy"],
                "one workflow for each previously unmeasured DIKSHA coarse profile",
            )

    def test_homepage_timeout_override_preserves_historical_default(self):
        with patch.dict(os.environ, {}, clear=False):
            os.environ.pop(HOMEPAGE_TIMEOUT_ENV, None)
            self.assertEqual(homepage_timeout_ms(), 240_000)
        with patch.dict(os.environ, {HOMEPAGE_TIMEOUT_ENV: "120000"}):
            self.assertEqual(homepage_timeout_ms(), 120_000)

    def test_adaptive_terminal_progress_excludes_step_noise(self):
        run = (
            "2026-11-06 10:00:00 | INFO  | MYSCHEME | "
            "[Run 2/5] SUCCESS | 8.12 s | failure_step=-"
        )
        step = (
            "2026-11-06 10:00:00 | INFO  | MYSCHEME | "
            "[Run 2/5] SUCCESS Step 03 select_gender | 0.10 s"
        )
        self.assertEqual(
            worker_progress_message(run),
            "[Run 2/5] SUCCESS | 8.12 s | failure_step=-",
        )
        self.assertIsNone(worker_progress_message(step))

    def test_adaptive_layer1_reports_adjacent_bounds(self):
        profiles = {
            name: {"download_mbps": value, "upload_mbps": value}
            for name, value in zip(
                ("P1", "P5", "P10", "P15", "P20", "P25", "P50"),
                (0.1, 0.5, 1.0, 2.0, 3.0, 4.0, 10.0),
            )
        }
        bounds = layer1_bounds(
            {
                "P50": "pass", "P25": "pass", "P20": "pass",
                "P10": "pass", "P5": "fail",
            },
            profiles, "download",
        )
        self.assertEqual(bounds["status"], "identified")
        self.assertEqual(bounds["failure_profile"], "P5")
        self.assertEqual(bounds["success_profile"], "P10")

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

    def test_threshold_profile_keeps_live_rtt_and_emulates_p50_download_loss(self):
        with tempfile.TemporaryDirectory() as temp:
            scenario = next(
                item for item in load_scenarios(
                    ROOT / "config/threshold_network_profiles.csv",
                    ROOT / "config/threshold_scenarios.csv",
                )
                if item.condition == "P50" and item.family == "D-THRESH"
            )
            network = prepare_network(
                scenario, Path(temp), None, delivery_bytes=1504,
            )
            self.assertEqual(network["one_way_delay_ms"], 0)
            self.assertEqual(network["download_loss_pct"], 0.760459)
            args = command(
                network, {name: name for name in ("mm-link", "mm-delay", "mm-loss")},
                ["python", "worker.py"], Path(temp) / "run",
            )
            self.assertNotIn("mm-delay", args)
            self.assertIn("mm-loss", args)
            self.assertIn("0.00760459", args)

    def test_standard_and_custom_builds_need_different_traces(self):
        with tempfile.TemporaryDirectory() as temp:
            path = Path(temp) / "trace"
            standard = write_trace(path, 1.2, 1500)
            custom = write_trace(path, 1.2, 1504)
            self.assertEqual(standard["capacity_mbps"], custom["capacity_mbps"])
            self.assertNotEqual(standard["sha256"], custom["sha256"])
            self.assertEqual(custom["delivery_opportunity_bytes"], 1504)

    def test_high_precision_trace_uses_recorded_bounded_approximation(self):
        with tempfile.TemporaryDirectory() as temp:
            meta = write_trace(Path(temp) / "trace", 31.995752, 1504)
            self.assertTrue(meta["rate_approximated"])
            self.assertLessEqual(meta["opportunities"], 100_000)
            self.assertLessEqual(meta["period_ms"], 3_600_000)
            self.assertTrue(math.isclose(meta["capacity_mbps"], 31.995752, rel_tol=1e-9))
            self.assertLess(abs(meta["capacity_error_pct"]), 0.000001)

    def test_transition_interval_is_direction_specific_and_reports_reversals(self):
        rows = []
        profiles = (
            ("P1", 0.1, "fail"), ("P5", 0.5, "fail"),
            ("P10", 1.0, "pass"), ("P15", 2.0, "pass"),
            ("P20", 3.0, "pass"), ("P25", 4.0, "pass"),
            ("P50", 10.0, "pass"),
        )
        for profile, throughput, outcome in profiles:
            successes = 3 if outcome == "pass" else 2
            rows.append({
                "profile": profile, "direction": "download",
                "download_mbps": throughput, "upload_mbps": 7,
                "successful_runs": successes, "completed_runs": 5,
                "requested_runs": 5, "majority_outcome": outcome,
            })
        result = transition_interval("myscheme", "download", rows)
        self.assertEqual(result["status"], "identified")
        self.assertEqual(result["failure_profile"], "P5")
        self.assertEqual(result["success_profile"], "P10")

        rows[4]["successful_runs"] = 2
        rows[4]["majority_outcome"] = "fail"
        result = transition_interval("myscheme", "download", rows)
        self.assertEqual(result["status"], "non_monotonic")
        self.assertEqual(result["candidate_interval_count"], 2)
        self.assertEqual(result["reversal_count"], 1)

    def test_invalid_csv_fails_before_execution(self):
        source = (ROOT / "config/network_conditions.csv").read_text()
        with tempfile.TemporaryDirectory() as temp:
            path = Path(temp) / "conditions.csv"
            for invalid in (
                source.replace("0.03", "nan"),
                source.replace("0.03", "-1"),
                source.replace("33.3,0", "33.3,2"),
                source.replace("Average,P50", "Other,P40"),
            ):
                path.write_text(invalid)
                with self.assertRaises(ValueError):
                    load_scenarios(path, ROOT / "config/network_scenarios.csv")

    def test_passthrough_flag_cannot_disable_shaping(self):
        with patch.dict(os.environ, {"MAHIMAHI_PASSTHROUGH_UNTIL_SIGNAL": "1", "HTTPS_PROXY": "http://example"}):
            env = child_environment()
            self.assertNotIn("MAHIMAHI_PASSTHROUGH_UNTIL_SIGNAL", env)
            self.assertEqual(env["HTTPS_PROXY"], "http://example")


class SupervisorTests(unittest.TestCase):
    def test_progress_callback_receives_checkpoint_without_changing_saved_output(self):
        with tempfile.TemporaryDirectory() as temp:
            directory = Path(temp)
            path = directory / "state.json"
            output = directory / "process.log"
            source = (
                "from framework.controlled import write_json; from pathlib import Path; "
                "import sys; print('full worker detail'); "
                "write_json(Path(sys.argv[1]), {'probe_success': True})"
            )
            observed = []
            state, reason, code = supervise(
                [sys.executable, "-c", source, str(path)], path, output,
                cwd=ROOT, env=child_environment(), progress=lambda value: observed.append(value),
            )
            self.assertEqual(code, 0)
            self.assertIsNone(reason)
            self.assertTrue(state["probe_success"])
            self.assertTrue(any(item.get("probe_success") for item in observed))
            self.assertIn("full worker detail", output.read_text())

    def test_concise_error_keeps_only_the_actionable_first_line(self):
        self.assertEqual(
            concise_error("Error: Page.goto: NS_ERROR_NET_TIMEOUT\nCall log:\n  detail"),
            "Page.goto: NS_ERROR_NET_TIMEOUT",
        )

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
        # DIKSHA uses its saved persistent session in headless Chromium.
        self.assertTrue(PORTALS["diksha"].headless)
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
        self.assertEqual(summary["workflow"]["failed_elapsed_ms"],
                         {"mean": 600000.0, "median": 600000.0, "stddev": 0.0,
                          "min": 600000.0, "max": 600000.0})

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
