#!/usr/bin/env python3
"""Measure simulated MTTR with automatic remediation enabled and disabled."""
import argparse
import math
import statistics
import sys
import tempfile
import time
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from run_dashboard import build
from selfheal import audit, knowledge_base
from selfheal import config as C
from selfheal.store import Store


def positive_int(value):
    number = int(value)
    if number < 1:
        raise argparse.ArgumentTypeError("must be at least 1")
    return number


def positive_float(value):
    number = float(value)
    if not math.isfinite(number) or number <= 0:
        raise argparse.ArgumentTypeError("must be greater than 0")
    return number


def run_trial(healer_enabled, trial, manual_recovery_seconds, tick_seconds, timeout_seconds):
    with tempfile.TemporaryDirectory(prefix="selfheal-mttr-") as temp_dir:
        old_audit_path, old_kb_path = audit.AUDIT_PATH, knowledge_base.KB_PATH
        audit.AUDIT_PATH = Path(temp_dir) / "audit.jsonl"
        knowledge_base.KB_PATH = Path(temp_dir) / "incident_kb.json"
        store = Store(":memory:")
        try:
            engine, target = build(
                mode="sim",
                auto_approve=healer_enabled,
                store=store,
                warmup=C.WARMUP_TICKS,
            )
            if getattr(target, "name", None) != "simulation":
                raise RuntimeError("MTTR trials must run against the in-process simulator")
            engine.tick_seconds = tick_seconds
            target.inject("database", "database_failure")
            detected_monotonic = None
            deadline = time.monotonic() + timeout_seconds

            while time.monotonic() < deadline:
                engine.step()
                incident = engine.incident
                if incident and detected_monotonic is None:
                    detected_monotonic = time.monotonic()

                if (
                    not healer_enabled
                    and incident
                    and incident["status"] in ("pending_approval", "escalated")
                    and detected_monotonic is not None
                    and time.monotonic() - detected_monotonic >= manual_recovery_seconds
                ):
                    target.clear_all()
                    if incident["status"] == "pending_approval":
                        engine.reject()
                    engine.acknowledge_escalation()

                if engine.closed:
                    result = engine.closed[-1]
                    return {
                        "mode": "healer_on" if healer_enabled else "healer_off",
                        "trial": trial,
                        "detected_at_utc": result.get("detected_at_utc"),
                        "action_started_at_utc": result.get("action_started_at_utc"),
                        "recovered_at_utc": result.get("recovered_at_utc"),
                        "mttr_seconds": result.get("mttr"),
                    }
                time.sleep(tick_seconds)

            raise RuntimeError(
                f"Trial {trial} ({'healer on' if healer_enabled else 'healer off'}) "
                f"did not recover within {timeout_seconds:g}s"
            )
        finally:
            store.close()
            audit.AUDIT_PATH = old_audit_path
            knowledge_base.KB_PATH = old_kb_path


def render_report(results, trials, manual_recovery_seconds, tick_seconds, timeout_seconds):
    lines = [
        "# MTTR experiment results",
        "",
        f"Generated UTC: {datetime.now(timezone.utc).isoformat()}",
        f"Trials per condition: {trials}",
        "",
        "Workload: the in-process simulator's `database_failure` fault. The healer-on "
        "condition enables automatic approval and remediation. The healer-off condition "
        f"uses manual recovery after {manual_recovery_seconds:g}s. Simulation step delay: "
        f"{tick_seconds:g}s.",
        "",
        f"Command: `python scripts/measure_mttr.py --trials {trials} "
        f"--manual-recovery-seconds {manual_recovery_seconds:g} --tick-seconds "
        f"{tick_seconds:g} --timeout-seconds {timeout_seconds:g}`.",
        "",
        "MTTR is elapsed wall-clock time from `detected_at_utc` to `recovered_at_utc`; "
        "action start is recorded separately. These results are simulated and are not "
        "Docker or production measurements.",
        "",
        "| Condition | Trial | Detection UTC | Action start UTC | Recovery UTC | MTTR (s) |",
        "|---|---:|---|---|---|---:|",
    ]
    for result in results:
        lines.append(
            "| {mode} | {trial} | {detected} | {action} | {recovered} | {mttr} |".format(
                mode=result["mode"],
                trial=result["trial"],
                detected=result["detected_at_utc"] or "-",
                action=result["action_started_at_utc"] or "-",
                recovered=result["recovered_at_utc"] or "-",
                mttr=f'{result["mttr_seconds"]:.3f}' if result["mttr_seconds"] is not None else "-",
            )
        )
    lines.extend(["", "## Mean MTTR", ""])
    for mode in ("healer_on", "healer_off"):
        values = [
            row["mttr_seconds"]
            for row in results
            if row["mode"] == mode and row["mttr_seconds"] is not None
        ]
        mean = f"{statistics.mean(values):.3f}s" if values else "no recovered trials"
        lines.append(f"- `{mode}`: {mean} ({len(values)}/{trials} recovered)")
    return "\n".join(lines) + "\n"


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--trials", type=positive_int, default=3, help="trials per condition")
    parser.add_argument(
        "--manual-recovery-seconds",
        type=float,
        default=5.0,
        help="simulated manual recovery delay when the healer is off",
    )
    parser.add_argument("--tick-seconds", type=positive_float, default=1.0)
    parser.add_argument("--timeout-seconds", type=positive_float, default=90.0)
    parser.add_argument("--output", type=Path, default=ROOT / "EXPERIMENTS.md")
    args = parser.parse_args()
    if not math.isfinite(args.manual_recovery_seconds) or args.manual_recovery_seconds < 0:
        parser.error("--manual-recovery-seconds must be finite and non-negative")

    results = []
    for trial in range(1, args.trials + 1):
        results.append(
            run_trial(True, trial, args.manual_recovery_seconds, args.tick_seconds, args.timeout_seconds)
        )
        results.append(
            run_trial(False, trial, args.manual_recovery_seconds, args.tick_seconds, args.timeout_seconds)
        )
    args.output.write_text(
        render_report(
            results,
            args.trials,
            args.manual_recovery_seconds,
            args.tick_seconds,
            args.timeout_seconds,
        ),
        encoding="utf-8",
    )
    print(f"Wrote {len(results)} trials to {args.output}")


if __name__ == "__main__":
    main()
