# RNG oversubscription: theory vs real traffic

Short version: the paper's oversubscription ratio for RNG is a **best-case**
number. It assumes traffic is split across Spraypoint paths in the best
possible way. Spraypoint itself uses plain ECMP, which splits traffic
**evenly**. With even splitting, our real-traffic measurement and our
calculation both give a ratio about **3.2-4.9x worse** than the best-case LP (3.4-5.5x worse than the model)
across every n, d, p and h we tried (Figure 11 below). The paper does not say this, and it never measures the ratio with real
traffic.

Compared with a fat tree, the answer depends on how the RNG is sized: the
paper-style RNG is about 4x worse than the fat tree with plain ECMP, but an
RNG built from exactly the fat tree's switches and cables matches it (2.7-3.3
vs 2.8 in Mininet, small size).

Lower ratio is better; 1 means every host can send at full rate at the same
time. A ratio r means every host can send at least 1/r of its rate at once
(paper §7.3, §9.1).

## 1. Three ways to get the ratio

| Method | What it assumes | Where |
|---|---|---|
| Model 7.3 | best case: each flow fills its short paths perfectly (paper §7.3) | `experiments/oversub_tests/oversubscription_model.py` |
| Max-concurrent-flow LP | best case: an LP picks the ideal amount of traffic per Spraypoint path (paper §9.1) | `experiments/oversub_tests/max_concurrent_flow.py` |
| Real traffic (rate search) | what Mininet switches actually do: Spraypoint + ECMP (equal split) | `experiments/oversub_tests/rate_search.py` |

The model and the LP are the paper's methods; the code is ours. Check: at the
paper's default fabric (n=1000, d=64, p=4, h=2) our model gives 3.27 and the
paper reports 3.25.

## 2. Results

In-regime RNG (all Model 7.3 constraints hold): n=210 ToRs, d=21, 1 host per
ToR, host link 10 Mbps, fabric links 10/21 Mbps (ToR ratio 1), Spraypoint
p=2, h=1, random matchings with seeds 1-3. All methods use the same matchings.

| Method | Ratio |
|---|---|
| Model 7.3 | 4.12 |
| LP, best split over Spraypoint paths | 4.09 |
| LP, any path (routing-free bound) | 2.81 |
| Even split, calculated (`extra_scripts/even_split_ratio.py`) | 14, 13, 16 (worst 16) |
| **Real traffic in Mininet (rate search, 16 streams per flow)** | **11.0-12.2 (worst 12.2); nothing passed up to 1/8** |

The measured value is a bit below the even-split calculation. The calculation
reports the most overloaded link. An overloaded link does not starve every
pair that crosses it, so the worst pair still gets a bit more.

The paper's own default fabric (calculation only, too large for Mininet):

| n=1000, d=64, p=4, h=2 | Ratio |
|---|---|
| Paper (LP) / our model | 3.25 / 3.27 |
| Even split, calculated | 12.5, 12.0, 11.25 |

Same n=210 fabric with other Spraypoint parameters, all measured in Mininet
too (p=4 h=2 is the paper's default):

| p, h | Model | LP | Even split (calc.) | Mininet estimate | Mininet: smallest passing 1/r |
|---|---|---|---|---|---|
| 2, 1 | 4.12 | 4.09 | 13-16 | 11.0-12.2 | none up to 1/8 |
| 4, 2 | 3.11 | 3.19 | 8.3-9.5 | 9.9-10.8 | 1/16 (1/12 fails) |
| 4, 3 | 2.98 | 3.04 | 8.1-8.7 | 9.5-10.5 | 1/16 (1/12 fails) |

Ranges cover the 3 matchings. More pointing next hops (higher h) help, but
real traffic stays about 3.4x the model for every setting. With h >= 2 the
measurement is a bit above the calculation. The calculation assumes a
perfect equal split, while 16 hashed streams per flow land unevenly.

**Repeatability.** We reran all three n=210 settings with the fixed code. The
fixed code gave exactly the same numbers as the log reanalysis, and the
estimated ratio repeated within about +-0.5:

| p, h | First run (reanalysed) | Rerun |
|---|---|---|
| 2, 1 | 11.0-12.2 | 10.9-11.8 |
| 4, 2 | 9.9-10.8 | 9.7-11.0 |
| 4, 3 | 9.5-10.5 | 9.7-10.3 |

The pass/fail at a given divisor is less stable. At 1/16 the failing
matrices got 94.2-94.6%, just under the 95% threshold, so a few packets
decide the result. Use the estimated ratio as the headline number. Use
pass/fail only as a bound: the limit lies between 1/12 and 1/16-1/20.

**Test duration.** Tests last 5 s, and Mininet's default queues (about 1000
packets) hold about 24 s of traffic on our 0.476 Mbps links. So short tests
could hide mild overload. Same point (n=210, p=4, h=2) with longer tests:

| Duration | Estimated ratio (worst matching) | Total loss at 1/8 | Worst pair at 1/16 |
|---|---|---|---|
| 5 s (two runs) | 10.8 / 10.95 | 7.0-8.6% | 94-98% |
| 15 s | 10.46 | 6.9-8.4% | 96-100% |
| 30 s | 11.52 | 7.6-8.9% | 81-95% (fails) |

