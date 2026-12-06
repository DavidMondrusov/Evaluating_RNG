# Preset sizes, 2 hosts per ToR

David's newer topology-size presets (15 per family, commit `3d250f8`):
**every topology, RNG, fat tree and Azure, has exactly 2 hosts per ToR**, so
the three families have the same ToRs *and* the same hosts at every size.
Largest: 480 ToRs / 960 hosts, just under the ~1,000 host limit.

## Folders

- [`theory/`](theory/)
  - `topology-size-presets.json`, `TOPOLOGY-SIZES.txt`: snapshot of the
    presets (originals in `static_results/`, with the static and
    path-length analysis in `static_results/topology-size-results.json`).
  - `topology-size-even-split.json`: even-split theory, made with
    `extra_scripts/even_split_presets.py` (the same script reproduces the
    4-host theory file exactly).
- `mininet/` (to do): one folder per preset once the Mininet rate search runs,
  like `../presets-4-hosts-per-tor/mininet/`.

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

## Mininet results

Not run yet. Every preset fits the ~1,000 host limit (RNG-15/FAT-15/AZ-15 at
960 hosts are borderline). Run with `--wait` so it never overlaps another run.
