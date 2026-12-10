# Government Portal Network Study

Part of the [Deepak Singh’s ICTD 2026 submissions](https://github.com/Deepak91168/IITD-ICTD-2026), which contains the final report, presentations, and M-Lab analysis notebooks. This repository maintains the experiment implementation separately.

Browser-based performance experiments for government web portals under different
network conditions. The implementation automates multiple portal workflows with
Playwright, including [myScheme](https://www.myscheme.gov.in/) scheme discovery
and JJM Citizen Corner village lookup, and records workflow timings.

The repository also contains a separate Android runner for the Damini and
Mausam applications. It uses uiautomator2 for UI readiness and routes the
emulator's TCP traffic through an inherited host socket whose outbound side is
inside Mahimahi. Merely putting the Python UI controller inside Mahimahi would
not shape an emulator running in the host network namespace.

## Project status

Implemented:

- Firefox automation through Playwright.
- myScheme profile-driven scheme discovery.
- JJM Citizen Corner state/district selection, village autocomplete, and Show.
- Navigation, workflow, and recommended-scheme load timings.
- Request/response and failed-request instrumentation in `framework/metrics.py`.
- YAML-based user profiles and network configuration models.

The baseline `scripts/run_experiment.py` runs against the active network
connection. The separate `scripts/run_controlled_experiment.py` runs the same
workflow under static Mahimahi conditions.

## Requirements

- Python 3.10 or newer
- Firefox and Chromium, installed through Playwright
- Network access to the registered portal domains
- For the `diksha` portal only: a Chromium persistent profile directory
  (default `~/.playwright_profiles/diksha_chromium`) with an already
  logged-in DIKSHA session. Create it once by running
  `playground/diksha.py` headed and logging in manually; the automated
  flow reuses that saved session and does not perform its own login.
  Chromium always opens the "Default" profile inside that directory, so if
  the login was saved under a different named profile (Chrome does this
  when it detects the intended profile is in use), point
  `PORTALS["diksha"].profile_directory` in `framework/portals.py` at that
  profile's folder name instead. On a network that requires an HTTP(S)
  proxy, `framework/browser.py` forwards `HTTPS_PROXY`/`HTTP_PROXY` to
  Chromium automatically (Chromium, unlike Firefox, does not read those
  environment variables on its own).

## Setup

Create and activate a virtual environment:

```bash
python3 -m venv .venv
source .venv/bin/activate
```

Install the Python dependencies and Playwright browser:

```bash
python -m pip install --upgrade pip
python -m pip install -r requirements.txt
python -m playwright install firefox chromium
```

## Run the experiment

From the repository root:

```bash
python -m scripts.run_experiment
```

The default profile is `config/profiles/user1.yaml`. The experiment runs
Firefox in headless mode. Each run uses a fresh Firefox process and isolated
browser context, then closes it before the next run. Progress is written to the
terminal and to the experiment log.

To visually validate a portal workflow without Mahimahi or any emulated
network condition, run one ordinary baseline workflow with `--headed`:

```bash
.venv/bin/python -m scripts.run_experiment \
  --portal agmarknet \
  --runs 1 \
  --headed \
  --results-dir results_visual_validation
```

This uses the active network exactly as the ordinary baseline runner does.
`--headed` applies only to that invocation and does not change the registered
portal's normal browser setting.

## Configuration

Edit `config/profiles/user1.yaml` to change the answers used by the automated
flow. The committed profile contains synthetic example data only; do not store
real credentials, identity details, or other sensitive personal information in
the repository.

```yaml
name: Example User
gender: Female
age: 30
state: Maharashtra
location: Rural
category: General
disability: false
minority: true
student: false
bpl: false
family_income: 250000
parent_income: 300000
```

Network profiles are stored under `config/networks/`. Their schema is defined
by `framework.models.NetworkConfig`.

## Repository layout

```text
config/
    profiles/user1.yaml             Input answers for the myScheme flow
    profiles/agmarknet.yaml         State/district/commodity-group labels
    profiles/jjm_citizen_corner.yaml  State/district values and village autocomplete query
    profiles/pmfby.yaml             Season/year/scheme/state/district/crop select values
    profiles/diksha.yaml            Search term and expected result link
    network_conditions.csv          Six static network conditions
    network_scenarios.csv           Six experiment families and varying factors
    networks/                       Legacy YAML definitions (not used by controlled runner)
framework/
    browser.py                      Shared Firefox launch settings, plus a Chromium
                                     persistent-context path for login-gated portals
    metrics.py                      Existing IIT step/request measurement logic
    portals.py                      Registry: portal URL, flow, profile, browser engine
    mahimahi.py                     CSV validation, runtime format probe, traces, commands
    controlled.py                   Checkpoints, process supervision, hard deadline
    network_quality.py              Existing optional baseline network tests
portals/my_gov_schemes/
    flows/main.py                   13-step workflow and action timeouts
    portal.py                       Portal definition
portals/agmarknet/
    flows/main.py                   State -> District -> Market -> Commodity Group -> fetch
    selectors.py                    Reusable button names and positional locators
    portal.py                       URL and portal identity
portals/jjm_citizen_corner/
    flows/main.py                   State -> District -> village autocomplete -> Show
    selectors.py                    Reusable element ids
    portal.py                       URL and portal identity
portals/pmfby/
    flows/main.py                   Season -> Year -> Scheme -> State -> District -> Crop -> Area
    selectors.py                    Reusable form labels
    portal.py                       URL and portal identity
portals/diksha/
    flows/main.py                   Board/Medium/Class/Subject filters, then textbook search.
                                     Requires the persistent, already-authenticated Chromium
                                     profile configured in framework/portals.py
    selectors.py                    Angular Material trigger/option ids recorded for that profile
    portal.py                       URL and portal identity
scripts/
    run_experiment.py               IIT baseline, shared run function and aggregation
    run_controlled_experiment.py    User-facing controlled experiment entry point
    controlled_worker.py            Internal worker; launched by the controller
    analyze_controlled_experiment.py  Audit aggregates, trace hashes and packet logs
tests/
    test_controlled.py              Automated tests without real Mahimahi
    verify_mahimahi.py              Real local network and Firefox cleanup checks
mobile_apps/
    registry.py                     Android app/package/workflow registry
    common.py                       Step timing and failure recording
    damini/workflow.py              Home and lightning-status readiness workflow
    mausam/workflow.py              Home -> Lightning detail workflow
scripts/run_mobile_controlled_experiment.py  Android Mahimahi experiment runner
scripts/mobile_proxy_worker.py      Host-reachable proxy with shaped outbound sockets
scripts/analyze_mobile_controlled_experiment.py  Completeness and shaping audit
results/
    myscheme/baseline/              Historical and new unshaped IIT experiments
    myscheme/controlled/            Scenario-specific controlled batches
    verification/                  Explicitly saved local validation evidence
```

## Android controlled experiments

Start with the Pixel_6a AVD containing both installed packages. The runner
temporarily starts one controlled emulator for the whole study, applies the
independent download/upload threshold profiles sequentially, and restores an
ordinary emulator afterward if one was running initially. The emulator is
headless by default; pass `--headed` only when visual debugging is required.

One-profile validation:

```bash
.venv/bin/python -m scripts.run_mobile_controlled_experiment \
  --app damini --direction download
```

Time-limited adaptive study for both apps and directions:

```bash
.venv/bin/python -m scripts.run_mobile_controlled_experiment \
  --all-apps
```

For each app and direction, the runner performs one workflow at each coarse
profile in best-to-worst order (`P50`, `P25`, `P20`, `P10`, `P5`, `P1`) and
stops at the first failure. When a passing profile is followed by a failure,
it runs exactly three adaptive geometric midpoints (`R1`, `R2`, `R3`) inside
that interval and writes the final pass/fail bounds. Thus the maximum is 36
workflows for two apps and two directions, and early failure normally reduces
that count. Android permission-controller interruptions are saved separately as
invalid attempts and retried once; they do not count as network failures or
trigger refinement.

Audit and print a compact timing/success table:

```bash
.venv/bin/python -m scripts.analyze_mobile_controlled_experiment \
  results_mobile_threshold_profiles/mobile-adaptive-threshold__damini-mausam__n001__<timestamp>
```

Each study contains `consolidated_summary.csv`, `consolidated_summary.json`, a
root `experiment.log`, per-profile network configuration/traces/packet logs,
and per-run `measurement.json`. Failures additionally save `failure.png`,
`hierarchy.xml`, and `logcat.txt`. Application data and caches are deliberately
preserved between runs; this study measures repeated real-use launches rather
than clean-install performance. Mahimahi event counts cover all emulator TCP
traffic during the workflow window, while workflow success and timing remain
specific to the selected application.

On successful completion the runner automatically creates `analysis/` with
`study_summary.json`, `study_summary.csv`, `step_summary.csv`, normalized
threshold bounds, and PNG figures for workflow time, slowdown versus P50,
adaptive pass/fail outcomes, and step timings. The analysis command above can
be used to audit and regenerate these files later.

## Troubleshooting

If Firefox is missing, run:

```bash
python -m playwright install firefox
```

If the initial myScheme action appears unresponsive under a throttled network,
the flow waits for the next workflow control rather than using a fixed sleep.
This makes synchronization event-driven while still allowing the page's
client-side application to finish initializing.

## Responsible use

Run experiments only against sites you are authorized to test. Keep request
rates reasonable and avoid submitting sensitive personal information.

## How to run a baseline experiment

1. From the repository root, create and activate the virtual environment:

   ```bash
   python3 -m venv .venv
   source .venv/bin/activate
   ```

2. Install dependencies and the Firefox browser:

   ```bash
   python -m pip install -r requirements.txt
   python -m playwright install firefox chromium
   ```

   Network-quality measurements use the official M-Lab `ndt7-client` and
   Ookla Speedtest CLI when they are installed. TRAI MySpeed has no supported
   official CLI for this runner and is recorded as unavailable rather than
   fabricated. The experiment continues if a provider cannot connect.

3. Configure the number of baseline runs. The default is 10:

   ```bash
   export NUM_RUNS=10
   ```

4. Select a portal and run the experiment:

   ```bash
   python -m scripts.run_experiment --portal myscheme --runs 10
   ```

   The other registered portals work the same way:

   ```bash
   python -m scripts.run_experiment --portal agmarknet --runs 10
   python -m scripts.run_experiment --portal jjm_citizen_corner --runs 10
   python -m scripts.run_experiment --portal pmfby --runs 10
   python -m scripts.run_experiment --portal diksha --runs 10
   ```

Network-quality checks are controlled by `RUN_NETWORK_QUALITY_TESTS` in
`scripts/run_experiment.py`. They are currently disabled by default; set the
value to `True` to run them once before the workflow repetitions.

Between consecutive workflow runs, the runner waits for a random 2-10 seconds
to avoid immediate repeated requests. This delay is logged and stored as
`inter_run_delay_ms` for reference, but is excluded from workflow and step
timings. The final run has no following delay and stores this field as `null`.

The results are written to:

```text
results/<portal>/baseline/<experiment_id>/baseline_measurements.json
results/<portal>/baseline/<experiment_id>/baseline_summary.json
results/<portal>/baseline/<experiment_id>/network_quality.json
results/<portal>/baseline/<experiment_id>/experiment.log
```

`baseline_measurements.json` contains all runs and their workflow steps.
`baseline_summary.json` contains aggregate timing statistics across successful
runs, and `network_quality.json` records the separate network-context tests.
Failed runs remain recorded with their failure step and error. The experiment
directory contains one combined result set for all requested runs.

### Adding a portal workflow

Each portal is isolated under `portals/<portal>/` and registered once in
`framework/portals.py`. A flow must accept `(page, profile, measurements)` and
record every application action through `measurements.measure_step`. Put input
values in a portal-specific YAML file under `config/profiles/`.

Five portals are registered today, all headless by default:

- `myscheme` — scheme-discovery questionnaire (Firefox).
- `agmarknet` — State → District → Market → Commodity Group filters, then
  fetch commodity prices (Firefox). The filter widgets are custom checkbox
  dropdowns rather than native `<select>` elements, so
  `portals/agmarknet/flows/main.py` drives them positionally instead of by
  profile value; `config/profiles/agmarknet.yaml` documents what the
  selected position currently corresponds to.
- `jjm_citizen_corner` — State → District selects plus a village autocomplete
  lookup, then Show (Firefox).
- `pmfby` — the premium-calculator form: Season → Year → Scheme → State →
  District → Crop → Area, all native `<select>`/input controls driven
  directly by `config/profiles/pmfby.yaml` (Firefox).
- `diksha` — Board/Medium/Class/Subject/content-type filters followed by a
  textbook search. This portal requires an authenticated session, so it runs
  on **Chromium** through a persistent context
  (`framework.browser.create_persistent_context`) pointed at the profile
  directory configured in `framework/portals.py`
  (`~/.playwright_profiles/diksha_chromium` by default). The board/medium/
  class/subject selections are Angular Material components recorded against
  that profile; only the search term and expected result link are
  parametrized through `config/profiles/diksha.yaml`.

To add another portal, follow the same shape: a `Portal(url, flow, profile)`
entry in `framework/portals.py` (add `engine="chromium"` and
`persistent_profile=...` only if the portal needs a saved login the way
`diksha` does), a `portals/<portal>/` package with `portal.py`,
`flows/main.py`, and an optional `selectors.py`, and an input YAML under
`config/profiles/`. The controlled runner, CSVs, supervision, and output
handling work for every registered portal without further changes.

## Static controlled experiments (Mahimahi)

Run from the repository root with the same virtual environment as the baseline.
Linux must have working `mm-link`, `mm-delay`, and `mm-loss` in PATH, installed
setuid root, and IPv4 forwarding enabled. Run the Python controller as your
normal user, not with `sudo`. Mahimahi cannot run inside a sandbox that prevents
its required privileges or network namespaces. The controller performs a real
namespace preflight for each scenario and aborts if setup fails; it never falls
back to an unshaped run.

```bash
# Inspect all unique configurations and their aliases without launching anything.
python -m scripts.run_controlled_experiment --list

# Verify namespace/command setup only (no portal traffic).
python -m scripts.run_controlled_experiment --scenario average-DU-ALL --preflight

# Run five independent repetitions, saved together with aggregate statistics.
python -m scripts.run_controlled_experiment --portal myscheme --scenario average-DU-ALL --runs 5

# Run 100 repetitions for one selected scenario.
python -m scripts.run_controlled_experiment --scenario poor-D-ALL --runs 100

# Run the full matrix; --runs applies independently to EACH unique scenario.
python -m scripts.run_controlled_experiment --all --runs 100

# Run selected families across all six conditions.
python -m scripts.run_controlled_experiment --family D-ALL --family U-ALL --family DU-ALL --runs 10
```

`--scenario` and `--family` can each be repeated. `--profile path.yaml` selects
another user profile.
`--runs N` is the maximum number of valid repetitions **per unique network configuration**.
If omitted, it uses `NUM_RUNS` from the environment or defaults to 10, like IIT.
For example, `--all --runs 5` means 32 × 5 = 160 workflows in one named batch,
grouped into six condition directories.
When `N > 30`, a scenario stops after 30 valid runs if none completes successfully.
The summaries retain requested and executed counts, the early-stopping reason, and
the approximate one-sided 95% upper success-rate bound of 10%. A scenario with any
success in its first 30 valid runs continues to the requested N.
The first single-run smoke test was only a connectivity check, not an estimate
of typical performance. Each N-run batch stores all individual runs plus mean,
median, sample standard deviation, minimum, maximum, success/failure counts,
and per-step aggregates using the same aggregation code as the IIT baseline.
Workflow timing statistics include successful workflows only; failed runs remain
in the measurements and success-rate denominator. Per-step statistics include
successful steps even when a later step in their workflow failed.

Each repetition starts a fresh Mahimahi namespace, Firefox process, and browser
context. The same random 2–10 second inter-run wait is used as in the IIT runner.
There are no automatic retries of observed workflow failures. Existing workflow
retries remain in place. Infrastructure failures are recorded as invalid attempts,
do not consume N or count as portal failures, and stop the resumable batch. When a
controlled browser reports `NS_ERROR_CONNECTION_REFUSED`, the controller probes the
same portal outside Mahimahi. If that unshaped path is also unavailable, the attempt
is classified as an upstream infrastructure failure and the batch stops immediately.

### Conditions and scenario families

`config/network_conditions.csv` contains the six supplied percentile profiles.
`config/network_scenarios.csv` specifies which factors vary. Both input CSVs and
the user profile are copied into each experiment directory for reproducibility.
Factors omitted from a family are held at the Average profile values, including
the other direction's throughput and 0.6% download loss. These are experiments
relative to the shaped Average reference, not relative to an unlimited link.

| Network condition | Profile definition | Download (Mbps) | Upload (Mbps) | Download RTT (ms) | Upload RTT (ms) | DU-ALL RTT (ms) | Download loss (%) |
| --- | --- | ---: | ---: | ---: | ---: | ---: | ---: |
| Extreme | P1 throughput, P99 RTT/loss; most constrained | 0.03 | 0.01 | 301 | 302 | 302 | 33.3 |
| Very poor | P5 throughput, P95 RTT/loss | 0.54 | 0.07 | 105 | 132 | 132 | 19.0 |
| Poor | P10 throughput, P90 RTT/loss | 1.55 | 0.08 | 65 | 84 | 84 | 13.8 |
| Degraded | P15 throughput, P85 RTT/loss | 3.04 | 0.10 | 54 | 69 | 69 | 11.2 |
| Moderately degraded | P25 throughput, P75 RTT/loss | 7.95 | 0.52 | 41 | 54 | 54 | 7.5 |
| Average | P50 throughput, P50 RTT/loss; median reference | 30.25 | 6.04 | 24 | 34 | 34 | 0.6 |

For the final DU-ALL study, both throughput limits, the DU-ALL RTT, and download
loss in each row are applied simultaneously and remain static for the complete
workflow. DU-ALL uses `max(download RTT, upload RTT)` because Mahimahi applies
one delay value to both directions. By default this value is added delay; when
`--base-rtt-ms` is supplied, the runner subtracts that measured base RTT to
approximate the listed target RTT. Upload loss was unavailable, so no upload
loss is emulated; this must not be interpreted as a measured 0% upload loss.

| Family | Factors taken from the selected condition |
| --- | --- |
| D-TR | Download throughput and download RTT |
| D-RL | Download RTT and download loss |
| D-TL | Download throughput and download loss; RTT stays at Average download RTT |
| D-ALL | Download throughput, download RTT, download loss |
| U-ALL | Upload throughput and upload RTT |
| DU-ALL | Both throughputs, max(download RTT, upload RTT), download loss |

Average aliases share two configurations: 24 ms RTT for download families and
34 ms for upload/combined families. Thus
36 family/profile labels produce **32 unique controlled configurations**.
The IIT baseline is separate. Equivalent aliases run only once per invocation.

### Command reference

Activate `.venv` before these commands, or replace `python` with `.venv/bin/python`.

| Task | Command |
| --- | --- |
| myScheme IIT baseline, N=10 | `python -m scripts.run_experiment --portal myscheme --runs 10` |
| AGMARKNET IIT baseline, N=10 | `python -m scripts.run_experiment --portal agmarknet --runs 10` |
| JJM Citizen Corner IIT baseline, N=10 | `python -m scripts.run_experiment --portal jjm_citizen_corner --runs 10` |
| PMFBY IIT baseline, N=10 | `python -m scripts.run_experiment --portal pmfby --runs 10` |
| DIKSHA IIT baseline, N=10 | `python -m scripts.run_experiment --portal diksha --runs 10` |
| Controlled Average, N=5 | `python -m scripts.run_controlled_experiment --scenario average-DU-ALL --runs 5` |
| Two families, N=5 each | `python -m scripts.run_controlled_experiment --scenario poor-D-TR --scenario poor-D-ALL --runs 5` |
| Full myScheme matrix, N=10 each | `python -m scripts.run_controlled_experiment --all --runs 10` |
| D-ALL, U-ALL, DU-ALL, N=10 each | `python -m scripts.run_controlled_experiment --family D-ALL --family U-ALL --family DU-ALL --runs 10` |
| Final DU-ALL study, N=10 each | `python -m scripts.run_controlled_experiment --portal myscheme --family DU-ALL --runs 10` |
| AGMARKNET DU-ALL study, N=10 each | `python -m scripts.run_controlled_experiment --portal agmarknet --family DU-ALL --runs 10` |
| Check setup for all configurations without portal traffic | `python -m scripts.run_controlled_experiment --all --preflight` |
| List configurations | `python -m scripts.run_controlled_experiment --list` |
| Show all options | `python -m scripts.run_controlled_experiment --help` |
| Unit tests | `python -m unittest discover -s tests -v` |
| Repeated real Mahimahi validation | `python -m tests.verify_mahimahi --repetitions 5 --output-dir results/verification/my_check` |
| Audit a saved batch | `python -m scripts.analyze_controlled_experiment "$experiment_dir"` |
| Compare baseline with a controlled batch | `python -m scripts.analyze_portal_study --baseline "$baseline_dir" --controlled "$experiment_dir"` |
| Resume an interrupted batch | `python -m scripts.run_controlled_experiment --resume "$experiment_dir"` |

Optional controlled-run inputs: `--portal NAME`, `--profile path.yaml`,
`--conditions path.csv`, `--families path.csv`, `--results-dir path`, and
`--base-rtt-ms VALUE`. `--results-dir` changes the root; the controller still
creates `<portal>/controlled/<batch_id>/` underneath it.
Run `controlled_worker.py` only through the controller. It intentionally rejects
execution outside a Mahimahi namespace.

### Cross-condition study analysis

`scripts.analyze_portal_study` reads one completed baseline and one completed
controlled batch for the same portal. It writes `study_summary.json`,
`study_summary.csv`, and 300-DPI PNG figures under
`<controlled batch>/analysis/`. The analysis first compares controlled Average
with the unshaped IIT baseline, then compares every controlled condition with
Average. Timing summaries use successful workflows only and retain the sample
count, while reliability and failure-location summaries include every run. The
figures include per-step views plus overall workflow timing, slowdown,
per-run request activity, failures, and request duration.

### Meaning of the network settings

The generated repeating traces have constant capacity, spaced uniformly at
integer millisecond resolution. Before generating them, the controller launches
a short local `mm-link` probe and reads the actual bytes per delivery opportunity
from its packet log. This installed build uses **1504 bytes**, while other builds
use 1500. The detected size, probe events, binary SHA-256, trace repeat period,
and trace SHA-256 are saved. Assuming 1500 on a 1504-byte build would make the
accounted capacity about 0.27% too high; runtime detection prevents that mismatch.
Throughput is a limit in Mahimahi's packet accounting, not
guaranteed application goodput. The low 0.01 Mbps upload setting necessarily
has widely spaced delivery opportunities (roughly one every 1.2 seconds).

RTT defaults to **added RTT**, because Mahimahi adds latency to a live path.
For example, CSV RTT 34 ms means `mm-delay 17`, on top of the existing RTT.
If you have a measured unshaped RTT reference, supply `--base-rtt-ms VALUE`.
The applied one-way delay is `ceil(max(0, CSV_RTT - VALUE) / 2)` milliseconds.
This is an approximation relative to that reference, not a guarantee of total
RTT across changing live/CDN paths. Targets below the reference cannot be
achieved; this is recorded. Odd RTTs round upward by at most 1 ms. All requested,
reference, and applied delay values are saved explicitly.

The composition is delay → download loss → bidirectional capacity link → worker.
Both queues explicitly use Mahimahi's infinite queue, so buffer overflow does
not introduce another configured loss source. Queueing can increase observed
RTT under load. Loss probability stays fixed throughout a run; individual drops
are random. The loss layer is outside the capacity link, so surviving download
packets consume link capacity. Raw `mm-link` logs show capacity opportunities
and transmitted packets; they are not a direct measurement of `mm-loss` drops.
Proxy environment variables and Mahimahi's passthrough flag are removed from
the worker environment to avoid accidentally bypassing the intended setup.

These semantics follow the [Mahimahi manual](https://manpages.debian.org/testing/mahimahi/mm-delay.1.en.html)
and [mm-link trace format](https://manpages.debian.org/testing/mahimahi/mm-link.1.en.html).

### Timing and saved results

The shared `run_once` function uses the same browser and flow behavior for IIT
and controlled runs. Homepage navigation allows 240 seconds for `DOMContentLoaded`
and then verifies the visible start button. Before clicking, a non-failing load
grace waits for up to 10 seconds; optional resources cannot fail the step. The
discovery transition permits at most three conditional clicks within one
30-second deadline and stops as soon as the gender question appears.
The flow and `framework/network_quality.py` are unchanged by this addition.
Navigation timing and LCP are optional measurements. If their JavaScript context
changes during navigation, the step keeps its real action result, those fields
are `null`, and `measurement_warnings` records the problem. Optional measurement
collection therefore cannot turn a successful portal action into a failed run.
Discovery diagnostics record load-grace status, click attempts, transition time,
final element visibility, and JavaScript page errors for each step.

Controlled runs add a 600-second wall-clock deadline from just before Firefox
launch until workflow completion. Setup has a separate 60-second guard, and
browser teardown has a separate 10-second guard. These are infrastructure guards,
not extra time for the workflow. Termination allows up to two seconds for graceful
cleanup before killing remaining processes in the run's private session. The
supervisor checks deadlines every 50 ms; OS scheduling can add slight overshoot.
The baseline has no new deadline. The 600-second cap is a study policy, not a
published user-abandonment model.

```text
results/<portal>/controlled/<portal>__<scope>__nNNN__<timestamp>/
    batch_manifest.json
    overall_summary.json
    overall_summary.csv
    experiment.log
    verification_report.json             # created by the audit command
    inputs/
        network_conditions.csv
        network_scenarios.csv
        profile.yaml
    conditions/
        01_average/
            condition_summary.json
            condition_summary.csv
            DU-ALL/                       # selected family; others use their own names
                scenario.json
                measurements.json
                summary.json
                network.json
                experiment.log
                verification_report.json
                traces/{uplink,downlink}.trace
                runs/
                    preflight/{job,command,checkpoint}.json
                    run_001/{job,command,checkpoint}.json
                    run_001/process.log
                    run_001/link.{uplink,downlink}.log
        02_moderately-degraded/
        03_degraded/
        04_poor/
        05_very-poor/
        06_extreme/
```

New batches execute conditions from least to most constrained: **Average →
Moderately degraded → Degraded → Poor → Very poor → Extreme**. The numeric
directory prefixes follow that execution order. Historical and already-running
batches retain their original directory order and remain resumable.

The measurement/summary fields follow the baseline format with additional network
and supervision metadata. `network.json` describes configured emulation
and preflight evidence; it does not run the old speed-test code or claim that the
configured values were measured against the portal. Each run is checkpointed
before/after steps; aggregate JSON files are replaced atomically after each run.
Checkpoint writes add a small amount of workflow overhead. On a hard timeout,
completed steps and the interrupted step are retained, with `metrics_incomplete`
marking partial measurements. Request counts for the interrupted step are not
available; its zero counts are placeholders and must not be treated as measured
zeros. Workflow totals then reflect the last saved checkpoint.

The terminal and scenario `experiment.log` show compact live run/step progress,
including elapsed time, the failure step, a one-line error, and the corresponding
run-log path. Complete worker and Playwright diagnostics remain in
`runs/<run_id>/process.log`; the long worker output is not duplicated into the
terminal or scenario log. The full Mahimahi invocation remains in each run's
`command.json`. Failed attempts, setup errors, and interrupted experiments retain
their files. Historical baseline directories are never overwritten. Full packet
logs can consume substantial disk space in long batches.

To inspect a batch, set its exact directory once (replace the example path):

```bash
experiment_dir='results/myscheme/controlled/myscheme__all-conditions__n010__<timestamp>'
cat "$experiment_dir/overall_summary.csv"             # one comparison row per scenario
cat "$experiment_dir/conditions/01_average/condition_summary.json"
cat "$experiment_dir/conditions/01_average/DU-ALL/summary.json"
cat "$experiment_dir/conditions/01_average/DU-ALL/measurements.json"
tail -f "$experiment_dir/experiment.log"              # batch progress
tail -f "$experiment_dir/conditions/01_average/DU-ALL/runs/run_001/process.log"
python -m scripts.analyze_controlled_experiment "$experiment_dir"
```

The audit writes `verification_report.json`, independently recalculates aggregate
statistics, verifies trace hashes, checks actual delivery budgets in each packet
log, confirms bidirectional traffic and namespace evidence, and identifies
missing runs or cleanup errors. Exit code 0 means these consistency checks passed;
read `warnings` too. The log's capacity is not browser goodput, and packet budget
logs alone do not measure loss probability or end-to-end RTT.

At Average, identical profiles share a reference directory when several aliases
are requested together. When only one family is selected, its requested identity
and directory are retained; for example, `--family DU-ALL` writes Average under
`01_average/DU-ALL/`. `aliases` and `requested_aliases` in the manifest still
record equivalent labels without rerunning identical configurations.

The existing final scheme click changes the URL using client-side navigation.
Because that does not create a new browser navigation entry, its TTFB/DCL/load/LCP
fields are saved as `null` with a `navigation_metrics_not_applicable` warning.
This prevents the homepage values from being reported again as destination-page
metrics. The current IIT success checks and step timings are retained, and final
measured/open page URLs are recorded in `browser_state` for diagnosis.

### Adding a portal and verifying the runner

Implement a flow with signature `(page, profile, measurements)` using
`measurements.measure_step(...)`, then add one `Portal(url, flow, profile)` entry
to `framework/portals.py`. The controlled runner, CSVs, supervision, and output
handling work for every registered portal. No step count or portal selectors are
embedded in the network layer. The existing baseline entry point remains myScheme.

```bash
python -m unittest discover -s tests -v
# Opt-in real Mahimahi checks against temporary local TCP/UDP servers:
python -m tests.verify_mahimahi --repetitions 5 --output-dir results/verification/my_check
```

The output directory must be new. If omitted, it uses
`/tmp/gov-mahimahi-verification-*`. This test measures asymmetric TCP delivery,
compares UDP RTT against a no-added-delay reference, checks a configured 20%
downlink loss over 400 probes per repetition, and forces cleanup after a real
Firefox launch. It uses a one-second test deadline to exercise the same supervisor;
production workflows retain their 600-second deadline. It does not access external
portals. Each repetition and the aggregate are saved in `verification.json`.

A five-run live batch separately verifies portal operation and aggregate output.
Five repetitions provide operational evidence; they do not establish statistical
convergence or guarantee that every portal will succeed under every condition.

## K-means network-profile experiments

The K-means study is independent of the percentile study above. Its inputs are
`config/kmeans_network_profiles.csv` and `config/kmeans_profile_scenario.csv`;
the existing percentile CSVs and historical `results/` directories are not
changed. All five profiles apply download throughput, upload throughput, RTT,
and downlink loss together as one static condition for the complete workflow.
Because the download and upload M-Lab datasets were clustered separately, these
rows are constructed controlled profiles rather than jointly observed
bidirectional connections. The exact pairings below are preserved as supplied.

| ID | Profile | Download (Mbps) | Upload (Mbps) | Target RTT (ms) | Downlink loss (%) |
| --- | --- | ---: | ---: | ---: | ---: |
| D1 | Higher-performing download | 88.81 | 0.82 | 14.28 | 0.39 |
| D2 | Throughput-constrained download | 6.96 | 0.82 | 40.25 | 0.15 |
| D3 | Loss-affected download | 19.96 | 0.82 | 31.29 | 15.85 |
| U1 | Higher-performing upload | 88.81 | 30.35 | 23.80 | 5.00* |
| U2 | Throughput-constrained upload | 88.81 | 0.82 | 44.56 | 5.00* |

`*` M-Lab did not supply upload loss. The supplied 5% for U1/U2 is an imposed
**downlink** loss used in the controlled profile; it is not measured upload
loss. Mahimahi receives half of the required added RTT as one-way `mm-delay`.
Pass a measured `--base-rtt-ms` if the table values should be treated as target
end-to-end RTTs relative to the active connection. Without it, the listed RTT
is added on top of the live path, exactly as in the percentile runner.

Use the dedicated command from the repository root:

```bash
# Inspect values without starting Mahimahi.
.venv/bin/python -m scripts.run_kmeans_experiment --list

# Validate all five namespaces and generated profiles without portal traffic.
.venv/bin/python -m scripts.run_kmeans_experiment --portal myscheme --preflight

# Run every K-means profile N times.
.venv/bin/python -m scripts.run_kmeans_experiment --portal myscheme --runs 10
```

The same command works for every registered portal by changing `--portal`.
An incomplete batch can be continued with
`--resume results_kmean_profiles/<portal>/controlled/<batch_id>`.

Each invocation creates one isolated batch:

```text
results_kmean_profiles/<portal>/controlled/<portal>__kmeans-profiles__nNNN__<timestamp>/
    batch_manifest.json
    overall_summary.{json,csv}
    experiment.log
    inputs/{network_conditions.csv,network_scenarios.csv,profile.yaml}
    conditions/
        01_d1/KMEANS/{scenario.json,network.json,measurements.json,summary.json,...}
        02_d2/KMEANS/
        03_d3/KMEANS/
        04_u1/KMEANS/
        05_u2/KMEANS/
```

After the batch completes, one command audits its traces and measurements and
then creates JSON/CSV summaries and PNG figures. The five profiles are treated
as peer controlled conditions: IIT is not included, D1 is not a baseline, and
relative-slowdown plots are not generated because no reference is designated:

```bash
.venv/bin/python -m scripts.analyze_kmeans_experiment \
  --controlled results_kmean_profiles/<portal>/controlled/<batch_id>
```

Outputs are stored in `<batch_id>/analysis/`, including
`study_summary.json`, `study_summary.csv`, and `figures/*.png`. The audit is
stored at `<batch_id>/verification_report.json` and the command stops before
plotting if integrity checks fail.

Paper-oriented cross-portal K-means figures are generated from the largest
latest completed batch found for every portal:

```bash
.venv/bin/python -m scripts.generate_research_figures \
  --kmeans-root results_kmean_profiles
```

The output in `results_kmean_profiles/figures_overall/` compares all tested
portals using workflow-time, within-portal penalty, response-curve, completion,
cross-portal distribution, and homepage-share figures. The directory also
contains `cross_portal_summary.csv`, `cross_portal_summary.json`, and source
metadata. Profiles remain peer conditions; the within-portal penalty figure
uses the fastest observed profile only as a descriptive normalization.

To regenerate the existing percentile figures in the same invocation, add:

```bash
--percentile-analysis results/<portal>/controlled/<percentile_batch>/analysis
```

### Run K-means profiles across the six web portals

From this repository’s root, after completing setup:

```bash
source .venv/bin/activate

for p in myscheme agmarknet jjm_citizen_corner pmfby diksha janaushadhi; do
  echo "=== $p $(date) ===" | tee -a kmeans_n5_run.log
  python -m scripts.run_kmeans_experiment --portal $p --runs 5 2>&1 | tee -a kmeans_n5_run.log
done
```

## Adaptive two-layer throughput-threshold study

This study is independent of the historical percentile and K-means studies.
It varies one throughput direction at a time while holding the other direction
at P50 and download packet-drop probability at its P50 value (0.760459%).
RTT is not emulated, so it remains the live network RTT. Upload loss is not
emulated. Portal workflows and their existing failure rules are reused without
modification.

The adaptive runner reduces unnecessary experiments without changing portal
automation or its existing failure rules. For each direction, Layer 1 runs
best-to-worst as P50 → P25 → P20 → P10 → P5 → P1 and stops immediately after
the first majority failure. P15 is intentionally excluded from this
time-constrained design. Layer 2 runs three sequential geometric-midpoint
profiles only inside the last-pass/first-fail interval. A midpoint that passes
becomes the new upper bound; one that fails becomes the new lower bound.

`--runs` must be odd so the majority cannot tie. With N=5, three or more
completed workflows is a pass. Duration is always measured but is never a
failure criterion. Download and upload are searched independently and all
throughput-shaped runs execute sequentially to avoid bandwidth interference.
Adaptive studies cap homepage navigation at 120 seconds to avoid spending four
minutes on a page that is not usable under the tested condition. This override
is recorded in the study and controlled-batch manifests; baseline runs retain
their established 240-second homepage allowance.

Throughput is shaped, and download receives an independent 0.760459% Mahimahi
packet-drop probability. The live path may also lose packets, so combined
observed loss can be higher (for independent drops, `p_live + p_shaped -
p_live * p_shaped`). RTT and upload loss are left to the live network.

| Profile | Download (Mbps) | Upload (Mbps) |
| --- | ---: | ---: |
| P1 | 0.172815 | 0.023676 |
| P5 | 0.725219 | 0.076293 |
| P10 | 1.881413 | 0.083146 |
| P20 | 5.737913 | 0.246500 |
| P25 | 8.669390 | 0.614737 |
| P50 | 31.995752 | 7.113619 |

```bash
# One portal, both layers and both directions, N=5.
.venv/bin/python -m scripts.run_adaptive_threshold_experiment \
  --portal myscheme --runs 5

# JJM Citizen Corner, both layers and both directions, N=5.
.venv/bin/python -m scripts.run_adaptive_threshold_experiment \
  --portal jjm_citizen_corner --runs 5

# Operational smoke test only; N=1 is not threshold evidence.
.venv/bin/python -m scripts.run_adaptive_threshold_experiment \
  --portal myscheme --runs 1

# Run only Layer 1, inspect its measured transition, then resume with Layer 2.
.venv/bin/python -m scripts.run_adaptive_threshold_experiment \
  --portal myscheme --runs 5 --layers 1
.venv/bin/python -m scripts.run_adaptive_threshold_experiment \
  --resume results_threshold_profiles/adaptive-threshold__<scope>__n005__<timestamp> \
  --layers 2

# Controlled diagnostic: headed, but still shaped at P50 download.
# Use scripts.run_experiment --headed for a pure automation-only check.
.venv/bin/python -m scripts.run_controlled_experiment \
  --portal myscheme \
  --conditions config/threshold_network_profiles.csv \
  --families config/threshold_scenarios.csv \
  --study-design threshold \
  --scenario p50-D-THRESH \
  --runs 1 \
  --headed \
  --results-dir results_threshold_profiles/headed_checks

# Selected portals, sequentially, N=5.
.venv/bin/python -m scripts.run_adaptive_threshold_experiment \
  --portal myscheme --portal agmarknet --runs 5

# Every registered portal, sequentially, N=5.
.venv/bin/python -m scripts.run_adaptive_threshold_experiment --all-portals --runs 5

# All portals, both directions, N=5, including adaptive refinement.
.venv/bin/python -m scripts.run_adaptive_threshold_experiment \
  --all-portals --runs 5 --layers all

# Download only, or upload only.
.venv/bin/python -m scripts.run_adaptive_threshold_experiment \
  --portal myscheme --direction download --runs 5

# Resume an interrupted study (selection and N come from its manifest).
.venv/bin/python -m scripts.run_adaptive_threshold_experiment \
  --resume results_threshold_profiles/adaptive-threshold__<scope>__n005__<timestamp>

# Check progress from another terminal while the study is running.
.venv/bin/python -m scripts.show_threshold_progress \
  results_threshold_profiles/adaptive-threshold__<scope>__n005__<timestamp>
```

Adaptive threshold scenarios shape throughput and apply the configured
independent download packet-drop probability; RTT and upload loss remain
unshaped and are determined by the live network.

Each invocation creates one study directory:

```text
results_threshold_profiles/adaptive-threshold__<scope>__nNNN__<timestamp>/
    study_manifest.json
    experiment.log
    consolidated_results.json
    consolidated_results.csv
    threshold_bounds.json
    threshold_bounds.csv
    inputs/
    portals/
        <portal>/
            portal_summary.json
            portal_summary.csv
            threshold_bounds.json
            threshold_bounds.csv
            <download|upload>/
                decision.json
                layer_1/<profile>/
                    result.json
                    launcher.log
                    <portal>/controlled/<complete controlled batch>/
                layer_2/<R1|R2|R3>/
                    network_profile.csv
                    result.json
                    launcher.log
                    <portal>/controlled/<complete controlled batch>/
```

Every profile directory retains the generated network input, launch command,
terminal log, Mahimahi traces and packet logs, per-run process logs, checkpoints,
measurements, and controlled summaries. The top-level bounds files give the
final failure and success throughput bounds independently for every portal and
direction. `reference_failed` means P50 itself did not achieve a majority pass;
`below_tested_range` means even P1 passed; `refined` means Layer 2 completed.

Live output and the top-level `experiment.log` intentionally contain only
study/profile decisions and one start/outcome line per run. `progress.json` is
updated durably during execution. Full controlled-run console output is stored
in each profile's `launcher.log`; complete UI-step details remain in the nested
scenario `experiment.log` and `runs/run_NNN/process.log` files.

The older `scripts.run_threshold_experiment` command remains available only for
reproducing the exhaustive seven-profile Layer 1 design. New time-constrained
threshold studies should use the adaptive runner above.
