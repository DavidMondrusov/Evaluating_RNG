# Passing rate divisors by binary search

The smallest rate divisor at which each fabric delivers a traffic pattern
without loss, for the RNG, the fat tree and the Azure Clos with 2 hosts per
ToR. Measured in Mininet on the test VM on 8 December 2026.

A rate divisor of r means that every flow is offered 1/r of its full rate.
A divisor passes when every pair of ToRs receives at least 95% of what it
was offered. The passing divisor is the fabric's measured oversubscription
ratio for that traffic, in the paper's sense: every sender can send 1/r of
its rate at the same time.

## Experiment

- Config: [`configs/experiment-config.binary-search-baseline.json`](../../../configs/experiment-config.binary-search-baseline.json),
  16 runs, code at commit `7bd325a`.
- Experiment: `Oversubscription binary search`, described at the top of
  [`experiments/oversub_tests/rate_binary_search.py`](../../../experiments/oversub_tests/rate_binary_search.py).
  Tolerance 5%, 5 seconds per measurement, 16 streams per flow, traffic
  seed 1, all ToRs active.
- Queues: 1,000 packets on every link of every fabric.
- Matching and Hub: the presets with 96 ToRs and 192 hosts (RNG-07, FAT-07,
  AZ-07). Clique: the presets with 24 ToRs and 48 hosts (RNG-02, FAT-02,
  AZ-02), because Clique needs 552 flows with 24 ToRs and 9,120 with 96.
- The RNG is a random graph, so each pattern ran on three graphs (seeds 1,
  2, 3).

## Files

- `runs/<run>/results.json`: the full result. `experiments[0].matrices[0]`
  holds `passing_divisor`, `failing_divisor` (the largest divisor that
  failed) and `host_link_divisor`.
- `runs/<run>/rate-binary-search.csv`: every measurement of the search, in
  the order it was made.
- `runs/<run>/status.log` and `traffic-matrix.xml`.
- `passing-divisors.png`: the chart below.
- The iperf3 logs (`rate-binary-search.log.gz`) are on the test VM only, in
  `/home/rng/rate-binary-search-tests/code-7bd325a/test-results/batch-20261208T020429626636Z-experiment-config.binary-search-baseline`.

## Passing divisors

![Passing rate divisors](passing-divisors.png)

Made by `extra_scripts/plot_binary_search.py` (writes it here).

The limit of each fabric lies between the largest failing divisor (in
brackets) and the passing divisor.

| Pattern | RNG, graph 1 | RNG, graph 2 | RNG, graph 3 | Fat tree | Azure Clos |
|---|---|---|---|---|---|
| Matching, 96 ToRs | 8.35 (8.00) | 8.82 (8.40) | 9.21 (8.77) | 3.67 (3.51) | 1.54 (1.47) |
| Hub, 96 ToRs | 153.0 (146.5) | 146.5 (140.3) | 174.2 (166.8) | 128.7 (123.2) | 123.2 (118.0) |
| Clique, 24 ToRs | 6.80 (6.51) | 7.46 (7.10) | 7.46 (7.10) | 3.00 (2.86) | 1.43 (none failed) |

## The RNG's three graphs

| Pattern | Mean | Lowest | Highest | Standard deviation |
|---|---|---|---|---|
| Matching | 8.79 | 8.35 (-5%) | 9.21 (+5%) | 0.43 (4.9% of the mean) |
| Hub | 157.9 | 146.5 (-7%) | 174.2 (+10%) | 14.5 (9.2%) |
| Clique | 7.24 | 6.80 (-6%) | 7.46 (+3%) | 0.38 (5.3%) |

For matching and Clique the graphs differ by about as much as the search's
tolerance of 5%. For Hub they differ by about twice that.

## The host link divisor

Hub and Clique ask some hosts for more than their own link carries, whatever
the fabric is. The host link divisor is the smallest divisor at which no
host is asked to send or receive more than its link rate. It is the same for
the three fabrics, and the search starts there:

| Pattern | Host link divisor | Passing divisor divided by it: RNG (mean), fat tree, Azure Clos |
|---|---|---|
| Matching | 1 | 8.79, 3.67, 1.54 |
| Hub | 95 | 1.66, 1.35, 1.30 |
| Clique | 1.43 | 5.06, 2.10, 1.00 |

