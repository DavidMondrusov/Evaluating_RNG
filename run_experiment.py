import argparse
import json
import math
import os
import platform
import socket
import sys
from datetime import datetime, timezone
from pathlib import Path
from collections.abc import Mapping

import fnss
import networkx
import mininet
from mininet.clean import cleanup as cleanup_mininet
from mininet.link import TCLink
from mininet.net import Mininet

import failures
from experiments import (
    failure_static,
    failure_sweep,
    iperf,
    load_sweep,
    path_length,
    shortest_path_length,
    static_experiment,
)

from experiments.oversub_tests import (
    max_concurrent_flow,
    oversubscription_model,
    rate_binary_search,
    rate_search,
)

from experiments import run_lock
from experiments.status import StatusLog
from routing import (
    DEFAULT_ROUTING,
    ROUTING_METHODS,
    configure as configure_routing,
    default_parameters as default_routing_parameters,
    get_controller_class,
)
from mininet_batch import BatchedOVSSwitch, stop_network
from tc_batch import BatchedTCIntf, batched_tc, flush_tc
from topologies import (
    azure_clos,
    generalized_fat_tree,
    jupiter,
    leaf_spine,
    rail_optimized,
    rng,
)
from traffic import _support, clique, hub, matching, uniform_random


ROOT = Path(__file__).resolve().parent
RESULTS_ROOT = ROOT / "test-results"
TOPOLOGIES = {
    "RNG random graph": {
        "builder": rng.build_topology,
        "parameters": dict(rng.DEFAULT_PARAMETERS),
        "validator": lambda parameters: rng.validate_parameters(**parameters),
        "prompts": ("n", "d", "hosts_per_switch"),
    },
    "Clos fat-tree": {
        "builder": generalized_fat_tree.build_topology,
        "parameters": dict(generalized_fat_tree.DEFAULT_PARAMETERS),
        "validator": generalized_fat_tree.validate_parameters,
        "prompts": ("radix", "tors"),
    },
    "Azure Clos": {
        "builder": azure_clos.build_topology,
        "parameters": dict(azure_clos.DEFAULT_PARAMETERS),
        "validator": azure_clos.validate_parameters,
        "prompts": (
            "podsets",
            "pods_per_podset",
            "tors_per_pod",
            "servers_per_tor",
            "tier1_per_pod",
            "spines_per_podset",
        ),
    },
    "Leaf-spine Clos": {
        "builder": leaf_spine.build_topology,
        "parameters": dict(leaf_spine.DEFAULT_PARAMETERS),
        "validator": leaf_spine.validate_parameters,
        "prompts": (
            "leaves",
            "spines",
            "hosts_per_leaf",
            "leaf_oversubscription",
        ),
    },
    "Jupiter direct-connect": {
        "builder": jupiter.build_topology,
        "parameters": dict(jupiter.DEFAULT_PARAMETERS),
        "validator": lambda parameters: jupiter.validate_parameters(
            **parameters
        ),
        "prompts": (
            "blocks",
            "middle_blocks",
            "tors_per_block",
            "hosts_per_tor",
        ),
    },
    "Rail-optimized": {
        "builder": rail_optimized.build_topology,
        "parameters": dict(rail_optimized.DEFAULT_PARAMETERS),
        "validator": lambda parameters: rail_optimized.validate_parameters(
            **parameters
        ),
        "prompts": (
            "scalable_units",
            "servers_per_unit",
            "gpus_per_server",
            "spine_count",
        ),
    },
}
TRAFFIC_MODELS = {
    "Matching host pairs": {
        "builder": matching.build_traffic,
        "parameters": {"demand_mbps": 1.0, "seed": 1},
        "scope": "tor",
    },
    "Hub": {
        "builder": hub.build_traffic,
        "parameters": {"demand_mbps": 1.0, "seed": 1},
        "scope": "tor",
    },
    "Clique": {
        "builder": clique.build_traffic,
        "parameters": {"demand_mbps": 1.0, "seed": 1},
        "scope": "tor",
    },
    "Uniform random host pairs": {
        "builder": uniform_random.build_traffic,
        "parameters": {"flow_count": 8, "demand_mbps": 1.0, "seed": 1},
        "scope": "host",
    },
}
EXPERIMENTS = {
    "Load sweep": {
        "runner": load_sweep.run,
        "parameters": {
            "duration_seconds": 5,
            "active_fractions": [index / 10 for index in range(1, 11)],
            "matrix_repetitions": 1,
            "streams_per_flow": 1,
            "rate_divisor": 1,
            "wait_for_empty_queues": False,
        },
        "requires_network": True,
        "needs_topology": True,
        "needs_traffic_model": True,
    },
    "Static topology analysis": {
        "runner": static_experiment.run,
        "parameters": {
            "pair_sample": static_experiment.DEFAULT_PAIR_SAMPLE,
            "pair_seed": static_experiment.DEFAULT_PAIR_SEED,
        },
        "requires_network": False,
    },
    "Static failure test": {
        "runner": failure_static.run,
        "parameters": dict(failure_static.DEFAULT_PARAMETERS),
        "requires_network": False,
    },
    "Failure sweep": {
        "runner": failure_sweep.run,
        "topology_transform": failure_sweep.transform_topology,
        "parameters": dict(failure_sweep.DEFAULT_PARAMETERS),
        "requires_network": True,
        "needs_topology": True,
        "needs_traffic_model": True,
    },
    "Spraypoint path length distribution": {
        "runner": path_length.run,
        "parameters": {},
        "requires_network": False,
        "needs_routing": True,
    },
    "ECMP shortest path length distribution": {
        "runner": shortest_path_length.run,
        "parameters": {},
        "requires_network": False,
    },
    "RNG oversubscription model": {
        "runner": oversubscription_model.run,
        "parameters": {},
        "requires_network": False,
        "needs_routing": True,
    },
    "Max-concurrent-flow LP": {
        "runner": max_concurrent_flow.run,
        "parameters": dict(max_concurrent_flow.DEFAULT_PARAMETERS_LP),
        "requires_network": False,
        "needs_routing": True,
    },
    "UDP per-flow probe": {
        "runner": iperf.run,
        "parameters": {"duration_seconds": 5, "concurrent": False},
        "requires_network": True,
        "uses_traffic_demand": True,
        "needs_traffic_seed": True,
    },
    "Oversubscription rate search": {
        "runner": rate_search.run,
        "parameters": dict(rate_search.DEFAULT_PARAMETERS),
        "requires_network": True,
        "needs_topology": True,
        "needs_traffic_model": True,
    },
    "Oversubscription binary search": {
        "runner": rate_binary_search.run,
        "parameters": dict(rate_binary_search.DEFAULT_PARAMETERS),
        "requires_network": True,
        "needs_topology": True,
        "needs_traffic_model": True,
    },
}
EXPERIMENT_LABELS = {
    "Load sweep": "sweep",
    "Oversubscription rate search": "rate",
    "Oversubscription binary search": "bsearch",
    "Static topology analysis": "static",
    "Static failure test": "fail",
    "Failure sweep": "fsweep",
    "Spraypoint path length distribution": "paths",
    "RNG oversubscription model": "osmodel",
    "Max-concurrent-flow LP": "mcf",
    "UDP per-flow probe": "iperf",
}
TOPOLOGY_LABELS = {
    "RNG random graph": "rng",
    "Clos fat-tree": "clos",
    "Azure Clos": "az",
    "Leaf-spine Clos": "lsp",
    "Jupiter direct-connect": "jup",
    "Rail-optimized": "rail",
}
ROUTING_LABELS = {
    "ECMP shortest path": "ecmp",
    "Spraypoint": "spray",
}
DEFAULT_TOPOLOGY = next(iter(TOPOLOGIES))
DEFAULT_TRAFFIC = next(iter(TRAFFIC_MODELS))
DEFAULT_EXPERIMENT = next(iter(EXPERIMENTS))


