"""CSV scenarios and fixed-capacity Mahimahi links (Linux only)."""
import csv
import hashlib
import math
import os
import re
import shutil
import subprocess
import tempfile
from dataclasses import asdict, dataclass, field
from fractions import Fraction
from pathlib import Path


@dataclass
class Scenario:
    name: str
    condition: str
    family: str
    download_mbps: float
    upload_mbps: float
    rtt_ms: float
    download_loss_pct: float
    aliases: list[str] = field(default_factory=list)

    def config_key(self):
        return (self.download_mbps, self.upload_mbps, self.rtt_ms, self.download_loss_pct)


def read_csv(path: Path, fields: set[str]) -> list[dict]:
    with path.open(newline="", encoding="utf-8-sig") as source:
        reader = csv.DictReader(source)
        if set(reader.fieldnames or []) != fields:
            raise ValueError(f"{path}: expected columns {sorted(fields)}")
        rows = list(reader)
    if not rows or any(None in row or None in row.values() for row in rows):
        raise ValueError(f"{path}: empty file or malformed row")
    return rows


def load_scenarios(conditions_path: Path, families_path: Path) -> list[Scenario]:
    numeric = {"download_mbps", "upload_mbps", "download_rtt_ms", "upload_rtt_ms",
               "download_loss_pct", "upload_loss_pct"}
    conditions = read_csv(conditions_path, numeric | {
        "condition", "throughput_percentile", "rtt_loss_percentile",
    })
    seen = set()
    for row in conditions:
        slug = re.sub(r"[^a-z0-9]+", "_", row["condition"].strip().lower()).strip("_")
        if not slug or slug in seen:
            raise ValueError("Condition names must be nonempty and unique")
        seen.add(slug)
        row["slug"] = slug
        for key in numeric:
            value = float(row[key])
            if not math.isfinite(value) or value < 0:
                raise ValueError(f"{slug}: invalid {key}")
            if key.endswith("mbps") and not 0 < value <= 1000:
                raise ValueError(f"{slug}: throughput must be in (0, 1000] Mbps")
            if key.endswith("loss_pct") and value > 100:
                raise ValueError(f"{slug}: loss must be a percentage in [0, 100]")
            row[key] = value
        if row["upload_loss_pct"] != 0:
            raise ValueError("Upload loss is unavailable in this study; expected 0 (not emulated)")
    # Historical matrices call the held-factor reference "Average".  The
    # throughput-threshold study labels the same role explicitly as P50.
    references = [
        row for row in conditions
        if row["slug"] == "average"
        or row["throughput_percentile"].strip().upper() == "P50"
    ]
    average = references[0] if len(references) == 1 else None
    families = read_csv(families_path, {
        "family", "vary_download_throughput", "vary_upload_throughput", "rtt_source",
        "vary_download_loss",
    })
    seen_families = set()
    for family in families:
        if not re.fullmatch(r"[A-Z][A-Z0-9-]*", family["family"]) or family["family"] in seen_families:
            raise ValueError("Family names must be unique uppercase identifiers")
        seen_families.add(family["family"])
        if family["rtt_source"] not in {"download", "upload", "max", "average_download"}:
            raise ValueError("Invalid rtt_source")
        for key in ("vary_download_throughput", "vary_upload_throughput", "vary_download_loss"):
            if family[key] not in {"true", "false"}:
                raise ValueError(f"{key} must be true or false")
    needs_average = any(
        family["rtt_source"] == "average_download"
        or any(family[key] == "false" for key in (
            "vary_download_throughput", "vary_upload_throughput", "vary_download_loss"
        ))
        for family in families
    )
    if needs_average and average is None:
        raise ValueError(
            "Held-constant factors require exactly one Average/P50 reference condition"
        )
    unique = {}
    for condition in conditions:
        for family in families:
            def factor(flag, key):
                return (condition if family[flag] == "true" else average)[key]

            if family["rtt_source"] == "average_download":
                rtt = average["download_rtt_ms"]
            else:
                rtt = {
                    "download": condition["download_rtt_ms"],
                    "upload": condition["upload_rtt_ms"],
                    "max": max(condition["download_rtt_ms"], condition["upload_rtt_ms"]),
                }[family["rtt_source"]]
            name = f"{condition['slug']}-{family['family']}"
            scenario = Scenario(
                name, condition["condition"], family["family"],
                factor("vary_download_throughput", "download_mbps"),
                factor("vary_upload_throughput", "upload_mbps"), rtt,
                factor("vary_download_loss", "download_loss_pct"), [name],
            )
            key = scenario.config_key()
            if key in unique:
                unique[key].aliases.append(name)
            else:
                unique[key] = scenario
    return list(unique.values())


def write_trace(path: Path, mbps: float, delivery_bytes: int) -> dict:
    # The opportunity size depends on the installed build. The final timestamp is the repeat period,
    # not period-1; starting at zero would add an extra boundary opportunity.
    if not isinstance(delivery_bytes, int) or not 1 <= delivery_bytes <= 65536:
        raise ValueError("Invalid Mahimahi delivery opportunity size")
    requested_rate = Fraction(str(mbps)) * 1000 / (delivery_bytes * 8)
    rate = requested_rate
    approximated = False
    if rate.numerator > 100_000 or rate.denominator > 3_600_000:
        # Six-decimal empirical percentiles can have enormous exact rational
        # periods. Find the nearest bounded rational while leaving headroom so
        # its numerator cannot cross the trace-size safety limit by rounding.
        max_denominator = min(
            3_600_000,
            max(1, int((100_000 - 2) / float(rate))),
        )
        rate = rate.limit_denominator(max_denominator)
        approximated = rate != requested_rate
    count, period = rate.numerator, rate.denominator
    if count <= 0 or count > 100_000 or period > 3_600_000:
        raise ValueError("Throughput precision produces an impractically large trace")
    content = "".join(f"{(i * period + count - 1) // count}\n" for i in range(1, count + 1))
    path.write_text(content)
    capacity = count * delivery_bytes * 8 / (period * 1000)
    return {"path": str(path), "sha256": hashlib.sha256(content.encode()).hexdigest(),
            "period_ms": period, "opportunities": count,
            "delivery_opportunity_bytes": delivery_bytes,
            "requested_mbps": mbps, "capacity_mbps": capacity,
            "rate_approximated": approximated,
            "capacity_error_pct": (capacity - mbps) / mbps * 100}


