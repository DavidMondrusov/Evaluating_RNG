"""Measure the oversubscription ratio with real traffic, the paper's way.

The paper (section 7.3) defines a fabric's oversubscription ratio r as the
smallest r for which every source can send 1/r of its host rate at the same
time. The load sweep instead sends every flow at the full host rate. Open-loop
UDP that overloads a multi-hop fabric wastes capacity: a packet can cross two
links and be dropped on the third. So the load sweep overstates r on fabrics
like RNG, where paths are several hops long.

This experiment tests the definition directly. For each rate divisor r it
sends every flow at 1/r of its full demand (same matrices as the load sweep,
same seeds) and checks whether every leaf pair receives at least
`delivery_threshold` of what it offered. "Received" is the volume that
arrived over the nominal duration (see _volume_based), not iperf's rate. Two numbers come out per matrix:

- passing_divisor: the smallest tested r where every pair passed;
- estimated_ratio: min over tested r of r / worst_pair_fraction, i.e. the
  best worst-pair rate (as a fraction of the host rate) seen at any load.
  It needs no threshold and lands between the tested divisors.
"""

import csv
import math
from contextlib import nullcontext
from pathlib import Path

from traffic import _support

from .. import iperf, load_sweep

DEFAULT_PARAMETERS = {
    "duration_seconds": 5,
    "active_fraction": 1.0,
    "matrix_repetitions": 1,
    "rate_divisors": [2, 3, 4, 5, 6, 8],
    "delivery_threshold": 0.95,
    "streams_per_flow": 1,
}

COLUMNS = (
    "repetition",
    "seed",
    "rate_divisor",
    "passed",
    "worst_pair_fraction",
    "worst_pair_rate_fraction_of_host",
    "aggregate_delivered_fraction",
    "packet_loss_percent",
    "offered_mbps",
    "delivered_mbps",
    "flow_count",
    "failed_flow_count",
    "mean_loaded_rtt_ms",
    "mean_idle_rtt_ms",
)


def validate_parameters(parameters, location):
    divisors = parameters.get("rate_divisors")
    if (
        not isinstance(divisors, list)
        or not divisors
        or not all(
            isinstance(value, (int, float))
            and not isinstance(value, bool)
            and math.isfinite(value)
            and value >= 1
            for value in divisors
        )
    ):
        raise ValueError(
            f"{location}.rate_divisors must be a non-empty list of numbers "
            "of at least 1"
        )
    threshold = parameters.get("delivery_threshold")
    if (
        not isinstance(threshold, (int, float))
        or isinstance(threshold, bool)
        or not 0 < threshold <= 1
    ):
        raise ValueError(
            f"{location}.delivery_threshold must be a number greater than 0 "
            "and at most 1"
        )
    fraction = parameters.get("active_fraction")
    if (
        not isinstance(fraction, (int, float))
        or isinstance(fraction, bool)
        or not 0 < fraction <= 1
    ):
        raise ValueError(
            f"{location}.active_fraction must be a number greater than 0 "
            "and at most 1"
        )


def _scaled(flows, divisor):
    return {
        flow_id: (source, destination, demand / divisor)
        for flow_id, (source, destination, demand) in flows.items()
    }


def _volume_based(measured, duration_seconds):
    """Delivered rate = bytes that arrived / the test's nominal duration.

    iperf's own receive rate divides by the server's clock, which runs past
    the nominal duration when parallel streams start a little apart, so a
    flow that lost nothing could look like it got only 93%. Volume over the
    nominal duration asks the question we care about: did what the flow was
    asked to send get through?
    """
    adjusted = {}
    for flow_id, values in measured.items():
        received_bytes = values[5] if len(values) > 5 else None
        if received_bytes is None:
            adjusted[flow_id] = values
        else:
            rate = received_bytes * 8 / duration_seconds / 1e6
            adjusted[flow_id] = (rate, *values[1:])
    return adjusted


def _row(repetition, seed, divisor, flows, measured, host_leaf, threshold,
         duration_seconds=None):
    if duration_seconds is not None:
        measured = _volume_based(measured, duration_seconds)
    summary = load_sweep._summary(
        1.0, flows, measured, host_leaf=host_leaf
    )
    worst = summary["minimum_flow_rate_fraction"]
    complete = summary["failed_flow_count"] == 0 and worst is not None
    offered = summary["offered_mbps"]
    delivered = summary["delivered_mbps"]
    return {
        "repetition": repetition,
        "seed": seed,
        "rate_divisor": divisor,
        "passed": bool(complete and worst >= threshold),
        "worst_pair_fraction": worst if complete else None,
        "worst_pair_rate_fraction_of_host": (
            worst / divisor if complete else None
        ),
        "aggregate_delivered_fraction": (
            delivered / offered if offered else None
        ),
        "packet_loss_percent": summary["packet_loss_percent"],
        "offered_mbps": offered,
        "delivered_mbps": delivered,
        "flow_count": summary["flow_count"],
        "failed_flow_count": summary["failed_flow_count"],
        "mean_loaded_rtt_ms": summary["mean_loaded_rtt_ms"],
        "mean_idle_rtt_ms": summary["mean_idle_rtt_ms"],
    }


