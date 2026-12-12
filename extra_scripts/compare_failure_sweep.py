"""Compare paired load-sweep and failure-sweep runs in one batch directory.

The failure-sweep config writes pairs such as ``01-rng-base`` and
``02-rng-fail``. This script reads each pair's ``load-sweep.csv`` and writes
``failure-comparison.csv`` next to them:

    python3 extra_scripts/compare_failure_sweep.py test-results/batch-...-experiment-config.failure-sweep

``degradation_factor`` is ``fail_r / base_r`` at the same active fraction.
Values above 1 mean the failure made the fabric worse; values below 1 mean the
measurement improved, which usually indicates noise or a hash-placement change.
Unreachable/undefined ratios stay empty rather than becoming ``inf``.
"""

import argparse
import csv
from pathlib import Path


COLUMNS = (
    "topology",
    "active_fraction",
    "oversubscription_ratio_base",
    "oversubscription_ratio_failed",
    "degradation_factor",
    "oversubscription_delta",
    "aggregate_ratio_base",
    "aggregate_ratio_failed",
    "aggregate_degradation_factor",
    "goodput_base",
    "goodput_failed",
    "base_valid",
    "fail_valid",
    "failure_id",
    "failed_elements",
    "notes",
)


def _number(row, column):
    value = row.get(column, "")
    if value is None or value == "":
        return None
    if isinstance(value, str) and value.lower() in {"true", "false"}:
        return 1.0 if value.lower() == "true" else 0.0
    try:
        return float(value)
    except (TypeError, ValueError):
        return None


def _ratio(numerator, denominator):
    if numerator is None or denominator is None or denominator == 0:
        return None
    return numerator / denominator


def _read_run(run_dir):
    path = run_dir / "load-sweep.csv"
    if not path.exists():
        return None
    with path.open("r", newline="", encoding="utf-8") as csv_file:
        return list(csv.DictReader(csv_file))


def _rows_by_fraction(rows):
    keyed = {}
    for row in rows or []:
        fraction = _number(row, "active_fraction")
        if fraction is not None:
            keyed[fraction] = row
    return keyed


def _run_pairs(batch_dir):
    pairs = {}
    for run_dir in sorted(p for p in batch_dir.iterdir() if p.is_dir()):
        name = run_dir.name.split("-", 1)[-1]
        for suffix in ("-base", "-fail"):
            if name.endswith(suffix):
                pairs.setdefault(name[: -len(suffix)], {})[suffix[1:]] = run_dir
                break
    return {
        topology: pair
        for topology, pair in pairs.items()
        if "base" in pair and "fail" in pair
    }


def compare(batch_dir):
    batch_dir = Path(batch_dir)
    comparisons = []
    for topology, pair in sorted(_run_pairs(batch_dir).items()):
        base_rows = _read_run(pair["base"])
        fail_rows = _read_run(pair["fail"])
        base_by_fraction = _rows_by_fraction(base_rows)
        fail_by_fraction = _rows_by_fraction(fail_rows)
        fractions = sorted(set(base_by_fraction) | set(fail_by_fraction))
        if not fractions:
            comparisons.append(
                {
                    "topology": topology,
                    "notes": "no load-sweep rows",
                }
            )
            continue
        for fraction in fractions:
            base = base_by_fraction.get(fraction)
            failed = fail_by_fraction.get(fraction)
            base_r = _number(base, "oversubscription_ratio")
            fail_r = _number(failed, "oversubscription_ratio")
            base_aggregate = _number(
                base, "aggregate_offered_to_delivered_ratio"
            )
            fail_aggregate = _number(
                failed, "aggregate_offered_to_delivered_ratio"
            )
            base_delivered = _number(base, "delivered_mbps")
            fail_delivered = _number(failed, "delivered_mbps")
            base_offered = _number(base, "offered_mbps")
            fail_offered = _number(failed, "offered_mbps")
            notes = []
            if base is None:
                notes.append("missing baseline row")
            if failed is None:
                notes.append("missing failure row")
            if base_r is None:
                notes.append("baseline ratio undefined")
            if fail_r is None:
                notes.append("failure ratio undefined")
            comparisons.append(
                {
                    "topology": topology,
                    "active_fraction": f"{fraction:g}",
                    "oversubscription_ratio_base": base_r,
                    "oversubscription_ratio_failed": fail_r,
                    "degradation_factor": _ratio(fail_r, base_r),
                    "oversubscription_delta": (
                        fail_r - base_r
                        if fail_r is not None and base_r is not None
                        else None
                    ),
                    "aggregate_ratio_base": base_aggregate,
                    "aggregate_ratio_failed": fail_aggregate,
                    "aggregate_degradation_factor": _ratio(
                        fail_aggregate, base_aggregate
                    ),
                    "goodput_base": _ratio(base_delivered, base_offered),
                    "goodput_failed": _ratio(
                        fail_delivered, fail_offered
                    ),
                    "base_valid": (base or {}).get("valid", ""),
                    "fail_valid": (failed or {}).get("valid", ""),
                    "failure_id": (failed or {}).get("failure_id", ""),
                    "failed_elements": (failed or {}).get(
                        "failed_elements", ""
                    ),
                    "notes": "; ".join(notes),
                }
            )
    return comparisons


def _write(batch_dir, rows):
    path = Path(batch_dir) / "failure-comparison.csv"
    with path.open("w", newline="", encoding="utf-8") as csv_file:
        writer = csv.DictWriter(csv_file, fieldnames=COLUMNS)
        writer.writeheader()
        for row in rows:
            writer.writerow({column: row.get(column) for column in COLUMNS})
    return path


def _format(value):
    if value is None or value == "":
        return "-"
    if isinstance(value, float):
        return f"{value:.3f}"
    return str(value)


def _print(rows):
    header = (
        f"{'topology':10s} {'f':>5s} {'r_base':>8s} {'r_fail':>8s} "
        f"{'degrade':>8s} {'valid base/fail':>15s}"
    )
    print(header)
    print("-" * len(header))
    for row in rows:
        print(
            f"{row.get('topology', '-'):10s} "
            f"{row.get('active_fraction', '-'):>5s} "
            f"{_format(row.get('oversubscription_ratio_base')):>8s} "
            f"{_format(row.get('oversubscription_ratio_failed')):>8s} "
            f"{_format(row.get('degradation_factor')):>8s} "
            f"{str(row.get('base_valid', '')) + '/' + str(row.get('fail_valid', '')):>15s}"
        )
        if row.get("notes"):
            print(f"{'':10s} note: {row['notes']}")


def _latest_batch():
    batches = sorted(
        Path("test-results").glob("batch-*-experiment-config.failure-sweep"),
        reverse=True,
    )
    return batches[0] if batches else None


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "batch",
        nargs="?",
        help="batch directory; defaults to the newest "
        "test-results/batch-*-experiment-config.failure-sweep",
    )
    args = parser.parse_args(argv)
    batch_dir = Path(args.batch) if args.batch else _latest_batch()
    if batch_dir is None:
        parser.error(
            "no batch given and no test-results/batch-*-experiment-config."
            "failure-sweep directory found"
        )
    if not batch_dir.is_dir():
        parser.error(f"{batch_dir} is not a directory")
    rows = compare(batch_dir)
    if not rows:
        parser.error(f"no paired *-base/*-fail runs with load-sweep.csv in {batch_dir}")
    path = _write(batch_dir, rows)
    _print(rows)
    print(f"\nwrote {path}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