The estimated ratio and the loss do not depend on duration, so 5 s is enough
for the headline number. Loaded latency keeps rising with duration (0.9 s ->
2.0 s at 1/4), so the deep queues are still filling, but that does not change
the loss. Pass/fail at light load is optimistic in 5 s tests: with 30 s, 1/16
fails for all three matchings. That only strengthens the finding.

**5 minutes (300 s), partial.** One matching (seed 1) at 1/8, 1/12 and 1/16.
The test hit a tool limit: our runner reads each program's output only after
the test, and the OS buffers 64 KB of unread output, so pings stopped after
about 2 minutes and about half of the iperf result reports were lost. For the
112 of 210 flows whose server packet counts survived (full 300 s counts):

| Divisor | Worst pair, 300 s (112 flows) | Same matching, 15 s and 30 s runs (210 flows) |
|---|---|---|
| 1/8 | 62% | 57-76% |
| 1/12 | 91% | 84-88% |
| 1/16 | 93% (fails) | 88-100% |

The 5-minute values fall inside the spread of the shorter runs. Using only
these three divisors, the estimate is 12.9 (short runs: 10.5-14.1). Missing
flows can only lower the worst pair, so the 5-minute ratio is at least this
large. Conclusion: 5 minutes does not bring ECMP closer to the model.
Recomputed with `~/rng-oversubscription/reanalyze_from_server.py`.

Calculation only: p=2 h=2 about 11 vs 3.23; p=4 h=1 about 12 vs 3.75; p=8
h=2 about 10.5 vs 2.96. None gets close.

**Bigger graph, measured in Mininet:** n=500, d=23 (smallest in-regime
degree), p=4 h=2, same method:

| n=500, d=23, p=4, h=2 | Ratio |
|---|---|
| Model 7.3 | 3.41 |
| LP | 3.52 (worst of 3 matchings, overnight job) |
| Even split, calculated | 12.0-13.25 |
| **Real traffic in Mininet** | **12.9-14.0** before the hash fix; **11.5-11.9** with it |

The gap grows with size: about 3.4x at n=210 and about 4x at n=500. The
calculation matches Mininet again. The run took 15 min (build 1.2, start
2.0, Spraypoint routing 2.7, teardown 1.0) with 0 failed flows.

**Figure 11, our version.** The paper's Figure 11 shows the model as n, d, p
and h vary. We swept the same four parameters around a default point
n=500, d=23, p=4, h=2 (all in the model's regime). Mininet = rate search,
worst of 3 matchings, 5 s tests, failed flows ignored, with the per-switch
ECMP hash fix (`"per_switch_hash": true`, section 7 item 6). The values
measured before the fix (5-20% higher) are in
`docs/fig11-oversubscription-before.png`. n=600 and n=650 were rerun on
2026-12-05 after the start-gate fix (section 7 item 7): their first runs
launched clients late, so flows did not fully overlap and the ratio came out
too low (13.3 and 12.6). Reruns: `test-results/batch-20261205T184831964808Z-experiment-config.gate-rerun-late-small/`.
n=800 and n=1000 were added on 2026-12-07 (same settings, rates 1/12-1/48,
`configs/experiment-config.fig11-n-large.json`, run in
`test-results/batch-20261207T150708573068Z-experiment-config.fig11-n-large/`;
47 and 77 min). No LP there (too slow at that size).

![Figure 11, our version](docs/rng-oversubscription/fig11-rng-oversubscription.png)

| Panel | Value | Model 7.3 | LP | Even split (calc) | Mininet |
|---|---|---|---|---|---|
| n (d=23) | 250 | 3.14 | 3.21 | 10.0 | 10.9 |
| | 400 | 3.31 | 3.40 | 13.0 | 11.4 |
| | 500 | 3.41 | 3.52 | 13.25 | 11.9 |
| | 600 | 3.49 | 3.60 | 16.0 | 13.4 |
| | 650 | 3.53 | 3.64 | 15.75 | 15.8 |
| | 800 | 3.66 | - | 17.75 | 18.5 |
| | 1000 | 3.83 | - | 27.9 | 22.4 |
| d (n=500) | 30 | 3.29 | 3.37 | 11.25 | 11.2 |
| | 40 | 3.19 | 3.23 | 11.25 | 13.2 |
| | 50 | 3.11 | 3.14 | 12.0 | 13.7 |
| p (n=500) | 1 | 4.16 | 4.00 | 21.5 | 17.3 |
| | 8 | 3.31 | 3.40 | 13.75 | 12.1 |
| | 23 | 2.93 | 3.30 | 19.5 | 16.1 |
| h (n=500) | 1 | 3.97 | 4.31 | 17.0 | 13.7 |
| | 3 | 3.37 | 3.41 | 12.4 | 11.9 |
| | 8 | 3.36 | 3.37 | 12.3 | 12.4 |

What it shows:

- **The gap holds everywhere:** Mininet is 3.2x (h=1) to 4.9x (p=23) above
  the LP, the true best case for the same paths (3.4x to 5.5x above the model).
- **The LP confirms the model** within about 4% at 11 of 13 points (n=500: LP
  3.52 worst of 3 matchings, all three 3.51-3.52, vs model 3.41). Two points
  differ more, both where the model is optimistic: p=23 (LP 3.30 vs 2.93,
  +12%) and h=1 (4.31 vs 3.97, +9%). The model's trends (better with more p,
  flat after h=3, slowly worse with n) also hold in the LP.
