"""Recompute a rate-search run from its log with volume-based delivery.

Runs made before the volume fix (iperf.py _received_bytes) measured delivery
with iperf's receive rate. That rate divides by the server's own clock, which
can run about 8% past the test with parallel streams, so lossless flows looked
like 92-96% and nothing passed the 95% threshold. The log keeps every flow's
full iperf3 JSON, so the run can be recomputed without Mininet:

    python3 extra_scripts/reanalyze_rate_search.py test-results/<batch>/<run>/

Assumes one flow per leaf pair (1 host per switch, matching traffic), which is
how the rate-search configs are set up.
"""

import json
import re
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from experiments import iperf  # noqa: E402

SECTION = re.compile(
    r"^--- Rate search: matrix (\d+)/\d+ \(seed (\d+)\), 1/([\d.]+) of full "
    r"rate, (\d+) flows ---$"
)
FLOW = re.compile(r"^--- Flow (\d+) (details|client output|ping output) ---$")


def sections(log_path):
    """Yield (matrix, seed, divisor, {flow_id: (offered, client_json)})."""
    current, flows, flow_id, kind, buffer = None, {}, None, None, []

    def close_flow():
        if flow_id is not None and kind == "client output":
            flows.setdefault(flow_id, {})["client"] = "".join(buffer)

    with open(log_path, encoding="utf-8", errors="replace") as handle:
        for line in handle:
            section = SECTION.match(line.rstrip("\n"))
            flow = FLOW.match(line.rstrip("\n"))
            if section or flow or line.startswith("--- Flow "):
                close_flow()
                buffer = []
            if section:
                if current:
                    yield (*current, flows)
                current = (
                    int(section.group(1)),
                    int(section.group(2)),
                    float(section.group(3)),
                )
                flows, flow_id, kind = {}, None, None
                continue
            if flow:
                flow_id, kind = int(flow.group(1)), flow.group(2)
                continue
            if line.startswith("--- Flow "):
                flow_id, kind = None, None
                continue
            if kind == "details":
                match = re.search(r"offered_mbps=([\d.e+-]+)", line)
                if match:
                    flows.setdefault(flow_id, {})["offered"] = float(
                        match.group(1)
                    )
            elif kind == "client output":
                buffer.append(line)
        close_flow()
    if current:
        yield (*current, flows)


def delivered_fraction(offered, client_text, duration_seconds):
    try:
        # The runner's reader skips warnings printed before the JSON.
        data = iperf._iperf_json(client_text, 0, "rate-search.log")
    except (iperf.IperfResultError, ValueError):
        return None
    received = iperf._received_bytes(data)
    if received is None:
        return None
    return min(1.0, received * 8 / duration_seconds / 1e6 / offered)


def main():
    run_dir = Path(sys.argv[1])
    threshold = float(sys.argv[2]) if len(sys.argv) > 2 else 0.95
    results = json.loads((run_dir / "results.json").read_text())
    search = next(
        e for e in results["experiments"]
        if e["name"] == "Oversubscription rate search"
    )
    duration = search["parameters"]["duration_seconds"]
    best = {}
    passing = {}
    print(f"{run_dir.name}: threshold {threshold:.0%}, duration {duration}s")
    for matrix, seed, divisor, flows in sections(run_dir / "rate-search.log"):
        fractions = [
            delivered_fraction(f.get("offered"), f.get("client", ""), duration)
            if f.get("offered") else None
            for f in flows.values()
        ]
        failed = sum(value is None for value in fractions)
        worst = None if failed else min(fractions)
        passed = worst is not None and worst >= threshold
        if worst is not None:
            best[matrix] = max(best.get(matrix, 0), worst / divisor)
        if passed:
            passing[matrix] = min(passing.get(matrix, divisor), divisor)
        print(
            f"  matrix {matrix} (seed {seed}) 1/{divisor:g}: worst pair "
            + (f"{worst:.1%}" if worst is not None else "n/a")
            + f", {failed} failed, {'PASS' if passed else 'fail'}"
        )
    for matrix in sorted(best):
        print(
            f"  matrix {matrix}: passing divisor {passing.get(matrix)}, "
            f"estimated ratio {1 / best[matrix]:.2f}"
        )
    estimates = [1 / value for value in best.values()]
    worst_passing = (
        max(passing.values()) if passing and len(passing) == len(best) else None
    )
    print(
        f"  => passing divisor (worst matrix) {worst_passing}, "
        "estimated ratio (worst matrix) "
        + (f"{max(estimates):.2f}" if estimates else "n/a")
    )


if __name__ == "__main__":
    main()
