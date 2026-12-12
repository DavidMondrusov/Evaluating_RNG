# Switch failures on the 96-ToR presets

Packet loss before and after a switch failure in RNG-07, FAT-07 and AZ-07
(96 ToRs and 192 hosts each), measured in Mininet on the test VM on
7 December 2026.

The experiment was repeated with the same queue length in all three fabrics
and with rate divisors from the binary search:
[`../failures-1000-packet-queues/`](../failures-1000-packet-queues/README.md).

## Experiment

- Config: `configs/experiment-config.failure-presets.json` as it was at commit
  `4208fb2`, 30 runs. The file has changed since.
- Queues: each builder's default, which is 50 packets per link in the RNG
  and the fat tree and 1,000 in the Azure Clos.
- Failure: 5% or 10% of all switches of a fabric, chosen at random with
  failure seeds 1 to 5. That is 5 or 10 switches in the RNG, 7 or 13 in the
  fat tree and 7 or 14 in the Azure Clos.
- Traffic: load sweep with `Matching host pairs`, 16 streams per flow,
  5 seconds, with 12, 24, 48, 72 and 96 active ToRs.
- Rate: each flow gets the full host rate divided by 10 (RNG), 4 (fat tree) or
  2 (Azure Clos). At these rates each fabric carries the traffic of all 96
  ToRs when nothing has failed.
- Each run measures the same traffic twice: before the failure, and after
  it with the routes recomputed. Flows from or to a host on a failed switch
  are left out of the second measurement.

"Failure modeling" in the [main README](../../../README.md) describes the
measurement and the columns of the CSV files.

## Files

- `failure-seeds.csv`: mean, lowest and highest value over the five failure
  seeds, for each fabric, failure size, number of active ToRs and measurement
  (`intact` is before the failure, `rerouted` after it).
- `runs/<run>/`: one folder per run, with
  - `failure-summary.csv`: the values of that run,
  - `results.json`: the full result. Its `failure` entry lists the failed
    switches and links and the hosts on a failed switch,
  - `intact/load-sweep.csv` and `rerouted/load-sweep.csv`: the load sweep's
    own table before and after the failure,
  - `status.log` and `traffic-matrix.xml`.
- `failure-loss.png`: the chart below.
- The iperf3 logs (`load-sweep.log.gz`) are on the test VM only, in
  `/home/rng/failure-aggregate-tests/code-4208fb2/test-results/batch-20261207T090456027562Z-experiment-config.failure-presets`.

## Chart

![Packet loss before and after a switch failure](failure-loss.png)

Each thin line is one failure seed. The number in each panel is the mean
packet loss after the failure with all 96 ToRs active. Made by
`extra_scripts/plot_failure_loss.py` (writes it here).

## Packet loss before the failure

Before the failure, no measurement lost more than 0.27% (RNG-07), 0.20%
(FAT-07) or 0.00% (AZ-07) of the sent traffic, and no flow failed. Values
within about 0.1 points of zero, including negative ones, are below what the
measurement resolves.

## Change in packet loss after the failure

Packet loss after the failure minus packet loss before it, in percentage
points: mean over the five failure seeds (lowest to highest).

### 5% of the switches failed

| Fabric | 12 active ToRs | 24 | 48 | 72 | 96 |
|---|---|---|---|---|---|
| RNG-07 | +0.07 (+0.00 to +0.11) | +0.01 (-0.06 to +0.04) | +0.06 (-0.08 to +0.29) | -0.02 (-0.05 to +0.02) | +0.00 (-0.17 to +0.14) |
| FAT-07 | +0.00 (-0.00 to +0.00) | +0.22 (-0.01 to +1.11) | +4.81 (-0.01 to +24.00) | +7.71 (-0.07 to +30.23) | +11.82 (-0.02 to +39.38) |
| AZ-07 | +0.00 (-0.00 to +0.00) | +0.00 (+0.00 to +0.00) | -0.00 (-0.01 to +0.01) | +0.18 (-0.01 to +0.52) | +0.90 (-0.01 to +2.66) |

### 10% of the switches failed

