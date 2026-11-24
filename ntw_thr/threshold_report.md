# Government portal network thresholds

Source study: `adaptive-threshold__all-portals__both__n005__2026-11-06_10-46-56` (2026-11-06T10:46:56+05:30 to 2026-11-06T20:37:23+05:30).

## Main takeaway

Thresholds are application- and direction-specific, not one universal network cutoff. For the five portals with usable fail/pass observations, the tightest observed pass-side limits came from JJM: about **2.858 Mbps download** and **0.188 Mbps upload**. Those are cautious cross-portal planning points inferred from separate per-portal brackets; not every portal was run at those exact rates. All six portals, including DIKSHA, are shown using their saved experimental outcomes in the plots below.

Agmarknet passed at the lowest tested rates (0.173 Mbps down and 0.0237 Mbps up), so its failure threshold lies below the tested range and was not identified. DIKSHA's saved outcomes are plotted normally; its failures mostly stopped at the login/board-selector UI, so they do not establish a network-only failure boundary.

Across the five portals with usable threshold results, the coarse best-to-worst trend was:

| Profile | Download: portals passing | Upload: portals passing |
|---|---:|---:|
| P50 | 5/5 | 5/5 |
| P25 | 5/5 | 5/5 |
| P20 | 5/5 | 5/5 |
| P10 | 4/5 | 4/5 |
| P5 | 4/4 tested | 4/4 tested |
| P1 | 1/4 tested | 1/4 tested |

Coverage is smaller at P5/P1 because the adaptive scan stopped testing a portal-direction after its first failed coarse profile. At P1 (0.173 Mbps down / 0.0237 Mbps up), myScheme, PMFBY, and Janaushadhi failed; Agmarknet passed; JJM was not tested that far down. Thus the low-rate region is failure-prone, but not a universal application failure point.

## Per-portal fail/pass ranges

| Portal | Direction | Observed fail point | Observed pass point | Interpretation |
|---|---|---:|---:|---|
| myScheme | download | 0.354018 Mbps (1/5 pass) | 0.423532 Mbps (5/5 pass) | refined observed fail/pass bracket; values are specific to this portal and direction |
| myScheme | upload | 0.0425007 Mbps (1/5 pass) | 0.0491947 Mbps (3/5 pass) | refined observed fail/pass bracket; values are specific to this portal and direction |
| Agmarknet | download | Not established | 0.172815 Mbps (4/5 pass) | All tested rates passed; threshold below tested range. |
| Agmarknet | upload | Not established | 0.023676 Mbps (4/5 pass) | All tested rates passed; threshold below tested range. |
| JJM | download | 2.48629 Mbps (0/5 pass) | 2.85815 Mbps (3/5 pass) | refined observed fail/pass bracket; values are specific to this portal and direction |
| JJM | upload | 0.163993 Mbps (1/5 pass) | 0.187855 Mbps (3/5 pass) | refined observed fail/pass bracket; values are specific to this portal and direction |
| PMFBY | download | 0.354018 Mbps (1/5 pass) | 0.423532 Mbps (5/5 pass) | refined observed fail/pass bracket; values are specific to this portal and direction |
| PMFBY | upload | 0.027405 Mbps (2/5 pass) | 0.0317214 Mbps (3/5 pass) | refined observed fail/pass bracket; values are specific to this portal and direction |
| Janaushadhi | download | 0.354018 Mbps (2/5 pass) | 0.423532 Mbps (4/5 pass) | refined observed fail/pass bracket; values are specific to this portal and direction |
| Janaushadhi | upload | 0.027405 Mbps (2/5 pass) | 0.0317214 Mbps (5/5 pass) | refined observed fail/pass bracket; values are specific to this portal and direction |
| DIKSHA | download | Not established | 5.73791 Mbps (4/5 pass) | Failures excluded due to auth/UI errors; no valid failure bound. |
| DIKSHA | upload | Not established | None | Failures excluded due to auth/UI errors; no valid failure bound. |

For refined ranges, the failure point is the highest measured failing throughput reported by the adaptive search and the pass point is its paired successful bound. The interval between them is an experimentally localized transition band, not a guaranteed cutoff. “Pass” follows the original majority rule (at least 3/5 completed workflows); the DIKSHA supplemental one-run outcomes are not treated as threshold evidence.

## Tested profile ladder (best to worst)

| Profile | Download throughput (Mbps) | Upload throughput (Mbps) |
|---|---:|---:|
| P50 | 31.995752 | 7.113619 |
| P25 | 8.669390 | 0.614737 |
| P20 | 5.737913 | 0.246500 |
| P15 (P15 was not included in the tested coarse ladder) | 3.523161 | 0.096321 |
| P10 | 1.881413 | 0.083146 |
| P5 | 0.725219 | 0.076293 |
| P1 | 0.172815 | 0.023676 |

## Experimental conditions and limitations

- Throughput was profiled one direction at a time; the opposite direction remained at P50.
- Added RTT was 0 ms (live/native RTT remained); download loss was fixed at 0.760459%; upload loss was 0%.
- The coarse search was P50, P25, P20, P10, P5, P1; P15 exists in the source profile table but was not tested.
- Most portal profile decisions used five runs and a 3/5 majority rule. Layer-2 results are three refinement profiles, also five runs each.
- Some outcomes are non-monotonic near the boundary, reflecting run-to-run variability. Treat ranges as observed transition bands, not deterministic service guarantees.
- DIKSHA download P20/P25/P50 were successful (4/5, 5/5, 5/5); DIKSHA lower-profile and upload failures were dominated by login/selector failures after headless runs. DIKSHA needs a separately validated authenticated run before claiming a failure threshold.

