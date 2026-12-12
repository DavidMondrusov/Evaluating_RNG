# Switch failures on the 96-ToR presets, 10 failure seeds, RNG on three graphs

Packet loss before and after a switch failure in RNG-07, FAT-07 and AZ-07
(96 ToRs and 192 hosts each), measured in Mininet on the test VM on
9 December 2026. These are the failure results the report uses.

This is the experiment in
[`../failures-1000-packet-queues/`](../failures-1000-packet-queues/README.md)
with two changes:

- 10 failure seeds instead of 5. Seeds 1 to 5 fail the same switches as
  there.
- The RNG runs on three random graphs (graph seeds 1, 2 and 3) instead of
  one, because the wiring of a random graph is a variable of its own.

Everything else is the same: every link has a queue of 1,000 packets, and
each fabric is offered the rate of its passing divisor from the
[binary search](../binary-search/README.md): 8.79 (RNG, mean of the three
graphs), 3.67 (fat tree) and 1.54 (Azure Clos).

## Experiment

- Config: [`configs/experiment-config.failure-presets-10-sets-3-graphs.json`](../../../configs/experiment-config.failure-presets-10-sets-3-graphs.json),
  100 runs, code at commit `4e756b2`. The docstring of
  [`extra_scripts/failure_presets_config.py`](../../../extra_scripts/failure_presets_config.py)
  has the command that writes this config.
- Runs: for each failure seed and failure size, the RNG on each of its
  three graphs, the fat tree and the Azure Clos. That is 60 RNG runs, 20 fat
  tree runs and 20 Azure Clos runs.
- Failure: 5% or 10% of all switches of a fabric, chosen at random with
  failure seeds 1 to 10. That is 5 or 10 switches in the RNG, 7 or 13 in the
  fat tree and 7 or 14 in the Azure Clos. For one seed, the switches failed
  at 10% include those failed at 5%.
- Traffic: load sweep with `Matching host pairs`, 16 streams per flow,
  5 seconds, with 12, 24, 48, 72 and 96 active ToRs.
- Each run measures the same traffic twice: before the failure, and after
  it with the routes recomputed. Flows from or to a host on a failed switch
  are left out of the second measurement. A flow between two working ToRs
  that the fabric can no longer connect counts as sent and not delivered.

"Failure modeling" in the [main README](../../../README.md) describes the
measurement and the columns of the CSV files.

To repeat the experiment and combine the seeds:

```bash
sudo /home/rng/mininet-env/bin/python run_experiment.py --wait \
  --config configs/experiment-config.failure-presets-10-sets-3-graphs.json
sudo python3 extra_scripts/summarize_failures.py test-results/batch-<time>-experiment-config.failure-presets-10-sets-3-graphs
```

It took 4 hours 35 minutes on the test VM.

## Files

- `runs/<run>/`: one folder per run, with `failure-summary.csv`,
  `results.json`, `intact/load-sweep.csv`, `rerouted/load-sweep.csv`,
  `status.log` and `traffic-matrix.xml`.
- `failure-seeds.csv`: mean, lowest and highest value over the ten failure
  seeds, for each fabric (each RNG graph separately), failure size, number
  of active ToRs and measurement (`intact` is before the failure,
  `rerouted` after it). Written by `extra_scripts/summarize_failures.py`.
- `failure-runs.csv`: one row per run with the failed switches by tier, the
  working ToRs that lost every uplink, the flows, and the packet loss before
  and after the failure at each share of active ToRs.
- `failure-5pct-packet-loss-by-active-fraction`,
  `failure-10pct-packet-loss-by-active-fraction` and
  `failure-packet-loss-by-failure-set`, each as `.png` and `.pdf`: the
  figures below, which are the report's failure figures.
- `failure-runs.csv` and the figures are written by
  [`extra_scripts/plot_failure_sets.py`](../../../extra_scripts/plot_failure_sets.py):

  ```bash
  ~/rng-oversubscription/plot-env/bin/python extra_scripts/plot_failure_sets.py
  ```

