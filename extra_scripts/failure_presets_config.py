"""Write the config for the failure experiments on the matched size presets.

The presets in ``static_results/topology-size-presets.json`` give an RNG, a
Clos fat-tree and an Azure Clos with the same number of ToRs and the same two
hosts per ToR. This script writes one run per ToR count, topology, failure
size and failure seed. Every run is a load sweep with a ``failure`` block, so
it measures packet loss at each active fraction before and after the failure
(see "Failure modeling" in the README).

    python3 extra_scripts/failure_presets_config.py

writes ``experiment-config.failure-presets.json``: 96 ToRs, 5% and 10% of
the switches failed, five failure seeds, matching traffic. Run it and
combine the seeds with:

    sudo ~/mininet-env/bin/python run_experiment.py --config experiment-config.failure-presets.json
    python3 summarize_failures.py test-results/batch-<time>-experiment-config.failure-presets

Other sizes and failures, for example a small trial:

    python3 extra_scripts/failure_presets_config.py --tors 12 --seeds 1 \\
        --output experiment-config.failure-presets-trial.json
"""

import argparse
import json
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
PRESETS = ROOT / "static_results" / "topology-size-presets.json"

# 16 streams per flow, 5 seconds and per_switch_hash are the settings the
# oversubscription rate search was validated with on these presets.
LOAD_SWEEP = {
    "name": "Load sweep",
    "duration_seconds": 5,
    "active_fractions": [0.2, 0.4, 0.6, 0.8, 1.0],
    "matrix_repetitions": 1,
    "streams_per_flow": 16,
}
MODE_NAMES = {"node": "switch", "link": "link"}


def build_runs(presets, tors, mode, fractions, seeds, traffic):
    """Return the runs, ordered so that each failure seed is complete in turn."""
    chosen = [
        preset
        for count in tors
        for preset in presets
        if preset["derived"]["tor_count"] == count
    ]
    missing = set(tors) - {preset["derived"]["tor_count"] for preset in chosen}
    if missing:
        raise ValueError(f"No preset has {sorted(missing)} ToRs")
    runs = []
    for seed in range(1, seeds + 1):
        for fraction in fractions:
            for preset in chosen:
                routing = preset["recommended_routing"]
                runs.append(
                    {
                        "name": (
                            f"{preset['id'].lower()}-"
                            f"{preset['derived']['tor_count']}tor-"
                            f"{MODE_NAMES[mode]}-{fraction * 100:g}pct-seed{seed}"
                        ),
                        "topology": preset["topology"],
                        "routing": {
                            "name": routing["name"],
                            "parameters": {
                                **routing.get("parameters", {}),
                                "per_switch_hash": True,
                            },
                        },
                        "traffic": {"name": traffic, "seed": 1},
                        "experiments": [LOAD_SWEEP],
                        "failure": {"mode": mode, "fraction": fraction, "seed": seed},
                    }
                )
    return runs


def main(argv=None):
    parser = argparse.ArgumentParser(
        description="Write the config for the failure experiments on the size presets."
    )
    parser.add_argument("--tors", type=int, nargs="+", default=[96],
                        help="ToR counts of the presets to use (default: 96)")
    parser.add_argument("--mode", choices=sorted(MODE_NAMES), default="node",
                        help="what fails: node (switches) or link (default: node)")
    parser.add_argument("--fractions", type=float, nargs="+", default=[0.05, 0.1],
                        help="share of the switches or links that fails (default: 0.05 0.1)")
    parser.add_argument("--seeds", type=int, default=5,
                        help="number of failure seeds, counted from 1 (default: 5)")
    parser.add_argument("--traffic", default="Matching host pairs",
                        help="traffic pattern (default: Matching host pairs)")
    parser.add_argument("--output", type=Path,
                        default=ROOT / "experiment-config.failure-presets.json")
    args = parser.parse_args(argv)

    presets = json.loads(PRESETS.read_text(encoding="utf-8"))["presets"]
    runs = build_runs(
        presets, args.tors, args.mode, args.fractions, args.seeds, args.traffic
    )
    args.output.write_text(json.dumps({"runs": runs}, indent=2) + "\n", encoding="utf-8")
    print(f"Wrote {len(runs)} runs to {args.output}")


if __name__ == "__main__":
    main()
