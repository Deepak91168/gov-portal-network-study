# Web-Portal Network Thresholding — Methodology and Evidence

> **In one sentence.** For each government portal and each throughput
> direction we step the shaped network rate down until the portal's
> end-to-end workflow stops completing reliably, then halve the gap (on a log
> scale) between the lowest rate that worked and the highest rate that failed.
> The result is an **observed fail → pass bracket** — an empirical range, not
> an exact physical limit.

## Study at a glance

| | |
|---|---|
| **Total experiment time** | **9 h 50 min 27 s** wall-clock (2026-11-06, 10:46:56 → 20:37:23 IST), sequential, unattended |
| **Workflow runs** | **435** completed (439 requested): **309 succeeded, 126 failed** |
| **Conditions tested** | **95** portal × direction × throughput-profile conditions |
| **Threshold searches** | 6 portals × 2 directions = **12** |
| **Rates per search** | 6 coarse percentile profiles + up to 3 adaptive refinements |
| **Wall-clock per run** | ≈ 1.4 min average (includes setup, teardown, timeouts, verification) |
| **Time inside successful workflows** | ≈ 4.7 h (derived: Σ mean successful-run duration × successes) |
| **Web result** | 8 refined brackets · 2 "below tested range" (Agmarknet) · 2 UI-confounded (DIKSHA) |
| **Mobile (separate, N=1)** | 9 runs in 5 min 44 s; Damini upload passes to P1; 3 searches fail at the P50 reference |

**Whole programme — 6 web workflows + 2 mobile apps**

