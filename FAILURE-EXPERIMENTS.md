# Failure experiments: design and options

A failure test should answer: **when one part of the fabric is gone, how much
of the offered load can the surviving topology still carry?** The load sweep
already defines that quantity, so this experiment should reuse its metric
rather than invent a second one.

This document covers the definitions, the options, the per-topology failure
scenarios, and an implementation plan. Nothing here is implemented yet.

## 0. Recommendation

- Four topologies: RNG, Leaf-spine Clos, Jupiter, Clos fat-tree. Rail-optimized is
  excluded for now because its links are hardcoded at 10 Mbps and it has no
  oversubscription knob.
- Primary mode: **pre-planned failure**. Remove the element from the FNSS
  topology, then build Mininet and routing on the surviving graph. This keeps
  the load-sweep metric well defined and does not measure control-plane speed.
- Metric: the load sweep's `oversubscription_ratio` for reachable ToR pairs,
  plus a separate availability fraction and a degradation factor against a
  paired no-failure baseline.
- Start with a static failure analysis (no Mininet), then an emulated failure
  sweep, then optionally post-failure reconvergence.

## 0.1 Which failures test the RNG claim

The paper's claim is not "RNG survives more failures". It is that expander
structure makes the **blast radius small** and the network hard to partition.
The supporting evidence is Fig. 12: the CDF of edge-disjoint path count (min
cut) across endpoint pairs. The counterexample is a fat tree, where "even a
single spine router failure halves the available capacity for most ToR pairs".

Prioritise failures that test blast radius:

1. **Single random fabric link** - the smallest failure. RNG should lose a
   little pair capacity and keep every ToR pair connected; a fat tree should
   lose a path but keep connectivity; Jupiter with one ToR uplink may isolate
   a whole ToR.
2. **k random fabric links** (k = 1, 2, 3, 5, 10% of links) - the graceful
   degradation curve. This is where edge expansion is supposed to show up.
3. **Single random switch** - a ToR/leaf failure isolates its hosts in every
   topology; a spine/core failure removes capacity in Leaf-spine/Clos; a Jupiter
   middle switch isolates a whole block. Compare blast radius, not just
   connectivity.
4. **Single upper-tier switch** (spine, core, aggregation, Jupiter middle) -
   the paper's explicit fat-tree counterexample. In a 4-spine Leaf-spine fabric one
   spine is 25% of uplink capacity, not 50%; to reproduce the paper's "halves
   capacity" scenario, compare against a 2-spine fat tree or fail 2 of 4.
5. **Adversarial min cut / all links of one switch** - the worst case. Use
   `networkx.edge_connectivity` and the minimum cut set, then fail that set.
6. **Capacity degradation** (halve a link rate instead of down) - separates
   "still connected but slower" from "disconnected".
7. **Random switch sets** - tests correlated blast radius as k grows.

Do not prioritise:

- Host failures: they are endpoint failures, identical in every fabric and
  only useful as a control.
- Failures beyond the minimum cut: everything disconnects; the result says
  nothing about topology design.
- Only one failure type: RNG's advantage is expected for many small,
  independent failures, not for a single large correlated one.

Important scale caveat: the paper's default is `d=64`; the current RNG point is
`d=3`, min cut 3, versus 4 spines in Leaf-spine and 2 in Clos. At that size RNG may
not beat the structured fabrics. Add a `d=6` or `d=8` RNG point (same ToR
count, adjusted fabric link rate) before concluding the claim fails.

## 0.2 One identical failure across all four topologies

Two events have the same meaning in RNG, Leaf-spine Clos, Jupiter and Clos:

1. **One ToR uplink link down** - a switch-to-switch link carrying a ToR's
   traffic. This is the primary comparable failure. In RNG it removes one of
   three fabric links; in Leaf-spine one of four leaf-to-spine links; in Clos one of two
   edge-aggregation links; in Jupiter the ToR has only one uplink, so the ToR
   becomes isolated. That asymmetry is a result, not a flaw in the test.
2. **One ToR switch down** - the ToR and its hosts disappear. This is the same
   event everywhere, but its meaning differs: in Leaf-spine, Clos and Jupiter a ToR
   is not a transit switch, so pairs between the remaining ToRs keep the same
   paths and capacity as baseline; in RNG every switch is also a transit
   switch, so the failure removes fabric capacity as well. It measures endpoint
   blast radius (one ToR, `h` hosts; Clos radix 4 has 2 hosts per ToR, the
   other three have 3) plus, for RNG only, transit loss. Report it as
   availability/blast radius, not as a like-for-like `r` comparison.