| Fabric | 12 active ToRs | 24 | 48 | 72 | 96 |
|---|---|---|---|---|---|
| RNG-07 | -0.03 (-0.12 to +0.07) | +0.00 (-0.09 to +0.08) | +0.04 (-0.04 to +0.15) | +0.07 (-0.01 to +0.22) | +0.02 (-0.14 to +0.22) |
| FAT-07 | +0.00 (-0.00 to +0.00) | +0.14 (-0.00 to +0.67) | +3.54 (-0.00 to +17.69) | +5.36 (+0.03 to +23.52) | +9.52 (-0.05 to +31.18) |
| AZ-07 | +0.00 (-0.00 to +0.00) | -0.00 (-0.00 to +0.00) | +0.00 (-0.01 to +0.02) | -0.01 (-0.03 to +0.02) | +1.55 (+0.01 to +3.30) |

## Traffic not delivered, with the flows of failed ToRs counted

The packet loss above covers only the flows that are still measured after
the failure. Here the flows from or to a host on a failed ToR count as
traffic that did not arrive. The values are in percent of the traffic sent
before the failure, with all 96 ToRs active: mean over the five failure
seeds (lowest to highest).

| Fabric | Switches failed | Not delivered | Flows of failed ToRs | Not delivered by the fabric |
|---|---|---|---|---|
| RNG-07 | 5% | 10.11 (8.45 to 10.63) | 10.00 (8.33 to 10.42) | 0.11 (0.03 to 0.21) |
| FAT-07 | 5% | 21.64 (14.54 to 44.22) | 10.42 (6.25 to 14.58) | 11.22 (-0.04 to 37.97) |
| AZ-07 | 5% | 10.42 (6.80 to 13.11) | 9.58 (4.17 to 12.50) | 0.83 (-0.02 to 2.63) |
| RNG-07 | 10% | 20.57 (19.04 to 20.99) | 20.42 (18.75 to 20.83) | 0.16 (0.09 to 0.29) |
| FAT-07 | 10% | 28.96 (21.00 to 44.23) | 21.25 (18.75 to 25.00) | 7.71 (-0.06 to 25.48) |
| AZ-07 | 10% | 22.49 (19.22 to 25.94) | 21.25 (16.67 to 25.00) | 1.24 (-0.02 to 2.75) |

- The three values are the columns `undelivered_percent`,
  `lost_host_flow_percent` and `undelivered_in_fabric_percent` of
  `failure-seeds.csv`, which has them for every number of active ToRs. The
  third is the first minus the second.
- Each failed ToR removes four of the 192 flows: its two hosts each send one
  flow and receive one. Five failed ToRs of 96 therefore remove about 10% of
  the flows.
- The three fabrics lose a similar share of flows this way, because a
  similar number of their ToRs failed: 5 or 10 in the RNG, 3 to 7 or 9 to 12
  in the fat tree and the Azure Clos.
- The last column is lower than the packet loss after the failure, because
  it is in percent of the traffic sent before the failure. For
  `08-fat-07-96tor-switch-5pct-seed2` it is 37.97% against 39.58%.

## Each run with all 96 ToRs active

Every RNG switch is a ToR. In the fat tree and the Azure Clos a failed
switch is a ToR, an aggregation switch or a spine switch.

