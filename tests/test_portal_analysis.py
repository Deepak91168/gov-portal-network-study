import unittest

from scripts.analyze_portal_study import (
    build_condition_rows,
    build_step_rows,
    ratio,
)


def sample(condition, mean_ms, median_ms):
    return {
        "condition": condition,
        "kind": "baseline" if condition == "IIT baseline" else "controlled",
        "network": {
            "download_mbps": None,
            "upload_mbps": None,
            "rtt_ms": None,
            "download_loss_pct": None,
        },
        "runs": {"completed": 10, "successful": 8, "failed": 2, "success_rate": 0.8},
        "workflow_duration_ms": {
            "mean": mean_ms,
            "median": median_ms,
            "stddev": 1,
            "min": 1,
            "max": 2,
        },
        "requests": {
            "mean_total": 1,
            "mean_failed": 0,
            "mean_http_errors": 0,
            "mean_duration_ms": 1,
            "total": 100,
            "failed": 2,
            "http_errors": 3,
        },
        "transfer": {"mean_downlink_bytes": 1, "mean_uplink_bytes": 1},
        "steps": {
            "step": {
                "attempted_samples": 10,
                "successful_samples": 8,
                "failed_samples": 2,
                "duration_ms": {"mean": mean_ms, "median": median_ms},
            }
        },
    }


class PortalAnalysisTests(unittest.TestCase):
    def test_ratio_handles_missing_reference(self):
        self.assertEqual(ratio(20, 10), 2.0)
        self.assertIsNone(ratio(None, 10))
        self.assertIsNone(ratio(10, None))

    def test_iit_and_average_references_are_both_calculated(self):
        datasets = [
            sample("IIT baseline", 10, 8),
            sample("Average", 20, 16),
            sample("Poor", 60, 64),
        ]
        rows = {row["condition"]: row for row in build_condition_rows(datasets)}
        self.assertEqual(rows["Average"]["mean_slowdown_vs_iit"], 2.0)
        self.assertEqual(rows["Poor"]["mean_slowdown_vs_iit"], 6.0)
        self.assertEqual(rows["Poor"]["mean_slowdown_vs_average"], 3.0)
        self.assertEqual(rows["Poor"]["mean_transport_completed_requests"], 1)
        self.assertEqual(rows["Poor"]["total_requests_observed"], 100)
        self.assertEqual(rows["Poor"]["request_completion_rate"], 0.98)
        self.assertEqual(rows["Poor"]["http_non_error_rate"], 0.97)

        steps = {row["condition"]: row for row in build_step_rows(datasets)}
        self.assertEqual(steps["Poor"]["median_slowdown_vs_iit"], 8.0)
        self.assertEqual(steps["Poor"]["median_slowdown_vs_average"], 4.0)

    def test_custom_controlled_reference_is_supported(self):
        datasets = [
            sample("IIT baseline", 10, 8),
            sample("D1", 20, 16),
            sample("D2", 50, 40),
        ]
        rows = {row["condition"]: row for row in build_condition_rows(datasets, "D1")}
        self.assertEqual(rows["D2"]["mean_slowdown_vs_reference"], 2.5)
        steps = {row["condition"]: row for row in build_step_rows(datasets, "D1")}
        self.assertEqual(steps["D2"]["median_slowdown_vs_reference"], 2.5)

    def test_peer_profiles_do_not_require_iit_or_reference(self):
        datasets = [sample("D1", 20, 16), sample("U1", 30, 24)]
        rows = build_condition_rows(datasets, None)
        self.assertTrue(all(row["mean_slowdown_vs_iit"] is None for row in rows))
        self.assertTrue(all(row["mean_slowdown_vs_reference"] is None for row in rows))
        steps = build_step_rows(datasets, None)
        self.assertTrue(all(row["median_slowdown_vs_reference"] is None for row in steps))


if __name__ == "__main__":
    unittest.main()
