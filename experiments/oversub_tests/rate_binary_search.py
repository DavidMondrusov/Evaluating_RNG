"""Find the smallest rate divisor at which a traffic matrix gets through.

The rate search (rate_search.py) tests a fixed list of rate divisors, so its
passing divisor is only as fine as that list. This experiment searches for
it. For each matrix it sends every flow at 1/r of its full demand and checks,
as the rate search does, whether every leaf pair receives at least
`delivery_threshold` of what it was offered:

1. It starts at the host link divisor: the smallest r at which no host is
   asked to send or receive more than its own link carries. This is 1 for
   matching traffic. With the Hub pattern it is large, because many hosts
   send to the hosts of one leaf. A smaller r would offer a host more than
   its link carries, so the search never goes below it.
2. It doubles r until a measurement passes, at most `max_doublings` times.
3. It measures the r between the largest failing r and the smallest passing
   r (their geometric mean) until the two differ by at most `tolerance`
   (0.05 is 5%).
4. It measures the passing r once more. A divisor near the limit can pass
   once by chance, so the result is a divisor that passed twice. If the
   repeat fails, it raises r by the tolerance and measures that r twice.

Per matrix it reports `passing_divisor`, `failing_divisor` (the largest r
that failed, so the limit lies between the two) and `host_link_divisor`. The
passing divisor is None if the search reached its largest r, the host link
divisor times 2 to the power of `max_doublings`, without a pass. The run's
`passing_divisor` is that of its worst matrix.

The passing divisor includes what the measurement itself adds to the links:
packet headers, the pings that measure latency, and iperf3 sending slightly
more than asked when a flow is split into many slow streams. This is small
for large flows and large for small ones: with Hub and 96 leaves, each flow
is about 0.1 Mbps and the headers alone add about 20%.

A fabric offered k times the rate of its passing divisor behaves like a k:1
oversubscribed fabric for that matrix, so the divisor for k:1 is
`passing_divisor / k`. That rate can only be offered if the divisor is not
below the host link divisor.
"""

import csv
import math
from contextlib import nullcontext
from pathlib import Path

from traffic import _support

from .. import iperf, load_sweep
from . import rate_search

DEFAULT_PARAMETERS = {
    "duration_seconds": 5,
    "active_fraction": 1.0,
    "matrix_repetitions": 1,
    "delivery_threshold": 0.95,
    "tolerance": 0.05,
    "max_doublings": 6,
    "streams_per_flow": 1,
}


def validate_parameters(parameters, location):
    # The threshold and the active fraction follow the rate search's rules.
    rate_search.validate_parameters(
        {**parameters, "rate_divisors": [1]}, location
    )
    tolerance = parameters.get("tolerance")
    if (
        not isinstance(tolerance, (int, float))
        or isinstance(tolerance, bool)
        or not 0 < tolerance <= 1
    ):
        raise ValueError(
            f"{location}.tolerance must be a number greater than 0 and at "
            "most 1"
        )
    doublings = parameters.get("max_doublings")
    if (
        not isinstance(doublings, int)
        or isinstance(doublings, bool)
        or doublings < 1
    ):
        raise ValueError(f"{location}.max_doublings must be a positive integer")


def host_link_divisor(flows, capacities):
    """Return the smallest divisor at which no host link is overloaded."""
    load = {}
    for source, destination, demand in flows.values():
        for end in ((source, "sends"), (destination, "receives")):
            load[end] = load.get(end, 0.0) + demand / capacities[end[0]]
    return max([1.0, *load.values()])


def search(passes, first, tolerance, last):
    """Return (the smallest passing divisor found, the largest failing one).

    `passes(divisor)` measures one divisor and returns whether it passed.
    The search starts at `first` and gives up above `last`. The passing
    divisor is None if nothing passed, and the failing divisor is None if
    nothing failed.
    """
    low, high = None, first
    while not passes(high):
        low, high = high, high * 2
        if high > last:
            return None, low
    while low is not None and high > low * (1 + tolerance):
        middle = round(math.sqrt(low * high), 2)
        if not low < middle < high:
            # The two are closer than the rounding of a divisor.
            break
        if passes(middle):
            high = middle
        else:
            low = middle
    passed = 1
    while passed < 2:
        if passes(high):
            passed += 1
        else:
            low, high, passed = high, round(high * (1 + tolerance), 2), 0
            if high > last:
                return None, low
    return high, low


def run(
    net,
    traffic_matrix,
    host_names,
    topology,
    duration_seconds,
    active_fraction,
    matrix_repetitions,
    delivery_threshold,
    tolerance,
    max_doublings,
    traffic_name,
    traffic_builder,
    traffic_parameters,
    output_dir,
    traffic_scope="tor",
    status=None,
    streams_per_flow=1,
):
    """Search each matrix's passing divisor. See the module description."""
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
    base_seed = traffic_parameters["seed"]
    log_path = output_dir / "rate-binary-search.log"
    csv_path = output_dir / "rate-binary-search.csv"
    matrices = []
    with log_path.open("w", encoding="utf-8") as log_file, csv_path.open(
        "w", newline="", encoding="utf-8"
    ) as csv_file:
        writer = csv.DictWriter(csv_file, fieldnames=rate_search.COLUMNS)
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
            measurements = 0

            def passes(divisor):
                nonlocal measurements
                measurements += 1
                flows = rate_search._scaled(full_flows, divisor)
                message = (
                    f"*** Binary search: matrix {repetition}/"
                    f"{matrix_repetitions} (seed {seed}), 1/{divisor:g} of "
                    f"full rate, {len(flows)} flows"
                )
                print(message)
                log_file.write(f"--- {message[4:]} ---\n")
                log_file.flush()
                with phase(
                    "binary search", repetition=repetition, divisor=divisor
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
                row = rate_search._row(
                    repetition,
                    seed,
                    divisor,
                    flows,
                    measured,
                    host_leaf,
                    delivery_threshold,
                    duration_seconds,
                )
                writer.writerow({**row, "passed": int(row["passed"])})
                csv_file.flush()
                worst = row["worst_pair_fraction"]
                print(
                    f"*** Binary search: 1/{divisor:g} -> worst pair got "
                    + (f"{worst:.1%}" if worst is not None else "nothing usable")
                    + f", {row['failed_flow_count']} failed flows, "
                    + ("PASS" if row["passed"] else "fail")
                )
                return row["passed"]

            first = round(host_link_divisor(full_flows, capacities), 2)
            passing, failing = search(
                passes, first, tolerance, first * 2 ** max_doublings
            )
            matrices.append(
                {
                    "repetition": repetition,
                    "seed": seed,
                    "flow_count": len(full_flows),
                    "host_link_divisor": first,
                    "passing_divisor": passing,
                    "failing_divisor": failing,
                    "measurements": measurements,
                }
            )

    log_path = iperf.compress_log(log_path)
    passing = [matrix["passing_divisor"] for matrix in matrices]
    return {
        "delivery_threshold": delivery_threshold,
        "tolerance": tolerance,
        "max_doublings": max_doublings,
        "active_fraction": active_count / len(leaves),
        "matrix_repetitions": matrix_repetitions,
        "streams_per_flow": streams_per_flow,
        "traffic_scope": traffic_scope,
        "log_file": log_path.name,
        "csv_file": csv_path.name,
        "matrices": matrices,
        # The fabric's divisor is set by its worst matrix, as in the rate
        # search. None means some matrix never passed.
        "passing_divisor": None if None in passing else max(passing),
    }