## End-to-end runtime and workflow-step slowdown

The P50 comparison plot and runtime table report mean completed workflow duration, not page-load-only time. The all-profile table also reports attempts, successes, mean elapsed time per attempt, and cumulative recorded workflow elapsed time. The cumulative total includes timed failed attempts but excludes setup, pauses, and inter-run overhead, so it is not the experiment's wall-clock duration.

The saved study contains **95 portal/direction/profile conditions** and **435 completed workflow attempts** (309 successful, 126 failed). Summing each attempt's recorded workflow elapsed time gives **459.29 minutes (7 h 39 min)** of measured workflow execution. The study ran from 10:46:56 to 20:37:23, or **9 h 50 min wall-clock**; the difference includes setup, scheduling, and inter-run time and is not included in the summed flow time.

Each portal's step-analysis figures use the arithmetic mean of successful samples for each step/profile. Slowdown compares each step with the same portal, direction, and step at P50. A blank/— cell means the step had no successful timing or no comparable P50 baseline; failed steps are never treated as zero seconds. DIKSHA has no successful upload P50 workflow, but timings remain available for steps that did succeed.

### Comparable P50 mean workflow duration

| Portal | Download (s) | Upload (s) |
|---|---:|---:|
| myScheme | 24.75 (n=5) | 17.96 (n=5) |
| Agmarknet | 19.03 (n=5) | 9.50 (n=5) |
| JJM | 31.35 (n=5) | 34.75 (n=5) |
| PMFBY | 48.22 (n=5) | 23.45 (n=5) |
| Janaushadhi | 19.57 (n=5) | 32.35 (n=5) |
| DIKSHA | 13.70 (n=5) | Not available (0 successful workflows) |

These are means of end-to-end workflow durations among successful P50 runs; not just the sum of step action times or page-load time.

### Mean completion time for every portal flow and network profile

The full table contains one row per portal and direction. Each profile cell is the mean end-to-end time in seconds, followed by successful/completed run counts. Failed attempts are not included in the mean; `N/A` means attempts completed but none succeeded, while `—` means the profile was not tested. See [flow_completion_times.md](./flow_completion_times.md), [flow_completion_times.txt](./flow_completion_times.txt), and [flow_completion_times.csv](./flow_completion_times.csv).

## Complementary D1/D2/D3/U1/U2 profile comparison

The following comparisons use the separate saved K-means profile experiments (September 17, 2026), not the adaptive P50/P25/P20/P10/P5/P1 threshold scan (November 6, 2026). They are kept separate so the two profile naming systems and experiment designs are not mixed.

These are observed measurements only. The profile heatmaps show the median duration of each successful step invocation and the end-to-end workflow median in the final column. The workflow plots show both mean and median across conditions. Cell/point `n` values expose the number of successful samples; incomplete workflows do not create timings for steps they never reached.

- `plots/kmeans_profiles/overview/`: cross-portal slowdown, homepage DOMContentLoaded, and mean-step comparisons.
- `plots/kmeans_profiles/workflow_time/`: per-portal mean and median end-to-end workflow times across D1/D2/D3/U1/U2.
- `plots/kmeans_profiles/step_timing/`: per-portal step medians and overall workflow medians for each condition.
- `kmeans_profile_comparison/kmeans_profile_flow_times.md`: mean and median end-to-end duration table with successful/completed run counts.
- `kmeans_profile_comparison/kmeans_profile_runtime_summary.csv`: machine-readable per-portal/profile mean, median, homepage time, mean step time, and slowdown data.

## Figure set and data files

All figures are saved as **300-dpi PNG plus vector PDF** under `plots/`, with larger labels and linear numeric axes. Existing plots are retained and regenerated in the improved style; profile-trend and split-direction plots supplement them.

- `plots/adaptive_threshold/overview/`: success heatmap, P50 runtime comparison, and observed threshold brackets.
- `plots/adaptive_threshold/flow_time/`: mean and median end-to-end workflow time by portal and tested profile.
- `plots/adaptive_threshold/step_timing/combined/`: two-direction, four-panel per-portal step-time/slowdown plots.
- `plots/adaptive_threshold/step_timing/download/` and `upload/`: direction-specific step-time and per-step P50 slowdown heatmaps.
- Matching `.pdf` files are vector versions of every PNG.
- `threshold_ranges.csv`, `profile_observations.csv`, and `tested_network_profiles.csv`: threshold bounds, saved outcomes, and tested network settings.
- `step_profile_averages_and_slowdown.csv`: exact per-profile step means, sample counts, and slowdown ratios.
- `portal_runtime_summary.txt` and `.csv`: flow averages, run counts, and cumulative timed workflow duration by portal/direction.
- `workflow_step_duties.txt` and `.csv`: precise step duties and completion checks for each portal flow.
- `threshold_figure_metadata.json`: provenance, figure inventory, and timing methodology.

Regenerate the plots and step catalogue from the saved study:

```bash
./.venv/bin/python -m scripts.generate_network_threshold_figures
```