def choose_one(title, choices):
    options = list(choices)
    while True:
        print(f"\n{title}")
        for index, name in enumerate(options, start=1):
            print(f"  {index}. {name}")
        answer = input(f"{title}: ").strip()
        if answer.isdigit() and 1 <= int(answer) <= len(options):
            return options[int(answer) - 1]
        print("Enter one of the listed numbers.")


def choose_many(title, choices):
    options = list(choices)
    while True:
        print(f"\n{title}")
        for index, name in enumerate(options, start=1):
            print(f"  {index}. {name}")
        answer = input(
            f"{title} (comma-separated, or 'all'): "
        ).strip()
        if answer.lower() == "all":
            return options
        try:
            indexes = [int(value.strip()) for value in answer.split(",")]
        except ValueError:
            indexes = []
        if (
            indexes
            and len(indexes) == len(set(indexes))
            and all(1 <= index <= len(options) for index in indexes)
        ):
            return [options[index - 1] for index in indexes]
        print("Enter listed numbers separated by commas, or 'all'.")


def prompt_positive_int(prompt, default):
    while True:
        answer = input(f"{prompt} [{default}]: ").strip()
        if not answer:
            return default
        try:
            value = int(answer)
        except ValueError:
            value = 0
        if value > 0:
            return value
        print("Enter a positive integer.")


def prompt_positive_float(prompt, default):
    while True:
        answer = input(f"{prompt} [{default}]: ").strip()
        if not answer:
            return default
        try:
            value = float(answer)
        except ValueError:
            value = 0
        if value > 0 and math.isfinite(value):
            return value
        print("Enter a positive finite number.")


def prompt_integer(prompt, default):
    while True:
        answer = input(f"{prompt} [{default}]: ").strip()
        if not answer:
            return default
        try:
            return int(answer)
        except ValueError:
            print("Enter an integer.")


def prompt_bool(prompt, default):
    hint = "Y/n" if default else "y/N"
    while True:
        answer = input(f"{prompt} [{hint}]: ").strip().lower()
        if not answer:
            return default
        if answer in ("y", "yes"):
            return True
        if answer in ("n", "no"):
            return False
        print("Enter yes or no.")


def require_mapping(value, location, allowed_keys):
    if not isinstance(value, Mapping):
        raise ValueError(f"{location} must be a JSON object")
    unknown_keys = set(value) - set(allowed_keys)
    if unknown_keys:
        raise ValueError(
            f"{location} contains unknown field(s): "
            + ", ".join(sorted(unknown_keys))
        )
    return value


