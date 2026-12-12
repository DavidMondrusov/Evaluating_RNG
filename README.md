# Evaluating RNG

RNG ([Bernardi et al., *RNG: Flat Datacenter Networks at Scale*](https://arxiv.org/abs/2604.15261))
is a flat datacenter network in which every switch is a top-of-rack (ToR)
switch, wired to the others as a random graph and routed with a protocol
called Spraypoint. The paper argues that RNG matches or beats a fat tree
while costing up to 45% less and tolerating failures better, but it computes
its capacity with a model and a linear program rather than measuring it.

This repo tests those claims with real traffic. It emulates RNG with
Spraypoint, a fat tree and an Azure-style Clos in Mininet, sends iperf3
traffic through them, and measures oversubscription, packet loss under load
and packet loss after switch failures.

## Key findings

- **RNG's failure resilience holds.** With 10% of its switches failed, RNG
  lost less than 1% of its traffic, against about 10% for the fat tree and
  7% for the Azure-style Clos.
- **The paper's oversubscription model is too optimistic for ECMP.**
  Measured ratios were 3.4 to 5.8 times the model, and the gap grows with
  size. The model and the LP assume traffic can be split over paths in the
  best proportions; replacing that with an even split, as ECMP does, brings
  the calculation within about 20% of the measurements.
- **The baseline matters.** With the same ToRs and hosts, RNG's measured
  oversubscription was 2 to 3 times that of the fat tree and 4 to 7 times
  that of the Azure-style Clos, and its lead in the failure tests shrinks
  from about 7 points of packet loss against the fat tree to about 2 against
  the Azure-style Clos.

These results come from a single VM with links scaled down to 10 Mbit/s and
fabrics of up to 1000 hosts, much smaller than a production fabric, so the comparisons between fabrics
are more reliable than any single number.

## What's in this repo

| Path | Contents |
|---|---|
| [`run_experiment.py`](run_experiment.py) | The experiment runner (interactive or `--config`) |
| [`topologies/`](topologies/) | RNG, fat tree and Azure-style Clos builders |
| [`routing/`](routing/), [`spraypoint-protocol/`](spraypoint-protocol/README.md) | ECMP and Spraypoint routing (OpenFlow rules for Open vSwitch) |
| [`traffic/`](traffic/) | Matching, hub and clique traffic patterns |
| [`experiments/`](experiments/) | Load sweep, rate search, failures, path lengths |
| [`configs/`](configs/README.md) | The experiment configs we ran, each explained |
| [`results/`](results/README.md) | Result summaries, indexed by figure |
| [`extra_scripts/`](extra_scripts/) | Plotting, the even-split calculation, config generators, VM tuning |
| [`docs/`](docs/) | Notes, including [the oversubscription findings](docs/OVERSUBSCRIPTION-FINDINGS.md) and [how to read each result](docs/RESULTS-GUIDE.md) |
| [`tests/`](tests/) | Unit tests |

## Setup

All experiments ran on one VM:

| | |
|---|---|
| OS | Ubuntu 22.04.5 LTS, kernel 5.15 |
| Hardware | 32 cores, 64 GiB RAM |
| Network tools | Open vSwitch 2.17, iperf 3.9, Mininet 2.3.0.dev6 |
| Python | 3.10 |

Mininet needs root, so experiments must run on a Linux machine (or VM) where
you have `sudo`. Smaller machines work for small fabrics, but the largest
runs need about the resources above (see
[Running large topologies](#running-large-topologies)).

1. System packages (Mininet, Open vSwitch, iperf3):

   ```bash
   sudo apt install mininet openvswitch-switch iperf3 net-tools python3-venv
   ```

2. The experiment environment, used for every Mininet run, the model and the
   LP:

   ```bash
   python3 -m venv ~/mininet-env
   ~/mininet-env/bin/python -m pip install mininet==2.3.0.dev6 fnss==0.9.1 networkx==3.4.2 numpy==2.2.6 scipy==1.15.3
   ```

3. The plotting environment, used only to draw charts (no root needed):

   ```bash
   python3 -m venv ~/rng-oversubscription/plot-env
   ~/rng-oversubscription/plot-env/bin/python -m pip install matplotlib==3.10.9 numpy==2.2.6
   ```

The commands in this repo use these two paths. The examples below assume the
repo is cloned at `/home/rng/Evaluating_RNG`; change the paths if yours is
elsewhere.

## Quick start

After [Setup](#setup), from the repo folder:

```bash
# Build a small RNG fabric with Spraypoint and ping every host pair
sudo ~/mininet-env/bin/python extra_scripts/verify_rng.py -n 16 -d 4

# Run an experiment interactively (choose topology, traffic and experiment)
sudo ~/mininet-env/bin/python run_experiment.py
```

## Reproducing our results

Every figure in our report is listed in [results/README.md](results/README.md)
with its results folder, its experiment config and the script that draws it.
Each results folder has its own README with the exact commands, and
[configs/README.md](configs/README.md) explains every experiment config. Run
the commands below from the repo folder.

**Re-run an experiment** (needs root; large configs take hours):

```bash
# Check the setup: build a small RNG fabric with Spraypoint and ping all hosts
sudo ~/mininet-env/bin/python extra_scripts/verify_rng.py -n 16 -d 4

# Re-run one experiment config, for example the RNG rate search on the 15 presets
sudo ~/mininet-env/bin/python run_experiment.py --wait --config configs/experiment-config.rng-2hosts-rate-search.json
```

New results are written to `test-results/batch-<time>-<config>/`. The raw
iperf3 logs of our own runs are not in git because of their size; the
`results/` folders keep the summaries that the figures are drawn from.

**Redraw a figure from the saved results** (no root, takes seconds):

```bash
# Oversubscription ratio of the 45 presets (RNG, fat tree, Azure Clos)
~/rng-oversubscription/plot-env/bin/python extra_scripts/report_presets_2hosts.py --report presets.png

# Oversubscription ratio of RNG as n, d, p and h vary
~/rng-oversubscription/plot-env/bin/python extra_scripts/plot_fig11.py fig11.png
```

## Reference

The sections below describe the runner, the config format and each experiment in detail.

### Running a network experiment

The interactive runner lets you choose a topology, traffic model, and one or
more experiments. FNSS builds both the topology and traffic matrix;
Mininet runs the network experiments.

Run Mininet experiments with root privileges and the Python environment that
has FNSS and Mininet installed:

```bash
sudo /home/rng/mininet-env/bin/python /home/rng/Evaluating_RNG/run_experiment.py
```

The prompts accept defaults by pressing Enter. Results are saved in a
timestamped directory under `test-results/`. A `--config` invocation puts every
run from that config in one combined folder,
`test-results/batch-<timestamp>-<config>/<NN>-<run name>/`. Interactive runs use
`test-results/<test>-<topology>-<routing>-<timestamp>/`, for example
`sweep-rng-ecmp-20261127T205649/`. Each run includes
`results.json`
(configuration, topology, software, and measurements) and
`traffic-matrix.xml`, plus files produced by its selected experiment. The
results directory is created automatically when the runner is started.

### Config files

The config format supports a `runs` array; each run can set a `name`, topology
name and parameters, a routing option, traffic model and parameters, and a
list of experiments with their parameters. The routing option defaults to
`ECMP shortest path`; `Spraypoint` is also available. Implementations are
registered in the [routing package](./routing). Spraypoint uses the local
[protocol package](./spraypoint-protocol) unchanged and deploys its full-mesh
OpenFlow rules after Mininet starts. Its parameters are `p`, `h`, `l` (use
`null` to derive automatically), and `hash_key`. Spraypoint also requires the
protocol's documented OVS/OpenFlow support and `arp` utility.

The runner supports `RNG random graph`, `Clos fat-tree` and `Azure Clos`
topologies (size presets:
[results/static/TOPOLOGY-SIZES.txt](./results/static/TOPOLOGY-SIZES.txt));
`Matching host pairs`, `Hub`, and `Clique` traffic; and the experiments
`Load sweep`, `Static topology analysis`, `Failure sweep`,
`Spraypoint path length distribution`,
`ECMP shortest path length distribution`, `RNG oversubscription model`,
`Max-concurrent-flow LP`, `Oversubscription rate search` and
`Oversubscription binary search`. Omitted fields use the same defaults as
the interactive menus. See
[docs/RESULTS-GUIDE.md](docs/RESULTS-GUIDE.md) for which field is the primary result
for each experiment. Every run gets its own results
directory; if a run fails, the runner records the error and continues with
later runs, then exits with a non-zero status.

Each run also writes `status.log`: timestamped `start`/`done`/`fail` lines with
elapsed seconds for topology build, traffic planning, Mininet build/start,
routing, each experiment, and Mininet stop. The load sweep adds `sweep matrix`,
`idle ping`, `iperf`, and `summary` phases per active fraction. Grep `done` and sort by the trailing seconds to find
the slow phase in a large run. HTB quantum warnings from `tc` are suppressed by
sizing the queue quantum near 100 KB.

`Azure Clos` is the paper-shaped three-tier fabric: Tier0 (ToR) -> Tier1
(row aggregation) -> Tier2 (spine), with the datacenter split into podsets
that are joined spine-to-spine. The structure follows Microsoft's published
description (modified Clos, commodity L3 switches, ECMP on every tier, tier
names Rack/Row/Data center) and the SIGCOMM'16 scale point (two podsets of
500+ servers at 40 Gb/s, about 4:1 across the podset cut). Microsoft does not
publish radix or the per-tier port split, so ports fall out of the counts:
`podsets`, `pods_per_podset`, `tors_per_pod`, `servers_per_tor`,
`tier1_per_pod` (ToR uplinks), `spines_per_podset` (Tier1 uplinks) and
`inter_podset_links`. Every link has the same capacity. Ratios: ToR tier
`servers/tier1`, Tier1 tier `tors/spines`, podset cut
`pods*tors*servers / (spines*inter)`, which is recorded as
`podset_oversubscription` on the topology graph because the per-switch static
ratio cannot see a spine-to-spine cut. The default is 2 podsets x 2 pods x
4 ToRs x 2 servers: 16 ToRs, 32 servers, 100 links, 1:1 per tier, 4:1 cut.
The published scale is `podsets=2, pods_per_podset=3, tors_per_pod=24,
servers_per_tor=8, tier1_per_pod=8, spines_per_podset=24,
inter_podset_links=5` (1152 servers, 3576 links, ~4.8:1 cut).

`Clos fat-tree` is the fat tree the RNG paper compares against
(section 9.3): one uniform switch radix, ToRs non-oversubscribed
(`radix/2` server ports and `radix/2` uplinks), a 3:1 aggregation tier
(`3*radix/4` ToR-facing ports, `radix/4` spine-facing) and spines that
only face aggregation switches. Every link has the same capacity, so the
1:1 and 3:1 ratios come from port counts, not from shrunken link rates.
This replaced the earlier k-ary builder, which used a 1:1 aggregation tier
and had to shrink aggregation-uplink rates to reach 3:1.
Size is a radix plus a whole, even number of pods:
`tors = pods * 3*radix/4`, `aggregation = pods * radix/2`,
`spines = pods * radix/8`, and `tors * radix/2` servers. The paper
comparison also requires `pods <= radix`, so a spine has enough ports to
reach every pod. For balanced ECMP, the matched presets additionally choose
pod counts that divide the radix; larger fabrics scale the radix instead of
extending a small-radix topology into extra layers. The paper
instance is `radix=128, tors=960` (64 servers per ToR, 640 aggregation
switches, 160 spines, 1,760 switches against RNG's 960 routers); the
default `radix=4, tors=12` is the paper's Figure 1a shape (12 ToRs,
24 hosts) and stays small enough to build quickly.

For matched load sweeps with a fixed host count per ToR, set `hosts_per_tor`
instead of scaling the legacy uniform `radix`. For example,
`tors=480`, `hosts_per_tor=2`, and `tors_per_pod=6` builds 960 hosts while
keeping the ToR 1:1 split and aggregation 3:1 split. In this mode, each pod
has one aggregation switch per ToR uplink; each aggregation switch connects
to all ToRs in its pod and to `tors_per_pod/3` shared spine switches.
`aggregation_radix` and `spine_radix` are maximum port counts for those tiers.
`tors` must be a whole number of pods, and at least two pods are required.
This fixed-host mode preserves the paper's tier ratios, but is no longer the
paper's uniform-radix construction; `radix` is used only by the legacy mode.

`traffic.scope` comes from the traffic model: `Matching`, `Hub` and `Clique`
use `tor`, applying the pattern to the
leaf graph and expanding each leaf flow into host flows at the leaf's full
rate. Azure Clos then defaults to stub hosts for those
patterns. Both settings
can be overridden in a config file.

The load sweep estimates a paper-style oversubscription ratio for each active
fraction of leaf switches. It rebuilds the selected traffic pattern using the
seeded subset of leaves, so the traffic matrix endpoints are leaves. Each
leaf-pair demand is carried by host-to-host iperf subflows: the source leaf's
aggregate host-link capacity is divided among its outgoing leaf pairs and then
among its attached hosts. Host endpoints are chosen on different leaves.
`oversubscription_ratio` is the inverse of the minimum delivered/offered rate
fraction across leaf pairs; this worst-pair metric is the one closest to the
paper's worst-flow measure. A pair with a failed flow is excluded and the row
is marked invalid; ratio columns are left empty, never `inf`.
`aggregate_offered_to_delivered_ratio` is total offered Mbps divided
by total delivered Mbps for the matrix; it can hide an individual pair that
gets very little service. Both metrics are reported in the CSV and results.
`matrix_repetitions` can be increased to report the mean, minimum, and maximum
ratio across independent traffic matrices. The default is one repetition to
keep Mininet runs practical; the paper used 100 matrices for its plotted
statistics. `rate_divisor` offers every flow its full rate divided by that
number; the default of 1 offers the full host-link rate, which overloads a
fabric whose oversubscription ratio is above 1. Active fractions that round to the same number of leaves are
measured only once, and the CSV reports the resulting actual fraction.
Matching traffic requires an even number of leaves, so an odd active count is
rounded down to the nearest even count.

Each active-fraction result also includes aggregate offered, sent, and
delivered Mbps, `failed_flow_count`, and packet loss. A client that exits
unsuccessfully or times out without usable counters contributes zero delivered
throughput and is counted as failed; the sweep continues. Raw client, server,
and ping output is recorded in `load-sweep.log`. Delivered throughput is taken
from iperf's server-side receiver intervals, not the client's offered/send
rate; intervals are aggregated because some iperf3 versions report an empty
final receiver summary.
This is an empirical estimate using iperf and the selected routing, not the
paper's exact multicommodity-flow LP.

### Failure sweep

`Failure sweep` applies one failure set before routing and runs the load sweep
on the surviving topology. Pair each failed run with an identical no-failure
`Load sweep` run in the same config. After the batch completes, compare each
pair with:

```bash
python3 extra_scripts/compare_failure_sweep.py test-results/batch-<time>-<config>
```

It writes `failure-comparison.csv` in the batch directory with
`oversubscription_ratio_base`, `oversubscription_ratio_failed`, and
`degradation_factor = failed / base` per active fraction.

### Static topology analysis

`Static topology analysis` needs no Mininet, no root, and no traffic pattern:
it reads only the topology, so it is safe to run before any long build. It
writes `oversubscription.csv` (per-switch fabric-facing capacity and ratio;
access-switch ratios are blank) and `tor-pairs.csv` (per ToR pair), and
reports in `results.json`:

* `maximum_oversubscription_ratio` plus the switch that has it. This compares
  fabric-facing downstream capacity with fabric-facing upstream capacity at
  transit switches; access switches with host-facing downlinks are excluded.
  It is independent of host count. `podset_oversubscription`, when present,
  remains a separate cut metric and can depend on server count.
  Do not use this maximum for RNG: its flat fabric has no transit tiers with
  distinct downstream and upstream fabric-facing capacities, so the metric is
  inapplicable.
* per ToR pair: the number of edge-disjoint paths (Menger), the shortest-path
  hop count, the aggregate pair capacity (max flow over the real link
  capacities), and the weakest and strongest single-path bottleneck.
* `aggregate_oversubscription_ratio` = offered ToR rate / aggregate pair
  capacity, and `single_path_oversubscription_ratio` = offered ToR rate /
  single-path bottleneck. The second is the ceiling single-path hashing (ECMP)
  leaves a flow with; the first is what spraying across disjoint paths can
  reach.
* `topology_summary`: node and link counts by type/layer, host and fabric
  capacity, link capacity distribution, hosts per ToR, connectivity.

Pair analysis costs one max-flow solve per pair (~40 ms at 128 ToRs), so at
most `pair_sample` pairs are analyzed (default 32; the sample is deterministic
for `pair_seed`). Every pair is analyzed when the fabric has fewer than that.

### RNG oversubscription model

**Why it exists.** For a Clos, oversubscription is a per-switch ratio
(downstream / upstream capacity), which is what `Static topology analysis`
reports. RNG has no tree, so that ratio is only its ToR access layer
(`hosts_per_switch * host_link_mbps / (d * fabric_link_mbps)`), and the
per-pair max flow in `tor-pairs.csv` solves one pair at a time with the rest
of the fabric idle, so it always gives `d` paths and the same ToR ratio. The
paper (§7.3, §9.1, Appendix G) instead defines oversubscription as `r` such
that, for a matching where every ToR sends at full rate to one other ToR, every
source can get at least `1/r` of its rate *at the same time* without exceeding
any link capacity. It gives a closed-form model (Model 7.3) for a random
matching; this experiment implements it.

**What it computes.** Model 7.3 (§7.3, Appendix G.2): the mesh-layer
(switch-to-switch) ratio `(mu2 + mu3 + mu4 + mu5)^-1`, where `mu_i` is the
share of a source's uplink capacity carried on `i`-hop paths. Inputs are `n`
and `d` (read from the `RNG random graph` topology) and Spraypoint's `p` and
`h` (read from the routing config, `l = 1` only). No Mininet, no root. It
writes `oversubscription-model.json` with:

* `mesh_oversubscription_ratio` -- the model's prediction, plus every `mu_i`
  and intermediate term (`phi3`, `kappa3`, `sigma4`, `sigma5`, `beta`) for
  checking by hand, and `flow_fraction_by_hops`;
* `tor_oversubscription_ratio` -- host capacity / fabric uplink capacity per
  switch, and `end_to_end_oversubscription_ratio` = ToR x mesh (floored at 1),
  following §7.4;
* `regime` -- whether `d >= 2(ln n + 5)` and `n/d^2 <= p <= d` hold, plus
  `d/n <= 0.1` (our threshold for Appendix G.2's unstated `2d << n`
  assumption; the stated bounds alone accept e.g. `n=20, d=16`). The model is
  derived only inside that regime; values outside it are still computed and
  only flagged, never rejected.

**Running it.** Interactively, select `RNG oversubscription model` and the
`RNG random graph` topology; routing is set to Spraypoint and the runner asks
for `p` and `h` (Enter keeps the defaults `p=2, h=1`). The interactive menu
does not ask for link speeds, so the ToR and end-to-end ratios use the default
`host_link_mbps` / `fabric_link_mbps`; use a config to set them. In a config,
list it next to `Load sweep` to get the prediction and the measurement in the
same results folder:

```json
{"runs": [{
  "name": "rng-model",
  "topology": {"name": "RNG random graph",
               "parameters": {"n": 12, "d": 3, "hosts_per_switch": 3,
                              "host_link_mbps": 10,
                              "fabric_link_mbps": 3.3333333333333335,
                              "seed": 1}},
  "routing": {"name": "Spraypoint", "parameters": {"p": 2, "h": 1}},
  "experiments": [{"name": "RNG oversubscription model"},
                  {"name": "Load sweep"}]
}]}
```

Without the runner:
`python3 -m experiments.oversub_tests.oversubscription_model -n 1000 -d 64 -p 4 -H 2`
(add `--tor-ratio R` for the end-to-end value). Tests:
`python3 -m unittest tests/test_oversubscription_model.py -v`.

**Validation and caveats.**

* It reproduces the paper's default (`n=1000, d=64, p=4, h=2`): 3.27 vs the
  stated 3.25 (§9.1). Fig. 11's data is not in the PDF text, so the tests
  check its trends (rises with `n`, falls with `d`, `h` flattens out) and
  footnote 7's `log_d(n/p) + 2` approximation for `h = 2`.
* Appendix G.2 writes `sigma4` in the `mu5` term but §7.3 writes
  `exp(-p d^2 / n)` (`sigma5`). `sigma5` is used: it gives 3.27, while
  `sigma4` gives 2.84.
* Every RNG config in this repo (`d = 3`) is outside the regime. For example
  `n=12, d=3, p=2, h=1` predicts mesh 3.53 (ToR 3.0, end-to-end 10.6), but
  the degree bound needs `d >= 15`. Read small-fabric predictions as
  indicative only.

**How it fits the comparison.** Three numbers for the same RNG fabric:

| Number | Source | Meaning |
|---|---|---|
| Model 7.3 | this experiment | the paper's formula |
| Max-concurrent-flow LP | `Max-concurrent-flow LP` | the paper's own evaluation method (§9.1, Fig. 11): best fluid split of a random matching over Spraypoint paths (plus an any-path bound) |
| Measured ratio | `Load sweep` (`oversubscription_ratio`) | real packets in Mininet; the paper does not measure this |

Model vs LP tests the formula's accuracy; LP vs measured shows what routing
and transport lose. For cross-topology comparisons the paper's Fig. 13 runs
the same LP with each topology's own routing (RNG on Spraypoint paths, fat
tree on shortest paths); an any-path LP for RNG would add a routing-free
upper bound.

### Max-concurrent-flow LP

`Max-concurrent-flow LP` is the paper's own oversubscription evaluation
(§9.1, Fig. 11). For each random matching it solves a multi-commodity flow
linear program for `lambda`, the largest fraction of **every** ToR's demand
that can be carried **at the same time** without exceeding any link capacity.
The matching's oversubscription ratio is `1 / lambda`; the paper reports the
worst ratio over 100 matchings. It is a fluid model: flows split in any
proportion, with no packets, queues, TCP or hashing. No Mininet, no root.
**Requires scipy** in the runner's environment
(`/home/rng/mininet-env/bin/python -m pip install scipy`); the solver is
HiGHS interior point (`linprog(method="highs-ipm")`).

Each ToR's demand is its full host-link capacity, as in the load sweep. Each
LP is solved twice: first for the largest `lambda`, then, with `lambda`
fixed, for the smallest total link usage, so `mean_hops` is not inflated by
detours.

Parameters (config `experiments[i]`):

* `modes` (default both):
  * `spraypoint` -- the paper's LP. Flow from `s` to `t` may go from `s` to
    any fabric neighbour (spraying), then only along Spraypoint's pointing
    next hops toward `t`.
  * `any_path` -- every fabric link: the best any routing could do on this
    graph. The gap to `spraypoint` is what Spraypoint's path restriction
    costs.
* `traffic`: `permutation` (default; every ToR sends to one ToR and receives
  from one, the paper's "perfect unidirectional matching") or `pairs` (ToRs
  exchange traffic in pairs, like the load sweep's ToR matching).
* `matchings` (default 10; the paper used 100) and `seed` (matching `i` uses
  `seed + i`).

Outputs: `max-concurrent-flow.csv` (one row per matching and mode) and
`max-concurrent-flow.json`. Per row: `concurrent_flow_fraction` (`lambda`),
`end_to_end_ratio_raw` (`1/lambda`, below 1 when uplinks exceed host
capacity), `end_to_end_oversubscription_ratio` (floored at 1; compare with the
load sweep's `oversubscription_ratio`), `mesh_oversubscription_ratio` (raw /
ToR ratio; compare with Model 7.3), `mean_hops`, `solve_seconds`, and `valid`
(false when a source has no Spraypoint path to its destination; that
commodity is left out and counted in `unreachable_commodities`). The summary
gives the **worst** (paper-style) and the spread per mode, and for RNG with
`l = 1` the Model 7.3 prediction next to it (`model`).

```json
{"runs": [{
  "name": "rng-lp",
  "topology": {"name": "RNG random graph",
               "parameters": {"n": 12, "d": 3, "hosts_per_switch": 3,
                              "host_link_mbps": 10,
                              "fabric_link_mbps": 3.3333333333333335,
                              "seed": 1}},
  "routing": {"name": "Spraypoint", "parameters": {"p": 2, "h": 1}},
  "experiments": [{"name": "RNG oversubscription model"},
                  {"name": "Max-concurrent-flow LP", "matchings": 100}]
}]}
```

Like the other Spraypoint experiments it requires `routing.name =
"Spraypoint"` in the runner (the `any_path` mode alone does not need it when
`analyze()` is called directly). Cost: one LP has about `n^2 * d` variables.
`n=12, d=3` solves in milliseconds, `n=64, d=8` in about 2 s and
`n=128, d=16` in about 35 s per matching (the `any_path` LP dominates).
Tests: `python3 -m unittest tests/test_max_concurrent_flow.py -v`.

### RNG topology

`RNG random graph` builds the flat, quasi-random fabric from
[the RNG paper](https://arxiv.org/abs/2604.15261): `n` switches, each with `d` fabric uplinks
wired as a uniformly random, connected, simple `d`-regular graph, and
`hosts_per_switch` hosts on every switch. Its parameters are `n`, `d`,
`hosts_per_switch`, `host_link_mbps`, `fabric_link_mbps`, and `seed` (the
wiring is reproducible per seed; `n * d` must be even). This v1 builds the
logical switch-to-switch graph directly; the paper's optical ShuffleBoxes are
not modelled. The graph has cycles, so use it with `Spraypoint` routing: the
default `OVS controller` learning switch floods ARP around loops.
`Static topology analysis` accepts RNG, but its per-switch ratio is only the
ToR access layer; use `RNG oversubscription model` for the paper's ratio.
Interactive runs with Spraypoint prompt for `p` and `h`.

```bash
# Deploy Spraypoint on an RNG fabric and pingAll (exit 0 on success)
sudo /home/rng/mininet-env/bin/python /home/rng/Evaluating_RNG/extra_scripts/verify_rng.py -n 16 -d 4

# Offline: compile the rules and simulate every host pair, no root needed
python3 extra_scripts/verify_rng.py --dry-run -n 16 -d 4

# Unit tests (offline)
python3 -m unittest tests/test_rng_topology.py -v
```

### Failure modeling

A `failure` block on a run in a JSON config measures the run's experiments
twice on the same Mininet network: before a failure, and after the failure
with the routes recomputed around it.

```json
"failure": {"mode": "link", "fraction": 0.1, "seed": 1}
```

* `mode`: `"link"` takes down links between two switches. `"node"` takes down
  switches, together with all of their links, including the links to their
  hosts.
* `count` or `fraction` sets how many fail. `count` is a number of links or
  switches and defaults to 1. `fraction` is a share of all links between
  switches, or of all switches, rounded to a whole number and never less than
  one. Use `fraction` to fail a comparable share in topologies of different
  sizes.
* `seed` decides which links or switches fail. The same seed on the same
  topology always fails the same ones.

The two measurements are:

1. `intact`: before the failure.
2. `rerouted`: after the failure, with the routes recomputed using only the
   links that still work. This is the network once routing has adapted; how
   long routing takes to adapt is not measured.

The run's results folder then holds:

* `intact/` and `rerouted/`: each experiment's usual files for that
  measurement.
* `failure-summary.csv`: one row per experiment and measurement, and per
  active fraction for the load sweep. Each row gives the number of flows, the
  failed flows, the sent and delivered traffic, `packet_loss_percent` (the
  share of the sent traffic that was not delivered) and `packet_loss_change`
  (that packet loss minus the packet loss in `intact`, in percentage points).
  For the load sweep it also gives `minimum_flow_rate_fraction`, the
  delivered share of the worst pair of ToRs, and `oversubscription_ratio`,
  which is one divided by it.
* `results.json`: under `failure`, the failed switches and links (Mininet
  names), the hosts that lost their switch, and the rows of
  `failure-summary.csv`. Each measurement's experiment results are under
  `phases`.

Only the load sweep gets rows in `failure-summary.csv`.

`intact` carries all of the run's traffic. In `rerouted`, hosts on a failed
switch send and receive nothing: their traffic would be lost in any topology,
so the packet loss in `rerouted` describes the rest of the network. Every
other flow is the same as in `intact`, with the same rate, for every traffic
pattern.

A flow counts as failed when iperf3 reports no result for it. It counts as
sent at its offered rate and not delivered. There are two causes:

* The failure cut the flow's source or destination off from the rest of the
  network while its own switch still works. For example, a fat tree pod whose
  aggregation switches all failed.
* Link queues are saturated. iperf3 opens each UDP stream with one packet,
  and reports nothing for the flow if that packet or the reply to it is
  dropped. To avoid this, offer no more traffic than the intact fabric can
  carry (`rate_divisor` of the load sweep).

Restrictions:

* The supported combinations are `Azure Clos` or `Clos fat-tree` with
  `ECMP shortest path`, and `RNG random graph` with `Spraypoint`. Any other
  combination stops with an error before Mininet starts.
* A run with a `failure` block cannot contain the `Failure sweep`, which
  removes failed links or switches of its own (see "Failure sweep" above).

For repeatable results, set `"per_switch_hash": true` in the routing
parameters. Each switch then chooses a flow's path from its IP addresses and
UDP ports. Rerouting recomputes the routes of the whole network, so it can also
move flows whose path did not cross a failed link. The load sweep does not
fix the source ports, so its flows take different paths in every run and in
each of the two measurements.

To average over several failures, give each failure seed its own run, as
`configs/experiment-config.failure-seeds.json` does for a fat tree and an RNG. After
the batch completes, combine the runs with the command below. It needs `sudo`
because the batch directory belongs to root after a run.

```bash
sudo python3 extra_scripts/summarize_failures.py test-results/batch-...-experiment-config.failure-seeds
```

It writes `failure-seeds.csv` in the batch directory. Each row covers the runs
that differ only in the failure seed, for one experiment, active fraction and
measurement, and gives the seeds and the mean, lowest and highest packet
loss, change in packet loss and share of failed flows across them. A
measurement in which no flow is left has no packet loss and is left out of
those values. That happens when every flow had an end on a failed switch: in
the Hub pattern when the hub fails, or in a matching with two active ToRs
when one of them fails.

The packet loss covers only the flows that are still measured after the
failure. Three more columns count the flows from or to a host on a failed
switch as traffic that did not arrive:

- `undelivered_percent`: the share of the traffic sent before the failure
  that did not arrive in this measurement.
- `lost_host_flow_percent`: the share of the flows that had an end on a
  failed switch. Every flow of a run is offered the same rate, so this is
  also their share of the traffic.
- `undelivered_in_fabric_percent`: the first minus the second, which is the
  traffic of the remaining flows that the network did not deliver.

To compare the three fabrics at the same size, use
`configs/experiment-config.failure-presets.json`. It takes the RNG, the fat tree and
the Azure Clos with 96 ToRs from `results/static/topology-size-presets.json`,
fails 5% and 10% of the switches of each with five failure seeds, and runs a
load sweep with matching traffic with 12, 24, 48, 72 and 96 active ToRs. Each
fabric is offered the traffic it can carry when nothing has failed: the full
host rate divided by 8.79 for the RNG, by 3.67 for the fat tree and by 1.54
for the Azure Clos. These are the passing rate divisors that the
oversubscription binary search found for these presets
([results](./results/presets-2-hosts-per-tor/binary-search/README.md)).
Every link has a queue of 1,000 packets, in all three fabrics, because a
divisor holds only for the queue length it was found with. Run it
and combine the seeds as above. `failure-seeds.csv` then has, for each fabric, failure
size and active fraction, the packet loss before the failure, after it, and
the change.

[extra_scripts/failure_presets_config.py](./extra_scripts/failure_presets_config.py)
writes that config:

```bash
python3 extra_scripts/failure_presets_config.py --divisors RNG-07=8.79 FAT-07=3.67 AZ-07=1.54 --buffer-packets 1000
```

To use other preset sizes, failure sizes, link failures, more seeds, another
traffic pattern, other rate divisors, another queue length or the full host
rate, run it with
different options:

```bash
python3 extra_scripts/failure_presets_config.py --help
```

### Running large topologies

Large fabrics create tens of thousands of virtual interfaces in the root
network namespace. Several host daemons react to every one
of them. Without mitigation this can starve DNS and keep the machine busy for
hours. Before a large experiment, quiet them with
[extra_scripts/mitigate.sh](./extra_scripts/mitigate.sh), and restore the
system afterwards:

```bash
sudo /home/rng/Evaluating_RNG/extra_scripts/mitigate.sh on
# ... run as many experiments as you like ...
sudo /home/rng/Evaluating_RNG/extra_scripts/mitigate.sh off

# Show the current state (no root needed)
/home/rng/Evaluating_RNG/extra_scripts/mitigate.sh status
```

`on` saves the original state in `/var/lib/mininet-mitigate`, and `off`
restores it. While mitigations are on:

- networkd-dispatcher, systemd-resolved and systemd-udevd are stopped.
- DNS goes straight to the upstream servers through a static
  `/etc/resolv.conf`.
- systemd-networkd and udev leave Mininet interfaces (`s*-eth*`, `h*-eth*`)
  alone.
- New interfaces get no IPv6.
- Hotplugged devices are not handled, because udev is stopped. This doesn't
  matter on the experiment VM.

If the machine reboots while mitigations are on, the services start again
but the override files remain. Run `off` and then `on` again before the next
experiment. If an experiment crashes, clean up Mininet with `sudo mn -c`; the
mitigations stay as they are.

The runner also batches the steps whose cost grows with fabric size: tc
shaping, OVS startup, ECMP flow tables, static ARP and teardown. See
[tc_batch.py](./tc_batch.py) and [mininet_batch.py](./mininet_batch.py).
Teardown briefly stops and restarts `ovs-vswitchd`, which removes all bridges
and ports at once, but only when every OVS bridge on the host belongs to the
experiment. Otherwise it removes them through the running daemon.

## About

Built as a course project for CSE589 by Charlie Herz, Anthony Garcia and
David Mondrusov. The RNG design, Spraypoint and Model 7.3 are from
Bernardi et al.; this repo is an independent reimplementation for
evaluation.