- **Mininet follows the even-split calculation**, within about 20%. In the
  n, p and h panels Mininet is mostly 5-20% below it (the calculation splits
  every flow perfectly evenly; real flows can get lucky hashes). At d=40-50
  Mininet is about 15% above it (fabric links get slower as d grows, 10/d
  Mbps each).
- **p goes the other way.** The model improves with more pointing (larger p);
  with even splitting p=23 is as bad as p=1. The best p for plain ECMP is
  4-8. With h the shape matches the model (flat after h=3), only higher.
- **Failed flows** (iperf control timeouts, heavy load only): up to 7 of 500
  at n=500, 0 from 1/16 on. In the n=600 and n=650 reruns at most 4 per test,
  only at 1/6-1/10 (overload); every matrix passes at 1/20 or 1/24.
- **Bigger n keeps getting worse, the model does not.** From n=250 to
  n=1000 Mininet doubles (10.9 to 22.4) while the model barely moves (3.14 to
  3.83): 5.1x the model at n=800 and 5.8x at n=1000. The senders sent all
  they were asked (about 2% more), so the losses are in the network, not the
  VM. n=800 passes at 1/20-1/24 and n=1000 at 1/24-1/32. One n=1000
  matching passed at 1/24 and then lost 12% on one pair at 1/28 (real network
  loss; hashing differs run to run); it does not change the result, which
  comes from 1/16. At n=1000 Mininet is 20% below the even-split value
  (22.4 vs 27.9): a few unlucky ToR pairs set the calculation, and real
  hashing does not hit them as hard.

Plot: `~/rng-oversubscription/plot-env/bin/python extra_scripts/plot_fig11.py docs/rng-oversubscription/fig11-rng-oversubscription.png`
(matplotlib is in its own venv, not the Mininet one).
Without our even-split line (paper model, LP and Mininet only): add `--no-even-split`, written to `docs/rng-oversubscription/fig11-rng-oversubscription-no-even-split.png`.

**Comparison with Clos topologies (calculation).** Same even-split
calculation, same random ToR matchings, but each topology with its own
realistic routing: plain ECMP over shortest paths for the Clos fabrics.
Worst of 3 matchings; "LP" = best possible routing over any path (small
sizes only, it gets slow).

| Topology | Size | Design ratio | LP | Plain ECMP, even split |
|---|---|---|---|---|
| Fat tree (paper's shape) | radix 8, 12 ToRs | 3:1 | 2.0 | 2.0 |
| Fat tree | radix 16, 48 ToRs | 3:1 | 3.0 | 3.0 |
| Fat tree | radix 32, 96 ToRs | 3:1 | - | 2.75 |
| Fat tree | radix 64, 480 ToRs | 3:1 | - | 3.25 |
| **Fat tree, paper's instance** | radix 128, 960 ToRs | 3:1 | - | **3.10** |
| Azure Clos | 32 ToRs | podset cut 4:1 | 2.0 | 2.0 |
| Azure Clos | 96 ToRs | 4:1 | - | 2.17 |
| Azure Clos | 144 ToRs | 4.8:1 | - | 2.67 |
| RNG + Spraypoint | n=500, d=23, p=4, h=2 | model 3.41 | 3.52 | 13.25 (Mininet 11.9) |
| RNG + Spraypoint | n=1000, d=64, p=4, h=2 | model 3.27 | - | 12.5 |
| RNG + plain shortest-path ECMP | n=210, d=21 | - | - | 31.5 |

(Clos ratios below the design value are matchings where few pairs cross the
oversubscribed tier.)

What it shows:

- **The Clos fabrics get their best case with plain ECMP.** Where we could
  solve the LP, even-split ECMP equals it exactly; at the paper's fat-tree
  size it is 3.10 for a 3:1 design. Their paths are symmetric, so an even
  split is already the best split.
- **RNG does not.** Its best case (model/LP about 3.3-3.5) is close to the
  fat tree's 3, which is the paper's argument. With the same plain ECMP it
  is about 4x worse than the fat tree (12.5-14 vs 3.1).
- So the paper's comparison holds only if RNG gets the smart (latency-aware,
  multipath) sender of §8; the Clos fabrics need no such thing.
- Without Spraypoint (shortest paths only) RNG is far worse still (23-31),
  which is why Spraypoint exists.

Script: `extra_scripts/even_split_topologies.py "<menu topology name>" '<builder parameters JSON>' [--lp]`
(Mininet venv, no root).

**Real traffic on both sides (Mininet, same plain ECMP, per-switch hash
seeds on, see section 7 item 6).** Rate search, 3 matchings, 5 s tests:

| Topology | Best case | Mininet, plain ECMP | Matchings |
|---|---|---|---|
| Fat tree, radix 16, 48 ToRs, 384 hosts | 3:1 design, LP 2.5-3.0 | **2.8** | 2.80 / 2.55 / 2.51 |
| RNG + Spraypoint, n=500, d=23, p=4, h=2 | model 3.41, LP 3.52 | **11.9** | 11.89 / 11.48 / 10.0 |

The fat tree reaches its best case with plain ECMP; RNG stays 3.4x above
its LP and about 4x above the fat tree. Config:
`configs/experiment-config.per-switch-hash.json`.

**Same equipment as the fat tree (Mininet).** The comparison above is not
matched: the fat tree has 88 switches, the RNG 500. So we also built RNGs
from exactly the fat tree's equipment: 88 switches with 16 ports each, all
links 10 Mbps, every switch a ToR (hosts + fabric links = 16). Same rate
search, matching traffic, per-switch hash on. Fat tree row from the run
above.

| Topology (88 switches, 16 ports) | Hosts | LP (any path) | Even split (calc) | Mininet, plain ECMP | Matchings |
|---|---|---|---|---|---|
| Fat tree, radix 16, 48 ToRs | 384 | 2.5-3.0 | 3.0 | **2.8** | 2.80 / 2.55 / 2.51 |
| RNG + Spraypoint, 4 hosts + 12 fabric links per switch | 352 | 2.8 | 3.0 | **2.7** | 2.70 / 2.55 / 2.46 |
| RNG + Spraypoint, 5 hosts + 11 fabric links per switch | 440 | 2.9 | 4.6 | **3.3** | 3.26 / 3.18 / 3.21 |

(RNG Mininet values: failed flows ignored, at most 3 of 352 and 27 of 440 at
the fastest rates; the runner's own estimate is 2.67 and 3.36.)

What it shows:

- **With the same switches and cables, RNG matches the fat tree even with
  plain ECMP:** 2.7 vs 2.8 with slightly fewer hosts, or 3.3 with 15% more
  hosts. Total traffic carried at once (hosts / ratio) is about the same in
  all three: 130-137 host rates.
- **The 4x gap above comes from how the RNG is sized**, not from RNG
  itself. In the paper-style RNG (one host per switch, fabric links of 10/d
  Mbps so the ToR is 1:1) Spraypoint's first spray step already fills every
  fabric link, so any uneven split overloads it. In the same-equipment RNG
  each switch has 2-3x more fabric capacity than its hosts use, so the even
  split has room.
- Model 7.3 is out of its regime here (d/n above 0.1, d below its degree
  bound), so we use the LP as the best case; the regime flag is in
  results.json.
- Small size only (Mininet limit). At this size Mininet is at or below the
  even-split calculation.

Config: `configs/experiment-config.rng-equal-equipment.json`.

**Other traffic patterns: our Figure 13 (calculation).** The paper's
Figure 13 (section 9.3) compares RNG and the fat tree on clique, hub and
matching traffic at active fraction f, with the LP (best split), and finds
RNG better by up to 30% for clique and hubs. We repeat it with even splits:
960 ToRs, both designed for worst-case 3:1 (fat tree radix 128 = the paper's
instance; RNG d=64, p=4, h=2), paper's pattern definitions (ToR level, rows
and columns sum to the ToR rate), worst of 3 matrices per point.

![Figure 13 with even splits](docs/fig13-even-split.png)

| Pattern | f | Fat tree, ECMP | RNG, Spraypoint ECMP | RNG / fat tree |
|---|---|---|---|---|
| clique | 0.05 | 1.07 | 3.59 | 3.3x |
| clique | 0.4 | 1.39 | 4.49 | 3.2x |
| clique | 1.0 | 2.90 | 6.07 | 2.1x |
| hubs | 0.05 | 1.07 | 3.40 | 3.2x |
| hubs | 0.4 | 2.00 | 4.91 | 2.5x |
| hubs | 1.0 | 2.90 | 6.07 | 2.1x |
| matching | 0.05 | 1.08 | 7.00 | 6.5x |
| matching | 0.4 | 1.41 | 9.50 | 6.8x |
| matching | 1.0 | 3.10 | 11.00 | 3.6x |

What it shows:

- With plain ECMP, **RNG is worse than the fat tree for every pattern and
  every f**: 2-3.6x for clique and hubs, 3.6-8x for matchings. The paper's
  Figure 13 conclusion (RNG better by up to 30%) needs the best split.
- The gap is largest when few ToRs are active. The fat tree then has spare
  capacity and stays near 1; RNG under even splits still overloads the last
  links into each destination (section 3).
- Matching f=1 here (11.0) agrees with the n=1000 calculation (11.25-12.5)
  and Mininet at n=500 (11.9 with the hash fix).
- Limits: calculation only; the LP for these patterns at 960 ToRs is out of
  reach, so we compare with the paper's statement, not its exact numbers.
  The fat tree's 1.07 at small f (not 1.0) comes from the even split over
  its spine wiring. Our runner's Hub and Clique traffic builders differ
  from the paper's definitions (one hub; one direction per pair), so a
  Mininet check would need new builders.

Scripts: `extra_scripts/even_split_patterns.py` (results in
`~/rng-oversubscription/fig13-*-960.json`), plot `extra_scripts/plot_fig13.py`.

