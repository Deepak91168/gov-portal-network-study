import json
import tempfile
import unittest
from pathlib import Path

from framework.mahimahi import load_scenarios
from scripts.run_mobile_controlled_experiment import (
    CONDITIONS,
    FAMILIES,
    geometric_midpoint,
    refinement_scenario,
    save_summaries,
    scenario_for,
)


class MobileControlledTests(unittest.TestCase):
    def test_refinement_changes_only_selected_direction(self):
        scenarios = load_scenarios(CONDITIONS, FAMILIES)
        reference = scenario_for(scenarios, "P50", "download")
        refined = refinement_scenario(reference, "download", geometric_midpoint(1, 4), "R1")
        self.assertEqual(refined.download_mbps, 2)
        self.assertEqual(refined.upload_mbps, 7.113619)
        self.assertEqual(refined.download_loss_pct, 0.760459)

    def test_direction_profile_selection_keeps_other_direction_at_p50(self):
        scenarios = load_scenarios(CONDITIONS, FAMILIES)
        download = scenario_for(scenarios, "P1", "download")
        upload = scenario_for(scenarios, "P1", "upload")
        self.assertEqual(download.config_key(), (0.172815, 7.113619, 0, 0.760459))
        self.assertEqual(upload.config_key(), (31.995752, 0.023676, 0, 0.760459))

    def test_incremental_summary_creates_unstarted_app_directories(self):
        with tempfile.TemporaryDirectory() as temporary:
            study = Path(temporary)
            manifest = {
                "study_id": "mobile-test",
                "status": "running",
                "apps": ["damini", "mausam"],
                "directions": ["download"],
                "profiles": ["P50"],
                "runs": 1,
            }
            result = {
                "app": "damini",
                "direction": "download",
                "profile": "P50",
                "success": True,
                "duration_ms": 1000,
                "network": {
                    "download_mbps": 31.995752,
                    "upload_mbps": 7.113619,
                    "download_loss_pct": 0.760459,
                },
                "mahimahi": {"downlink_events": 10, "uplink_events": 5},
            }
            save_summaries(study, manifest, [result])
            for app in manifest["apps"]:
                path = study / "apps" / app / "download/P50/summary.json"
                self.assertTrue(path.is_file())
                payload = json.loads(path.read_text())
                self.assertEqual(payload["completed_runs"], int(app == "damini"))


if __name__ == "__main__":
    unittest.main()
