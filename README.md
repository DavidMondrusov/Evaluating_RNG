# Evaluating_RNG
CSE589 project

This repo has a wiki where we can place our research, finding, and any considerations we make.

## Running a network experiment

The interactive runner lets you choose a topology, traffic model, and one or
more experiments. The starter setup provides a 4-ary fat-tree (12 ToRs, 24 hosts),
reproducible random host-pair traffic, a UDP per-flow probe (sequential by
default, concurrent on request), and concurrent ICMP latency measurements.
FNSS builds both the topology and traffic matrix;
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
`traffic-matrix.xml`, plus files produced by its selected experiment
(`iperf.csv` and `iperf.log` for performance tests, or
`oversubscription.csv` for transit-tier fabric ratio analysis). The results
directory is created automatically when the runner is started.

### Running the quick JSON smoke test

The example config is a single, quick smoke test: a 4-ary Clos topology, one
1 Mbps flow, and a one-second UDP iperf measurement. Run it without answering
the menus:

```bash
sudo /home/rng/mininet-env/bin/python /home/rng/Evaluating_RNG/run_experiment.py \
  --config /home/rng/Evaluating_RNG/experiment-config.example.json
```

For a broader smoke test over RNG, Clos fat-tree and Azure Clos at small
sizes, every experiment once per topology, use experiment-config.smoke.json
(root) or experiment-config.smoke-static.json (no root). The expected
numbers are in [SMOKE-CHECKLIST.md](./SMOKE-CHECKLIST.md).

The config format supports a `runs` array; each run can set a `name`, topology
name and parameters, a routing option, traffic model and parameters, and a
list of experiments with their parameters. The routing option defaults to
`ECMP shortest path`; `Spraypoint` is also available. Implementations are
registered in the [routing package](./routing). Spraypoint uses the local
[protocol package](./spraypoint-protocol) unchanged and deploys its full-mesh
OpenFlow rules after Mininet starts. Its parameters are `p`, `h`, `l` (use
`null` to derive automatically), and `hash_key`. Spraypoint also requires the
protocol's documented OVS/OpenFlow support and `arp` utility.

The runner supports `Clos fat-tree`, `Azure Clos`, `Leaf-spine Clos`,
`Rail-optimized`, and `Jupiter direct-connect` topologies (size presets for
RNG, Azure Clos and Clos fat-tree: TOPOLOGY-SIZES.txt); `Uniform random
host pairs`, `Matching host pairs`, `Hub`, and `Clique` traffic; and
`UDP per-flow probe`, `Load sweep`, `Static topology analysis`, `Static
failure test`, and `Failure sweep` experiments. Omitted fields use the same defaults as the interactive menus
(4-ary topology, 8 flows at
1 Mbps, seed 1, and 5-second iperf duration). See
[RESULTS-GUIDE.md](./RESULTS-GUIDE.md) for which field is the primary result
for each experiment. Every run gets its own results
directory; if a run fails, the runner records the error and continues with
later runs, then exits with a non-zero status. See
[expected-test-results.md](./expected-test-results.md) for the smoke test's
expected output and pass criteria.

Each run also writes `status.log`: timestamped `start`/`done`/`fail` lines with
elapsed seconds for topology build, traffic planning, Mininet build/start,
routing, each experiment, and Mininet stop. The load sweep adds `sweep matrix`,
`idle ping`, `iperf`, and `summary` phases per active fraction, and the UDP
per-flow probe adds one phase per flow (or one concurrent-flows phase when
`concurrent` is true). Grep `done` and sort by the trailing seconds to find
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

`Leaf-spine Clos` is the scaled two-tier fabric for large sweeps: leaves and
spines are independent, `leaf_oversubscription` sets aggregate host capacity
per leaf against its uplinks (each spine link carries its share), and stub
mode gives one host per leaf carrying the whole leaf rate. Use it when you
want many ToRs and many ECMP paths per link; use Azure Clos when you want the
three-tier paper shape.

The interactive prompt accepts `leaf_oversubscription`; for example, enter
`3` to make aggregate host-link capacity per leaf three times its aggregate
leaf-to-spine capacity. This is a local leaf ratio, not the paper's network-wide
worst-case oversubscription ratio.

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
instance is `radix=128, tors=960` (64 servers per ToR, 640 aggregation
switches, 160 spines, 1,760 switches against RNG's 960 routers); the
default `radix=4, tors=12` is the paper's Figure 1a shape (12 ToRs,
24 hosts) and stays small enough to build quickly.

`traffic.scope` comes from the traffic model: `Uniform random host pairs` uses
`host`; `Matching`, `Hub` and `Clique` use `tor`, applying the pattern to the
leaf graph and expanding each leaf flow into host flows at the leaf's full
rate. Azure Clos and Leaf-spine Clos then default to stub hosts for those
patterns. Both settings
can be overridden in a config file.