**Figure 11 across topologies: even split vs real traffic (Mininet,
2026-12-04/05).** Does the even-split calculation predict real traffic on
every topology, not only RNG? Theory = even split, worst of 3 matchings,
each topology with its own routing (fat tree and Azure: ECMP shortest path,
from David's 4-hosts-per-ToR size presets, now in
`results/presets-4-hosts-per-tor/theory/topology-size-even-split.json`;
RNG: Spraypoint p=4 h=2). Real = rate search as above (16 streams per flow,
5 s, 95% delivery, per-switch hash, worst of 3 matchings, failed flows
ignored). Note "theory" here is the even split, **not** the paper's best
case: the 3-5x gap to the LP above still holds; this checks that the even
split explains real traffic.

![Figure 11 across topologies](docs/fig11-topologies.png)
![Figure 11 per topology](docs/fig11-per-topology.png)

| Preset | ToRs | Hosts | Even split | Mininet | Mininet / even split |
|---|---|---|---|---|---|
| FAT-01 | 12 | 48 | 2.00 | 2.37 | 1.19 |
| FAT-02 | 24 | 96 | 3.00 | 3.17 | 1.06 |
| FAT-03 | 36 | 216 | 3.00 | 3.24 | 1.08 |
| FAT-04 | 48 | 192 | 3.00 | 3.46 | 1.15 |
| FAT-05 | 60 | 600 | 3.00 | 3.27 | 1.09 |
| FAT-06 | 72 | 864 | 2.67 | 2.84 | 1.06 |
| FAT-07 | 96 | 768 | 3.00 | 3.09 | 1.03 |
| AZ-01 | 12 | 48 | 2.67 | 2.55 | 0.96 |
| AZ-02 | 24 | 96 | 2.67 | 2.91 | 1.09 |
| AZ-03 | 36 | 144 | 2.67 | 2.67 | 1.00 |
| AZ-04 | 48 | 192 | 2.33 | 2.27 | 0.97 |
| AZ-05 | 60 | 240 | 2.40 | 2.67 | 1.11 |
| AZ-06 | 72 | 288 | 2.44 | 2.56 | 1.05 |
| AZ-07 | 96 | 384 | 2.17 | 2.31 | 1.07 |
| AZ-08 | 120 | 480 | 2.27 | 2.40 | 1.06 |
| AZ-09 | 144 | 576 | 2.22 | 2.58 | 1.16 |
| AZ-10 | 180 | 720 | 2.04 | 2.33 | 1.14 |
| AZ-11 | 216 | 864 | 2.15 | 2.46 | 1.15 |
| AZ-12 | 264 | 1056 | 2.12 | 2.24 | 1.06 |
| RNG n=250 | 250 | 250 | 10.00 | 10.89 | 1.09 |
| RNG n=400 | 400 | 400 | 13.00 | 11.42 | 0.88 |
| RNG n=500 | 500 | 500 | 13.25 | 11.89 | 0.90 |
| RNG n=600 | 600 | 600 | 16.00 | 13.42 | 0.84 |
| RNG n=650 | 650 | 650 | 15.75 | 15.82 | 1.00 |

What it shows:

- **The even split predicts real traffic on all three topologies, within
  about ±15%** (fat tree 1.03-1.19, Azure 0.96-1.16, RNG 0.84-1.09).
- **RNG is about 5x worse than both Clos topologies** at every size we ran
  (11-16 vs 2.2-3.5), and grows with size; fat tree and Azure stay flat.
- **Fat tree and Azure are mostly a little above theory**, RNG mostly a
  little below. Likely reason: ECMP hashes whole flows, so some collide on
  one link, while the calculation splits perfectly. Speculation; not measured.
- **RNG points are not David's RNG presets.** They are the Figure 11 runs
  (d=23, 1 host per ToR). The RNG presets (4 hosts per ToR, same ToRs and
  hosts as Azure) were run later, RNG-01..12 (2026-12-06): real 6.0-8.6 vs
  theory 6.0-11.25, so RNG stays about 3x worse than Azure at equal size.
  Real/theory is 0.94-1.03 up to 36 ToRs and 0.65-0.82 above (below theory,
  unlike the 1-host runs). Details and charts:
  `results/presets-4-hosts-per-tor/`.
- Failed flows appear only at overload (1/1.5-1/2 for Clos, 1/6-1/10 for RNG).

**How big Mininet can go: about 1,000 hosts.** The limit is the number of
hosts (each runs an iperf3 sender and receiver, 16 streams each), not ToRs or
links: RNG d=50 at n=500 (~12,500 fabric links) runs fine, while Azure breaks
at 312 ToRs because it has 1,248 hosts. On our 32-core VM:

| Hosts | Run | Result |
|---|---|---|
| 1,056 | AZ-12 (264 ToRs) | valid, largest valid run |
| 1,248 | AZ-13 (312 ToRs) | broken: passes 1/3.5, then fails lighter 1/5 and 1/6 (69%) |
| 1,440 | AZ-14 (360 ToRs) | suspicious: 1.35x theory, others 0.96-1.16x |
| 1,536 | AZ-15 (384 ToRs) | broken: 1/4 worse than 1/3.5 |

