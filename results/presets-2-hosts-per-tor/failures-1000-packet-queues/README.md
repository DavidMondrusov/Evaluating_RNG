# Switch failures on the 96-ToR presets, 1,000-packet queues

Packet loss before and after a switch failure in RNG-07, FAT-07 and AZ-07
(96 ToRs and 192 hosts each), measured in Mininet on the test VM on
8 December 2026.

This repeats the experiment in [`../failures/`](../failures/README.md) with
two changes:

- Every link of every fabric has a queue of 1,000 packets. In the first
  experiment the queues were the builders' defaults: 50 packets in the RNG
  and the fat tree, 1,000 in the Azure Clos.
- Each fabric is offered the rate of its passing divisor from the
  [binary search](../binary-search/README.md), found with these queues:
  8.79 (RNG, mean of three random graphs), 3.67 (fat tree) and 1.54 (Azure
  Clos). The first experiment used 10, 4 and 2.

## Experiment

- Config: [`configs/experiment-config.failure-presets.json`](../../../configs/experiment-config.failure-presets.json),
  30 runs, code at commit `afb27b5`.
- Failure: 5% or 10% of all switches of a fabric, chosen at random with
  failure seeds 1 to 5. That is 5 or 10 switches in the RNG, 7 or 13 in the
  fat tree and 7 or 14 in the Azure Clos. The failed switches are the same
  as in the first experiment. For one seed, the switches failed at 10%
  include those failed at 5%.
- Traffic: load sweep with `Matching host pairs`, 16 streams per flow,
  5 seconds, with 12, 24, 48, 72 and 96 active ToRs.
- Each run measures the same traffic twice: before the failure, and after
  it with the routes recomputed. Flows from or to a host on a failed switch
  are left out of the second measurement.

"Failure modeling" in the [main README](../../../README.md) describes the
measurement and the columns of the CSV files.

## Files

- `failure-seeds.csv`: mean, lowest and highest value over the five failure
  seeds, for each fabric, failure size, number of active ToRs and measurement
  (`intact` is before the failure, `rerouted` after it).
- `runs/<run>/`: one folder per run, with `failure-summary.csv`,
  `results.json`, `intact/load-sweep.csv`, `rerouted/load-sweep.csv`,
  `status.log` and `traffic-matrix.xml`.
- `failure-loss.png` and `failure-comparison.png`: the charts below.
- The iperf3 logs (`load-sweep.log.gz`) are on the test VM only, in
  `/home/rng/failure-aggregate-tests/code-afb27b5/test-results/batch-20261208T025119017983Z-experiment-config.failure-presets`.

## Chart

![Packet loss before and after a switch failure](failure-loss.png)

Each thin line is one failure seed. The number in each panel is the mean
packet loss after the failure with all 96 ToRs active. Made by
`extra_scripts/plot_failure_loss.py` with this folder as its argument.

## Packet loss before the failure

Before the failure, no measurement lost more than 0.58% (RNG-07), 0.71%
(FAT-07) or 0.96% (AZ-07) of the sent traffic, and no flow failed. This is
more than in the first experiment (0.27%, 0.20%, 0.00%), because each
fabric now starts closer to its limit.

## Change in packet loss after the failure

Packet loss after the failure minus packet loss before it, in percentage
points: mean over the five failure seeds (lowest to highest).

### 5% of the switches failed

| Fabric | 12 active ToRs | 24 | 48 | 72 | 96 |
|---|---|---|---|---|---|
| RNG-07 | +0.00 (-0.06 to +0.11) | -0.06 (-0.15 to -0.01) | +0.08 (-0.08 to +0.25) | +0.04 (-0.12 to +0.10) | +0.05 (-0.21 to +0.22) |
| FAT-07 | +0.00 (-0.00 to +0.00) | +0.01 (-0.00 to +0.02) | +4.22 (-0.01 to +21.08) | +5.85 (+0.01 to +23.53) | +8.75 (-0.11 to +31.52) |
| AZ-07 | +0.91 (-0.01 to +1.96) | +1.77 (+0.00 to +3.93) | +1.50 (+0.07 to +3.59) | +1.92 (+0.31 to +4.21) | +2.88 (+0.81 to +5.74) |