def check_installation() -> dict:
    binaries = {}
    for name in ("mm-link", "mm-delay", "mm-loss"):
        binary = shutil.which(name)
        if not binary:
            raise RuntimeError(f"{name} is not installed or is missing from PATH")
        binaries[name] = binary
    if Path("/proc/sys/net/ipv4/ip_forward").read_text().strip() != "1":
        raise RuntimeError("Mahimahi requires net.ipv4.ip_forward=1 on the host")
    if os.environ.get("MAHIMAHI_BASE"):
        raise RuntimeError("Run the controller outside existing Mahimahi namespaces")
    return binaries


def detect_link_format(binaries: dict) -> dict:
    """Measure the installed binary's accounting unit, not a source-tree guess."""
    from framework.controlled import stop_processes

    with tempfile.TemporaryDirectory(prefix="mahimahi-format-") as temporary:
        directory = Path(temporary)
        trace = directory / "trace"
        trace.write_text("1\n")
        log = directory / "link.log"
        argv = [binaries["mm-link"], str(trace), str(trace), f"--downlink-log={log}",
                "--", "/bin/sleep", "0.1"]
        with (directory / "process.log").open("w+") as output:
            process = subprocess.Popen(argv, stdout=output, stderr=subprocess.STDOUT,
                                       stdin=subprocess.DEVNULL, env=child_environment(), start_new_session=True)
            try:
                code = process.wait(timeout=10)
            finally:
                stop_processes(process)
            output.seek(0)
            diagnostics = output.read()
        if code != 0 or not log.exists():
            raise RuntimeError(f"Mahimahi format probe failed: {diagnostics.strip()}")
        events = [line for line in log.read_text().splitlines()
                  if len(line.split()) == 3 and line.split()[1] == "#"]
        sizes = {int(line.split()[2]) for line in events}
        if len(sizes) != 1:
            raise RuntimeError(f"Expected a single delivery size in Mahimahi log, got {sizes}")
        return {"delivery_opportunity_bytes": sizes.pop(), "probe_opportunities": events[:5],
                "mm_link_sha256": hashlib.sha256(Path(binaries["mm-link"]).read_bytes()).hexdigest()}


def prepare_network(scenario: Scenario, directory: Path, base_rtt_ms: float | None,
                    *, delivery_bytes: int) -> dict:
    if base_rtt_ms is not None and (not math.isfinite(base_rtt_ms) or base_rtt_ms < 0):
        raise ValueError("base-rtt-ms must be finite and nonnegative")
    # mm-delay accepts integer one-way milliseconds. Round up, recording the
    # applied value; never claim we can subtract latency from a live path.
    delta = max(0, scenario.rtt_ms - (base_rtt_ms or 0))
    delay = math.ceil(delta / 2)
    traces = directory / "traces"
    traces.mkdir()
    return {
        **asdict(scenario),
        "static": True,
        "upload_loss_pct": 0,
        "upload_loss_available": False,
        "rtt_mode": "target_relative_to_reference" if base_rtt_ms is not None else "added",
        "reference_base_rtt_ms": base_rtt_ms,
        "one_way_delay_ms": delay,
        "added_rtt_ms": delay * 2,
        "reference_plus_added_rtt_ms": None if base_rtt_ms is None else base_rtt_ms + delay * 2,
        "target_below_reference": base_rtt_ms is not None and scenario.rtt_ms < base_rtt_ms,
        "queue": "infinite",
        "loss_model": "independent downlink packet drops with fixed probability",
        "traces": {
            "uplink": write_trace(traces / "uplink.trace", scenario.upload_mbps, delivery_bytes),
            "downlink": write_trace(traces / "downlink.trace", scenario.download_mbps, delivery_bytes),
        },
    }


def command(network: dict, binaries: dict, child: list[str], log_prefix: Path) -> list[str]:
    # Loss outside the capacity link: download drops happen before the link;
    # surviving packets consume its capacity. Keep this ordering for every run.
    args = []
    if network["one_way_delay_ms"]:
        args += [binaries["mm-delay"], str(network["one_way_delay_ms"])]
    if network["download_loss_pct"]:
        args += [binaries["mm-loss"], "downlink", str(network["download_loss_pct"] / 100)]
    return args + [
        binaries["mm-link"], network["traces"]["uplink"]["path"],
        network["traces"]["downlink"]["path"],
        "--uplink-queue=infinite", "--downlink-queue=infinite",
        f"--uplink-log={log_prefix}.uplink.log", f"--downlink-log={log_prefix}.downlink.log",
        "--", *child,
    ]


def child_environment() -> dict:
    env = dict(os.environ)
    # An inherited passthrough flag would silently disable all shaping.
    env.pop("MAHIMAHI_PASSTHROUGH_UNTIL_SIGNAL", None)
    env.pop("MAHIMAHI_BASE", None)
    # Preserve the host's proxy configuration. Some portals are unreachable
    # from the institutional network without it (DIKSHA is one example), and
    # proxy packets still traverse the Mahimahi namespace and shaped link.
    env["PYTHONUNBUFFERED"] = "1"
    return env