A valid run never gets worse when the load gets lighter; when it does, the
host CPU, not the network, is the bottleneck. FAT-09 (1,728 hosts) was not
rerun. In ToRs: RNG (1 host/ToR) about 1,000 (estimate: tested to 650),
Azure (4/ToR) about 260, fat tree (radix/2 per ToR) depends on the radix.

Data: fat tree `test-results/batch-20261204T202256117224Z-experiment-config.fattree-presets-rate-search/`,
Azure `test-results/batch-20261204T205606379489Z-experiment-config.azure-presets-rate-search/`,
AZ-09..11 `test-results/batch-20261205T000249596686Z-experiment-config.limit-test-rate-search/`
(its AZ-12+ and FAT-06/07/09 runs started late, section 7 item 7, not used),
AZ-12..15, FAT-06, FAT-07 `test-results/batch-20261205T045232250598Z-experiment-config.limit-test-gate-rerun/`
(AZ-15 stopped halfway when the disk filled), FAT-05 and RNG n=600/650
`test-results/batch-20261205T184831964808Z-experiment-config.gate-rerun-late-small/`.
Plots: `extra_scripts/plot_topology_sizes.py`, `extra_scripts/plot_topology_panels.py`.

## 3. Why even splitting is so much worse

Spraypoint (paper §5) first **sprays**: the source sends to any of its d
neighbours, chosen by ECMP. Then it **points**: each switch forwards toward
the destination through one of h next hops, again by ECMP. With h=1 every
switch has exactly one next hop per destination, so after the spray each of
the d branches follows a fixed route.

Those routes **merge**. On the n=210 fabric, the busiest link carries 14 of
the 21 branches of the same flow, so it needs 14x its share. ECMP gives every
branch the same 1/21, because a switch only sees its own next hops. It
cannot know that some of them merge further down. The LP avoids the hot link
by sending less traffic into the branches that merge. That is the whole gap.

```
source --+-- neighbour 1 --+
         +-- neighbour 2 --+--> same link --> ... --> destination
         +-- neighbour 3 --+
         +-- ... (d neighbours, equal share each)
```

We checked that our Spraypoint levels follow the paper's rules exactly: 0
violations over all 210 destinations (l=1, WP0=21, WP1=37, IR=150, OR=1).

## 4. What the paper says

- **Routing (§4, §5):** "routers use ECMP (equal cost multipath) to spread
  traffic across all next hops". Spraying picks "a randomly chosen neighbor
  (i.e., ECMP)". Our Mininet setup does the same.
- **Ratio (§9.1):** "We compute r by solving a linear program ... Traffic for
  each flow is spread across Spraypoint paths, and the LP minimizes r". That
  is the best split, not ECMP's equal split.
- **Model (§7.3):** "μi is the maximum fraction of flow carried by i-hop
  paths". That is also a best case.
- **Production (§8):** the servers use multipath transport. Each sender
  splits a connection into tens of "flowlets" with different headers, so ECMP
  hashes them onto different paths, and it "uses latency as one of the
  signals when picking which flowlet to use". The production benchmark was
  127 concurrent flows between random servers, not a worst-case matching. It
  compares RNG with a fat tree and does not measure the oversubscription ratio.

## 5. What we know and what we speculate

**Known (measured and calculated):**

- With plain ECMP and simple senders (iperf at a fixed rate), RNG's ratio is
  about 3x the paper's theoretical value: about 12 vs 4.1 measured, and 11-12.5
  vs 3.25 calculated for the paper's default fabric.
- The cause is even splitting combined with Spraypoint's merging paths, not
  Mininet. The measured value matches the calculation.

**Speculation (the paper does not show it):**

- Smart senders that detect congested paths and send less on them, like the
  latency-aware flowlet transport in §8, could approach the best split and
  therefore the theoretical ratio.
- The paper never states that this is needed to reach its ratio, and it
  never measures the ratio with real traffic. So we cannot tell whether
  production RNG fabrics actually reach 3.25.

Suggested wording: *"The paper's oversubscription ratio assumes optimal
traffic splitting. Spraypoint with plain ECMP does not achieve it. We measured
and calculated a ratio about 3x worse. Only adaptive, congestion-aware senders
could get close, and the paper neither states this dependency nor measures
it."*

## 6. Limits

- **Traffic is the paper's kind, with two differences.** The paper uses
  random matchings because the worst-case traffic is a matching (§7.3,
  §9.1, Appendix G, citing Namyar et al. [37]). Two differences from the paper:
  - *Fewer matchings.* The paper keeps the worst of 100. We use 3 in
    Mininet and 1-3 in the LP, for time, so our worst case could be
    slightly optimistic. The paper notes the spread is narrow, and ours is
    too (n=500 p4h2: 10.0-11.9 in Mininet, LP 3.51-3.52).
  - *Pairs instead of a one-way matching.* The paper's matching is
    unidirectional: each ToR sends to one ToR and receives from a possibly
    different one (A->B, B->C, C->A). We use pairs (A<->B), the runner's
    "Matching host pairs" and the LP's `traffic: pairs`. Each ToR still sends
    and receives once at full rate, so the load is the same kind. The LP
    also supports the paper's version (`traffic: permutation`).