- The iperf3 logs (`load-sweep.log.gz`) are on the test VM only, in
  `/home/rng/failure-aggregate-tests/code-4e756b2/test-results/batch-20261209T062400674343Z-experiment-config.failure-presets-10-sets-3-graphs`.

## Figures

Mean packet loss after the failure (solid) and before it (dashed) against
the share of active ToRs. Each Clos line is the mean of 10 runs, the RNG
line the mean of 30 runs (10 failure seeds on each of 3 graphs).

![5% of the switches failed](failure-5pct-packet-loss-by-active-fraction.png)
![10% of the switches failed](failure-10pct-packet-loss-by-active-fraction.png)

Every run with all 96 ToRs active. The bar is the mean.

![Packet loss of every run](failure-packet-loss-by-failure-set.png)

## Packet loss with all 96 ToRs active

| Fabric | Switches failed | Runs | Mean before | Mean after | Median after | Lowest to highest after | Mean change in points |
|---|---|---|---|---|---|---|---|
| RNG-07 | 5% | 30 | 0.42% | 0.48% | 0.44% | 0.16% to 1.13% | +0.06 |
| FAT-07 | 5% | 10 | 0.43% | 7.27% | 3.62% | 0.10% to 31.62% | +6.84 |
| AZ-07 | 5% | 10 | 0.30% | 2.66% | 2.70% | 0.67% to 6.30% | +2.37 |
| RNG-07 | 10% | 30 | 0.33% | 0.66% | 0.67% | 0.14% to 1.32% | +0.33 |
| FAT-07 | 10% | 10 | 0.40% | 10.22% | 9.59% | 0.01% to 23.20% | +9.83 |
| AZ-07 | 10% | 10 | 0.30% | 7.22% | 3.28% | 0.99% to 20.67% | +6.92 |

Before the failure, no measurement at any number of active ToRs lost more
than 0.73% (RNG-07), 0.77% (FAT-07) or 0.60% (AZ-07) of the sent traffic,
and no flow failed.

The RNG's three graphs, mean packet loss after the failure (highest run):

| Switches failed | Graph 1 | Graph 2 | Graph 3 |
|---|---|---|---|
| 5% | 0.38% (0.51%) | 0.52% (1.13%) | 0.55% (0.84%) |
| 10% | 0.56% (0.85%) | 0.69% (1.32%) | 0.74% (1.32%) |

## Packet loss after the failure, by number of active ToRs

Mean over the runs in percent (lowest to highest).

### 5% of the switches failed

| Fabric | 12 active ToRs | 24 | 48 | 72 | 96 |
|---|---|---|---|---|---|
| RNG-07 | 0.13 (0.01 to 0.24) | 0.21 (0.10 to 0.90) | 0.24 (0.11 to 0.49) | 0.33 (0.07 to 0.63) | 0.48 (0.16 to 1.13) |
| FAT-07 | 1.66 (-0.00 to 16.65) | 0.90 (-0.01 to 9.08) | 3.42 (-0.03 to 20.87) | 5.24 (-0.07 to 23.80) | 7.27 (0.10 to 31.62) |
| AZ-07 | 1.25 (0.00 to 5.20) | 1.83 (0.01 to 4.25) | 1.50 (-0.00 to 3.42) | 1.65 (0.07 to 3.19) | 2.66 (0.67 to 6.30) |

### 10% of the switches failed

| Fabric | 12 active ToRs | 24 | 48 | 72 | 96 |
|---|---|---|---|---|---|
| RNG-07 | 0.16 (0.05 to 0.26) | 0.23 (0.10 to 0.71) | 0.30 (0.17 to 0.61) | 0.42 (0.13 to 1.01) | 0.66 (0.14 to 1.32) |
| FAT-07 | 3.33 (-0.00 to 16.65) | 2.85 (-0.01 to 11.10) | 4.09 (-0.04 to 16.18) | 7.71 (-0.05 to 21.00) | 10.22 (0.01 to 23.20) |
| AZ-07 | 5.31 (0.00 to 17.97) | 4.82 (0.00 to 18.17) | 4.55 (0.84 to 16.46) | 5.40 (0.80 to 17.54) | 7.22 (0.99 to 20.67) |