def _matrix_result(rows):
    passing = [row["rate_divisor"] for row in rows if row["passed"]]
    best = [
        row["worst_pair_rate_fraction_of_host"]
        for row in rows
        if row["worst_pair_rate_fraction_of_host"]
    ]
    return {
        "passing_divisor": min(passing) if passing else None,
        "estimated_ratio": 1 / max(best) if best else None,
        "complete_divisors": sum(
            row["worst_pair_fraction"] is not None for row in rows
        ),
    }


def summarize(rows, divisors):
    by_repetition = {}
    for row in rows:
        by_repetition.setdefault(row["repetition"], []).append(row)
    matrices = [
        {"repetition": repetition, **_matrix_result(matrix_rows)}
        for repetition, matrix_rows in sorted(by_repetition.items())
    ]
    passing = [m["passing_divisor"] for m in matrices]
    estimates = [
        m["estimated_ratio"] for m in matrices if m["estimated_ratio"]
    ]
    return {
        "matrices": matrices,
        # The fabric's ratio is set by its worst matrix, as in the LP.
        "passing_divisor": (
            max(passing) if passing and None not in passing else None
        ),
        # False means some matrix failed even at the largest divisor, so the
        # ratio is above max(rate_divisors).
        "all_matrices_passed": bool(passing) and None not in passing,
        "estimated_ratio": max(estimates) if estimates else None,
        "median_estimated_ratio": (
            sorted(estimates)[len(estimates) // 2] if estimates else None
        ),
    }


def run(
    net,
    traffic_matrix,
    host_names,
    topology,
    duration_seconds,
    active_fraction,
    matrix_repetitions,
    rate_divisors,
    delivery_threshold,
    traffic_name,
    traffic_builder,
    traffic_parameters,
    output_dir,
    traffic_scope="tor",
    status=None,
    streams_per_flow=1,
):
    """Send each matrix at 1/r of full demand for every r in rate_divisors."""
    del traffic_matrix
    output_dir = Path(output_dir)
    phase = status.phase if status else (lambda *args, **kwargs: nullcontext())
    leaves, hosts_by_leaf = _support.leaf_hosts(topology)
    capacities = _support.host_capacity(topology)
    host_leaf = {
        host: leaf for leaf, hosts in hosts_by_leaf.items() for host in hosts
    }
    active_count = min(
        len(leaves), max(2, math.ceil(len(leaves) * active_fraction))
    )
    if traffic_name == "Matching host pairs":
        active_count = max(2, active_count - active_count % 2)
    divisors = sorted({float(value) for value in rate_divisors})
    base_seed = traffic_parameters["seed"]
    log_path = output_dir / "rate-search.log"
    csv_path = output_dir / "rate-search.csv"
    rows = []
    with log_path.open("w", encoding="utf-8") as log_file, csv_path.open(
        "w", newline="", encoding="utf-8"
    ) as csv_file:
        writer = csv.DictWriter(csv_file, fieldnames=COLUMNS)
        writer.writeheader()
        for repetition in range(1, matrix_repetitions + 1):
            seed = base_seed + repetition - 1
            active_leaves, matrix = load_sweep._traffic_for_active_leaves(
                topology,
                leaves,
                hosts_by_leaf,
                active_count,
                seed,
                traffic_builder,
                traffic_parameters,
                traffic_scope,
            )
            if traffic_scope == "tor":
                full_flows = _support.expand_leaf_flows(
                    matrix,
                    topology,
                    {leaf: hosts_by_leaf[leaf] for leaf in active_leaves},
                    capacities,
                )
            else:
                full_flows = _support.host_flows(matrix, capacities)
            full_flows = _support.without_lost_hosts(full_flows, topology)
            for divisor in divisors:
                flows = _scaled(full_flows, divisor)
                message = (
                    f"*** Rate search: matrix {repetition}/"
                    f"{matrix_repetitions} (seed {seed}), 1/{divisor:g} of "
                    f"full rate, {len(flows)} flows"
                )
                print(message)
                log_file.write(f"--- {message[4:]} ---\n")
                log_file.flush()
                with phase(
                    "rate search", repetition=repetition, divisor=divisor
                ):
                    idle_latency = iperf.measure_idle(net, flows, host_names)
                    run_kwargs = {"status": status} if status else {}
                    if streams_per_flow != 1:
                        run_kwargs["streams_per_flow"] = streams_per_flow
                    measured = iperf.run_flows_concurrently(
                        net,
                        flows,
                        host_names,
                        duration_seconds,
                        log_file,
                        idle_latency,
                        **run_kwargs,
                    )
                row = _row(
                    repetition,
                    seed,
                    divisor,
                    flows,
                    measured,
                    host_leaf,
                    delivery_threshold,
                    duration_seconds,
                )
                rows.append(row)
                writer.writerow({**row, "passed": int(row["passed"])})
                csv_file.flush()
                worst = row["worst_pair_fraction"]
                print(
                    f"*** Rate search: 1/{divisor:g} -> worst pair got "
                    + (f"{worst:.1%}" if worst is not None else "nothing usable")
                    + f", {row['failed_flow_count']} failed flows, "
                    + ("PASS" if row["passed"] else "fail")
                )

    log_path = iperf.compress_log(log_path)
    result = summarize(rows, divisors)
    return {
        "rate_divisors": divisors,
        "delivery_threshold": delivery_threshold,
        "active_fraction": active_count / len(leaves),
        "matrix_repetitions": matrix_repetitions,
        "streams_per_flow": streams_per_flow,
        "traffic_scope": traffic_scope,
        "log_file": log_path.name,
        "csv_file": csv_path.name,
        **result,
    }