- With Hub, 190 hosts send to the two hosts of one ToR. Even a fabric
  without any limit needs more than 95, because each flow is so small
  (about 0.1 Mbps) that packet headers and the latency pings add to the
  hub's links: about 30% by our estimate. The fat tree and the Azure Clos
  are at that level, so their fabric is probably not the limit for Hub.
  The RNG needs clearly more.
- With Clique, the Azure Clos passed at the host link divisor: its fabric
  is not the limit.

## Queue length

The builders' default queue lengths differ: 50 packets for the RNG and the
fat tree, 1,000 for the Azure Clos. The same search with other queue
lengths, same fabric and traffic:

| Run | 50-packet queues | 1,000-packet queues |
|---|---|---|
| RNG-07 graph 1, matching | 8.40 (run 16 here) | 8.35 |
| FAT-07, matching | 4.20 | 3.67 |
| FAT-02, Clique | 6.51 | 3.00 |
| FAT-07, Hub | no divisor found | 128.7 |

- The fat tree's divisors are lower with long queues, most of all for
  Clique. The RNG's matching divisor does not change.
- With 50-packet queues Hub cannot be measured: when all flows start, the
  handshake packets of their streams reach the hub's two hosts at once and
  are dropped, so 18 to 58 of the 190 flows never start, at any rate.
- The fat tree's runs with 50-packet queues are from a trial on 7 December
  and are on the test VM only, in
  `/home/rng/rate-binary-search-tests/code-ff0efc4/test-results/`.

## Using a divisor

- To start a fabric at the edge of loss with one of these patterns, offer
  it the rate of its passing divisor, with the same queue length and stream
  count as here.
- A fabric offered k times that rate behaves like a k:1 oversubscribed
  fabric for the pattern: the divisor is the passing divisor divided by k.
  It cannot go below the host link divisor.
- The divisors hold for all ToRs active. With fewer active ToRs a fabric
  carries more.

## Load-sweep divisors at 10 Mbps host links

The load sweep should keep `host_link_mbps` at the binary-search baseline of
10 Mbps and change `rate_divisor`. A passing divisor `D` is the rate at
which the fabric passed; offering 1.3 times that load uses
`rate_divisor = D / 1.3`.

The divisor cannot be lower than the host-link divisor `H`, or endpoint
links become the bottleneck. Thus the maximum load factor relative to the
passing rate is `D / H`. For a 1.3:1 target, use `D / 1.3` when that is at
least `H`; otherwise use `H`, which gives the maximum host-link-limited load.
The RNG values below are per graph seed, matching the three RNG runs in the
load-sweep configs. Divisors are rounded to 0.001. Where the maximum is
below 1.3, the table reports that maximum instead. Azure Clique is excluded
from the 24-ToR Clique sweep.

| Pattern | Fabric | Passing divisor D | Host-link divisor H | `rate_divisor` | Achieved load factor |
|---|---|---:|---:|---:|---:|
| Matching, 96 ToRs | RNG, seeds 1 / 2 / 3 | 8.35 / 8.82 / 9.21 | 1 | 6.423 / 6.785 / 7.085 | 1.30 / 1.30 / 1.30 |
| Matching, 96 ToRs | Fat tree | 3.67 | 1 | 2.823 | 1.30 |
| Matching, 96 ToRs | Azure Clos | 1.54 | 1 | 1.185 | 1.30 |
| Hub, 96 ToRs | RNG, seeds 1 / 2 / 3 | 153.0 / 146.5 / 174.2 | 95 | 117.692 / 112.692 / 134.000 | 1.30 / 1.30 / 1.30 |
| Hub, 96 ToRs | Fat tree | 128.7 | 95 | 99.000 | 1.30 |
| Hub, 96 ToRs | Azure Clos | 123.2 | 95 | 95 | 1.297 |
| Clique, 24 ToRs | RNG, seeds 1 / 2 / 3 | 6.80 / 7.46 / 7.46 | 1.43 | 5.231 / 5.738 / 5.738 | 1.30 / 1.30 / 1.30 |
| Clique, 24 ToRs | Fat tree | 3.00 | 1.43 | 2.308 | 1.30 |
