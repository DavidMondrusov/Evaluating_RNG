# Results index

The results are kept in folders by experiment. Each folder has a README
with the config, the command, the result files and the script that draws
its charts. Raw runs are written to `test-results/` (not in git); the
folders here keep the small result files, and each README names the folder
on the test VM that holds the iperf3 logs.

## Figures and tables of the report

| In the report | Results and README | Config | Chart or table made by |
|---|---|---|---|
| Oversubscription ratio of the RNG as n, d, p and h vary (figure and table) | [`../docs/OVERSUBSCRIPTION-FINDINGS.md`](../docs/OVERSUBSCRIPTION-FINDINGS.md), section 2 "Figure 11, our version"; section 8 lists the batch of each value | `configs/experiment-config.fig11-per-switch-hash.json`, `configs/experiment-config.per-switch-hash.json`, `configs/experiment-config.gate-rerun-late-small.json`, `configs/experiment-config.fig11-n-large.json` | `extra_scripts/plot_fig11.py`; model and even split: `extra_scripts/even_split_ratio.py` |
| Oversubscription ratio of the 45 presets (figure and table) | [`presets-2-hosts-per-tor/`](presets-2-hosts-per-tor/README.md) | `configs/experiment-config.rng-2hosts-rate-search.json`, `configs/experiment-config.fattree-2hosts-rate-search.json`, `configs/experiment-config.azure-2hosts-rate-search.json` | `extra_scripts/report_presets_2hosts.py --report <file.png>` |
| Passing rate divisors of the 96-ToR presets, the RNG's three graphs, queue lengths | [`presets-2-hosts-per-tor/binary-search/`](presets-2-hosts-per-tor/binary-search/README.md) | `configs/experiment-config.binary-search-baseline.json` | `extra_scripts/plot_binary_search.py` |
| Packet loss by share of active ToRs, matching and Hub (four charts) | [`performance/`](performance/README.md) | `performance/performance_experiments/` | `extra_scripts/plot_batch_load_sweep.py` |
| Packet loss after switch failures (three charts) | [`presets-2-hosts-per-tor/failures-10-sets/`](presets-2-hosts-per-tor/failures-10-sets/README.md) | `configs/experiment-config.failure-presets-10-sets-3-graphs.json` | `extra_scripts/plot_failure_sets.py` |

## All folders

| Folder | Contents |
|---|---|
| [`presets-2-hosts-per-tor/`](presets-2-hosts-per-tor/README.md) | The 15 sizes per family with 2 hosts per ToR (12 to 480 ToRs): even-split theory and the rate search in Mininet for all 45 presets |
| [`presets-2-hosts-per-tor/binary-search/`](presets-2-hosts-per-tor/binary-search/README.md) | Passing rate divisors by binary search for matching, Hub and Clique |
| [`presets-2-hosts-per-tor/failures-10-sets/`](presets-2-hosts-per-tor/failures-10-sets/README.md) | Switch failures: 10 failure seeds, the RNG on three graphs, 1,000-packet queues |
| [`presets-2-hosts-per-tor/failures-1000-packet-queues/`](presets-2-hosts-per-tor/failures-1000-packet-queues/README.md) | The same failure experiment with 5 failure seeds and one RNG graph |
| [`presets-2-hosts-per-tor/failures/`](presets-2-hosts-per-tor/failures/README.md) | The first failure experiment: default queue lengths, rate divisors 10, 4 and 2 |
| [`presets-2-hosts-per-tor/performance/`](presets-2-hosts-per-tor/performance/README.md) | Load levels of 1 to 3 times the passing rate, 16 streams per flow |
| [`performance/`](performance/README.md) | Packet loss by share of active ToRs at 1.3 times the passing rate and at one common rate, 1 stream per flow |
| [`presets-4-hosts-per-tor/`](presets-4-hosts-per-tor/README.md) | The earlier 20 sizes per family (RNG and Azure Clos 4 hosts per ToR, fat tree radix/2): theory and rate search |
| [`static/`](static/) | The size presets (`topology-size-presets.json`, `TOPOLOGY-SIZES.txt`), their static and path-length configs, and the analysis `static_results/topology-size-results.json` |

Not in these folders:

- **RNG with 1 host per ToR (Figure 11 of the RNG paper)**: the values are in
  `docs/OVERSUBSCRIPTION-FINDINGS.md` and the charts in `docs/`.

Theory for any presets file:
`~/mininet-env/bin/python extra_scripts/even_split_presets.py <presets.json> <out.json>`