def normalize_run_config(config, location):
    config = require_mapping(
        config,
        location,
        {"name", "topology", "routing", "traffic", "experiments", "failure"},
    )
    name = config.get("name")
    if name is not None and (not isinstance(name, str) or not name.strip()):
        raise ValueError(f"{location}.name must be a non-empty string")

    routing_config = require_mapping(
        config.get("routing", {}),
        f"{location}.routing",
        {"name", "parameters"},
    )
    routing_name = routing_config.get("name", DEFAULT_ROUTING)
    if not isinstance(routing_name, str) or routing_name not in ROUTING_METHODS:
        raise ValueError(
            f"{location}.routing.name must be one of: "
            + ", ".join(ROUTING_METHODS)
        )
    # Optional keys (e.g. per_switch_hash) are accepted but only appear in
    # the normalized parameters when given, so existing results keep their shape.
    optional_routing_parameters = getattr(
        ROUTING_METHODS[routing_name], "OPTIONAL_PARAMETERS", ()
    )
    routing_parameters = require_mapping(
        routing_config.get("parameters", {}),
        f"{location}.routing.parameters",
        {
            *default_routing_parameters(routing_name),
            *optional_routing_parameters,
        },
    )
    routing_parameters = {
        **default_routing_parameters(routing_name),
        **routing_parameters,
    }
    if "per_switch_hash" in routing_parameters and not isinstance(
        routing_parameters["per_switch_hash"], bool
    ):
        raise ValueError(
            f"{location}.routing.parameters.per_switch_hash must be true or "
            "false"
        )
    if routing_name == "Spraypoint":
        for parameter in ("p", "h"):
            value = routing_parameters[parameter]
            if not isinstance(value, int) or isinstance(value, bool) or value < 1:
                raise ValueError(
                    f"{location}.routing.parameters.{parameter} must be a "
                    "positive integer"
                )
        levels = routing_parameters["l"]
        if levels is not None and (
            not isinstance(levels, int)
            or isinstance(levels, bool)
            or levels < 0
        ):
            raise ValueError(
                f"{location}.routing.parameters.l must be a non-negative "
                "integer or null"
            )
        hash_key = routing_parameters["hash_key"]
        if not isinstance(hash_key, str) or not hash_key:
            raise ValueError(
                f"{location}.routing.parameters.hash_key must be a "
                "non-empty string"
            )

    topology_config = config.get("topology", {})
    topology_config = require_mapping(
        topology_config,
        f"{location}.topology",
        {"name", "parameters"},
    )
    topology_name = topology_config.get("name", DEFAULT_TOPOLOGY)
    if not isinstance(topology_name, str) or topology_name not in TOPOLOGIES:
        raise ValueError(
            f"{location}.topology.name must be one of: "
            + ", ".join(TOPOLOGIES)
        )
    topology_parameters = topology_config.get("parameters", {})
    topology_parameters = require_mapping(
        topology_parameters,
        f"{location}.topology.parameters",
        TOPOLOGIES[topology_name]["parameters"],
    )
    explicit_host_mode = "host_mode" in topology_parameters
    topology_parameters = {
        **TOPOLOGIES[topology_name]["parameters"],
        **topology_parameters,
    }
    try:
        TOPOLOGIES[topology_name]["validator"](topology_parameters)
    except ValueError as error:
        raise ValueError(
            f"{location}.topology.parameters: {error}"
        ) from error

    raw_traffic = config.get("traffic", {})
    if not isinstance(raw_traffic, Mapping):
        raise ValueError(f"{location}.traffic must be a JSON object")
    traffic_name = raw_traffic.get("name", DEFAULT_TRAFFIC)
    if not isinstance(traffic_name, str) or traffic_name not in TRAFFIC_MODELS:
        raise ValueError(
            f"{location}.traffic.name must be one of: "
            + ", ".join(TRAFFIC_MODELS)
        )
    traffic_parameters = TRAFFIC_MODELS[traffic_name]["parameters"]
    traffic_config = require_mapping(
        raw_traffic,
        f"{location}.traffic",
        {"name", "scope", *traffic_parameters},
    )
    traffic_scope = traffic_config.get(
        "scope", TRAFFIC_MODELS[traffic_name]["scope"]
    )
    if traffic_scope not in ("host", "tor"):
        raise ValueError(f"{location}.traffic.scope must be 'host' or 'tor'")
    stub_for_tor_traffic = (
        "host_mode" in TOPOLOGIES[topology_name]["parameters"]
        and traffic_scope == "tor"
        and not explicit_host_mode
    )
    traffic_config = {**traffic_config, "scope": traffic_scope}
    traffic_parameters = {
        **traffic_parameters,
        **{
            key: value
            for key, value in traffic_config.items()
            if key not in ("name", "scope")
        },
    }
    if "flow_count" in traffic_parameters:
        flow_count = traffic_parameters["flow_count"]
        if (
            not isinstance(flow_count, int)
            or isinstance(flow_count, bool)
            or flow_count < 1
        ):
            raise ValueError(f"{location}.traffic.flow_count must be a positive integer")
    demand_mbps = traffic_parameters["demand_mbps"]
    if (
        not isinstance(demand_mbps, (int, float))
        or isinstance(demand_mbps, bool)
        or not math.isfinite(demand_mbps)
        or demand_mbps <= 0
    ):
        raise ValueError(
            f"{location}.traffic.demand_mbps must be a positive finite number"
        )
    seed = traffic_parameters["seed"]
    if not isinstance(seed, int) or isinstance(seed, bool):
        raise ValueError(f"{location}.traffic.seed must be an integer")

    raw_experiments = config.get("experiments", [{"name": DEFAULT_EXPERIMENT}])
    if not isinstance(raw_experiments, list) or not raw_experiments:
        raise ValueError(f"{location}.experiments must be a non-empty list")
    experiments = []
    for index, raw_experiment in enumerate(raw_experiments, start=1):
        experiment_location = f"{location}.experiments[{index}]"
        experiment_name = (
            raw_experiment.get("name", DEFAULT_EXPERIMENT)
            if isinstance(raw_experiment, Mapping)
            else DEFAULT_EXPERIMENT
        )
        if (
            not isinstance(experiment_name, str)
            or experiment_name not in EXPERIMENTS
        ):
            raise ValueError(
                f"{experiment_location}.name must be one of: "
                + ", ".join(EXPERIMENTS)
            )
        experiment_parameters = EXPERIMENTS[experiment_name]["parameters"]
        experiment_config = require_mapping(
            raw_experiment,
            experiment_location,
            {"name", *experiment_parameters},
        )
        parameters = {
            **experiment_parameters,
            **{
                key: value
                for key, value in experiment_config.items()
                if key != "name"
            },
        }
        if "duration_seconds" in parameters:
            duration_seconds = parameters["duration_seconds"]
            if (
                not isinstance(duration_seconds, int)
                or isinstance(duration_seconds, bool)
                or duration_seconds < 1
            ):
                raise ValueError(
                    f"{experiment_location}.duration_seconds must be a "
                    "positive integer"
                )
        if "concurrent" in parameters and not isinstance(
            parameters["concurrent"], bool
        ):
            raise ValueError(
                f"{experiment_location}.concurrent must be a boolean"
            )
        if "wait_for_empty_queues" in parameters and not isinstance(
            parameters["wait_for_empty_queues"], bool
        ):
            raise ValueError(
                f"{experiment_location}.wait_for_empty_queues must be a boolean"
            )
        if "active_fractions" in parameters:
            fractions = parameters["active_fractions"]
            if not isinstance(fractions, list) or not fractions:
                raise ValueError(
                    f"{experiment_location}.active_fractions must be a "
                    "non-empty list"
                )
            for fraction in fractions:
                if (
                    not isinstance(fraction, (int, float))
                    or isinstance(fraction, bool)
                    or not math.isfinite(fraction)
                    or not 0 < fraction <= 1
                ):
                    raise ValueError(
                        f"{experiment_location}.active_fractions values must "
                        "be numbers greater than 0 and at most 1"
                    )
        if "matrix_repetitions" in parameters:
            repetitions = parameters["matrix_repetitions"]
            if (
                not isinstance(repetitions, int)
                or isinstance(repetitions, bool)
                or repetitions < 1
            ):
                raise ValueError(
                    f"{experiment_location}.matrix_repetitions must be a "
                    "positive integer"
                )
        if experiment_name == "Oversubscription rate search":
            rate_search.validate_parameters(parameters, experiment_location)
        if experiment_name == "Oversubscription binary search":
            rate_binary_search.validate_parameters(
                parameters, experiment_location
            )
        if "streams_per_flow" in parameters:
            streams = parameters["streams_per_flow"]
            # iperf3 accepts at most 128 parallel streams (-P).
            if (
                not isinstance(streams, int)
                or isinstance(streams, bool)
                or not 1 <= streams <= 128
            ):
                raise ValueError(
                    f"{experiment_location}.streams_per_flow must be an "
                    "integer from 1 to 128"
                )
        if "rate_divisor" in parameters:
            divisor = parameters["rate_divisor"]
            if (
                not isinstance(divisor, (int, float))
                or isinstance(divisor, bool)
                or not math.isfinite(divisor)
                or divisor < 1
            ):
                raise ValueError(
                    f"{experiment_location}.rate_divisor must be a number "
                    "of at least 1"
                )
        experiments.append(
            {"name": experiment_name, "parameters": parameters}
        )

    if (
        any(
            EXPERIMENTS[experiment["name"]].get("needs_routing")
            for experiment in experiments
        )
        and routing_name != "Spraypoint"
    ):
        raise ValueError(
            f"{location}.routing.name must be 'Spraypoint' when any of these "
            "experiments is selected: "
            + ", ".join(
                name for name, definition in EXPERIMENTS.items()
                if definition.get("needs_routing")
            )
        )

    # Stub hosts exist to represent a leaf's aggregate traffic as one host,
    # so only a run that actually generates traffic needs them; a static-only
    # run keeps the topology's own host model.
    if stub_for_tor_traffic and any(
        EXPERIMENTS[experiment["name"]]["requires_network"]
        for experiment in experiments
    ):
        topology_parameters["host_mode"] = "stub"

    if (
        topology_parameters.get("host_mode") == "stub"
        and traffic_scope != "tor"
    ):
        raise ValueError(
            f"{location}.traffic.scope must be 'tor' when the topology "
            "uses stub hosts"
        )

    return {
        "name": name.strip() if name else None,
        "routing": {"name": routing_name, "parameters": routing_parameters},
        "topology": {"name": topology_name, "parameters": topology_parameters},
        "traffic": {
            "name": traffic_name,
            "scope": traffic_scope,
            **traffic_parameters,
        },
        "experiments": experiments,
        "failure": (
            None
            if config.get("failure") is None
            else normalize_failure(
                config["failure"],
                topology_name,
                routing_name,
                experiments,
                f"{location}.failure",
            )
        ),
    }


