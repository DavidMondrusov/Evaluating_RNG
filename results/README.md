# Results index

Mininet results, grouped by hosts per ToR. Raw runs live in `test-results/`
(gitignored, on the VM only); each folder here keeps the small summary files
plus the source path.

| Folder | What | Hosts per ToR |
|---|---|---|
| [presets-4-hosts-per-tor/](presets-4-hosts-per-tor/) | Azure AZ-01..12 and fat tree FAT-01..07 presets, theory vs Mininet | Azure 4, fat tree radix/2 |
| presets-2-hosts-per-tor/ (to do) | David's presets rebuilt with 2 hosts per ToR | 2 |

Other results:
- RNG Figure 11 (1 host per ToR): `OVERSUBSCRIPTION-FINDINGS.md` and
  `docs/fig11-oversubscription.png`.
- Static (theory-only) analysis of every preset: `static_results/`.