- Mininet runs cover n=210 to n=650 for RNG and up to 1,056 hosts overall
  (machine limit: about 1,000 hosts, section 2). The n=1000 numbers are
  calculations, not runs. The LP was solved only at n=210 and n=250 (n=500
  needs over 15 min per matching).
  Update: the overnight LP covers all 13 Figure 11 points (1 matching
  each, 3 at the default point); d=50 took 25 h (d=40 took 9 h).
- Real traffic is open-loop UDP (iperf3) at fixed rates. We did not test an
  adaptive sender.
- Link speeds are scaled down about 10,000x but Mininet keeps its default
  queue of about 1000 packets, so queues are unrealistically deep (seconds,
  not milliseconds). The headline ratio is insensitive to this (duration
  check above), but pass/fail at light load is optimistic in 5 s tests.
- Each topology is at its own size in Mininet (RNG n=500 vs fat tree 48
  ToRs); the ratio does not depend much on size for either (calculation).
- **Hash polarization (section 7 item 6):** Figure 11 was rerun with the
  per-switch hash fix (all 13 points; the values dropped 0-20%, e.g. n=500
  p4h2 14.0 to 11.9, h=1 16.3 to 13.7). The n=210 tables were measured
  before the fix and are probably 5-20% too high. The calculation and the
  model/LP are not affected.

## 7. How we measured real traffic (and what went wrong first)

1. **One flow per host uses one path.** The load sweep sends one iperf flow
   per host. ECMP pins a flow to one path, so RNG used 1 of 21 paths. The
   ratio came out at 25.7. Fix: `streams_per_flow` (iperf3 `-P N`, same total
   rate, default 1).
2. **Lost handshakes.** iperf3 3.9 opens each UDP stream with one handshake
   datagram, no retry and a 30 s timeout. Clients start one after another, so
   late clients lost their handshakes in queues the early ones had filled. Up
   to 140 of 210 flows failed. Fix: with more than one stream, all clients
   wait for one common start time.
3. **Full-rate UDP overstates the ratio.** The load sweep sends at the full
   host rate. Overloaded open-loop UDP wastes capacity on multi-hop paths: a
   packet can cross two links and then be dropped on the third. Fix: the
   **rate search** sends at 1/r of the host rate (r = 3, 4, 5, 6, 8) and checks
   whether every pair gets at least 95% through. That is the paper's
   definition of r.

4. **iperf's receive rate is wrong with parallel streams.** The streams start
   a little apart, so iperf's server clock runs about 8% past the 5 s test.
   iperf divides by that longer time, so flows that lost no packets looked
   like 92-96% and nothing passed even at 1/16. Fix: delivery is now the
   volume that arrived (packet counts x datagram size) divided by the
   nominal duration (`iperf._received_bytes`, `rate_search._volume_based`).
   Older runs can be recomputed from their logs with
   `extra_scripts/reanalyze_rate_search.py`. All rate-search numbers in this
   document use the fixed measurement.

5. **Long tests overflow output pipes.** Outputs are read only after the
   test; a pipe holds 64 KB. In 300 s tests pings (10 lines/s) stopped at
   about 120 s and about half of the iperf reports were lost. Not fixed; tests
   of 30 s or less are unaffected. A fix would read outputs while the test
   runs and/or pass iperf3 `-i 0` (no per-second reports).

6. **ECMP hash polarization in our OVS setup.** OVS select groups pick a
   bucket with dp_hash, and the hash basis defaults to 0, so every switch
   computes the same hash. A switch after the first then makes the choice
   the previous switch already fixed. Measured on the radix-16 fat tree
   (`extra_scripts/check_hash_polarization.py`): every aggregation switch
   sent 100% of its spine traffic on 1 of its 4 spine links (e.g.
   [2983, 0, 0, 0]); with a per-switch basis, 25-32% each. The first fat-tree
   rate search lost 30-65% even at 1/6 (same-pod pairs 100%, cross-pod 47%).
   For Spraypoint the spray hop is unaffected (first hash), h=1 pointing too
   (one next hop), but h>=2 pointing choices were fixed by the spray choice.
   Fix: routing parameter `"per_switch_hash": true` (ECMP and Spraypoint,
   off by default): each switch gets its own hash basis over OpenFlow 1.5
   (`selection_method=hash` on the IP addresses and UDP ports; the results in
   this document were measured with `dp_hash` and the same basis),
   and the runner reads the groups back and stops if a basis is missing,
   because OpenFlow 1.3/1.4 accept the setting but silently drop it. The
   Spraypoint library is unchanged; its own OpenFlow 1.3 loader (`ovs.py`,
   not used by the runner) would still be polarized.
7. **Clients started late on big runs.** Each iperf client was given a
   start time of now + 1 s + 10 ms per flow. Launching ~600+ clients with 16
   streams each took longer than that on our 32-core VM, so late clients
   started 1.5-3.3 s after the rest and the 5 s flows did not fully overlap.
   This made the ratio look better than it is (n=650: 12.6 late, 15.8 fixed).
   Fix (`experiments/iperf.py`, `StartGate`): every client and ping first
   waits on a FIFO, and the runner opens it once all of them have been
   launched, so they all start together. Affected and rerun: n=600, n=650
   and the fat-tree preset FAT-05; smaller runs were on time.