def normalize_failure(failure, topology_name, routing_name, experiments, location):
    failure = require_mapping(
        failure, location, {"mode", "count", "fraction", "seed"}
    )
    if (topology_name, routing_name) not in failures.SUPPORTED:
        supported = "; ".join(
            f"{topology} with {routing}"
            for topology, routing in sorted(failures.SUPPORTED)
        )
        raise NotImplementedError(
            f"Failures are not modeled for {topology_name} with "
            f"{routing_name}. Supported: {supported}."
        )
    mode = failure.get("mode")
    if mode not in failures.MODES:
        raise ValueError(f"{location}.mode must be \"node\" or \"link\"")
    if "count" in failure and "fraction" in failure:
        raise ValueError(f"{location}: give \"count\" or \"fraction\", not both")
    if "fraction" in failure:
        fraction = failure["fraction"]
        if (
            not isinstance(fraction, (int, float))
            or isinstance(fraction, bool)
            or not 0 < fraction <= 1
        ):
            raise ValueError(
                f"{location}.fraction must be a number above 0 and at most 1"
            )
        size = {"fraction": float(fraction)}
    else:
        count = failure.get("count", 1)
        if not isinstance(count, int) or isinstance(count, bool) or count < 1:
            raise ValueError(f"{location}.count must be a positive integer")
        size = {"count": count}
    seed = failure.get("seed", 1)
    if not isinstance(seed, int) or isinstance(seed, bool):
        raise ValueError(f"{location}.seed must be an integer")
    for experiment in experiments:
        if experiment["name"] in ("Static failure test", "Failure sweep"):
            raise ValueError(
                f"{location}: remove either the \"failure\" block or the "
                f"{experiment['name']} experiment. That experiment removes "
                "failed links or switches of its own, so the run would "
                "have both failures."
            )
        if (
            experiment["name"] == "UDP per-flow probe"
            and not experiment["parameters"]["concurrent"]
        ):
            raise ValueError(
                f"{location}: set \"concurrent\": true on the UDP per-flow "
                "probe. Without it, the probe stops at the first flow that "
                "fails, for example a flow whose host lost its switch."
            )
    return {"mode": mode, **size, "seed": seed}