## Each fat tree and Azure Clos run with all 96 ToRs active

A failed switch is a ToR, an aggregation switch (tier 1 in the Azure Clos)
or a spine switch. FAT-07 has 96 ToRs, 32 aggregation switches and 2 spine
switches; AZ-07 has 96 ToRs, 24 aggregation switches and 16 spine switches.
"Cut-off ToRs" are working ToRs whose aggregation switches all failed.
`failure-runs.csv` has the same values for the 60 RNG runs, where every
failed switch is a ToR and no ToR was cut off.

| Run | Failed ToRs | Failed aggregation | Failed spine | Cut-off ToRs | Flows left of 192 | Failed flows | Loss before | Loss after | Change |
|---|---|---|---|---|---|---|---|---|---|
| `04-fat-07-96tor-switch-5pct-seed1` | 6 | 1 | 0 | 0 | 168 | 0 | 0.60% | 1.57% | +0.97 |
| `14-fat-07-96tor-switch-5pct-seed2` | 3 | 3 | 1 | 0 | 180 | 0 | 0.37% | 31.62% | +31.24 |
| `24-fat-07-96tor-switch-5pct-seed3` | 5 | 2 | 0 | 0 | 172 | 0 | 0.08% | 3.32% | +3.25 |
| `34-fat-07-96tor-switch-5pct-seed4` | 7 | 0 | 0 | 0 | 164 | 0 | 0.59% | 0.10% | -0.49 |
| `44-fat-07-96tor-switch-5pct-seed5` | 4 | 3 | 0 | 0 | 176 | 0 | 0.43% | 9.15% | +8.72 |
| `54-fat-07-96tor-switch-5pct-seed6` | 6 | 1 | 0 | 0 | 168 | 0 | 0.16% | 3.91% | +3.74 |
| `64-fat-07-96tor-switch-5pct-seed7` | 6 | 1 | 0 | 0 | 168 | 0 | 0.37% | 1.59% | +1.21 |
| `74-fat-07-96tor-switch-5pct-seed8` | 5 | 2 | 0 | 6 | 172 | 24 | 0.48% | 14.08% | +13.60 |
| `84-fat-07-96tor-switch-5pct-seed9` | 6 | 1 | 0 | 0 | 168 | 0 | 0.77% | 4.20% | +3.43 |
| `94-fat-07-96tor-switch-5pct-seed10` | 5 | 2 | 0 | 0 | 172 | 0 | 0.45% | 3.20% | +2.75 |
| `09-fat-07-96tor-switch-10pct-seed1` | 11 | 2 | 0 | 0 | 152 | 0 | 0.37% | 0.06% | -0.31 |
| `19-fat-07-96tor-switch-10pct-seed2` | 9 | 3 | 1 | 0 | 156 | 0 | 0.50% | 23.20% | +22.70 |
| `29-fat-07-96tor-switch-10pct-seed3` | 11 | 2 | 0 | 0 | 148 | 0 | 0.58% | 1.99% | +1.41 |
| `39-fat-07-96tor-switch-10pct-seed4` | 12 | 1 | 0 | 0 | 144 | 0 | 0.47% | 0.01% | -0.46 |
| `49-fat-07-96tor-switch-10pct-seed5` | 9 | 4 | 0 | 0 | 156 | 0 | 0.19% | 9.36% | +9.18 |
| `59-fat-07-96tor-switch-10pct-seed6` | 10 | 3 | 0 | 0 | 152 | 0 | 0.40% | 4.86% | +4.46 |
| `69-fat-07-96tor-switch-10pct-seed7` | 9 | 4 | 0 | 6 | 156 | 20 | 0.25% | 17.50% | +17.25 |
| `79-fat-07-96tor-switch-10pct-seed8` | 10 | 3 | 0 | 6 | 152 | 24 | 0.60% | 20.13% | +19.54 |
| `89-fat-07-96tor-switch-10pct-seed9` | 8 | 5 | 0 | 0 | 160 | 0 | 0.41% | 9.82% | +9.41 |
| `99-fat-07-96tor-switch-10pct-seed10` | 7 | 6 | 0 | 6 | 164 | 20 | 0.22% | 15.31% | +15.09 |
| `05-az-07-96tor-switch-5pct-seed1` | 6 | 1 | 0 | 0 | 168 | 0 | 0.06% | 1.04% | +0.98 |
| `15-az-07-96tor-switch-5pct-seed2` | 3 | 3 | 1 | 0 | 184 | 0 | 0.05% | 6.30% | +6.25 |
| `25-az-07-96tor-switch-5pct-seed3` | 5 | 2 | 0 | 0 | 172 | 0 | 0.32% | 3.10% | +2.78 |
| `35-az-07-96tor-switch-5pct-seed4` | 6 | 1 | 0 | 0 | 168 | 0 | 0.45% | 2.70% | +2.25 |
| `45-az-07-96tor-switch-5pct-seed5` | 4 | 0 | 3 | 0 | 176 | 0 | 0.44% | 2.74% | +2.30 |
| `55-az-07-96tor-switch-5pct-seed6` | 5 | 2 | 0 | 0 | 172 | 0 | 0.27% | 2.59% | +2.32 |
| `65-az-07-96tor-switch-5pct-seed7` | 6 | 0 | 1 | 0 | 172 | 0 | 0.60% | 0.67% | +0.07 |
| `75-az-07-96tor-switch-5pct-seed8` | 5 | 1 | 1 | 0 | 176 | 0 | 0.50% | 1.50% | +1.00 |
| `85-az-07-96tor-switch-5pct-seed9` | 6 | 1 | 0 | 0 | 168 | 0 | 0.10% | 2.69% | +2.58 |
| `95-az-07-96tor-switch-5pct-seed10` | 5 | 2 | 0 | 0 | 172 | 0 | 0.18% | 3.30% | +3.13 |
| `10-az-07-96tor-switch-10pct-seed1` | 12 | 1 | 1 | 0 | 144 | 0 | 0.21% | 0.99% | +0.77 |
| `20-az-07-96tor-switch-10pct-seed2` | 9 | 4 | 1 | 0 | 160 | 0 | 0.49% | 7.70% | +7.21 |
| `30-az-07-96tor-switch-10pct-seed3` | 12 | 2 | 0 | 0 | 148 | 0 | 0.48% | 1.91% | +1.42 |
| `40-az-07-96tor-switch-10pct-seed4` | 12 | 1 | 1 | 0 | 144 | 0 | 0.29% | 3.20% | +2.91 |
| `50-az-07-96tor-switch-10pct-seed5` | 9 | 1 | 4 | 0 | 160 | 0 | 0.23% | 9.01% | +8.77 |
| `60-az-07-96tor-switch-10pct-seed6` | 10 | 3 | 1 | 0 | 152 | 0 | 0.37% | 3.36% | +2.99 |
| `70-az-07-96tor-switch-10pct-seed7` | 9 | 2 | 3 | 0 | 160 | 0 | 0.07% | 2.96% | +2.90 |
| `80-az-07-96tor-switch-10pct-seed8` | 11 | 2 | 1 | 0 | 156 | 0 | 0.30% | 2.87% | +2.57 |
| `90-az-07-96tor-switch-10pct-seed9` | 9 | 2 | 3 | 8 | 156 | 32 | 0.27% | 20.67% | +20.39 |
| `100-az-07-96tor-switch-10pct-seed10` | 7 | 4 | 3 | 8 | 164 | 28 | 0.28% | 19.57% | +19.29 |