The UDP per-flow probe runs the selected flows one at a time by default. Each
flow records an idle ICMP baseline, then another ping probe runs concurrently
with the iperf flow to capture loaded packet loss and RTT. Set
`"concurrent": true` on the experiment to run all flows together instead; the
result is then contention-limited rather than single-flow capacity. Client,
server, and ping output are kept in `iperf.log`. Each flow is bounded by its
configured duration plus a 15-second timeout.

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
statistics. Active fractions that round to the same number of leaves are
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

### Failure tests

`Static failure test` needs no Mininet. It removes the selected links or
switches from a topology copy and reports pair reachability, edge-disjoint
paths, and aggregate pair-capacity loss. `experiment-config.failure-static.json`
runs it for RNG, Leaf-spine, Jupiter, and Clos with one ToR uplink and one ToR
switch
per topology.

`Failure sweep` applies one failure set before routing and runs the load sweep
on the surviving topology. `experiment-config.failure-sweep.json` pairs each
topology's failed run with an identical no-failure `Load sweep` run. After the
batch completes, compare each pair with:

```bash
python3 compare_failure_sweep.py test-results/batch-...-experiment-config.failure-sweep
```

It writes `failure-comparison.csv` in the batch directory with
`oversubscription_ratio_base`, `oversubscription_ratio_failed`, and
`degradation_factor = failed / base` per active fraction. See
[FAILURE-EXPERIMENTS.md](./FAILURE-EXPERIMENTS.md) for the failure model and
caveats.

### Real Mininet integration tests

The normal `unittest discover -s tests` suite mocks Mininet, so it checks the
logic but not an actual network build. To exercise the real runners:

```bash
sudo env RUN_REAL_MININET=1 ~/mininet-env/bin/python3 \
    -m unittest tests.test_real_experiments -v
```

That module always runs the 8-run static failure config without root. With root
and `RUN_REAL_MININET=1` it also runs one real `Load sweep`, one real
`Failure sweep`, and one real `UDP per-flow probe` on a small RNG topology. It
checks completed status, flow counts, required columns, valid flags, and the
absence of `inf`; it does not assert exact Mbps because throughput is timing-
and hash-dependent. Without root or without the environment variable, those
three tests are reported as skipped, so the normal suite stays safe and fast.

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
  reach. A 128x32 Leaf-spine Clos with 0.625 Mbps spine links has 32 disjoint
paths,
  aggregate ratio 1.0, and single-path ratio 32.0.
* `topology_summary`: node and link counts by type/layer, host and fabric
  capacity, link capacity distribution, hosts per ToR, connectivity.

Pair analysis costs one max-flow solve per pair (~40 ms at 128 ToRs), so at
most `pair_sample` pairs are analyzed (default 32; the sample is deterministic
for `pair_seed`). Every pair is analyzed when the fabric has fewer than that.

To try Spraypoint on the same measurement path, run
[experiment-config.spraypoint.json](./experiment-config.spraypoint.json) with
the `--config` command. It uses a 4-ary Clos topology, one flow, and a
three-second throughput test.

### RNG topology

`RNG random graph` builds the flat, quasi-random fabric from
[RNG-paper.pdf](./RNG-paper.pdf): `n` switches, each with `d` fabric uplinks
wired as a uniformly random, connected, simple `d`-regular graph, and
`hosts_per_switch` hosts on every switch. Its parameters are `n`, `d`,
`hosts_per_switch`, `host_link_mbps`, `fabric_link_mbps`, and `seed` (the
wiring is reproducible per seed; `n * d` must be even). This v1 builds the
logical switch-to-switch graph directly; the paper's optical ShuffleBoxes are
not modelled. The graph has cycles, so use it with `Spraypoint` routing: the
default `OVS controller` learning switch floods ARP around loops. The
oversubscription experiment only supports Clos layers and rejects RNG.

```bash
# Full runner path: RNG + Spraypoint + UDP iperf
sudo /home/rng/mininet-env/bin/python /home/rng/Evaluating_RNG/run_experiment.py \
  --config /home/rng/Evaluating_RNG/experiment-config.rng.json

# Deploy Spraypoint on an RNG fabric and pingAll (exit 0 on success)
sudo /home/rng/mininet-env/bin/python /home/rng/Evaluating_RNG/verify_rng.py -n 16 -d 4

# Offline: compile the rules and simulate every host pair, no root needed
python3 verify_rng.py --dry-run -n 16 -d 4

# Unit tests (offline)
python3 -m unittest tests/test_rng_topology.py -v
```

## Running large topologies

Large fabrics create tens of thousands of virtual interfaces in the root
network namespace. For example, `Leaf-spine Clos` with 256 leaves, 64 spines
and
2 hosts per leaf creates about 34k. Several host daemons react to every one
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

For scale, the full 256x64 Leaf-spine Clos run with ECMP and a load sweep took
92 min originally and about 27 min with these changes. Most of the remaining
time (about 15 min) is OVS adding the 34k switch ports at startup.