def load_config(path):
    try:
        with Path(path).open(encoding="utf-8") as config_file:
            config = json.load(config_file)
    except json.JSONDecodeError as error:
        raise ValueError(
            f"Invalid JSON in {path} at line {error.lineno}, "
            f"column {error.colno}: {error.msg}"
        ) from error
    config = require_mapping(config, "config", {"runs"})
    runs = config.get("runs")
    if not isinstance(runs, list) or not runs:
        raise ValueError("config.runs must be a non-empty list")
    return [
        normalize_run_config(run, f"config.runs[{index}]")
        for index, run in enumerate(runs, start=1)
    ]


def _slug(text, fallback="run"):
    cleaned = "".join(
        character if character.isalnum() or character in "-_." else "-"
        for character in str(text)
    ).strip("-_.")
    while "--" in cleaned:
        cleaned = cleaned.replace("--", "-")
    return cleaned or fallback


def run_directory_label(config):
    experiments = "-".join(
        EXPERIMENT_LABELS.get(
            experiment["name"], _slug(experiment["name"], "test")
        )
        for experiment in config["experiments"]
    )
    topology = TOPOLOGY_LABELS.get(
        config["topology"]["name"], _slug(config["topology"]["name"], "topo")
    )
    parts = [part for part in (experiments, topology) if part]
    if any(
        EXPERIMENTS[experiment["name"]].get("requires_network")
        or EXPERIMENTS[experiment["name"]].get("needs_routing")
        for experiment in config["experiments"]
    ):
        routing = ROUTING_LABELS.get(
            config["routing"]["name"], _slug(config["routing"]["name"], "route")
        )
        if routing:
            parts.append(routing)
    return "-".join(parts) or "run"


def create_run_directory(parent=None, name=None):
    RESULTS_ROOT.mkdir(parents=True, exist_ok=True)
    run_id = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%S%fZ")
    if parent is None:
        run_dir = RESULTS_ROOT / (f"{name}-{run_id}" if name else run_id)
    else:
        parent.mkdir(parents=True, exist_ok=True)
        run_dir = parent / (name or f"run-{run_id}")
    run_dir.mkdir()
    return run_id, run_dir


def create_batch_directory(config_path):
    RESULTS_ROOT.mkdir(parents=True, exist_ok=True)
    stamp = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%S%fZ")
    batch_dir = RESULTS_ROOT / f"batch-{stamp}-{_slug(config_path.stem, 'config')}"
    batch_dir.mkdir()
    return batch_dir


def write_summary(path, summary):
    path.write_text(
        json.dumps(summary, indent=2, sort_keys=True) + "\n",
        encoding="utf-8",
    )


def topology_snapshot(topology):
    return {
        "node_count": topology.number_of_nodes(),
        "edge_count": topology.number_of_edges(),
        "nodes": [
            {"id": str(node), "attributes": attributes}
            for node, attributes in topology.nodes(data=True)
        ],
        "edges": [
            {
                "source": str(source),
                "target": str(destination),
                "attributes": attributes,
            }
            for source, destination, attributes in topology.edges(data=True)
        ],
    }


class _QuietTCIntf(BatchedTCIntf):
    """Keep the HTB quantum near 100 KB so tc stops warning about r2q.

    Inherits BatchedTCIntf, so inside ``batched_tc()`` the (adjusted) tc
    commands of root-namespace interfaces are queued and applied with one
    ``tc -batch`` per flush (see tc_batch.py); outside it, it behaves like
    TCIntf.
    """

    def bwCmds(self, *args, **kwargs):
        cmds, parent = super().bwCmds(*args, **kwargs)
        bandwidth = kwargs.get("bw", args[0] if args else None)
        if bandwidth:
            r2q = max(1, round(float(bandwidth) * 1.25))
            cmds = [
                command.replace(
                    "htb default 1", f"htb default 1 r2q {r2q}"
                )
                if "qdisc add" in command and "htb" in command
                else command
                for command in cmds
            ]
        return cmds, parent


class _QuietTCLink(TCLink):
    def __init__(self, *args, **kwargs):
        kwargs.setdefault("cls1", _QuietTCIntf)
        kwargs.setdefault("cls2", _QuietTCIntf)
        super().__init__(*args, **kwargs)


def to_mininet_topology(topology):
    """Convert an FNSS topology to a Mininet Topo, keeping link buffer sizes.

    FNSS stores buffer sizes in the "buffer" link attribute, but
    fnss.to_mininet only reads "buffer_size", so it silently drops them.
    Copy each buffer into the link's max_queue_size, which TCLink applies as
    the netem queue limit (in packets) on both interfaces.
    """
    mininet_topology = fnss.to_mininet(topology, relabel_nodes=True)
    if topology.graph.get("buffer_unit") != "packets":
        # max_queue_size counts packets; fnss.to_mininet discards other units.
        return mininet_topology

    # Same relabeling as fnss.to_mininet: sorted hosts h1.., sorted switches s1..
    mininet_names = {}
    for node_type, prefix in (("host", "h"), ("switch", "s")):
        nodes = sorted(
            node for node, attributes in topology.nodes(data=True)
            if attributes.get("type") == node_type
        )
        for index, node in enumerate(nodes, start=1):
            mininet_names[node] = f"{prefix}{index}"

    for source, target, attributes in topology.edges(data=True):
        if "buffer" in attributes:
            link_info = mininet_topology.linkInfo(
                mininet_names[source], mininet_names[target]
            )
            link_info.setdefault("max_queue_size", int(attributes["buffer"]))
    return mininet_topology


def prompt_spraypoint_parameters(defaults):
    """Ask for Spraypoint's p and h; Enter keeps the default shown."""
    print(
        "Spraypoint parameters (press Enter to keep the default):\n"
        "  p = waypoints each node picks per level\n"
        "  h = next hops kept per pointing decision"
    )
    parameters = dict(defaults)
    parameters["p"] = prompt_positive_int("Spraypoint p", defaults["p"])
    parameters["h"] = prompt_positive_int("Spraypoint h", defaults["h"])
    return parameters


