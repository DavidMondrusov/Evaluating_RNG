"""Combine the failure runs of one batch that differ only in the failure seed.

A run with a ``failure`` block writes its traffic totals per phase to
``results.json`` (see ``failures.summarize``). This script reads every run in
one batch folder, groups the runs that have the same topology, routing,
traffic, experiment settings and failure size, and writes
``failure-seeds.csv`` into that folder:

    python3 extra_scripts/summarize_failures.py test-results/batch-...-experiment-config.failure-seeds

Each row covers one group, experiment, active fraction and phase. It lists the
seeds and gives the mean, lowest and highest value across them of:

* ``packet_loss_percent``: the share of the sent traffic that was not
  delivered,
* ``packet_loss_change``: that packet loss minus the packet loss the same run
  had before the failure, in percentage points,
* ``failed_flow_share``: the failed flows divided by all flows,
* ``minimum_flow_rate_fraction``: the delivered share of the worst pair of
  ToRs (load sweep only).

After a switch failure, the flows from or to a host on a failed switch are not
measured, so the values above describe the remaining flows only. Three more
values count those flows as traffic that did not arrive:

* ``undelivered_percent``: the share of the traffic sent before the failure
  that did not arrive in this measurement,
* ``lost_host_flow_percent``: the share of the flows that had an end on a
  failed switch. Every flow of a run is offered the same rate, so this is
  also their share of the traffic,
* ``undelivered_in_fabric_percent``: the first minus the second, which is the
  traffic of the remaining flows that the network did not deliver.
"""

import argparse
import csv
import json
from pathlib import Path


GROUP_COLUMNS = (
    "topology",
    "topology_parameters",
    "routing",
    "routing_parameters",
    "traffic",
    "traffic_parameters",
    "failure_mode",
    "failure_size",
    "experiment_index",
    "experiment",
    "experiment_parameters",
    "active_fraction",
    "phase",
)
METRICS = (
    "packet_loss_percent",
    "packet_loss_change",
    "failed_flow_share",
    "minimum_flow_rate_fraction",
    "undelivered_percent",
    "lost_host_flow_percent",
    "undelivered_in_fabric_percent",
)
COLUMNS = (
    *GROUP_COLUMNS,
    "runs",
    "failure_seeds",
    *(
        f"{metric}_{statistic}"
        for metric in METRICS
        for statistic in ("mean", "min", "max")
    ),
)


def _compact(value):
    return json.dumps(value, sort_keys=True, separators=(",", ":"))


def _undelivered(row, before):
    """Return what one measurement did not deliver, lost hosts' flows included.

    `before` is the row of the same experiment and active fraction before the
    failure. Returns nothing if that row has no flows or no sent traffic.
    """
    sent, flows = before.get("sent_mbps"), before["flow_count"]
    if not sent or not flows:
        return {}
    total = 100 * (1 - (row.get("delivered_mbps") or 0.0) / sent)
    lost = 100 * (flows - row["flow_count"]) / flows
    return {
        "undelivered_percent": total,
        "lost_host_flow_percent": lost,
        "undelivered_in_fabric_percent": total - lost,
    }


def _run_rows(result):
    """Yield (group, failure seed, metric values) for each row of one run."""
    failure = result["failure"]
    size = (
        f"fraction {failure['fraction']}"
        if "fraction" in failure
        else f"count {failure['count']}"
    )
    # A run whose experiments all work without the network has no traffic.
    traffic = result.get("traffic") or {}
    run = (
        result["topology"]["name"],
        _compact(result["topology"]["parameters"]),
        result["routing"]["name"],
        _compact(result["routing"]["parameters"]),
        traffic.get("name"),
        _compact(
            {
                key: traffic[key]
                for key in ("scope", "flow_count", "demand_mbps", "seed")
                if key in traffic
            }
        ),
        failure["mode"],
        size,
    )
    experiments = result["phases"]["intact"]
    intact = {
        (row["experiment_index"], row["active_fraction"]): row
        for row in failure["summary"]
        if row["phase"] == "intact"
    }
    for row in failure["summary"]:
        group = (
            *run,
            row["experiment_index"],
            row["experiment"],
            _compact(experiments[row["experiment_index"] - 1]["parameters"]),
            row["active_fraction"],
            row["phase"],
        )
        # If every flow had an end on a failed switch, no flow is left to
        # measure. Such a row has no packet loss, and all of its traffic
        # counts as undelivered.
        yield group, failure["seed"], {
            "packet_loss_percent": row["packet_loss_percent"],
            "packet_loss_change": row["packet_loss_change"],
            "failed_flow_share": (
                row["failed_flow_count"] / row["flow_count"]
                if row["flow_count"]
                else None
            ),
            "minimum_flow_rate_fraction": row.get("minimum_flow_rate_fraction"),
            **_undelivered(
                row, intact[row["experiment_index"], row["active_fraction"]]
            ),
        }


def summarize(batch_dir):
    """Return (rows for failure-seeds.csv, names of the runs left out).

    A run is left out if it has no failure summary, for example because it
    had no ``failure`` block or did not finish.
    """
    groups = {}
    skipped = []
    for run_dir in sorted(p for p in Path(batch_dir).iterdir() if p.is_dir()):
        try:
            result = json.loads(
                (run_dir / "results.json").read_text(encoding="utf-8")
            )
        except (FileNotFoundError, json.JSONDecodeError):
            result = {}
        if "summary" not in (result.get("failure") or {}):
            skipped.append(run_dir.name)
            continue
        for group, seed, values in _run_rows(result):
            groups.setdefault(group, []).append((seed, values))
    rows = []
    for group, runs in groups.items():
        row = {
            **dict(zip(GROUP_COLUMNS, group)),
            "runs": len(runs),
            "failure_seeds": " ".join(str(seed) for seed, _ in sorted(runs, key=lambda run: run[0])),
        }
        for metric in METRICS:
            values = [v[metric] for _, v in runs if v.get(metric) is not None]
            row[f"{metric}_mean"] = sum(values) / len(values) if values else None
            row[f"{metric}_min"] = min(values) if values else None
            row[f"{metric}_max"] = max(values) if values else None
        rows.append(row)
    return rows, skipped


def main(argv=None):
    parser = argparse.ArgumentParser(
        description="Combine failure runs that differ only in the failure seed."
    )
    parser.add_argument("batch_dir", type=Path, help="Batch folder in test-results/")
    args = parser.parse_args(argv)
    rows, skipped = summarize(args.batch_dir)
    output_path = args.batch_dir / "failure-seeds.csv"
    with output_path.open("w", newline="", encoding="utf-8") as csv_file:
        writer = csv.DictWriter(csv_file, fieldnames=COLUMNS)
        writer.writeheader()
        writer.writerows(rows)
    print(f"Wrote {len(rows)} rows to {output_path}")
    if skipped:
        print("Left out, because they have no failure summary: " + ", ".join(skipped))


if __name__ == "__main__":
    main()