The final runs had 0 failed flows below overload.

## 8. Reproduce

```
# Model, LP and a full-rate load sweep (needs root for the load sweep)
sudo /home/rng/mininet-env/bin/python run_experiment.py \
  --config configs/experiment-config.rng-oversubscription-in-regime.json

# Real traffic, rate search (needs root, about 6 min)
sudo /home/rng/mininet-env/bin/python run_experiment.py \
  --config configs/experiment-config.rng-rate-search.json

# Same graph, paper's parameters p=4 h=2 and p=4 h=3 (needs root, ~20 min)
sudo /home/rng/mininet-env/bin/python run_experiment.py \
  --config configs/experiment-config.rng-rate-search-params.json

# Figure 11 across topologies: fat tree and Azure presets (needs root)
sudo /home/rng/mininet-env/bin/python run_experiment.py \
  --config configs/experiment-config.fattree-presets-rate-search.json
sudo /home/rng/mininet-env/bin/python run_experiment.py \
  --config configs/experiment-config.azure-presets-rate-search.json
~/rng-oversubscription/plot-env/bin/python extra_scripts/plot_topology_sizes.py
~/rng-oversubscription/plot-env/bin/python extra_scripts/plot_topology_panels.py

# Recompute a rate search from its log (no root)
python3 extra_scripts/reanalyze_rate_search.py test-results/<batch>/<run>/

# Even-split calculation (no root, seconds)
python3 extra_scripts/even_split_ratio.py -n 210 -d 21 -p 2 -H 1
python3 extra_scripts/even_split_ratio.py -n 1000 -d 64 -p 4 -H 2
```

Results used here:

- Model and LP: `test-results/batch-20261128T203252028264Z-inregime-static/`
- Full-rate load sweep: `test-results/batch-20261128T221213080742Z-experiment-config.rng-oversubscription-in-regime-traffic/`
- Streams per flow: `test-results/batch-20261129T160428926948Z-experiment-config.rng-streams-per-flow/`
- Rate search p=2 h=1: `test-results/batch-20261129T165901004428Z-experiment-config.rng-rate-search/`
- Rate search p=4 h=2 and h=3 (with LP): `test-results/batch-20261129T183417014984Z-experiment-config.rng-rate-search-params/`
- Rate search n=500 (recomputed with the volume fix): `test-results/batch-20261129T191221393455Z-experiment-config.rng-rate-search-n500/`
- Rerun of the three n=210 settings (fixed code): `test-results/batch-20261129T192948058461Z-experiment-config.rng-rate-search-recheck/`
- Duration check, 15 s and 30 s: `test-results/batch-20261129T202651297236Z-experiment-config.rng-rate-search-duration/`
- Duration check, 300 s (partial): `test-results/batch-20261130T011559126034Z-experiment-config.rng-rate-search-duration-5min/`
- Figure 11 (before the fix) p panel: `test-results/batch-20261129T212624155076Z-experiment-config.fig11-p/`
- Figure 11 (before the fix) h panel: `test-results/batch-20261129T222405757485Z-experiment-config.fig11-h/`
- Figure 11 (before the fix) n panel: `test-results/batch-20261129T232632407895Z-experiment-config.fig11-n/`
- Figure 11 (before the fix) d panel: `test-results/batch-20261130T020315630016Z-experiment-config.fig11-d/`
- Fat tree before the fix (polarized): `test-results/batch-20261130T180013021383Z-experiment-config.fattree-rate-search/`
- Fat tree and RNG n=500 with per-switch hash: `test-results/batch-20261130T200059443040Z-experiment-config.per-switch-hash/`
- Figure 11 across topologies and the host limit (section 2): fat tree `test-results/batch-20261204T202256117224Z-experiment-config.fattree-presets-rate-search/`, Azure `test-results/batch-20261204T205606379489Z-experiment-config.azure-presets-rate-search/`, limit test `test-results/batch-20261205T000249596686Z-experiment-config.limit-test-rate-search/` and its rerun with the start gate `test-results/batch-20261205T045232250598Z-experiment-config.limit-test-gate-rerun/`, late-start reruns (RNG n=600/650, FAT-05) `test-results/batch-20261205T184831964808Z-experiment-config.gate-rerun-late-small/`

Three folders listed above were deleted on 2026-12-05 when the disk filled
(`...011559...duration-5min`, `...180013...fattree-rate-search`,
`...203551...fig11-per-switch-hash`). Their values are kept in this document
and in `extra_scripts/plot_fig11.py`; the configs are still in the repo.
Logs are now gzipped at the end of each run (`rate-search.log.gz`, about 10x
smaller); `reanalyze_rate_search.py` reads both forms.
- RNG with the fat tree's equipment (88 switches): `test-results/batch-20261201T021643404347Z-experiment-config.rng-equal-equipment/`
- Figure 11, all 13 points with per-switch hash (the plotted values): `test-results/batch-20261130T203551579875Z-experiment-config.fig11-per-switch-hash/`