def interactive_config():
    print("Network experiment runner")
    # Experiments come first: the selected ones decide which follow-up menus
    # are needed (routing for path length, routing and traffic for a Mininet
    # run), so topology is prompted with that already known.
    experiment_names = choose_many("Choose experiments to run", EXPERIMENTS)
    topology_name = choose_one("Choose a topology", TOPOLOGIES)
    topology_parameters = dict(TOPOLOGIES[topology_name]["parameters"])
    for parameter_name in TOPOLOGIES[topology_name].get("prompts", ()):
        default = topology_parameters[parameter_name]
        label = parameter_name.replace("_", " ").capitalize()
        if parameter_name == "leaf_oversubscription":
            value = prompt_positive_float(
                "Leaf host-to-uplink oversubscription ratio", default
            )
        elif isinstance(default, int):
            value = prompt_positive_int(label, default)
        else:
            value = prompt_positive_float(label, default)
        topology_parameters[parameter_name] = value
    network_required = any(
        EXPERIMENTS[name]["requires_network"] for name in experiment_names
    )
    needs_spraypoint = any(
        EXPERIMENTS[name].get("needs_routing") for name in experiment_names
    )

    # Traffic only shapes a Mininet run; a static topology analysis reads the
    # topology alone and asks for nothing. Path length analysis is static but
    # reads Spraypoint's pointing rules, so it pins routing to Spraypoint.
    routing_name = DEFAULT_ROUTING
    traffic = None
    if needs_spraypoint:
        routing_name = "Spraypoint"
        required_by = ", ".join(
            name for name in experiment_names
            if EXPERIMENTS[name].get("needs_routing")
        )
        print(f"\nRouting: Spraypoint (required by {required_by})")
    elif network_required:
        routing_name = choose_one("Choose a routing option", ROUTING_METHODS)
    if network_required:
        traffic_name = choose_one("Choose a traffic model", TRAFFIC_MODELS)
        traffic_scope = TRAFFIC_MODELS[traffic_name]["scope"]
        if "host_mode" in TOPOLOGIES[topology_name]["parameters"]:
            topology_parameters["host_mode"] = (
                "stub" if traffic_scope == "tor" else "server"
            )
        traffic_defaults = TRAFFIC_MODELS[traffic_name]["parameters"]
        traffic = {
            "name": traffic_name,
            "scope": traffic_scope,
            "demand_mbps": traffic_defaults["demand_mbps"],
            "seed": traffic_defaults["seed"],
        }
        if "flow_count" in traffic_defaults:
            traffic["flow_count"] = prompt_positive_int(
                "Number of traffic flows", traffic_defaults["flow_count"]
            )
        if any(
            EXPERIMENTS[name].get("uses_traffic_demand")
            for name in experiment_names
        ):
            if traffic_scope == "host":
                traffic["demand_mbps"] = prompt_positive_float(
                    "Demand per flow (Mbps)", traffic_defaults["demand_mbps"]
                )
            traffic["seed"] = prompt_integer(
                "Random seed", traffic_defaults["seed"]
            )

    routing_parameters = default_routing_parameters(routing_name)
    if routing_name == "Spraypoint":
        routing_parameters = prompt_spraypoint_parameters(routing_parameters)

    experiments = []
    for experiment_name in experiment_names:
        parameters = EXPERIMENTS[experiment_name]["parameters"]
        experiment = {"name": experiment_name}
        if "duration_seconds" in parameters:
            experiment["duration_seconds"] = prompt_positive_int(
                "UDP iperf duration per flow (seconds)", 5
            )
        if "concurrent" in parameters:
            experiment["concurrent"] = prompt_bool(
                "Run all flows concurrently", False
            )
        if "matrix_repetitions" in parameters:
            experiment["matrix_repetitions"] = prompt_positive_int(
                "Traffic matrices per active fraction", 1
            )
        experiments.append(experiment)

    config = {
        "topology": {
            "name": topology_name,
            "parameters": topology_parameters,
        },
        "routing": {
            "name": routing_name,
            "parameters": routing_parameters,
        },
        "experiments": experiments,
    }
    if traffic is not None:
        config["traffic"] = traffic
    return normalize_run_config(config, "interactive run")