| Platform | Workflows | Searches | Runs per profile | Runs | Wall-clock | Basis |
|---|---:|---:|---:|---:|---:|---|
| Web portals | 6 | 12 | 5 (DIKSHA ≤3) | 435 | 9 h 50 min 27 s | measured |
| Mobile apps | 2 | 4 | 1 | 9 | 5 min 44 s | measured (exploratory) |
| **Total measured** | **8** | **16** | | **444** | **≈ 9 h 56 min** | measured |
| Mobile at web depth (N=5) | 2 | 4 | 5 | ≈ 145 | ≈ 1.5 h | projection ([§11.3](#113-projection-if-mobile-ran-at-web-depth)) |
| **Total at full depth** | **8** | **16** | | **≈ 580** | **≈ 11.4 h** | projection |

Runs per portal (completed / successful): myScheme 90 / 61 · Agmarknet 60 / 55 ·
JJM Citizen Corner 70 / 43 · PMFBY 90 / 68 · Janaushadhi 90 / 68 · DIKSHA 35 / 14.

---

## 1. The method in one picture

![Adaptive threshold search flowchart](figures/methodology_flowchart.png)

*Figure 1 — One portal, one direction. Every diamond is a majority decision
over 5 runs. A search can end in exactly three ways: `reference_failed`,
`below_tested_range`, or a reported bracket.*

**Reading the flowchart in four moves**

1. **Confirm the reference.** The portal must pass at P50 (the best profile); otherwise there is nothing to compare against.
2. **Scan down.** Test P25 → P20 → P10 → P5 → P1, five runs each, and **stop at the first failing profile**.
3. **Refine.** Between the failing rate `F` and the last passing rate `P`, test the geometric midpoint `R = √(F × P)` three times, moving `F` or `P` after each result.
4. **Report** the final `F → P` as an observed bracket, with run counts.

## 2. Test setup

![Test setup: controller, headless browser, Mahimahi shaping, live Internet](figures/test_setup_diagram.png)

*Figure 2 — Signal path for one run. The controller picks the profile; a
headless browser (Playwright) runs the portal workflow through a Mahimahi
shell that enforces the profile rate and loss; traffic then reaches the live
portal over the real Internet.*

### 2.1 What is varied — one direction at a time

| Experiment family | Changed | Held at P50 |
|---|---|---|
| `D-THRESH` | Download throughput | Upload throughput |
| `U-THRESH` | Upload throughput | Download throughput |

### 2.2 What is held fixed

| Control | Setting |
|---|---|
| RTT | Native/live network RTT; **no added delay** |
| Download packet loss | **0.760459 %** (the P50 loss probability) |
| Upload packet loss | **Not emulated** (0 %) |
| Shaping | Mahimahi `mm-link` (profile rate) + `mm-loss` (download loss) |
| Browser | Headless Firefox via Playwright (DIKSHA: persistent Chromium profile) |
| Timeout | 120 s homepage timeout; runs are sequential |

So each bracket answers a *conditional* question: "at what download (or
upload) rate does this workflow stop completing reliably, with the other
direction at P50 and the loss/RTT above?" It is **not** a joint
download–upload–loss–delay boundary, and no RTT or loss threshold is
identified.

### 2.3 What is recorded

Per run: success flag, per-step timings, failing step and error text,
Mahimahi event logs. Per profile: successes *k* of 5 → majority decision.
Per search: final `F → P` bracket and a status.

## 3. Workflows tested

A run is a **success only if the portal's whole registered workflow
completes** — each step has a completion check, and the last check ends the
run. Page-open success or elapsed time alone does not count.

| Portal | Steps | What the workflow does | Final completion check |
|---|---:|---|---|
| myScheme | 13 | Open site → start eligibility questionnaire → answer 10 questions → submit → open first recommended scheme | Destination page of the first recommended scheme available |
| Agmarknet | 5 | Open site → clear default state filter → select a state → submit query | Expected CAPTCHA / error-boundary response visible* |
| JJM Citizen Corner | 6 | Open site → select state, district → type village → pick suggestion → Show | Show action completes |
| PMFBY | 10 | Open premium calculator → season, year, scheme, state, district, crop, area → calculate | Farmer premium result visible |
| Janaushadhi | 6 | Open Locate Kendra → select state, district → enter PIN → search | Search completes; page body remains available |
| DIKSHA | 10 | Open site → Login/Register → pick board, medium, class, subject | Content-type selector available |

\* Agmarknet's query path ends at the portal's CAPTCHA/error response, so its
"success" means reaching that expected response, not retrieving market data.

Step-by-step duties and checks per portal:
[`report/web/workflow_step_duties.csv`](../report/web/workflow_step_duties.csv).

## 4. Network profile ladder

Rates are M-Lab-derived percentile throughputs (Mbps). Source:
[`data/m_lab_profile_ladder.csv`](data/m_lab_profile_ladder.csv).

| Profile | Download (Mbps) | Upload (Mbps) | In Layer-1 scan? |
|---|---:|---:|:---:|
| P50 | 31.995752 | 7.113619 | ✅ (reference) |
| P25 | 8.669390 | 0.614737 | ✅ |
| P20 | 5.737913 | 0.246500 | ✅ |
| P15 | 3.523161 | 0.096321 | ❌ reference only |
| P10 | 1.881413 | 0.083146 | ✅ |
| P5 | 0.725219 | 0.076293 | ✅ |
| P1 | 0.172815 | 0.023676 | ✅ |

R1, R2 and R3 are **computed** rates, not percentile labels. P15 is never a
bracket endpoint. The download ladder spans ≈185× (0.173 → 32 Mbps) and the
upload ladder ≈300× (0.0237 → 7.11 Mbps), which is why refinement uses a log
scale.

## 5. Decision rule (pass / fail)

| Successful runs (of 5) | 0 | 1 | 2 | 3 | 4 | 5 |
|---|:---:|:---:|:---:|:---:|:---:|:---:|
| **Profile decision** | Fail | Fail | Fail | Pass | Pass | Pass |

- Majority voting tolerates an occasional unlucky run while still catching
  rates where most runs break.
- It is a classification *convention*, not a confidence interval; 3/5 is
  borderline, not "reliable".
- A profile needs all five valid runs before it is classified; missing runs
  raise an incomplete-profile error rather than being imputed. DIKSHA is the
  exception ([§9](#9-diksha-exception)).

## 6. Step-by-step procedure

Apply separately for each portal and each direction. "N=5" means five runs
*at each tested rate*.

| # | Step | What to do | Record |
|--:|---|---|---|
| 1 | Fix the workflow | Use the portal's registered workflow and completion checks (§3). | Failure reason per run |
| 2 | Pick one direction | Vary download (hold upload at P50) or vary upload (hold download at P50). | `D-THRESH` / `U-THRESH` |
| 3 | Apply fixed controls | Native RTT, 0.760459 % download loss, no upload loss. | Condition row |
| 4 | Test the P50 reference | Run ×5; apply majority rule. If it fails → `reference_failed`, **stop**. | `k/5` at P50 |
| 5 | Scan Layer 1 | After a pass, test P25, P20, P10, P5, P1 in order, ×5 each. **Stop at the first fail.** | Pass/fail per profile |
| 6 | Form the initial bracket | First failure = `F`; profile just above it = `P`. If P1 passes with no failure → `below_tested_range`. | `F`, `P`, or status |
| 7 | Compute R1 | `R1 = √(F × P)`; run ×5; classify. | R1 rate, `k/5` |
| 8 | Move one endpoint | Fail → `F ← R`. Pass → `P ← R`. | Updated bracket |
| 9 | Compute R2, then R3 | Repeat 7–8 on the updated bracket; **at most three refinements**. | R2/R3 results |
| 10 | Report | Final `F` and `P` as *tested* values with labels, `k/5`, controls, any confounding flag. | Ranges table row |

### 6.1 Layer 1 — coarse scan

```text
P50 ─▶ P25 ─▶ P20 ─▶ P10 ─▶ P5 ─▶ P1        best ──────────▶ worst
 ✔      ✔      ✔      ✘                     scan stops at the first ✘
                ▲      ▲
                P      F      ← initial bracket
```

Profiles below the first failure are **not tested** (not "failed"). If P1
passes, no failing rate was observed and **no zero-Mbps failure is invented**.

### 6.2 Layer 2 — geometric refinement

```text
R = √(F × P)        fail → F ← R        pass → P ← R        repeat ≤ 3 times
```

- **Why geometric?** Rates span two to three orders of magnitude; `√(F×P)`
  halves the bracket on a log scale, removing the same *ratio* of uncertainty
  wherever the bracket sits. An arithmetic midpoint wastes tests near the top
  of a low-rate bracket.
- **How tight?** Each step halves `log(P/F)`, so three steps take the ratio to
  its eighth root (e.g. 4.2× → ≈1.2×). Saved final `interval_ratio` values
  are ≈1.15–1.20.
- **R labels follow iteration, not rate.** R2 may sit below R1 if R1 passed;
  that is normal.

### 6.3 Possible search outcomes

| Status | Meaning | Reported as |
|---|---|---|
| `refined` | Failing and passing rates found and narrowed by R1–R3 | Bracket `F → P` with `k/5` |
| `below_tested_range` | Every profile down to P1 passed | "No failure down to *P1* rate" |
| `reference_failed` | P50 itself failed | Failure noted; no bracket |
| `inconclusive_auth_ui_failures` | Failures were login/UI, not network | No network bound ([§9](#9-diksha-exception)) |

### 6.4 Run budget per search

| Case | Runs (N=5) |
|---|---:|
| Minimum (P50 fails) | 5 |
| Maximum (6 coarse + 3 refinements) | 45 |
| Observed web average | ≈ 36 per search |
| Web study planning bound | ≤ 504 workflows (actual: 439 requested, 435 completed) |

## 7. Worked examples

![Bracket narrowing per portal and direction](figures/saved_web_threshold_refinement_funnel.png)

*Figure 3 — Bracket narrowing (log axis). Rows are Layer 1, R1, R2, R3; each
bar is the bracket after that step, red/blue tints are the fail/pass sides and
the gold band is the final bracket. Numbers in markers are successful runs of 5.*

### 7.1 PMFBY download — clean convergence

Layer 1: P5 = 0.725219 passed (5/5); P1 = 0.172815 failed (0/5).

| Step | Calculation | Rate (Mbps) | Success | Decision | Bracket after (F, P) |
|---|---|---:|:---:|:---:|---|
| Initial | Layer 1 | 0.1728 / 0.7252 | 0/5 / 5/5 | fail / pass | (0.1728, 0.7252) |
| R1 | √(0.1728 × 0.7252) | 0.3540 | 1/5 | **Fail** | (0.3540, 0.7252) |
| R2 | √(0.3540 × 0.7252) | 0.5067 | 5/5 | **Pass** | (0.3540, 0.5067) |
| R3 | √(0.3540 × 0.5067) | 0.4235 | 5/5 | **Pass** | (0.3540, 0.4235) |

**Final 0.354 → 0.424 Mbps** (bracket ratio 4.2× → 1.20×).

### 7.2 Janaushadhi upload — R-labels run downward

Layer 1: P5 = 0.076293 passed (5/5); P1 = 0.023676 failed (0/5).

| Step | Rate (Mbps) | Success | Decision | Bracket after (F, P) |
|---|---:|:---:|:---:|---|
| R1 | 0.042501 | 5/5 | Pass | (0.023676, 0.042501) |
| R2 | 0.031721 | 5/5 | Pass | (0.023676, 0.031721) |
| R3 | 0.027405 | 2/5 | **Fail** | (0.027405, 0.031721) |

**Final 0.0274 → 0.0317 Mbps.** R2 and R3 sit *below* R1 because R1 and R2
passed and kept pulling the pass bound down.

### 7.3 JJM Citizen Corner download — non-monotonic outcomes

Layer 1: P20 = 5.737913 passed (5/5); P10 = 1.881413 failed (1/5).

| Step | Rate (Mbps) | Success | Decision | Bracket after (F, P) |
|---|---:|:---:|:---:|---|
| R1 | 3.2856 | 3/5 | Pass | (1.8814, 3.2856) |
| R2 | 2.4863 | 0/5 | **Fail** | (2.4863, 3.2856) |
| R3 | 2.8582 | 3/5 | Pass | (2.4863, 2.8582) |

**Final 2.486 → 2.858 Mbps.** R1 at a *higher* rate barely passed (3/5) while
R2 failed 0/5 — outcomes are noisy near the boundary and bounds follow the
observed decisions.

### 7.4 Agmarknet — no boundary found

Every profile down to P1 passed (4/5 in both directions) → `below_tested_range`;
no refinement, no failing endpoint.

## 8. Results

![Per-portal bounds and R1–R3 outcomes](figures/saved_web_threshold_brackets_final.png)

*Figure 4 — Final bounds per portal. Each R1–R3 line gives rate, outcome and
successful runs of 5; the line and circle at the bottom of each group mark the
final bracket, the pink band the failing side (linear axis).*

### 8.1 Final observed brackets (N=5 portals)

Interval = **highest failing rate → lowest passing rate** (Mbps), successful
runs of five in parentheses.

| Portal | Direction | Failing endpoint | Passing endpoint | Status |
|---|---|---|---|---|
| myScheme | Download | 0.3540 — R1 (1/5) | 0.4235 — R3 (5/5) | refined |
| myScheme | Upload | 0.04250 — R1 (1/5) | 0.04919 — R3 (3/5) | refined |
| Agmarknet | Download | — | 0.1728 — P1 (4/5) | below tested range |
| Agmarknet | Upload | — | 0.02368 — P1 (4/5) | below tested range |
| JJM Citizen Corner | Download | 2.486 — R2 (0/5) | 2.858 — R3 (3/5) | refined |
| JJM Citizen Corner | Upload | 0.1640 — R3 (1/5) | 0.1879 — R2 (3/5) | refined |
| PMFBY | Download | 0.3540 — R1 (1/5) | 0.4235 — R3 (5/5) | refined |
| PMFBY | Upload | 0.02741 — R3 (2/5) | 0.03172 — R2 (3/5) | refined |
| Janaushadhi | Download | 0.3540 — R1 (2/5) | 0.4235 — R3 (4/5) | refined |
| Janaushadhi | Upload | 0.02741 — R3 (2/5) | 0.03172 — R2 (5/5) | refined |

![Layer-1 scan and final brackets for all portals](figures/saved_web_threshold_overview.png)

*Figure 5 — Full coarse scan for all six portals with the final brackets
(Layer 1 only; R1–R3 are in Figures 3–4).*

### 8.2 Observations (and their limits)

- **Most demanding:** JJM Citizen Corner needs ≈2.5–2.9 Mbps download and
  ≈0.16–0.19 Mbps upload; the others tolerate far less.
- **Most tolerant:** Agmarknet completed even at P1 in both directions
  (remember its workflow ends at the CAPTCHA response, §3).
- **Identical-looking brackets** for myScheme, PMFBY and Janaushadhi download
  (0.354 → 0.424) arise because they shared the *same initial Layer-1
  bracket* and formula, so they tested identical rates. This does **not** show
  equal true thresholds — success counts differ (R1: 1/5, 1/5, 2/5).
- **Upload brackets sit 1–2 orders of magnitude below download brackets**,
  partly because the upload ladder rates are far smaller.

## 9. DIKSHA exception

| Setting | DIKSHA | Other portals |
|---|---|---|
| Runs per profile | up to 3 | 5 |
| Stop rule | after 2 consecutive passes or 2 consecutive failures; else majority of 3 | majority of 5 |

Supplemental one-run checks were later added for unmeasured coarse profiles.
Many DIKSHA failures came from **login / board-selector / app-readiness**
problems rather than the network. Therefore:

- DIKSHA is **not an N=5 result**; one-run checks are weaker than a five-run majority.
- Its failures are **UI-confounded**: no clean network-only boundary
  (`inconclusive_auth_ui_failures`). The only clean datum is download
  P20 = 5.737913 Mbps passing (4/5).
- Values reported from another computer are separate, user-supplied evidence,
  not outputs of this study.

DIKSHA is excluded from the table in §8.1.

## 10. Reporting a bracket, and limitations

**How to report.** Read a range as `highest failing rate → lowest passing
rate`. The endpoints are *tested* values; rates between them were generally
not tested. Say "*observed empirical bracket*", not "the threshold is X Mbps";
always give `k/5` counts. For `below_tested_range`, write "no failure down to
0.173 Mbps (download) / 0.0237 Mbps (upload)" — a `0` on a slide is only a
placeholder for that status. Suggested wording: *"myScheme download completed
5/5 at 0.424 Mbps and 1/5 at 0.354 Mbps, so its reliability boundary lies
within that bracket (N=5, one direction varied, the other at P50)."*

**Limitations**

1. **Single study, single day** — live portals and upstream networks change.
2. **Binary majority rule** — 3/5 is a convention, not strong reliability.
3. **Non-monotonic outcomes** — noise can violate "pass probability falls with
   rate" (§7.3); bounds follow observed decisions.
4. **One direction at a time** — no joint download–upload effects.
5. **RTT and loss not varied** — native RTT and fixed 0.76 % download loss only.
6. **Coarse ladder** — width limited by Layer-1 spacing and three refinements.
7. **Workflow-specific** — results hold for the registered workflow, not the whole portal.
8. **DIKSHA** is UI-confounded (§9).

## 11. Mobile apps (separate experiment, N=1)

Two mobile apps — **Damini** and **Mausam** — were tested separately, giving
**8 workflows in total (6 web + 2 mobile)**. The mobile study uses the same
adaptive idea on an Android emulator (Pixel 6a) and the same rate ladder, but
**one run per profile** (success = pass). It is **exploratory screening**, not
comparable in precision to web N=5.

Study `mobile-adaptive-threshold__damini-mausam__n001__2026-11-25_01-19-07`:
completed in **5 min 44 s**, 9 runs, verification 48/48. Traffic path:
emulator all-TCP proxy → Mahimahi → live network; app data not cleared between runs.

### 11.1 Workflows and measured outcomes

| App | Steps | Workflow |
|---|---:|---|
| Damini | 3 | open application → wait for homepage → wait for Lightning status |
| Mausam | 7 | open application → homepage → location → temperature → open menu → open Lightning → wait for Lightning view |

| App | Direction | Profiles run | Result | Status |
|---|---|---|---|---|
| Damini | Download | P50 | **Fail** — app closed while waiting for UI readiness | `reference_failed` |
| Damini | Upload | P50 → P1 (6) | **Pass at all six** (4.6–5.4 s/run) | `below_tested_range` (to 0.0237 Mbps) |
| Mausam | Download | P50 | **Fail** — Lightning view did not load (≈128 s timeout) | `reference_failed` |
| Mausam | Upload | P50 | **Fail** — Lightning menu element not found (≈127 s) | `reference_failed` |

Damini upload times were flat (5.21 s at P50; 4.56–5.42 s elsewhere; slowdown
0.88×–1.04×): no measurable throughput sensitivity for that three-step flow
down to 0.0237 Mbps.

### 11.2 Reading these honestly

- A **reference failure** means failure at the *best* profile, so no bracket
  exists. The recorded errors are app-readiness / UI-automation errors, so the
  cause is **not established as network-related**.
- Profiles after an adaptive stop are **not tested**, not failed.
- N=1 gives only 0 % or 100 %; it carries no confidence.

Data: [`data/mobile_study_summary_separate_scope.csv`](data/mobile_study_summary_separate_scope.csv)
and `report/mobile/` (figures, tables, manifest).

### 11.3 Projection if mobile ran at web depth

*A planning estimate, not a result.* At web depth (N=5, ≤9 profiles) the four
mobile searches need at most 4 × 9 × 5 = **180 runs**; at the web average of
≈36 runs per search that is ≈ **145 runs**. At the mobile study's measured
≈38 s per run (344 s / 9, including two ≈2-minute readiness timeouts) this is
≈ **1.5 h**, giving ≈ 580 runs and ≈ 11.4 h for the whole programme. No mobile
thresholds are extrapolated: three of four searches have no passing reference.

## 12. Reproducing and file index

```bash
python -m scripts.run_adaptive_threshold_experiment --all-portals \
    --direction download --direction upload --runs 5 --refinement-steps 3
python -m scripts.run_adaptive_threshold_experiment --resume <study_dir>   # resume

python scripts/generate_methodology_diagrams.py        # Figures 1, 2
python scripts/generate_saved_web_bracket_figure.py    # Figures 3, 5
python scripts/generate_saved_web_bracket_final.py     # Figure 4
```

| File | Content |
|---|---|
| [`data/m_lab_profile_ladder.csv`](data/m_lab_profile_ladder.csv) | Exact profile rates supplied to the runner |
| [`data/saved_web_study_manifest.json`](data/saved_web_study_manifest.json) | Design, policies, controls, totals |
| [`data/saved_web_profile_observations.csv`](data/saved_web_profile_observations.csv) | Per portal/direction/profile run counts and outcomes |
| [`data/saved_web_threshold_ranges.csv`](data/saved_web_threshold_ranges.csv) | Final endpoints and statuses |
| [`data/mobile_study_summary_separate_scope.csv`](data/mobile_study_summary_separate_scope.csv) | Mobile per-run summary |
| [`figures/methodology_flowchart.png`](figures/methodology_flowchart.png) | Figure 1 |
| [`figures/test_setup_diagram.png`](figures/test_setup_diagram.png) | Figure 2 |
| [`figures/saved_web_threshold_refinement_funnel.png`](figures/saved_web_threshold_refinement_funnel.png) | Figure 3 |
| [`figures/saved_web_threshold_brackets_final.png`](figures/saved_web_threshold_brackets_final.png) | Figure 4 |
| [`figures/saved_web_threshold_overview.png`](figures/saved_web_threshold_overview.png) | Figure 5 |
| [`figures/saved_web_threshold_brackets.png`](figures/saved_web_threshold_brackets.png) | Original bracket plot (kept as-is) |

PDF copies sit beside every PNG. Originals of the study outputs remain in
`ntw_thr/` and `results_threshold_profiles/`.