Recommended setup:

- Primary: one ToR uplink failure, same count and seed for every topology.
- Secondary: one ToR switch failure, reported as hosts/ToRs lost, availability,
  and for RNG the transit capacity loss; not a like-for-like `r` degradation.
- Separate, not identical: one upper-tier switch failure per topology (Leaf-spine
  spine, Clos core or aggregation, Jupiter middle block). RNG has no upper
  tier, so this cannot be made identical; it is the paper's fat-tree
  counterexample and belongs in its own scenario.

In the static test both cases are configured with `switch_layers`/`link_scope`
so the sampled element has the same role in each topology. In `Failure sweep`,
use `link_scope: "uplink"` for the primary case; a ToR switch failure needs a
baseline on the surviving ToR set, because the offered endpoints change.

## 1. What counts as a failure

| Failure | Remove | Endpoints affected |
|---|---|---|
| Fabric link | one switch-to-switch edge | none |
| ToR uplink | one edge from a ToR/leaf to the fabric | that ToR loses one path |
| Spine / middle switch | one spine (Leaf-spine/Clos) or middle-block switch (Jupiter) | none directly, but capacity drops |
| ToR / leaf switch | the switch and its host links | all hosts on that ToR |
| Host | one host and its host link | that host only |
| Correlated | all links of one switch, or a whole block/room | same as switch failure |

Two failures are equivalent across topologies only by **count and tier**, not
by capacity lost. Report the capacity loss separately from `Static topology
analysis` on the failed graph.

## 2. Metric: reuse the load-sweep definition

For a traffic matrix and an active ToR set, the load sweep computes, per
ordered leaf pair with offered load `O_p` and delivered `D_p`:

```
pair_fraction  f_p = min(1, D_p / O_p)
oversubscription_ratio r = 1 / min f_p        # same as load-sweep
aggregate_ratio = sum(O) / sum(D)
goodput = sum(D) / sum(O)
```

For failures add:

```
reachable_pairs      = pairs whose ToRs still have a path in the failed graph
unreachable_pairs    = pairs with a path in the baseline but not after failure
availability         = reachable_pairs / baseline_pairs
degradation_factor   = r_failed / r_baseline  (same pattern, seed, active set)
capacity_loss        = 1 - pair_capacity_min_failed / pair_capacity_min_baseline
```

Rules:

- Never let an unreachable pair become `inf`. It is not a measurement; it is
  availability. Compute `r` over reachable pairs, write `unreachable_pairs`
  and `availability` separately.
- Distinguish **measurement failure** from **unreachable**. A reachable pair
  whose iperf flow fails is `valid=False`; a pair with no path is unreachable
  and must be excluded from `r` by construction.
- Do a reachability check with `networkx.has_path` on the failed graph before
  choosing `r`, so unreachable pairs never reach the iperf path.
- Pair every failure point with a no-failure run on the **same active ToR set
  and seed**. Comparing against a full-topology baseline confounds the
  failure with a change in active nodes.

CSV columns (results first, same convention as the load sweep):

```
active_fraction, oversubscription_ratio, degradation_factor,
aggregate_offered_to_delivered_ratio, delivered_mbps, offered_mbps,
reachable_fraction, unreachable_pair_count, packet_loss_percent,
mean_loaded_rtt_ms, mean_idle_rtt_ms, failure_mode, failure_count,
failure_seed, failed_elements, measured_flow_count, failed_flow_count,
valid, matrix_repetitions
```

## 3. Routing modes

The current routing is static. There is no dynamic reconvergence, so the
failure test must say what routing runs on.

### Mode A — pre-planned failure (recommended)

1. Build the full topology.
2. Remove the failed element (or isolate it) from the FNSS graph.
3. Build the traffic matrix on the surviving ToRs.
4. Convert to Mininet and configure routing on the surviving graph.
5. Run the concurrent flows and compute the load-sweep metric.

Measures inherent topology resilience. No transient, no control plane. This is
the only mode that compares topologies cleanly.

### Mode B — fail after routing, no reconvergence

Build and route the full topology, then take the element down with
`net.configLinkStatus(a, b, 'down')` or `node.stop()`, and run the traffic
without recomputing routes. Paths that used the failed element blackhole.

Useful to show what a static-routing deployment does, but it mostly measures
"no reconvergence" rather than the topology.

### Mode C — fail after routing, then reconverge

Same as B, then recompute routing and measure the outage and the post-recovery
ratio. This needs code changes:

- ECMP `routing/ecmp.py:configure` reads `net.links` and clears all flows and
  groups before installing (`bundle_lines` starts with `flow delete` and
  `group delete group_id=all`), so re-running it replaces stale rules. But
  `net.links` still contains down links, so it must be given a pruned graph
  or the failed links must be removed from `net.links` first. Otherwise it
  will reinstall paths over the failed element.
- Spraypoint has `deployer.clear()` and `deploy_full_mesh()`, but its
  `FabricGraph` is also built from `net`, so the same pruning is required.
- Static ARP entries must be refreshed after reconvergence.
- Recovery time needs a definition: first successful ping, first flow above a
  throughput threshold, or all flows restored. Record timestamps in
  `status.log`.

Mode C measures the routing implementation as much as the topology. Do it as
a second phase, not the primary comparison.

## 4. What each topology does under a single failure

Computed on the matched point (RNG 12 ToRs / d=3 / 3 hosts; Leaf-spine 12 leaves x
4 spines / 3 hosts; Jupiter blocks=4, middle_blocks=1, tors_per_block=3, 3
hosts; Clos radix 4, 12 ToRs but 2 hosts per ToR). "Connectivity" is on the
switch graph.

| Topology | Switch node/edge connectivity | ToR/leaf switch down | Fabric link down | Spine/middle down |
|---|---|---|---|---|
| RNG n=12, d=3 | 3 / 3 | isolates its 3 hosts; the other 11 ToRs stay fully connected (0 pairs lost) | 0 ToR pairs disconnected; shortest path can stretch by up to 3 hops | same as any switch: isolates its 3 hosts |
| Leaf-spine 12x4 | 4 / 4 | isolates its 3 hosts; other 11 ToRs fully connected | 0 pairs disconnected; no path stretch (equal-length alternative spine) | 0 pairs disconnected; 25% of each leaf's uplink capacity lost |
| Jupiter B=4, M=1, T=3 | **1 / 1** | ToR's only uplink: removing it isolates that ToR (11 pairs lost); removing the ToR isolates 3 hosts | ToR uplink down isolates that ToR; a DCNI link keeps connectivity via another block but adds 1 hop | middle switch down isolates its whole block: 3 ToRs and 9 hosts, 30 of 66 ToR pairs |
| Clos radix 4 | 2 / 2 | edge switch down isolates its 2 hosts; other ToRs connected | 0 pairs disconnected; no stretch | core or aggregation switch down: 0 pairs disconnected |

Consequences for the experiment:

- Jupiter at `middle_blocks=1` is single-homed at the ToR level (one uplink)
  and has block-level connectivity 1. Any single middle-switch failure
  isolates a block. That is a real design property, not a bug; report it.
  If you want a meaningful multi-path failure test for Jupiter, use
  `blocks=4, middle_blocks=2, tors_per_block=3, hosts_per_tor=6` (72 hosts,
  2 paths) and state that it is a different point.
- RNG d=3 loses no connectivity under one link failure, but paths can get much
  longer, so capacity and latency, not reachability, are the interesting
  effects.
- Leaf-spine and Clos are built so that one spine/core/aggregation failure does not
  disconnect ToRs; the effect is capacity loss and hash redistribution.
- Azure Clos adds a third failure domain: each podset's spine plane. A
  spine failure inside a podset removes that podset's share of the
  inter-podset capacity but leaves the other podset intact; report
  cross-podset availability separately from intra-podset pairs.
- ToR/leaf failures change the set of endpoints. Handle them at `f=1` or
  rebuild the active set on the surviving ToRs; do not silently shrink `f`.

## 5. Traffic under failure

Three different questions, choose explicitly:

1. **Fixed matrix, endpoints survive** (link/spine/middle/DCNI failure):
   keep the matching/clique/hub exactly as in the baseline. This is the
   cleanest `r` comparison; only paths change.
2. **ToR failure**: the failed ToR cannot send or receive. Remove its hosts
   from the traffic plan, then either
   - keep the requested active count by promoting spare ToRs (record the
     replacements), or
   - run at `f=1` and report the effective active fraction after the loss.
   Do not compare a 12-ToR baseline with an 11-ToR failure row as if the
   offered load were the same.
3. **Partial failure inside the active set**: same as 2 for affected pairs.

Recommended rule: fabric-element failures at any `f`; ToR/host failures at
`f=1` only, or with an explicit active-set rebuild.

The traffic matrix must be built on the surviving topology, not on the full
topology with failed nodes masked later, otherwise row and column sums no
longer match local capacity.

## 6. Measurement procedure (Mode A)

For each topology, active fraction `f`, matching/clique/hub, seed, and failure
set:

1. Build the base topology.
2. Apply the failure spec -> failed FNSS topology.
3. `Static topology analysis` on the failed topology: switch count, pair
   capacity, edge-disjoint paths, reachability. Store it in `results.json`.
4. Build the traffic matrix on the surviving ToRs with the same builder and
   seed as the baseline.
5. Expand to host flows at full leaf capacity, as the load sweep does.
6. Mark pairs with no path as unreachable and exclude them from `r`.
7. Build Mininet from the failed topology, route, run all flows concurrently
   for `duration_seconds`, measure per flow.
8. Summarize with the load-sweep helper: per-pair fraction, `r`, aggregate
   ratio, goodput, loss, RTT, `valid`.
9. Repeat over `matrix_repetitions`, failure sets, and active fractions.
10. Join with the paired no-failure baseline: `python3
    compare_failure_sweep.py <batch-dir>` writes `failure-comparison.csv` with
    `degradation_factor = failed / base` per active fraction.

Failure sets should be sampled like matching seeds: `failure_seed` chooses the
set, `failure_sets` gives the count, and the report shows min/median/max over
sets. For single-element scenarios, the set is explicit.

## 7. Implementation options

### 7.1 Static-only first (implemented)

Implemented as `experiments/failure_static.py`, registry name
`Static failure test`, with `experiment-config.failure-static.json` as the
four-topology example. It writes `failure-summary.csv` and
`failure-pairs.csv`.

No Mininet, no root. For each failure set:

- remove the element from the topology,
- run `experiments/static_experiment.analyze`,
- compute pair capacity, edge-disjoint paths, and reachability,
- optionally run the future LP for `r`.

This gives a deterministic capacity/degradation table in seconds and tells
you which scenarios are worth emulating. It also produces the expected values
to validate the emulated runs against.

### 7.2 Emulated failure sweep (implemented, one failure set per run)

Implemented as `experiments/failure_sweep.py` with the `topology_transform`
hook in `run_experiment.py`. It reuses the load sweep's planning and metric,
applies one failure set before routing and build, and appends failure columns
to `load-sweep.csv`. To sweep failure count, location, or set index, use
several runs; pair each with a normal `Load sweep` run on the same topology,
traffic seed, and active fractions. `experiment-config.failure-sweep.json`
contains those pairs, and `compare_failure_sweep.py` joins their results into
`failure-comparison.csv`.

It reuses, not copies, the load-sweep helpers:

- `load_sweep._traffic_for_active_leaves`
- `load_sweep._flows_for_matrix`
- `load_sweep._summary` (promote it to a shared helper if the private import
  is undesirable)
- `traffic/_support.expand_leaf_flows`

The architectural hook in `run_experiment.py` is in place: after the topology
build and before the traffic plan, it applies an optional
`"topology_transform"` from the experiment's registry entry:

```
"topology_transform": callable(topology, parameters) -> topology
```

The failure experiment supplies a transform that removes/isolates the requested
elements. The existing build, traffic, Mininet, and routing paths then run
unchanged on the surviving graph. An experiment with a transform must be the
only experiment in its run.

For Mode B/C the hook is not used; the runner takes the element down after
routing and optionally re-runs `configure_routing`.

### 7.3 Registry entry

```
"Failure sweep": {
    "runner": failure_sweep.run,
    "parameters": {
        "duration_seconds": 5,
        "active_fractions": [...],
        "matrix_repetitions": 1,
        "failure_mode": "link",       # link | switch | explicit
        "failure_count": 1,
        "failure_sets": 1,
        "failure_seed": 1,
        "apply": "before_routing",    # before_routing | after_routing
        "reroute": False,
        "paired_baseline": True,
    },
    "requires_network": True,
    "needs_topology": True,
    "needs_traffic_model": True,
    "uses_traffic_demand": True,
}
```

Validation: `failure_mode` in the allowed set, count >= 1, sets >= 1, seed
integer, `apply`/`reroute` booleans, explicit targets must exist in the
topology. Reuse the existing `normalize_run_config` style.

### 7.4 Config sketch

```json
{
  "name": "failure-link-1-rng",
  "topology": {"name": "RNG random graph", "parameters": {"n": 12, "d": 3, "hosts_per_switch": 3, "host_link_mbps": 10, "fabric_link_mbps": 3.3333333333333335, "seed": 1}},
  "routing": {"name": "ECMP shortest path"},
  "traffic": {"name": "Matching host pairs", "demand_mbps": 1.0, "seed": 1},
  "experiments": [{
    "name": "Failure sweep",
    "duration_seconds": 5,
    "active_fractions": [0.5, 1.0],
    "matrix_repetitions": 3,
    "failure_mode": "link",
    "failure_count": 1,
    "failure_sets": 10,
    "failure_seed": 1,
    "apply": "before_routing",
    "reroute": false,
    "paired_baseline": true
  }]
}
```