def run_experiment(config, config_source=None, results_parent=None, run_label=None):
    topology_config = config["topology"]
    traffic_config = config["traffic"]
    if run_label is None and results_parent is None:
        run_label = run_directory_label(config)
    run_id, run_dir = create_run_directory(results_parent, run_label)
    status = StatusLog(run_dir / "status.log")
    status.note(
        f"run {config['name'] or run_id} "
        f"source={config_source or 'interactive'}"
    )
    with status.phase(
        "topology build",
        name=topology_config["name"],
        **topology_config["parameters"],
    ):
        topology = TOPOLOGIES[topology_config["name"]]["builder"](
            **topology_config["parameters"]
        )
    transforms = [
        experiment
        for experiment in config["experiments"]
        if EXPERIMENTS[experiment["name"]].get("topology_transform")
    ]
    if transforms:
        if len(config["experiments"]) > 1:
            raise ValueError(
                "an experiment with a topology transform must be the only "
                "experiment in the run"
            )
        transform_experiment = transforms[0]
        with status.phase(
            "topology transform", name=transform_experiment["name"]
        ):
            topology = EXPERIMENTS[transform_experiment["name"]][
                "topology_transform"
            ](topology, transform_experiment["parameters"])
    network_required = any(
        EXPERIMENTS[experiment["name"]]["requires_network"]
        for experiment in config["experiments"]
    )
    traffic_matrix = None
    traffic_flows = None
    if network_required:
        with status.phase(
            "traffic plan",
            model=traffic_config["name"],
            scope=traffic_config["scope"],
        ):
            builder = TRAFFIC_MODELS[traffic_config["name"]]["builder"]
            parameters = {
                key: traffic_config[key]
                for key in ("demand_mbps", "seed", "flow_count")
                if key in traffic_config
            }
            if traffic_config["scope"] == "host":
                traffic_matrix = builder(topology, **parameters)
                traffic_flows = {
                    flow_id: (source, destination, float(demand))
                    for flow_id, ((source, destination), demand) in enumerate(
                        traffic_matrix.flows().items(), start=1
                    )
                }
            else:
                leaves, hosts_by_leaf = _support.leaf_hosts(topology)
                traffic_matrix = builder(
                    _support.leaf_subgraph(topology, leaves), **parameters
                )
                traffic_flows = _support.expand_leaf_flows(
                    traffic_matrix,
                    topology,
                    hosts_by_leaf,
                    _support.host_capacity(topology),
                )
        status.note(
            f"traffic plan: {len(traffic_flows)} host flows from "
            f"{len(traffic_matrix)} matrix flows"
        )

    traffic_summary = None
    if traffic_matrix is not None:
        traffic_path = run_dir / "traffic-matrix.xml"
        fnss.write_traffic_matrix(traffic_matrix, str(traffic_path))
        traffic_summary = {
            "name": traffic_config["name"],
            "scope": traffic_config["scope"],
            "flow_count": len(traffic_flows),
            "matrix_flow_count": len(traffic_matrix),
            "demand_mbps": traffic_config["demand_mbps"],
            "seed": traffic_config["seed"],
            "volume_unit": traffic_matrix.attrib["volume_unit"],
            "file": traffic_path.name,
            "flows": [
                {
                    "source_node": str(source),
                    "destination_node": str(destination),
                    "demand_mbps": demand,
                }
                for source, destination, demand in traffic_flows.values()
            ],
        }

    summary = {
        "run_id": run_id,
        "status": "in_progress",
        "started_at": datetime.now(timezone.utc).isoformat(),
        "completed_at": None,
        "machine": socket.gethostname(),
        "working_directory": str(ROOT),
        "config_source": str(config_source) if config_source else "interactive",
        "run_name": config["name"],
        "software": {
            "python": sys.version,
            "platform": platform.platform(),
            "fnss": getattr(fnss, "__version__", "unknown"),
            "networkx": networkx.__version__,
            "mininet_module_path": mininet.__file__,
        },
        "topology": {
            "name": topology_config["name"],
            "parameters": topology_config["parameters"],
            **topology_snapshot(topology),
        },
        "routing": config["routing"],
        "routing_setup": None,
        "traffic": traffic_summary,
        "experiments": [],
    }
    summary_path = run_dir / "results.json"
    write_summary(summary_path, summary)

    def run_experiments(
        results, output_dir, phase_topology, traffic_topology, flows
    ):
        """Run every configured experiment and append its result to `results`.

        Network experiments send `flows` and plan any traffic of their own on
        `traffic_topology`. Experiments without a network analyze
        `phase_topology`, which leaves out failed parts.

        An experiment whose name occurs more than once in the run writes its
        files to `experiment-<position>` inside `output_dir`, so that the
        repeats do not overwrite each other's files.
        """
        names = [experiment["name"] for experiment in config["experiments"]]
        run_output_dir = output_dir
        for position, experiment_config in enumerate(
            config["experiments"], start=1
        ):
            experiment_name = experiment_config["name"]
            experiment_definition = EXPERIMENTS[experiment_name]
            folder = None
            output_dir = run_output_dir
            if names.count(experiment_name) > 1:
                folder = f"experiment-{position}"
                output_dir = run_output_dir / folder
                output_dir.mkdir(exist_ok=True)
            with status.phase("experiment", name=experiment_name):
                if experiment_definition["requires_network"]:
                    topology_arguments = (
                        {"topology": traffic_topology}
                        if experiment_definition.get("needs_topology")
                        else {}
                    )
                    if experiment_definition.get("needs_traffic_seed"):
                        topology_arguments["traffic_seed"] = traffic_config["seed"]
                    if experiment_definition.get("needs_traffic_model"):
                        topology_arguments.update(
                            {
                                "traffic_name": traffic_config["name"],
                                "traffic_builder": TRAFFIC_MODELS[
                                    traffic_config["name"]
                                ]["builder"],
                                "traffic_parameters": {
                                    key: traffic_config[key]
                                    for key in (
                                        "demand_mbps",
                                        "seed",
                                        "flow_count",
                                    )
                                    if key in traffic_config
                                },
                                "traffic_scope": traffic_config["scope"],
                            }
                        )
                    experiment_result = experiment_definition["runner"](
                        net,
                        flows,
                        host_names,
                        output_dir=output_dir,
                        status=status,
                        **topology_arguments,
                        **experiment_config["parameters"],
                    )
                else:
                    topology_arguments = (
                        {"routing": config["routing"]}
                        if experiment_definition.get("needs_routing")
                        else {}
                    )
                    experiment_result = experiment_definition["runner"](
                        phase_topology,
                        output_dir=output_dir,
                        **topology_arguments,
                        **experiment_config["parameters"],
                    )
            results.append(
                {
                    "name": experiment_name,
                    "parameters": experiment_config["parameters"],
                    **({"folder": folder} if folder else {}),
                    **experiment_result,
                }
            )
            write_summary(summary_path, summary)

    net = None
    network_needs_cleanup = False
    experiments_completed = False
    network_stopped = not network_required
    try:
        if not network_stopped:
            if os.geteuid() != 0:
                raise PermissionError(
                    "Mininet requires root privileges. Run this script with "
                    "the environment's Python executable via sudo."
                )

            with status.phase("mininet convert"):
                mininet_topology = to_mininet_topology(topology)
            host_nodes = sorted(
                node for node, attributes in topology.nodes(data=True)
                if attributes.get("type") == "host"
            )
            host_names = {
                node: f"h{index}"
                for index, node in enumerate(host_nodes, start=1)
            }
            with status.phase("mininet cleanup"):
                cleanup_mininet()
            # tc rescans every interface on each call, so batch it to keep
            # deploy time linear in the number of links (see tc_batch.py).
            # OVS add-port in net.start() clears the qdiscs; Mininet re-queues
            # them, hence the second flush.
            with batched_tc():
                with status.phase(
                    "mininet build",
                    nodes=topology.number_of_nodes(),
                    links=topology.number_of_edges(),
                ):
                    net = Mininet(
                        topo=mininet_topology,
                        link=_QuietTCLink,
                        switch=BatchedOVSSwitch,
                        controller=get_controller_class(
                            config["routing"]["name"]
                        ),
                        build=False,
                    )
                    network_needs_cleanup = True
                    network_stopped = False
                    net.build()
                    flush_tc()
                with status.phase("mininet start"):
                    net.start()
                    flush_tc()
            with status.phase(
                "routing configure", name=config["routing"]["name"]
            ):
                summary["routing_setup"] = configure_routing(
                    config["routing"]["name"],
                    net,
                    config["routing"]["parameters"],
                )
            write_summary(summary_path, summary)
        if config["failure"] is None:
            run_experiments(
                summary["experiments"], run_dir, topology, topology, traffic_flows
            )
        else:
            failed_switches, failed_links = failures.choose(
                topology, **config["failure"]
            )
            names = failures.mininet_names(topology)
            lost_hosts = failures.lost_hosts(topology, failed_switches)
            lost = {names[host] for host in lost_hosts}
            # After the failure, hosts on a failed switch send and receive
            # nothing, so the result describes the rest of the network. All
            # other traffic is the same as before (see
            # traffic/_support.py without_lost_hosts).
            rerouted_topology = topology.copy()
            rerouted_topology.graph["lost_hosts"] = lost_hosts
            rerouted_flows = traffic_flows and _support.without_lost_hosts(
                traffic_flows, rerouted_topology
            )
            summary["failure"] = {
                **config["failure"],
                # With "fraction", this is the number that was chosen.
                "count": len(
                    failed_switches
                    if config["failure"]["mode"] == "node"
                    else failed_links
                ),
                "failed_switches": [names[node] for node in failed_switches],
                "failed_links": [[names[u], names[v]] for u, v in failed_links],
                "lost_hosts": sorted(lost),
            }
            summary["phases"] = {phase: [] for phase in failures.PHASES}
            remaining = failures.surviving(
                topology, failed_switches, failed_links
            )
            for phase in failures.PHASES:
                if net is not None and phase == "rerouted":
                    with status.phase("failure apply", links=len(failed_links)):
                        failures.apply(net, topology, failed_links)
                    with status.phase(
                        "routing reconfigure", name=config["routing"]["name"]
                    ):
                        summary["rerouting_setup"] = configure_routing(
                            config["routing"]["name"],
                            net,
                            config["routing"]["parameters"],
                        )
                phase_dir = run_dir / phase
                phase_dir.mkdir()
                if phase == "intact":
                    run_experiments(
                        summary["phases"][phase],
                        phase_dir,
                        topology,
                        topology,
                        traffic_flows,
                    )
                else:
                    run_experiments(
                        summary["phases"][phase],
                        phase_dir,
                        remaining,
                        rerouted_topology,
                        rerouted_flows,
                    )
            summary["failure"]["summary"] = failures.summarize(
                summary["phases"], run_dir / "failure-summary.csv"
            )
            write_summary(summary_path, summary)
        experiments_completed = True
    finally:
        try:
            if network_needs_cleanup:
                with status.phase("mininet stop"):
                    summary["teardown"] = stop_network(net)
                network_stopped = True
        finally:
            active_exception = sys.exc_info()[1]
            summary["status"] = (
                "completed"
                if experiments_completed and network_stopped
                else "failed"
            )
            if active_exception is not None:
                summary["error"] = {
                    "type": type(active_exception).__name__,
                    "message": str(active_exception),
                }
            summary["completed_at"] = datetime.now(timezone.utc).isoformat()
            write_summary(summary_path, summary)
            status.note(f"run {summary['status']}")
            status.close()

    if summary["status"] == "completed":
        print(f"\nResults saved in {run_dir}")
    return run_dir