## Cut-off pods

A fat tree pod has 6 ToRs and 2 aggregation switches; an Azure Clos pod has
8 ToRs and 2 tier-1 switches. When both upper switches of a pod fail, its
ToRs still work but no path leaves the pod. Their flows fail and count as
sent and not delivered.

- Fat tree: failure seed 8 at 5%, and seeds 7, 8 and 10 at 10%. Six ToRs
  are cut off each time, 20 to 24 flows fail with all ToRs active, and the
  loss is 14% to 20%.
- Azure Clos: failure seeds 9 and 10 at 10%. Eight ToRs are cut off, 28 and
  32 flows fail, and the loss is 20% and 21%.
- RNG: no ToR was cut off and no flow failed in any of the 60 runs.

These six runs are the only ones with failed flows. They also took longer,
because each failed flow waits for iperf3's connection timeout.

## Traffic not delivered, with the flows of failed ToRs counted

The packet loss above covers only the flows that are still measured after
the failure. Here the flows from or to a host on a failed ToR count as
traffic that did not arrive. The values are in percent of the traffic sent
before the failure, with all 96 ToRs active: mean over the ten failure
seeds, and for the RNG over its three graphs. They are the columns
`undelivered_percent`, `lost_host_flow_percent` and
`undelivered_in_fabric_percent` of `failure-seeds.csv`.

