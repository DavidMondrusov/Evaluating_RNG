# Preset sizes, 2 hosts per ToR

David's newer topology-size presets (15 per family, commit `3d250f8`):
**every topology, RNG, fat tree and Azure, has exactly 2 hosts per ToR**, so
the three families have the same ToRs *and* the same hosts at every size.
Largest: 480 ToRs / 960 hosts, just under the ~1,000 host limit.

## Folders

- [`theory/`](theory/)
  - `topology-size-presets.json`, `TOPOLOGY-SIZES.txt`: snapshot of the
    presets (originals in `results/static/`, with the static and
    path-length analysis in
    `results/static/static_results/topology-size-results.json`).
  - `topology-size-even-split.json`: even-split theory, made with
    `extra_scripts/even_split_presets.py` (the same script reproduces the
    4-host theory file exactly).
- [`mininet/`](mininet/): one folder per preset (RNG-01..15, FAT-01..15,
  AZ-01..15) with `rate-search.csv`, `results.json`, `status.log` and
  `traffic-matrix.xml`. The full logs stay on the VM in `test-results/`:
  `batch-20261207T001051328943Z-experiment-config.rng-2hosts-rate-search`,
  `batch-20261207T034359434014Z-experiment-config.fattree-2hosts-rate-search`,
  `batch-20261207T063050407304Z-experiment-config.azure-2hosts-rate-search`
  (configs: `configs/experiment-config.{rng,fattree,azure}-2hosts-rate-search.json`).
- [`summary.csv`](summary.csv): one row per preset (theory, real,
  real/theory, divisor where every flow passed per matching, validity).
- Charts below. `summary.csv` and all charts are made by
  `extra_scripts/report_presets_2hosts.py` from `mininet/` and `theory/`.

## Theory (even split, worst of 3 matchings)

Lower is better; 1 = no oversubscription. In brackets: the same ToR count in
the 4-hosts-per-ToR presets, where it exists.

| ToRs | Hosts | RNG | Fat tree | Azure |
|---|---|---|---|---|
| 12 | 24 | 6.00 (6.00) | 2.00 (2.00) | 1.33 (2.67) |
| 24 | 48 | 8.00 (8.00) | 3.00 (3.00) | 1.33 (2.67) |
| 36 | 72 | 8.00 (8.00) | 3.00 (3.00) | 1.33 (2.67) |
| 48 | 96 | 8.25 (8.25) | 3.00 (3.00) | 1.17 (2.33) |
| 60 | 120 | 7.25 (7.25) | 3.00 (3.00) | 1.20 (2.40) |
| 72 | 144 | 7.75 (7.75) | 3.00 (2.67) | 1.22 (2.44) |
| 96 | 192 | 8.50 (8.50) | 3.00 (3.00) | 1.08 (2.17) |
| 120 | 240 | 9.25 (9.25) | 3.00 (2.80) | 1.13 (2.27) |
| 144 | 288 | 10.75 (10.75) | 3.00 (3.00) | 1.11 (2.22) |
| 180 | 360 | 10.00 (10.00) | 3.00 (2.47) | 1.02 (2.04) |
| 216 | 432 | 11.00 (11.00) | 3.00 (3.00) | 1.07 (2.15) |
| 264 | 528 | 11.25 (11.25) | 3.00 (2.64) | 1.06 (2.12) |
| 360 | 720 | 11.00 (11.00) | 3.00 (2.40) | 1.11 (2.22) |
| 432 | 864 | 14.00 (14.00) | 3.00 (3.00) | 1.11 (2.22) |
| 480 | 960 | 18.00 (18.00) | 3.00 (2.90) | 1.00 (1.97) |

**Read before comparing with the 4-host folder:**
- **RNG is the same** at 2 and 4 hosts per ToR: its link speed scales with
  hosts per ToR, so the ratio doesn't change.
- **Azure is about half** (1.0-1.33 vs 2.1-2.7): it keeps the same switches
  and uplinks but has half the hosts, so it is less oversubscribed by design.
- **Fat tree is 3.0 everywhere**: it now uses the fixed-host mode
  (`hosts_per_tor=2`, 1:1 at the ToR, 3:1 at aggregation), not radix/2.

So 2-host and 4-host results are each a fair comparison *within* their
folder, but don't mix them in one chart without saying so.

## Mininet results (real traffic)

Rate search, worst of the same 3 matchings as theory: UDP iperf3, 16 streams
per flow, 5 s, 95% delivery, per_switch_hash, buffer 1000 packets for fat
tree/Azure (RNG builder: 50). Run 2026-12-07, one batch at a time with
`--wait`. **All 45 runs completed and are valid** (AZ-13..15: upper bounds,
see below): no matching ever passed
at one rate and then failed at a lighter one.

![All three at 2 hosts per ToR](fig11-all-2hosts.png)
![RNG: theory vs real](fig11-rng.png)
![Fat tree: theory vs real](fig11-fattree.png)
![Azure: theory vs real](fig11-azure.png)

