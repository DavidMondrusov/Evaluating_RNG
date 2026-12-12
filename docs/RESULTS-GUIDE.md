# Results guide

Every run writes machine-readable output, but not every column is a headline
result. This page says which value to read for each experiment and which ones
are supporting detail.

## Where results live

A config batch looks like:

```
test-results/batch-<timestamp>-<config>/
  01-rng-base/
    results.json
    status.log
    load-sweep.csv
    load-sweep.log
  02-rng-fail/
    results.json
    status.log
    load-sweep.csv
    load-sweep.log
```

- `results.json` is the run summary: `status`, `config`, `experiments`, and the
  experiment-specific fields.
- `status.log` is the phase timing and any failure. Grep `fail` first.
- The experiment CSV is the row-level data; the files are named in each section
  below.
- Empty CSV cells mean "undefined", not zero and not infinity. Treat
  `valid=0` as no usable result for that row.

## Quick answers

| Question | Experiment | Read this |
|---|---|---|
| What is the topology's capacity and path diversity? | `Static topology analysis` | `maximum_oversubscription_ratio`; `pair_analysis.edge_disjoint_paths`; `pair_analysis.pair_capacity_mbps`; `worst_pair` |
| What is the worst-pair oversubscription under load? | `Load sweep` | `oversubscription_ratio` at each `active_fraction` |
| How much did a failure hurt? | `Failure sweep` + `extra_scripts/compare_failure_sweep.py` | `degradation_factor`, fail/base `oversubscription_ratio`, `fail_valid` |
| What is the Spraypoint path-length distribution? | `Spraypoint path length distribution` | `mean_hops`, `median_hops`, `pair_mean_hops`, `unreachable_fraction`; the CSV CDF |
| What are ECMP shortest-path lengths? | `ECMP shortest path length distribution` | `mean_hops`, `median_hops`, `pair_mean_hops`, `unreachable_fraction`; the CSV CDF |
| What is the total congestion level? | `Load sweep` | `aggregate_offered_to_delivered_ratio` (secondary) |

## Path-length distributions

Both path-length experiments are static: they need no Mininet or traffic.
`Spraypoint path length distribution` measures the paths induced by Spraypoint
for every ordered ToR pair. `ECMP shortest path length distribution` measures
the shortest fabric-hop distance for every ordered ToR pair; all ECMP paths
between a pair have the same hop count. Each reports the reachable-pair hop
distribution and the fraction of unreachable pairs.

## Static topology analysis

No Mininet, no traffic. Files: `oversubscription.csv`, `tor-pairs.csv`.

Primary result:

- `results.json.experiments[i].maximum_oversubscription_ratio` — the largest
  fabric-facing downstream/upstream ratio over transit switches. Access
  switches without downstream fabric links are excluded, so this is
  independent of host count. It is not the end-to-end ratio for a ToR pair;
  it can be `null` when the topology has no transit tier to compare.
- `pair_analysis.edge_disjoint_paths.{min,median,mean,max}` — path diversity per
  ToR pair; this is the natural static comparison to the paper's Fig. 12.
- `pair_analysis.pair_capacity_mbps.{min,median,mean}` — aggregate max-flow
  capacity per pair, in Mbps.
- `pair_analysis.worst_pair` — the pair with the lowest capacity and path count.
- `podset_oversubscription` — for a podset fabric (Azure Clos) the aggregate
  spine-to-spine cut ratio; `null` for flat and two-tier topologies. This is
  the ratio the per-switch fields cannot show.

Supporting:

- `pair_analysis.shortest_path_hops` — actual shortest fabric-hop distance for
  each analyzed ToR pair; computed independently of edge-disjoint path search.
- `tor-pairs.csv` has `single_path_capacity_min_mbps` and
  `single_path_oversubscription_ratio` per pair — what one hashed flow would
  get, not the fabric's aggregate ratio.
- `topology_summary.connected_components` / `is_connected`.