| Run | Failed ToRs | Failed aggregation | Failed spine | Flows left of 192 | Loss before | Loss after | Change |
|---|---|---|---|---|---|---|---|
| `01-rng-07-96tor-switch-5pct-seed1` | 5 | | | 172 | 0.14% | 0.10% | -0.04 |
| `04-rng-07-96tor-switch-10pct-seed1` | 10 | | | 152 | 0.09% | 0.18% | +0.10 |
| `07-rng-07-96tor-switch-5pct-seed2` | 5 | | | 176 | 0.13% | 0.17% | +0.04 |
| `10-rng-07-96tor-switch-10pct-seed2` | 10 | | | 156 | 0.12% | 0.33% | +0.22 |
| `13-rng-07-96tor-switch-5pct-seed3` | 5 | | | 172 | 0.08% | 0.22% | +0.14 |
| `16-rng-07-96tor-switch-10pct-seed3` | 10 | | | 152 | 0.21% | 0.10% | -0.11 |
| `19-rng-07-96tor-switch-5pct-seed4` | 5 | | | 172 | 0.06% | 0.10% | +0.05 |
| `22-rng-07-96tor-switch-10pct-seed4` | 10 | | | 152 | 0.24% | 0.10% | -0.14 |
| `25-rng-07-96tor-switch-5pct-seed5` | 5 | | | 172 | 0.27% | 0.10% | -0.17 |
| `28-rng-07-96tor-switch-10pct-seed5` | 10 | | | 152 | 0.12% | 0.17% | +0.05 |
| `02-fat-07-96tor-switch-5pct-seed1` | 6 | 1 | 0 | 168 | 0.19% | 2.80% | +2.61 |
| `05-fat-07-96tor-switch-10pct-seed1` | 11 | 2 | 0 | 152 | -0.11% | 0.19% | +0.30 |
| `08-fat-07-96tor-switch-5pct-seed2` | 3 | 3 | 1 | 180 | 0.20% | 39.58% | +39.38 |
| `11-fat-07-96tor-switch-10pct-seed2` | 9 | 3 | 1 | 156 | -0.03% | 31.15% | +31.18 |
| `14-fat-07-96tor-switch-5pct-seed3` | 5 | 2 | 0 | 172 | -0.05% | 5.09% | +5.15 |
| `17-fat-07-96tor-switch-10pct-seed3` | 11 | 2 | 0 | 148 | -0.10% | 2.91% | +3.01 |
| `20-fat-07-96tor-switch-5pct-seed4` | 7 | 0 | 0 | 164 | -0.05% | -0.07% | -0.02 |
| `23-fat-07-96tor-switch-10pct-seed4` | 12 | 1 | 0 | 144 | -0.01% | -0.06% | -0.05 |
| `26-fat-07-96tor-switch-5pct-seed5` | 4 | 3 | 0 | 176 | -0.01% | 11.97% | +11.98 |
| `29-fat-07-96tor-switch-10pct-seed5` | 9 | 4 | 0 | 156 | -0.04% | 13.11% | +13.14 |
| `03-az-07-96tor-switch-5pct-seed1` | 6 | 1 | 0 | 168 | -0.03% | -0.04% | -0.01 |
| `06-az-07-96tor-switch-10pct-seed1` | 12 | 1 | 1 | 144 | -0.04% | -0.02% | +0.01 |
| `09-az-07-96tor-switch-5pct-seed2` | 3 | 3 | 1 | 184 | -0.03% | 2.64% | +2.66 |
| `12-az-07-96tor-switch-10pct-seed2` | 9 | 4 | 1 | 160 | -0.04% | 3.03% | +3.07 |
| `15-az-07-96tor-switch-5pct-seed3` | 5 | 2 | 0 | 172 | -0.04% | 0.45% | +0.49 |
| `18-az-07-96tor-switch-10pct-seed3` | 12 | 2 | 0 | 148 | -0.04% | 0.01% | +0.05 |
| `21-az-07-96tor-switch-5pct-seed4` | 6 | 1 | 0 | 168 | -0.04% | 0.68% | +0.72 |
| `24-az-07-96tor-switch-10pct-seed4` | 12 | 1 | 1 | 144 | -0.04% | 1.27% | +1.31 |
| `27-az-07-96tor-switch-5pct-seed5` | 4 | 0 | 3 | 176 | -0.04% | 0.58% | +0.61 |
| `30-az-07-96tor-switch-10pct-seed5` | 9 | 1 | 4 | 160 | -0.01% | 3.29% | +3.30 |

One flow failed in the whole experiment: in
`29-fat-07-96tor-switch-10pct-seed5` after the failure, with 96 active ToRs.
It counts as sent and not delivered.

## Reading the results

- The RNG's packet loss changed by at most 0.29 points in every measurement.
- The fat tree's packet loss depends on which switches fail. With no failed
  aggregation or spine switch it did not change (seed 4, 5%). With three
  aggregation switches and one spine switch failed it rose by 39 points
  (seed 2, 5%).
- The Azure Clos lost at most 3.3 points more, and only with 72 or 96 active
  ToRs.
- A failed ToR removes its own flows from the measurement, so a larger
  failure does not always mean more loss: the fat tree's mean change is lower
  at 10% than at 5%.
- The fabrics are offered different absolute rates (one tenth, one quarter
  and one half of the host rate). The comparison is between fabrics that
  each start at a load they carry without loss.
- Five seeds give a wide range for the fat tree. The mean is dominated by
  seed 2.