| ToRs | Hosts | RNG real (theory) | Fat tree real (theory) | Azure real (theory) |
|---|---|---|---|---|
| 12 | 24 | 6.76 (6.00) | 2.18 (2.00) | 1.30 (1.33) |
| 24 | 48 | 8.00 (8.00) | 2.80 (3.00) | 1.36 (1.33) |
| 36 | 72 | 7.06 (8.00) | 3.06 (3.00) | 1.42 (1.33) |
| 48 | 96 | 6.77 (8.25) | 3.16 (3.00) | 1.40 (1.17) |
| 60 | 120 | 6.46 (7.25) | 3.10 (3.00) | 1.48 (1.20) |
| 72 | 144 | 6.62 (7.75) | 3.29 (3.00) | 1.47 (1.22) |
| 96 | 192 | 6.83 (8.50) | 3.14 (3.00) | 1.44 (1.08) |
| 120 | 240 | 7.09 (9.25) | 3.13 (3.00) | 1.50 (1.13) |
| 144 | 288 | 6.65 (10.75) | 3.22 (3.00) | 1.43 (1.11) |
| 180 | 360 | 7.53 (10.00) | 3.18 (3.00) | 1.43 (1.02) |
| 216 | 432 | 7.27 (11.00) | 3.06 (3.00) | 1.46 (1.07) |
| 264 | 528 | 8.23 (11.25) | 3.33 (3.00) | 1.46 (1.06) |
| 360 | 720 | 10.68 (11.00) | 3.53 (3.00) | ≤ 1.60 (1.11) |
| 432 | 864 | 10.87 (14.00) | 3.37 (3.00) | ≤ 1.95 (1.11) |
| 480 | 960 | 11.29 (18.00) | 3.46 (3.00) | ≤ 2.12 (1.00) |

## What it shows

- **Same ranking as 4 hosts per ToR, now up to 960 hosts:** Azure is best
  (real 1.3-1.5; at most 1.6-2.1 at the three largest sizes), fat tree next
  (2.2-3.5), RNG worst (6.5-11.3). At the same ToRs and hosts, RNG is
  about 2-3x worse than fat tree and 4-7x worse than Azure.
- **Fat tree: real matches theory** (0.93-1.18).
- **RNG: real is at or below theory**, as at 4 hosts per ToR: close at small
  sizes (RNG-01/02: 1.13, 1.00; RNG-13: 0.97), 0.62-0.89 elsewhere. The
  stricter measure (every flow keeps 95%) passes at 1/8-1/20, nearer theory.
  RNG-15 (theory 18) measured 11.3.
- **Azure: real is a bit above theory**, 0.98-1.06 up to 36 ToRs and
  1.2-1.4 up to 264 ToRs. Likely reason: theory is ~1, so any unevenness of
  ECMP hashing (16 streams per flow) shows up directly; fat tree shows a
  little of the same. Not measured.
- **AZ-13, AZ-14 and AZ-15 (360-480 ToRs, hollow points) hit the VM's
  limit, not the network's.** At the test that set their result (4.8-7.2
  Gbit/s in total), many iperf senders could not send what they were asked
  (AZ-13: 246 of 720; AZ-14: 44 of 864; AZ-15: 21 of 960). Unsent traffic
  counts as lost, so **1.60, 1.95 and 2.12 are upper bounds**. Counting
  only what was actually sent gives 1.47, 1.63 and 1.65 (a bit optimistic:
  less sent also means less load), so the true values lie in between. Up
  to AZ-12 (5.3 Gbit/s) no sender fell short. So the "gap grows with size"
  at the top is the VM, not Azure: network-only, Azure stays at 1.3-1.65.
  Only Azure gets this high because it is tested at the highest rates; fat
  tree and RNG are set at <= 3.8 Gbit/s (FAT-15: 1 short sender, no
  effect). No conclusion changes (at 480 ToRs: Azure <= 2.12, fat tree
  3.46, RNG 11.29). Not rerun; a clean value would need e.g.
  `host_link_mbps: 5` (all Azure links scale with it, same theory, half the
  traffic).
- **Failed iperf flows** (flows that never started) only happen under heavy
  overload (RNG at 1/4-1/6; fat tree at 1/1.5-1/2), where those rates fail
  anyway, so they don't change any result. One exception: RNG-15 had 1 failed
  flow at 1/10, in a matching that only passed at 1/16.

## 2 vs 4 hosts per ToR (same ToR count)

- **RNG:** similar (2 hosts 6.5-8.2 vs 4 hosts 6.0-8.6 up to 264 ToRs), as
  expected since its theory is the same at 2 and 4.
- **Azure:** about half (1.3-1.5 vs 2.2-2.9), as the theory predicts (half
  the hosts on the same switches).
- **Fat tree:** about the same (2.2-3.5 vs 2.4-3.5), but the 4-host presets
  use radix/2 hosts per ToR, so this is not a like-for-like comparison.
