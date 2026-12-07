# Results index

Results grouped by **hosts per ToR**. Each folder is a self-contained set:
the presets used, their theory (even split), and the Mininet results
(real traffic). Raw runs live in `test-results/` (gitignored, VM only);
the folders here keep the small summary files plus the source path.

| Folder | Presets | Hosts per ToR | Theory | Mininet (real traffic) |
|---|---|---|---|---|
| [presets-4-hosts-per-tor/](presets-4-hosts-per-tor/) | David's original 20 sizes per family (12-648 ToRs) | RNG 4, Azure 4, fat tree radix/2 | ✅ | Azure AZ-01..12, fat tree FAT-01..07; RNG config ready, not run |
| [presets-2-hosts-per-tor/](presets-2-hosts-per-tor/) | David's newer 15 sizes per family (12-480 ToRs) | 2 for every family | ✅ | not run yet |

Not mixed into these folders:
- **RNG Figure 11 (1 host per ToR)**: `OVERSUBSCRIPTION-FINDINGS.md` and
  `docs/fig11-*.png`.
- **Static analysis and path lengths** of the current presets:
  `static_results/topology-size-results.json`.

Theory for any presets file:
`~/mininet-env/bin/python extra_scripts/even_split_presets.py <presets.json> <out.json>`
