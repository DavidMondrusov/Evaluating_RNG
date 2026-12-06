# Preset sizes, 4 hosts per ToR

David's original topology-size presets (20 per family), kept in
[`theory/`](theory/): `topology-size-presets.json`, `TOPOLOGY-SIZES.txt` and
the even-split theory `topology-size-even-split.json`. (`static_results/` now
holds the newer 2-hosts-per-ToR presets; see `../presets-2-hosts-per-tor/`.)
**RNG and Azure use 4 hosts per ToR; fat tree uses radix/2 hosts per ToR**
(so only FAT-01, 02 and 04 are exactly 4 per ToR; see the Hosts/ToR column).

- **Theory** = even split, worst of 3 matchings
  (`theory/topology-size-even-split.json`).
- **Real** = Mininet rate search, worst of the same 3 matchings
  (UDP iperf3, 16 streams per flow, 5 s, 95% delivery, per_switch_hash ECMP).
  Lower is better; 1 = no oversubscription.

## Charts

![Fat tree: theory vs real](fig11-fattree.png)
![Azure: theory vs real](fig11-azure.png)

Labels on the points are real / theory. Made by
`extra_scripts/plot_topology_panels.py` (writes them here).

## Mininet results

| Preset | ToRs | Hosts | Hosts/ToR | Theory (even split) | Real (Mininet) | Real/Theory | Status |
|---|---|---|---|---|---|---|---|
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

- **RNG-01..12 at 4 hosts per ToR**: theory only so far. Config ready:
  `experiment-config.rng-presets-rate-search.json` (RNG-13+ is past the
  ~1,000 host limit).
- **AZ-13..15 (1,248+ hosts)**: ran but broken (past the ~1,000 host limit).
- **FAT-08+**: not run (too many hosts).

Charts with RNG too (1 host per ToR): `docs/fig11-topologies.png`,
`docs/fig11-per-topology.png`. Host limit: `docs/host-limit.png`. Write-up: `OVERSUBSCRIPTION-FINDINGS.md`
section "Figure 11 across topologies".