## 8. Scenario matrix

Minimum useful set for the four topologies:

| Scenario | Leaf-spine 12x4 | Jupiter B4/M1/T3 | RNG n=12/d=3 | Clos radix 4 |
|---|---|---|---|---|
| 1 fabric link | leaf-spine link | DCNI link | random fabric link | core-aggregation link |
| 1 ToR uplink | leaf uplink | ToR uplink (single) | one of 3 | edge-aggregation link |
| 1 spine/middle | spine out of 4 | middle switch (isolates block) | n/a (every switch is a ToR) | core switch |
| 1 ToR/leaf | leaf switch | ToR switch | switch | edge switch |
| random k links | k=1,2,4 | k=1,2 | k=1,2,3 | k=1,2 |
| correlated | one spine + its links | one block's middle switch | all links of one switch | one aggregation switch |

Always report, per scenario: `availability`, `r_failure`, `r_baseline`,
`degradation_factor`, `aggregate goodput`, loaded RTT, and switch/link counts
from the static analysis.

## 9. Pitfalls

- **Node renaming.** `to_mininet_topology` relabels sorted hosts and switches.
  Removing a node changes `sN`/`hN` for every later node. Build the traffic
  matrix and host map on the failed topology; never carry names across.
- **ECMP sees `net.links`.** A link taken down with `configLinkStatus` is still
  in `net.links`; re-running `configure` would route over it. Prune the graph
  or pass an explicit failed graph.
- **Spraypoint sees `net`.** Same issue for `FabricGraph`; call
  `deployer.clear()` before redeploying and refresh static ARP.
- **Stale Mininet state.** The runner now calls `mininet.clean.cleanup()`
  (imported as `cleanup_mininet`) before every build; an aborted run no longer
  poisons the next one. Do not remove that phase.
- **Static ARP.** After a node or link change, stale ARP entries blackhole
  traffic; refresh `static_arp(net)` after reconvergence.
- **`inf` is not a failure metric.** Unreachable pairs are availability, not
  `r`. The load sweep already avoids writing `inf`; keep that rule.
- **iperf failure vs blackhole.** A reachable pair whose iperf client dies is
  `valid=False`; an unreachable pair must be filtered before iperf starts.
- **Active set changes.** A ToR failure changes the offered load unless you
  rebuild the active set. Report requested and effective `f`.
- **Hash granularity.** With ECMP, fewer surviving paths means more flows per
  path; measured `r` is `r_design * P / K` where `K` is the number of paths
  hash actually uses. More paths lost -> larger apparent `r`, even if the
  surviving capacity is adequate. Compare static pair capacity alongside.
- **Buffer and delay defaults differ** (Leaf-spine 0.05 ms / 1000 packets, others
  1 ms / 50). Equalize for cross-topology RTT comparison.
- **Jupiter M=1 is single-homed.** Its failure results are dominated by that
  design choice; state it or use M=2 and a different point.
- **Host counts differ.** Clos radix 4 matches the other three at 12 ToRs but
  carries 2 hosts per ToR, not 3 (24 vs 36 hosts). Report per-ToR capacity
  and cost, not raw totals, or accept the smaller host count explicitly.

## 10. Phased plan

1. **Static failure analysis.** For each topology and scenario, remove the
   element, run `static_experiment.analyze`, and write a table of reachability,
   pair capacity, paths, and capacity loss. No Mininet. This is a few hours of
   work and immediately shows which failures matter.
2. **Emulated failure sweep, Mode A.** Add the topology-transform hook and
   `experiments/failure_sweep.py`, reuse the load-sweep metric, run the
   scenario matrix with paired baselines.
3. **Mode C, optional.** Add post-routing failure, graph pruning, rerouting,
   and recovery time. Only if the question "how fast does it recover" matters;
   it measures the routing implementation more than the topology.

## 11. Open questions

- Confirm the four topologies: RNG, Leaf-spine Clos, Jupiter, Clos fat-tree (Rail
  excluded)?
- Primary failure type: one element, random k elements, or both?
- Jupiter: keep M=1 and report single-homing, or switch to M=2 for the
  failure study (different host count and point)?
- ToR failures: `f=1` only, or rebuild the active set to preserve `f`?
- Baseline: paired in the same run (2x runtime) or a separate config joined by
  key?
- Do you want the static analysis and the emulated sweep as one experiment
  report, or two separate outputs?