### 10% of the switches failed

| Fabric | 12 active ToRs | 24 | 48 | 72 | 96 |
|---|---|---|---|---|---|
| RNG-07 | +0.01 (-0.16 to +0.19) | +0.01 (-0.07 to +0.13) | +0.09 (-0.07 to +0.36) | +0.08 (-0.06 to +0.19) | +0.18 (-0.10 to +0.35) |
| FAT-07 | +0.00 (+0.00 to +0.00) | +0.01 (-0.00 to +0.01) | +3.06 (+0.01 to +15.23) | +3.65 (-0.10 to +16.81) | +6.60 (-0.43 to +22.02) |
| AZ-07 | +1.61 (+0.02 to +2.56) | +1.80 (+0.00 to +3.93) | +1.79 (+0.74 to +3.83) | +2.11 (+0.80 to +4.75) | +3.87 (+0.66 to +8.04) |

## Comparison with the first experiment

![The two failure experiments](failure-comparison.png)

Made by `extra_scripts/plot_failure_comparison.py` (writes it here).

Change in packet loss with all 96 ToRs active, mean over the five seeds
(lowest to highest):

| Fabric | Switches failed | First experiment | This experiment |
|---|---|---|---|
| RNG-07 | 5% | +0.00 (-0.17 to +0.14) | +0.05 (-0.21 to +0.22) |
| FAT-07 | 5% | +11.82 (-0.02 to +39.38) | +8.75 (-0.11 to +31.52) |
| AZ-07 | 5% | +0.90 (-0.01 to +2.66) | +2.88 (+0.81 to +5.74) |
| RNG-07 | 10% | +0.02 (-0.14 to +0.22) | +0.18 (-0.10 to +0.35) |
| FAT-07 | 10% | +9.52 (-0.05 to +31.18) | +6.60 (-0.43 to +22.02) |
| AZ-07 | 10% | +1.55 (+0.01 to +3.30) | +3.87 (+0.66 to +8.04) |

- The order of the fabrics is the same: the RNG changes least, the fat tree
  most.
- The fat tree loses less than before and the Azure Clos more. The Azure
  Clos is now offered 30% more traffic than in the first experiment
  (divisor 1.54 instead of 2), the fat tree 9% more with queues 20 times as
  long.
- The Azure Clos now loses traffic after a failure at every number of
  active ToRs. In the first experiment it lost none below 72.

## Why the Azure Clos loses traffic with few active ToRs

Every ToR of AZ-07 has two uplinks of 10 Mbps, one to each of the two
tier-1 (aggregation) switches of its pod. A pod has 8 ToRs. At divisor 1.54
the two hosts of a ToR send 13 Mbps together, which is 65% of the two
uplinks. When one of a pod's tier-1 switches fails, each of its ToRs has
one uplink of 10 Mbps left for 13 Mbps, however few other ToRs are active.

The runs show this. The middle columns give the number of ToR uplinks that
carry more than their capacity after the failure, if traffic splits evenly
over the remaining paths, and the measured change in packet loss:

| Run | Failed tier-1, spine | 12 active ToRs | 24 active ToRs |
|---|---|---|---|
| `03-az-07-96tor-switch-5pct-seed1` | 1, 0 | 0 uplinks, -0.0 | 6 uplinks, +2.1 |
| `24-az-07-96tor-switch-10pct-seed4` | 1, 1 | 2 uplinks, +2.0 | 0 uplinks, +0.0 |
| `09-az-07-96tor-switch-5pct-seed2` | 3, 1 | 2 uplinks, +2.0 | 10 uplinks, +3.9 |
| `27-az-07-96tor-switch-5pct-seed5` | 0, 3 | 0 uplinks, +0.0 | 0 uplinks, +0.0 |

