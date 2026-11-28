"""Failure sweep: a load sweep on a topology with one failure set applied.

This is the emulated counterpart to the static failure test. It reuses the
load sweep's traffic planning and metric, so the result is directly comparable
to a normal load sweep on the unfailed topology.

The failure is applied before routing and Mininet build, which means:

* the traffic matrix is built on the surviving ToRs,
* routing is installed on the surviving graph,
* no reconvergence is measured.

One run applies one failure set. To sweep failure count or location, use
several runs (a batch config) with different `failure_count`,
`failure_seed`, or `failure_set_index`. Pair each failure run with a normal
`Load sweep` run on the same topology, traffic seed, and active fractions to
obtain the degradation factor.

Parameters are the load sweep's parameters plus:

    failure_mode       explicit | random_links | random_switches
    failure_count      elements per random set
    failure_sets       number of random sets to generate
    failure_set_index  which generated set this run applies (0-based)
    failure_seed       base seed for sampling
    link_scope         fabric | uplink | all
    switch_layers      optional layer filter for random_switches
    failures           explicit list of sets for failure_mode=explicit

The failure is recorded in `load-sweep.csv` as extra trailing columns and in
`results.json` under `failure`.
"""

import csv
import json
from pathlib import Path

from experiments import failure_static, load_sweep


DEFAULT_PARAMETERS = {
    "duration_seconds": 5,
    "active_fractions": [index / 10 for index in range(1, 11)],
    "matrix_repetitions": 1,
    "failure_mode": "random_links",
    "failure_count": 1,
    "failure_sets": 1,
    "failure_set_index": 0,
    "failure_seed": 1,
    "link_scope": "fabric",
    "switch_layers": [],
    "failures": [],
}

FAILURE_COLUMNS = (
    "failure_id",
    "failure_mode",
    "failure_count",
    "failure_seed",
    "failure_set_index",
    "failed_elements",
    "removed_hosts",
)


def _parameters(parameters):
    return {**DEFAULT_PARAMETERS, **parameters}


def _failure_set(topology, parameters):
    parameters = _parameters(parameters)
    index = parameters["failure_set_index"]
    if (
        not isinstance(index, int)
        or isinstance(index, bool)
        or index < 0
    ):
        raise ValueError("failure_set_index must be a non-negative integer")
    failure_sets = failure_static._failure_sets(topology, parameters)
    if index >= len(failure_sets):
        raise ValueError(
            f"failure_set_index {index} is outside the "
            f"{len(failure_sets)} generated failure sets"
        )
    return failure_sets[index], parameters


def transform_topology(topology, parameters):
    """Remove this run's failure set and record what was removed."""
    (failure_id, failure_set), parameters = _failure_set(
        topology, parameters
    )
    failed_topology, removed_hosts = failure_static._apply_failure(
        topology, failure_set
    )
    failed_topology.graph["failure_metadata"] = {
        "failure_id": failure_id,
        "failure_mode": parameters["failure_mode"],
        "failure_count": len(failure_set),
        "failure_seed": parameters["failure_seed"],
        "failure_set_index": parameters["failure_set_index"],
        "failed_elements": failure_set,
        "removed_hosts": removed_hosts,
    }
    return failed_topology


def _append_failure_columns(csv_path, metadata):
    with csv_path.open("r", newline="", encoding="utf-8") as csv_file:
        reader = csv.DictReader(csv_file)
        rows = list(reader)
        fieldnames = list(reader.fieldnames) + list(FAILURE_COLUMNS)

    values = {
        "failure_id": metadata["failure_id"],
        "failure_mode": metadata["failure_mode"],
        "failure_count": metadata["failure_count"],
        "failure_seed": metadata["failure_seed"],
        "failure_set_index": metadata["failure_set_index"],
        "failed_elements": json.dumps(
            metadata["failed_elements"], sort_keys=True, separators=(",", ":")
        ),
        "removed_hosts": metadata["removed_hosts"],
    }
    temp_path = csv_path.with_suffix(".csv.tmp")
    with temp_path.open("w", newline="", encoding="utf-8") as csv_file:
        writer = csv.DictWriter(csv_file, fieldnames=fieldnames)
        writer.writeheader()
        for row in rows:
            writer.writerow({**row, **values})
    temp_path.replace(csv_path)


def run(
    net,
    traffic_matrix,
    host_names,
    topology,
    duration_seconds,
    active_fractions,
    matrix_repetitions,
    traffic_name,
    traffic_builder,
    traffic_parameters,
    output_dir,
    traffic_scope="tor",
    status=None,
    **parameters,
):
    metadata = topology.graph.get("failure_metadata")
    if not metadata:
        raise ValueError(
            "failure sweep needs transform_topology to run before the "
            "network build"
        )

    result = load_sweep.run(
        net,
        traffic_matrix,
        host_names,
        topology,
        duration_seconds,
        active_fractions,
        matrix_repetitions,
        traffic_name,
        traffic_builder,
        traffic_parameters,
        output_dir,
        traffic_scope=traffic_scope,
        status=status,
    )
    csv_path = Path(output_dir) / result["csv_file"]
    _append_failure_columns(csv_path, metadata)
    return {
        **result,
        "failure": metadata,
        "failure_csv_file": result["csv_file"],
    }