Do not quote `maximum_oversubscription_ratio` as the paper's end-to-end `r`.
For a Clos it is per tier; for RNG it is the ToR access layer only.

## Load sweep

Requires Mininet. File: `load-sweep.csv`, one row per active fraction (after
combining `matrix_repetitions`).

Primary result:

- `oversubscription_ratio` — `1 / min(delivered/offered)` over complete leaf
  pairs. This is the worst-pair metric, the closest to the paper's worst-flow
  measure. Report it per `active_fraction`; do not collapse the curve to one
  number without saying which fraction.
- `minimum_flow_rate_fraction` — the same quantity before inversion; useful when
  explaining a ratio.
- `valid` — `1` only when every flow on every pair measured and a ratio exists.

Supporting:

- `aggregate_offered_to_delivered_ratio` — total offered / total delivered
  across measured flows. It can look good while one pair is starved; use it as
  the second number, not the headline.
- `min_oversubscription_ratio` / `max_oversubscription_ratio` — spread across
  matrix repetitions, not across pairs.
- `delivered_mbps`, `offered_mbps`, `sent_mbps`, `packet_loss_percent`,
  `mean_loaded_rtt_ms`, `mean_idle_rtt_ms`.
- `active_leaf_count`, `flow_count`, `measured_flow_count`,
  `failed_flow_count`.

Do not read `sent_mbps` as delivered. It is the client-reported send rate.
Do not compare raw `delivered_mbps` across topologies with different ToR counts;
use the ratio or goodput fraction.

## Failure sweep

Requires Mininet. File: `load-sweep.csv` with trailing failure columns:
`failure_id`, `failure_mode`, `failure_count`, `failure_seed`,
`failure_set_index`, `failed_elements`, `removed_hosts`.

Primary result:

- The same `oversubscription_ratio` and `valid` fields as the load sweep.
- `failure_id` and `failed_elements` identify exactly which set was applied.
- The paired baseline is a normal `Load sweep` run with the same topology,
  routing, traffic seed, and active fractions.

After the batch, run:

```bash
python3 extra_scripts/compare_failure_sweep.py test-results/batch-<time>-<config>
```

`failure-comparison.csv` adds:

- `oversubscription_ratio_base`, `oversubscription_ratio_failed`.
- `degradation_factor = failed / base`. Above 1 means worse; below 1 usually
  means noise or hash placement changed.
- `aggregate_degradation_factor` for the aggregate ratio.
- `goodput_base`, `goodput_failed` (`delivered/offered`).
- `base_valid`, `fail_valid`, `notes`.

Treat a comparison row as usable only when both `base_valid` and `fail_valid`
are 1. A failed flow is not a zero-throughput result; the ratio is left empty.

## Spraypoint path length distribution

Static; requires `routing.name = "Spraypoint"`. File:
`path-length-distribution.csv` with `hops`, `path_fraction`,
`cumulative_fraction`.

Primary result:

- `mean_hops` — mean fabric hops between ToR switches, weighted by path
  probability.
- `median_hops` — weighted median.
- `pair_mean_hops.{min,median,mean,max}` — spread of per-pair means.
- `unreachable_fraction` — share of source/destination ToR pairs with no
  Spraypoint path. Non-zero means the small fabric cannot realize the pointing
  graph; do not silently drop those pairs.
- `dropped_spray_fraction` — share of spray branches with no pointing path.

Use the CSV for the CDF (paper Fig. 7), not only the mean.

## Run-level fields

`results.json` also has:

- `status` — `completed` or `failed`.
- `error` — the failure message when a run fails.
- `experiments[i].name` and `.parameters` — what was actually run after
  defaults were merged.
- `experiments[i].csv_file` — the row-level file for that experiment.

The `status.log` phases are useful when a run is slow or fails: `topology
build`, `traffic plan`, `topology transform`, `mininet cleanup`, `mininet
build`, `mininet start`, `routing configure`, `experiment`, and `mininet stop`.
