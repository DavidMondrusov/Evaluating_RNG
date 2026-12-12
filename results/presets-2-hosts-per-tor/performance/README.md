# Performance under load on the size presets

How the RNG, the fat tree and the Azure Clos (2 hosts per ToR) carry
matching, Hub and Clique traffic when they are offered more than they can
carry without loss. Measured in Mininet on the test VM on 8 December 2026.

## Experiment

- Config: [`configs/experiment-config.performance-presets.json`](../../../configs/experiment-config.performance-presets.json),
  9 runs with 22 load sweeps, code at commit `1ab2609`.
- Starting point: each fabric's passing divisor for the pattern, from the
  [binary search](../binary-search/README.md). At that rate every pair of
  ToRs receives its traffic when all ToRs are active.
- Load levels: 1, 1.5, 2 and 3 times that rate, the same levels for every
  fabric. A fabric offered k times its passing rate behaves like a k:1
  oversubscribed fabric for the pattern: every sender could get 1/k of what
  it offers through without congestion. A level is left out when it would
  ask a host for more than its own link carries.
- At each level, one load sweep: 12.5%, 25%, 50%, 75% and 100% of the ToRs
  active, 5 seconds, 16 streams per flow, traffic seed 1.
- Queues: 1,000 packets on every link of every fabric.
- Matching and Hub run on the presets with 96 ToRs, Clique on those with 24
  ToRs. The RNG runs on graph 1, with the mean passing divisor of its three
  graphs.
- One run per pattern and fabric. All its load sweeps use the same network.
- Before each measurement the run waits until no switch or host interface
  has a packet queued (`wait_for_empty_queues`).

Rate divisors of the load sweeps, by level:

| Pattern | RNG | Fat tree | Azure Clos |
|---|---|---|---|
| Matching | 8.79, 5.86, 4.39, 2.93 | 3.67, 2.45, 1.83, 1.22 | 1.54, 1.03 |
| Hub | 157.91, 105.27 | 128.65 | 123.2 |
| Clique | 7.24, 4.83, 3.62, 2.41 | 3.0, 2.0, 1.5 | 1.43 |

## Files

- `runs/<run>/results.json`: the full result. Each entry of `experiments` is
  one load sweep, with its `rate_divisor`, its `measurements` (one per
  share of active ToRs) and its `queue_waits`.
- `runs/<run>/experiment-<n>/load-sweep.csv`: the table of the n-th load
  sweep of the run.
- `runs/<run>/status.log` and `traffic-matrix.xml`.
- `performance-levels.png`, `performance-ratio.png` and
  `performance-loss.png`: the charts below, made by
  `extra_scripts/plot_performance.py`.
- The iperf3 logs (`load-sweep.log.gz`) are on the test VM only, in
  `/home/rng/performance-tests/code-1ab2609/test-results/batch-20261208T041031888223Z-experiment-config.performance-presets`.

## Charts

The three fabrics side by side, with all ToRs active:

![The fabrics at the same load level](performance-levels.png)

Each fabric and pattern over the share of active ToRs, one line per load
level:

![Measured oversubscription ratio](performance-ratio.png)

![Packet loss](performance-loss.png)

## Results with all ToRs active

The measured ratio is what the worst pair of ToRs offered divided by what
it received. The packet loss is the share of all sent traffic that did not
arrive.

### Matching, 96 ToRs

| Level | RNG: ratio, loss | Fat tree: ratio, loss | Azure Clos: ratio, loss |
|---|---|---|---|
| 1 | 1.07, 0.3% | 1.04, 0.3% | 1.02, 0.4% |
| 1.5 | 1.18, 3.5% | 1.27, 9.6% | 1.56, 9.5% |
| 2 | 1.40, 11.0% | 1.63, 26.4% | not reachable |
| 3 | 1.62, 18.2% | 2.66, 47.5% | not reachable |

### Hub, 96 ToRs

| Level | RNG: ratio, loss | Fat tree: ratio, loss | Azure Clos: ratio, loss |
|---|---|---|---|
| 1 | 1.01, 2.1% | 1.00, -0.1% | 1.00, -0.1% |
| 1.5 | 1.39, 11.6% | not reachable | not reachable |

### Clique, 24 ToRs

| Level | RNG: ratio, loss | Fat tree: ratio, loss | Azure Clos: ratio, loss |
|---|---|---|---|
| 1 | 1.08, 0.4% | 1.06, 0.8% | 1.05, 0.2% |
| 1.5 | 1.44, 5.9% | 1.63, 13.3% | not reachable |
| 2 | 1.80, 16.0% | 1.92, 25.0% | not reachable |
| 3 | 2.51, 26.0% | not reachable | not reachable |

The values for fewer active ToRs are in the charts and in each load sweep's
CSV file.

## Reading the results

- At level 1 every fabric delivers its traffic: the measured ratio is at
  most 1.08 and the loss at most 0.8%, except the RNG with Hub (2.1%).
- The measured ratio stays below the level that was set. At level 3 with
  matching traffic the RNG's worst pair is at 1.62 and the fat tree's at
  2.66. The level says what every sender could send if all of them held
  back equally. Here no sender holds back, and only the traffic that
  crosses an overloaded link is cut.
- At the same level the RNG loses less than the fat tree: 18% against 48%
  at level 3 with matching traffic, and 16% against 25% at level 2 with
  Clique. The RNG is offered less in absolute terms: its passing rate is
  the host rate divided by 8.79, the fat tree's divided by 3.67.
- The Azure Clos can only be raised to level 1.5 with matching traffic,
  because its passing divisor is 1.54 and a host cannot send more than its
  link rate. There it loses 4% to 5% even with 12.5% of its ToRs active.
- With fewer active ToRs every fabric carries more: at level 2 with
  matching traffic the fat tree loses nothing with 12.5% of its ToRs active
  and 26% with all of them.

## Limits of these results

- Hub leaves almost no room above level 1. For the fat tree and the Azure
  Clos the hub's own host links are the limit, so only the RNG has a second
  level.
- With Clique, the host links need a larger divisor when only some ToRs are
  active (1.50 to 1.67 with 3 to 18 of 24 ToRs) than when all are (1.43).
  The Azure Clos at divisor 1.43 and the fat tree at divisor 1.5 are at or
  below that, so their loss with 12.5% to 50% of the ToRs active (1% to 4%)
  comes from host links, not from the fabric.
- In four measurements some flows did not start: the RNG with Clique at
  level 2 with all ToRs active (4 of 552 flows) and at level 3 with 75% and
  100% (1 and 25 flows), and the fat tree with Clique at level 2 with all
  ToRs active (3 flows). Their ratio is computed from the remaining pairs.
- One traffic matrix and, for the RNG, one graph per pattern. The passing
  divisors are known to 5%.

## Queue waits

Each of the 110 measurements started with empty queues. The wait took at
most 0.9 seconds, and 99 of the 110 waits found the queues empty at the
first look.

An earlier attempt of the same test, without the wait, was stopped after
six runs. Its 65 measurements differ from the ones here by -0.06 points of
packet loss on average (median 0.00, range -3.6 to +2.2). So the missing
wait did not change the results. Those runs are on the test VM only, in
`/home/rng/performance-tests/code-4a4ad5c/test-results/`.