def main(argv=None):
    parser = argparse.ArgumentParser(description="Run Mininet network experiments.")
    parser.add_argument(
        "--config",
        type=Path,
        help="JSON file describing one or more runs; omit for interactive menus.",
    )
    parser.add_argument(
        "--wait",
        action="store_true",
        help="If another experiment run is in progress, wait for it to "
        "finish instead of stopping.",
    )
    args = parser.parse_args(argv)
    try:
        if args.config is None:
            config = interactive_config()
            with run_lock.experiment_lock("interactive", wait=args.wait):
                run_experiment(config)
            return 0

        config_path = args.config.expanduser().resolve()
        runs = load_config(config_path)
        # The lock covers the whole batch so nobody slips in between runs.
        # Static runs lock too: their CPU use skews a Mininet run's results.
        with run_lock.experiment_lock(config_path, wait=args.wait):
            return run_batch(runs, config_path)
    except run_lock.RunInProgress as busy:
        print(busy, file=sys.stderr)
        return 2


def run_batch(runs, config_path):
    batch_dir = create_batch_directory(config_path)
    print(f"\nResults folder: {batch_dir}")
    failures = 0
    for index, config in enumerate(runs, start=1):
        label = config["name"] or f"run {index}/{len(runs)}"
        run_label = f"{index:02d}-{_slug(config['name'], f'run-{index}')}"
        print(f"\n=== {label} ===")
        try:
            run_experiment(
                config,
                config_source=config_path,
                results_parent=batch_dir,
                run_label=run_label,
            )
        except Exception as error:
            failures += 1
            print(f"Run failed ({type(error).__name__}): {error}", file=sys.stderr)
    if failures:
        print(f"\n{failures} of {len(runs)} configured run(s) failed.", file=sys.stderr)
        print(f"Partial results in {batch_dir}", file=sys.stderr)
        return 1
    print(f"\nCompleted all {len(runs)} configured run(s).")
    print(f"Results in {batch_dir}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
