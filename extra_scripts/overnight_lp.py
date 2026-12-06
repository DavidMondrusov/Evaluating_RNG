"""Run the Spraypoint max-concurrent-flow LP on a large RNG, e.g. overnight.

No root. Uses a lot of CPU, so do not run it at the same time as a Mininet
experiment. Each matching is saved as soon as it is solved, so stopping the
script early keeps the finished ones.

    nohup python3 -u extra_scripts/overnight_lp.py -n 500 -d 23 -p 4 -H 2 \
        > ~/rng-oversubscription/lp-n500.log 2>&1 &

Results: ~/rng-oversubscription/lp-n<n>-d<d>-p<p>-h<h>.json
"""

import argparse
import json
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from experiments.oversub_tests import max_concurrent_flow as mcf  # noqa: E402
from experiments.oversub_tests import oversubscription_model as model  # noqa: E402
from topologies import rng  # noqa: E402


def main():
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("-n", type=int, required=True)
    parser.add_argument("-d", type=int, required=True)
    parser.add_argument("-p", type=int, default=4)
    parser.add_argument("-H", type=int, default=2)
    parser.add_argument("--matchings", type=int, default=3)
    parser.add_argument("--seed", type=int, default=1)
    parser.add_argument("--topology-seed", type=int, default=1)
    args = parser.parse_args()

    out = Path.home() / "rng-oversubscription" / (
        f"lp-n{args.n}-d{args.d}-p{args.p}-h{args.H}.json"
    )
    topology = rng.build_topology(
        n=args.n,
        d=args.d,
        hosts_per_switch=1,
        host_link_mbps=10,
        fabric_link_mbps=10 / args.d,
        seed=args.topology_seed,
    )
    routing = {"name": "Spraypoint", "parameters": {"p": args.p, "h": args.H}}
    result = {
        "parameters": vars(args),
        "model": model.mesh_model(args.n, args.d, args.p, args.H)[
            "mesh_oversubscription_ratio"
        ],
        "matchings": [],
    }
    print(f"model {result['model']:.3f}; writing {out}", flush=True)
    for seed in range(args.seed, args.seed + args.matchings):
        started = time.time()
        analysis = mcf.analyze(
            topology, routing, matchings=1, seed=seed, traffic="pairs",
            modes=["spraypoint"],
        )
        row = analysis["rows"][0]
        row["wall_seconds"] = time.time() - started
        result["matchings"].append(row)
        ratios = [
            m["mesh_oversubscription_ratio"] for m in result["matchings"]
        ]
        result["worst_lp_ratio"] = max(ratios)
        out.write_text(json.dumps(result, indent=2) + "\n")
        print(
            f"seed {seed}: LP ratio {row['mesh_oversubscription_ratio']:.3f} "
            f"in {row['wall_seconds'] / 60:.0f} min",
            flush=True,
        )
    print("done", flush=True)


if __name__ == "__main__":
    main()