- Loss with few active ToRs appears only where an active ToR has lost one
  of its two tier-1 switches. With three spine switches failed and no
  tier-1 switch (seed 5, 5%), the Azure Clos lost nothing up to 72 active
  ToRs.
- In the first experiment each ToR sent 10 Mbps (divisor 2), which one
  uplink still carries. That is why it showed no loss below 72 active ToRs.
- A fat tree ToR sends 5.4 Mbps at its divisor and an RNG ToR 2.3 Mbps, so
  neither is at the limit of a single uplink.

## Traffic not delivered, with the flows of failed ToRs counted

The packet loss above covers only the flows that are still measured after
the failure. Here the flows from or to a host on a failed ToR count as
traffic that did not arrive. The values are in percent of the traffic sent
before the failure, with all 96 ToRs active: mean over the five failure
seeds (lowest to highest). They are the columns `undelivered_percent`,
`lost_host_flow_percent` and `undelivered_in_fabric_percent` of
`failure-seeds.csv`.

| Fabric | Switches failed | Not delivered | Flows of failed ToRs | Not delivered by the fabric |
|---|---|---|---|---|
| RNG-07 | 5% | 10.43 (8.74 to 10.98) | 10.00 (8.33 to 10.42) | 0.43 (0.24 to 0.57) |
| FAT-07 | 5% | 19.08 (13.46 to 36.54) | 10.42 (6.25 to 14.58) | 8.66 (0.13 to 30.29) |
| AZ-07 | 5% | 12.71 (10.65 to 14.65) | 9.58 (4.17 to 12.50) | 3.13 (1.08 to 6.49) |
| RNG-07 | 10% | 20.73 (19.11 to 21.31) | 20.42 (18.75 to 20.83) | 0.32 (0.10 to 0.48) |
| FAT-07 | 10% | 26.93 (21.28 to 37.08) | 21.25 (18.75 to 25.00) | 5.68 (0.15 to 18.33) |
| AZ-07 | 10% | 24.70 (22.56 to 27.11) | 21.25 (16.67 to 25.00) | 3.45 (0.68 to 6.98) |

## Each run with all 96 ToRs active

Every RNG switch is a ToR. In the fat tree and the Azure Clos a failed
switch is a ToR, an aggregation switch or a spine switch.