| Fabric | Switches failed | Not delivered | Flows of failed ToRs | Not delivered by the fabric |
|---|---|---|---|---|
| RNG-07 | 5% | 10.42 | 10.00 | 0.42 |
| FAT-07 | 5% | 17.74 | 11.04 | 6.70 |
| AZ-07 | 5% | 12.47 | 10.00 | 2.47 |
| RNG-07 | 10% | 20.15 | 19.58 | 0.56 |
| FAT-07 | 10% | 28.17 | 19.79 | 8.38 |
| AZ-07 | 10% | 25.61 | 19.58 | 6.03 |

## Repeat of the earlier experiment

The 30 runs with failure seeds 1 to 5 on RNG graph 1, the fat tree and the
Azure Clos repeat the runs in `../failures-1000-packet-queues/`. Over their
300 measurements the packet loss differs by 0.004 points on average, by
0.11 points on average in absolute value, by less than 0.31 points in 90%
of the measurements and by 1.09 points at most.

## Reading the results

- The RNG's packet loss stays below 1.4% in every run, at both failure
  sizes and on all three graphs.
- The fat tree's packet loss depends on which switches fail. With only ToRs
  failed it does not change (seed 4, 5%). One failed aggregation switch
  costs 1 to 4 points. One of its two spine switches costs 31 points
  (seed 2, 5%). A cut-off pod costs 14 to 20 points.
- The Azure Clos loses 0.7% to 9% in the runs without a cut-off pod, and
  about 20% in the two runs with one. Its ToRs send 13 Mbps over two 10 Mbps
  uplinks, so one failed tier-1 switch overloads the other uplink of every
  ToR in its pod, at any number of active ToRs (see "Why the Azure Clos
  loses traffic with few active ToRs" in the README of the earlier
  experiment).
- With 10 seeds, 10% failed is worse than 5% failed for every fabric. With
  5 seeds the fat tree's mean was lower at 10% than at 5%. A failed ToR
  removes its own flows from the measurement, so single runs can still lose
  less at 10% than at 5% (fat tree seeds 1 to 4).
- The fabrics are offered different absolute rates: the host rate divided
  by 8.79, 3.67 and 1.54. Each starts at the load it carries without loss.
- The fat tree has two spine switches at this size, so one spine is half of
  the capacity between pods.
- The means of the fat tree and the Azure Clos rest on a few runs: the
  spine failure and the cut-off pods.
