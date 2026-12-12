# Preset sizes, 4 hosts per ToR

David's original topology-size presets (20 per family), kept in
[`theory/`](theory/): `topology-size-presets.json`, `TOPOLOGY-SIZES.txt` and
the even-split theory `topology-size-even-split.json`. (`results/static/`
holds the newer 2-hosts-per-ToR presets; see `../presets-2-hosts-per-tor/`.)
**RNG and Azure use 4 hosts per ToR; fat tree uses radix/2 hosts per ToR**
(so only FAT-01, 02 and 04 are exactly 4 per ToR; see the Hosts/ToR column).

- **Theory** = even split, worst of 3 matchings
  (`theory/topology-size-even-split.json`).
- **Real** = Mininet rate search, worst of the same 3 matchings
  (UDP iperf3, 16 streams per flow, 5 s, 95% delivery, per_switch_hash;
  ECMP for Clos, Spraypoint with the preset's p and h for RNG).
  Lower is better; 1 = no oversubscription.

## Charts

![All three at 4 hosts per ToR](fig11-all-4hosts.png)
![RNG: theory vs real](fig11-rng.png)
![Fat tree: theory vs real](fig11-fattree.png)
![Azure: theory vs real](fig11-azure.png)

Labels on the points are real / theory. Made by
`extra_scripts/plot_topology_panels.py` (writes them here).

## What it shows

- **RNG is about 3x worse than Azure at the same size and same hosts**
  (real 6-9 vs 2.2-2.9), and fat tree is close to Azure (2.4-3.5).
- **Fat tree and Azure: real matches theory** (0.96-1.19).
- **RNG: real is at or below theory.** Small sizes match (0.94-1.03 up to
  36 ToRs); from 48 ToRs up real is 0.65-0.82 of theory. With 1 host per
  ToR (Figure 11 runs) it was 0.84-1.09. Possible reason, not measured:
  "real" uses the worst flow, and with 4 hosts per ToR each flow only partly
  crosses the busiest link, so it loses less than that link's load suggests.
  The stricter measure agrees better: every flow kept 95% delivery only at
  1/8-1/12 of full rate (RNG-11/12: 1/12 vs theory 11.0-11.25).
- **AZ-11/12 are slightly inflated by the VM** (checked 2026-12-07): at the
  test that set their result (4.3 and 5.3 Gbit/s in total) 4 of 864 and 13
  of 1,056 iperf senders sent less than asked. Counting only what was sent:
  AZ-11 2.31 -> 2.28, AZ-12 2.24 -> 2.13. Small; no conclusion changes.
  Details in `../presets-2-hosts-per-tor/README.md`.
- Failed iperf flows (RNG-07..12) happen almost only at the heaviest loads
  (1/4-1/5, 2-3x over capacity) and are ignored, as in the earlier runs.
- RNG buffers are 50 packets (fixed in its builder); Clos runs used 1000.

RNG run: `configs/experiment-config.rng-presets-rate-search.json`.

## Mininet results

| Preset | ToRs | Hosts | Hosts/ToR | Theory (even split) | Real (Mininet) | Real/Theory | Status |
|---|---|---|---|---|---|---|---|
| [RNG-01](mininet/RNG-01/) | 12 | 48 | 4 | 6.00 | 6.20 | 1.03 | valid (1 failed flow at 1/5) |
| [RNG-02](mininet/RNG-02/) | 24 | 96 | 4 | 8.00 | 7.55 | 0.94 | valid |
| [RNG-03](mininet/RNG-03/) | 36 | 144 | 4 | 8.00 | 7.91 | 0.99 | valid |
| [RNG-04](mininet/RNG-04/) | 48 | 192 | 4 | 8.25 | 6.11 | 0.74 | valid |
| [RNG-05](mininet/RNG-05/) | 60 | 240 | 4 | 7.25 | 5.97 | 0.82 | valid |
| [RNG-06](mininet/RNG-06/) | 72 | 288 | 4 | 7.75 | 6.10 | 0.79 | valid |
| [RNG-07](mininet/RNG-07/) | 96 | 384 | 4 | 8.50 | 6.98 | 0.82 | valid (4 failed flows at 1/4) |
| [RNG-08](mininet/RNG-08/) | 120 | 480 | 4 | 9.25 | 6.75 | 0.73 | valid (6 failed flows at 1/4) |
| [RNG-09](mininet/RNG-09/) | 144 | 576 | 4 | 10.75 | 6.94 | 0.65 | valid (13 failed flows at 1/4) |
| [RNG-10](mininet/RNG-10/) | 180 | 720 | 4 | 10.00 | 7.40 | 0.74 | valid (29 failed flows, only at overload 1/4-1/6) |
| [RNG-11](mininet/RNG-11/) | 216 | 864 | 4 | 11.00 | 8.00 | 0.73 | valid (92 failed flows, only at overload 1/4-1/5) |
| [RNG-12](mininet/RNG-12/) | 264 | 1056 | 4 | 11.25 | 8.63 | 0.77 | valid (121 failed flows, only at overload 1/4-1/6) |
| [FAT-01](mininet/FAT-01/) | 12 | 48 | 4 | 2.00 | 2.37 | 1.19 | valid |
| [FAT-02](mininet/FAT-02/) | 24 | 96 | 4 | 3.00 | 3.17 | 1.06 | valid |
| [FAT-03](mininet/FAT-03/) | 36 | 216 | 6 | 3.00 | 3.24 | 1.08 | valid |
| [FAT-04](mininet/FAT-04/) | 48 | 192 | 4 | 3.00 | 3.46 | 1.15 | valid |
| [FAT-05](mininet/FAT-05/) | 60 | 600 | 10 | 3.00 | 3.27 | 1.09 | valid (rerun after start-gate fix) |
| [FAT-06](mininet/FAT-06/) | 72 | 864 | 12 | 2.67 | 2.84 | 1.06 | valid (rerun after start-gate fix) |
| [FAT-07](mininet/FAT-07/) | 96 | 768 | 8 | 3.00 | 3.09 | 1.03 | valid (rerun after start-gate fix) |
| [AZ-01](mininet/AZ-01/) | 12 | 48 | 4 | 2.67 | 2.55 | 0.96 | valid |
| [AZ-02](mininet/AZ-02/) | 24 | 96 | 4 | 2.67 | 2.91 | 1.09 | valid |
| [AZ-03](mininet/AZ-03/) | 36 | 144 | 4 | 2.67 | 2.67 | 1.00 | valid |
| [AZ-04](mininet/AZ-04/) | 48 | 192 | 4 | 2.33 | 2.27 | 0.97 | valid |
| [AZ-05](mininet/AZ-05/) | 60 | 240 | 4 | 2.40 | 2.67 | 1.11 | valid |
| [AZ-06](mininet/AZ-06/) | 72 | 288 | 4 | 2.44 | 2.56 | 1.05 | valid |
| [AZ-07](mininet/AZ-07/) | 96 | 384 | 4 | 2.17 | 2.31 | 1.07 | valid |
| [AZ-08](mininet/AZ-08/) | 120 | 480 | 4 | 2.27 | 2.40 | 1.06 | valid |
| [AZ-09](mininet/AZ-09/) | 144 | 576 | 4 | 2.22 | 2.58 | 1.16 | valid |
| [AZ-10](mininet/AZ-10/) | 180 | 720 | 4 | 2.04 | 2.33 | 1.14 | valid |
| [AZ-11](mininet/AZ-11/) | 216 | 864 | 4 | 2.15 | 2.46 | 1.15 | borderline (stray low-load failures) |
| [AZ-12](mininet/AZ-12/) | 264 | 1056 | 4 | 2.12 | 2.24 | 1.06 | valid (rerun after start-gate fix; at the host limit) |

Each `mininet/<preset>/` folder has `results.json`, `rate-search.csv`,
`status.log` and `traffic-matrix.xml`, copied from the `source` folder in
`summary.csv`. The big `rate-search.log.gz` files stay on the VM in
`test-results/` (gitignored).

## Not here

- **RNG-13..20**: past the ~1,000 host limit at 4 hosts per ToR.
- **AZ-13..15 (1,248+ hosts)**: ran but broken (past the ~1,000 host limit).
- **FAT-08+**: not run (too many hosts).

Charts with RNG too (1 host per ToR): `docs/fig11-topologies.png`,
`docs/fig11-per-topology.png`. Host limit: `docs/host-limit.png`. Write-up: `docs/OVERSUBSCRIPTION-FINDINGS.md`
section "Figure 11 across topologies".