| Run | Failed ToRs | Failed aggregation | Failed spine | Flows left of 192 | Loss before | Loss after | Change |
|---|---|---|---|---|---|---|---|
| `01-rng-07-96tor-switch-5pct-seed1` | 5 | | | 172 | 0.41% | 0.58% | +0.17 |
| `04-rng-07-96tor-switch-10pct-seed1` | 10 | | | 152 | 0.30% | 0.64% | +0.35 |
| `07-rng-07-96tor-switch-5pct-seed2` | 5 | | | 176 | 0.27% | 0.49% | +0.22 |
| `10-rng-07-96tor-switch-10pct-seed2` | 10 | | | 156 | 0.15% | 0.44% | +0.29 |
| `13-rng-07-96tor-switch-5pct-seed3` | 5 | | | 172 | 0.36% | 0.26% | -0.10 |
| `16-rng-07-96tor-switch-10pct-seed3` | 10 | | | 152 | 0.28% | 0.52% | +0.24 |
| `19-rng-07-96tor-switch-5pct-seed4` | 5 | | | 172 | 0.58% | 0.37% | -0.21 |
| `22-rng-07-96tor-switch-10pct-seed4` | 10 | | | 152 | 0.29% | 0.19% | -0.10 |
| `25-rng-07-96tor-switch-5pct-seed5` | 5 | | | 172 | 0.30% | 0.46% | +0.16 |
| `28-rng-07-96tor-switch-10pct-seed5` | 10 | | | 152 | 0.24% | 0.35% | +0.11 |
| `02-fat-07-96tor-switch-5pct-seed1` | 6 | 1 | 0 | 168 | 0.59% | 1.60% | +1.02 |
| `05-fat-07-96tor-switch-10pct-seed1` | 11 | 2 | 0 | 152 | 0.14% | 0.54% | +0.40 |
| `08-fat-07-96tor-switch-5pct-seed2` | 3 | 3 | 1 | 180 | 0.38% | 31.90% | +31.52 |
| `11-fat-07-96tor-switch-10pct-seed2` | 9 | 3 | 1 | 156 | 0.20% | 22.22% | +22.02 |
| `14-fat-07-96tor-switch-5pct-seed3` | 5 | 2 | 0 | 172 | 0.40% | 3.22% | +2.82 |
| `17-fat-07-96tor-switch-10pct-seed3` | 11 | 2 | 0 | 148 | 0.26% | 2.25% | +1.98 |
| `20-fat-07-96tor-switch-5pct-seed4` | 7 | 0 | 0 | 164 | 0.28% | 0.17% | -0.11 |
| `23-fat-07-96tor-switch-10pct-seed4` | 12 | 1 | 0 | 144 | 0.71% | 0.28% | -0.43 |
| `26-fat-07-96tor-switch-5pct-seed5` | 4 | 3 | 0 | 176 | 0.54% | 9.03% | +8.49 |
| `29-fat-07-96tor-switch-10pct-seed5` | 9 | 4 | 0 | 156 | 0.41% | 9.42% | +9.01 |
| `03-az-07-96tor-switch-5pct-seed1` | 6 | 1 | 0 | 168 | 0.44% | 1.25% | +0.81 |
| `06-az-07-96tor-switch-10pct-seed1` | 12 | 1 | 1 | 144 | 0.31% | 0.97% | +0.66 |
| `09-az-07-96tor-switch-5pct-seed2` | 3 | 3 | 1 | 184 | 0.96% | 6.70% | +5.74 |
| `12-az-07-96tor-switch-10pct-seed2` | 9 | 4 | 1 | 160 | 0.25% | 6.95% | +6.70 |
| `15-az-07-96tor-switch-5pct-seed3` | 5 | 2 | 0 | 172 | 0.28% | 2.94% | +2.67 |
| `18-az-07-96tor-switch-10pct-seed3` | 12 | 2 | 0 | 148 | 0.55% | 2.04% | +1.49 |
| `21-az-07-96tor-switch-5pct-seed4` | 6 | 1 | 0 | 168 | 0.27% | 2.42% | +2.15 |
| `24-az-07-96tor-switch-10pct-seed4` | 12 | 1 | 1 | 144 | 0.33% | 2.80% | +2.48 |
| `27-az-07-96tor-switch-5pct-seed5` | 4 | 0 | 3 | 176 | 0.20% | 3.21% | +3.01 |
| `30-az-07-96tor-switch-10pct-seed5` | 9 | 1 | 4 | 160 | 0.27% | 8.31% | +8.04 |

One flow failed in the whole experiment: in
`12-az-07-96tor-switch-10pct-seed2` after the failure, with 96 active ToRs.
It counts as sent and not delivered.

## Reading the results

- The RNG's packet loss changed by at most 0.36 points in every measurement.
- The fat tree's packet loss depends on which switches fail. With only ToRs
  failed it did not change (seed 4, 5%). With three aggregation switches and
  one of its two spine switches failed it rose by 32 points (seed 2, 5%).
  That seed sets the mean.
- The Azure Clos lost 0.7 to 8 points more with all ToRs active, in every
  run.
- A failed ToR removes its own flows from the measurement, so a larger
  failure does not always mean more loss: the fat tree's mean change is
  lower at 10% than at 5%. The table that counts the flows of failed ToRs
  shows the full effect.
- The fabrics are offered different absolute rates: the host rate divided
  by 8.79, 3.67 and 1.54. Each starts at the load it carries without loss.
- Five seeds give a wide range for the fat tree.
