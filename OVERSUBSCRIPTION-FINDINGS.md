# RNG oversubscription: theory vs real traffic

Short version: the paper's oversubscription ratio for RNG is a **best-case**
number. It assumes traffic is split across Spraypoint paths in the best
possible way. Spraypoint itself uses plain ECMP, which splits traffic
**evenly**. With even splitting, our real-traffic measurement and our
calculation both give a ratio about **3.4-5.8x worse** than the best-case LP (3.5-6.5x worse than the model)
across every n, d, p and h we tried (Figure 11 below). The paper does not say this, and it never measures the ratio with real
traffic.

Lower ratio is better; 1 means every host can send at full rate at the same
time. A ratio r means every host can send at least 1/r of its rate at once
(paper §7.3, §9.1).

## 1. Three ways to get the ratio

| Method | What it assumes | Where |
|---|---|---|
| Model 7.3 | best case: each flow fills its short paths perfectly (paper §7.3) | `experiments/oversubscription_model.py` |
| Max-concurrent-flow LP | best case: an LP picks the ideal amount of traffic per Spraypoint path (paper §9.1) | `experiments/max_concurrent_flow.py` |
| Real traffic (rate search) | what Mininet switches actually do: Spraypoint + ECMP (equal split) | `experiments/rate_search.py` |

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
| LP | not run yet (over 15 min per matching; overnight job) |
| Even split, calculated | 12.0-13.25 |
| **Real traffic in Mininet** | **12.9-14.0**; 2 of 3 matchings pass at 1/20, 1 fails even at 1/20 |

The gap grows with size: about 3.4x at n=210 and about 4x at n=500. The
calculation matches Mininet again. The run took 15 min (build 1.2, start
2.0, Spraypoint routing 2.7, teardown 1.0) with 0 failed flows.

**Figure 11, our version.** The paper's Figure 11 shows the model as n, d, p
and h vary. We swept the same four parameters around a default point
n=500, d=23, p=4, h=2 (all in the model's regime). Mininet = rate search,
worst of 3 matchings, 5 s tests, failed flows ignored.

![Figure 11, our version](docs/fig11-oversubscription.png)

| Panel | Value | Model 7.3 | LP | Even split (calc) | Mininet |
|---|---|---|---|---|---|
| n (d=23) | 250 | 3.14 | 3.21 | 10.0 | 10.9 |
| | 400 | 3.31 | 3.40 | 13.0 | 13.3 |
| | 500 | 3.41 | 3.52 | 13.25 | 14.0 |
| | 600 | 3.49 | 3.60 | 16.0 | 15.2 |
| | 650 | 3.53 | 3.64 | 15.75 | 13.5 |
| d (n=500) | 30 | 3.29 | 3.37 | 11.25 | 13.8 |
| | 40 | 3.19 | 3.23 | 11.25 | 13.6 |
| | 50 | 3.11 | (running) | 12.0 | 15.4 |
| p (n=500) | 1 | 4.16 | 4.00 | 21.5 | 18.9 |
| | 8 | 3.31 | 3.40 | 13.75 | 13.3 |
| | 23 | 2.93 | 3.30 | 19.5 | 19.0 |
| h (n=500) | 1 | 3.97 | 4.31 | 17.0 | 16.3 |
| | 3 | 3.37 | 3.41 | 12.4 | 13.1 |
| | 8 | 3.36 | 3.37 | 12.3 | 13.05 |

What it shows:

- **The gap holds everywhere:** Mininet is 3.4x (n=250) to 5.8x (p=23) above
  the LP, the true best case for the same paths (3.5x to 6.5x above the model).
- **The LP confirms the model** within about 4% at 10 of 12 points (n=500: LP
  3.52 worst of 3 matchings, all three 3.51-3.52, vs model 3.41). Two points
  differ more, both where the model is optimistic: p=23 (LP 3.30 vs 2.93,
  +12%) and h=1 (4.31 vs 3.97, +9%). The model's trends (better with more p,
  flat after h=3, slowly worse with n) also hold in the LP.
- **Mininet follows the even-split calculation**, within about 15% in the n, p and h panels.
  At larger d Mininet is 15-30% above it (fabric links get slower as d grows,
  10/d Mbps each).
- **p goes the other way.** The model improves with more pointing (larger p);
  with even splitting p=23 is as bad as p=1. The best p for plain ECMP is
  4-8. With h the shape matches the model (flat after h=3), only higher.
- **Failed flows** (iperf control timeouts, heavy load only, 0 from 1/16 on):
  up to 7 of 500 at n=500, up to 35 of 650 at n=650. If rounds with any
  failed flow were skipped instead of ignored, the n=600-650 values would be
  18-20, so the plotted values are the favourable ones.

Plot: `~/rng-oversubscription/plot-env/bin/python extra_scripts/plot_fig11.py docs/fig11-oversubscription.png`
(matplotlib is in its own venv, not the Mininet one).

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
| RNG + Spraypoint | n=500, d=23, p=4, h=2 | model 3.41 | 3.52 | 13.25 (Mininet 14.0) |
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
(Mininet venv, no root). A Mininet rate search on the radix-16 fat tree is
the real-traffic check: `experiment-config.fattree-rate-search.json`.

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

- Mininet runs cover n=210 to n=650 (machine limit). The n=1000 numbers are
  calculations, not runs. The LP was solved only at n=210 and n=250 (n=500
  needs over 15 min per matching).
  Update: the overnight LP covers 12 of the 13 Figure 11 points (1 matching
  each, 3 at the default point); d=50 was still unsolved after 14 h (d=40 took 9 h).
- Real traffic is open-loop UDP (iperf3) at fixed rates. We did not test an
  adaptive sender.
- Link speeds are scaled down about 10,000x but Mininet keeps its default
  queue of about 1000 packets, so queues are unrealistically deep (seconds,
  not milliseconds). The headline ratio is insensitive to this (duration
  check above), but pass/fail at light load is optimistic in 5 s tests.
- The Clos comparison is a calculation so far; the fat-tree Mininet rate
  search (`experiment-config.fattree-rate-search.json`) is the real-traffic
  check. Each topology is at its own size (RNG n=500 vs fat tree 48 ToRs in
  Mininet); the ratio does not depend much on size for either.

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

The final runs had 0 failed flows.

## 8. Reproduce

```
# Model, LP and a full-rate load sweep (needs root for the load sweep)
sudo /home/rng/mininet-env/bin/python run_experiment.py \
  --config experiment-config.rng-oversubscription-in-regime.json

# Real traffic, rate search (needs root, about 6 min)
sudo /home/rng/mininet-env/bin/python run_experiment.py \
  --config experiment-config.rng-rate-search.json

# Same graph, paper's parameters p=4 h=2 and p=4 h=3 (needs root, ~20 min)
sudo /home/rng/mininet-env/bin/python run_experiment.py \
  --config experiment-config.rng-rate-search-params.json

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
- Figure 11 p panel: `test-results/batch-20261129T212624155076Z-experiment-config.fig11-p/`
- Figure 11 h panel: `test-results/batch-20261129T222405757485Z-experiment-config.fig11-h/`
- Figure 11 n panel: `test-results/batch-20261129T232632407895Z-experiment-config.fig11-n/`
- Figure 11 d panel: `test-results/batch-20261130T020315630016Z-experiment-config.fig11-d/`
