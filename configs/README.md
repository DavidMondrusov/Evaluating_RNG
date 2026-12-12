# Experiment configs

Each file describes one batch of runs for `run_experiment.py`. A run is a
topology, a routing, a traffic pattern and the experiments to run on it. Run
a config from the repo folder:

```bash
sudo ~/mininet-env/bin/python run_experiment.py --wait --config configs/<file>.json
```

Results go to `test-results/batch-<time>-<file name>/`. See
[results/README.md](../results/README.md) for which results each figure of
the report uses, and the main [README](../README.md) for the config format.

Abbreviations: **rate search** is the oversubscription rate search (a ladder
of rate divisors, pass = every ToR pair receives 95%); **binary search** finds
the passing divisor more finely; **load sweep** measures loss as the share of
active ToRs grows; **model** is the paper's Model 7.3; **LP** is the
max-concurrent-flow LP; **psh** is the per-switch ECMP hash fix.

## Used in the report

| Config | Runs | What it does |
|---|---|---|
| `experiment-config.fig11-per-switch-hash.json` | 13 | RNG oversubscription as n, d, p and h vary (one host per ToR), model + rate search, with the per-switch hash. Main data of the RNG sweep figure. |
| `experiment-config.per-switch-hash.json` | 2 | The default RNG point (n=500, d=23, p=4, h=2) and a 48-ToR fat tree with the per-switch hash. |
| `experiment-config.gate-rerun-late-small.json` | 3 | Reruns of RNG n=600 and n=650 and fat tree FAT-05 after the start-gate fix (their first runs started clients late). |
| `experiment-config.fig11-n-large.json` | 2 | RNG n=800 and n=1000 for the RNG sweep figure (model + rate search; the LP was too slow). |
| `experiment-config.rng-2hosts-rate-search.json` | 15 | Rate search on the 15 RNG presets, 12 to 480 ToRs, two hosts per ToR. |
| `experiment-config.fattree-2hosts-rate-search.json` | 15 | The same for the 15 fat-tree presets. |
| `experiment-config.azure-2hosts-rate-search.json` | 15 | The same for the 15 Azure Clos presets. |
| `experiment-config.binary-search-baseline.json` | 16 | Passing rate divisors by binary search on the 96-ToR presets (matching and hub, RNG on three graphs) and on the 24-ToR presets (clique). These set the rates of the performance and failure tests. |
| `experiment-config.failure-presets-10-sets-3-graphs.json` | 100 | Switch failures on the 96-ToR presets, 5% and 10% of switches, 10 failure seeds per fabric, RNG on three graphs. Data of the failure figure. |

The performance figure (packet loss by share of active ToRs) uses its own
configs in
[`results/performance/performance_experiments/`](../results/performance/performance_experiments/).

## Earlier and supporting experiments

**RNG sweep, first version** (before the per-switch hash fix; replaced by
`fig11-per-switch-hash`):

| Config | Runs | What it does |
|---|---|---|
| `experiment-config.fig11-n.json` | 4 | n = 250, 400, 600, 650 (d=23), model, LP at one point, rate search. |
| `experiment-config.fig11-d.json` | 3 | d = 30, 40, 50 at n=500. |
| `experiment-config.fig11-p.json` | 3 | p = 1, 8, 23 at n=500. |
| `experiment-config.fig11-h.json` | 3 | h = 1, 3, 8 at n=500. |
| `experiment-config.rng-rate-search-n500.json` | 1 | The default point n=500, d=23, p=4, h=2. |

**Checking the method on a small in-regime RNG** (n=210, d=21, one host per
ToR, where all of Model 7.3's conditions hold):

| Config | Runs | What it does |
|---|---|---|
| `experiment-config.rng-oversubscription-in-regime.json` | 1 | Model, LP and a load sweep. |
| `experiment-config.rng-oversubscription-in-regime-traffic.json` | 1 | Model and a load sweep (no LP). |
| `experiment-config.rng-rate-search.json` | 1 | First rate search. |
| `experiment-config.rng-rate-search-params.json` | 2 | Rate search with model and LP for h=2 and h=3 (p=4). |
| `experiment-config.rng-rate-search-recheck.json` | 3 | Repeat of the rate search for (p, h) = (2, 1), (4, 2) and (4, 3). |
| `experiment-config.rng-rate-search-duration.json` | 2 | Test length of 15 s and 30 s, to choose the duration. |
| `experiment-config.rng-rate-search-duration-5min.json` | 1 | Test length of 5 minutes. |
| `experiment-config.rng-streams-per-flow.json` | 4 | 4, 8, 16 and 21 iperf3 streams per flow, to choose the streams per flow (16). |

**Other comparisons:**

| Config | Runs | What it does |
|---|---|---|
| `experiment-config.rng-equal-equipment.json` | 2 | RNG with the same equipment as a fat tree (88 switches; d=12 with 4 hosts and d=11 with 5 hosts per ToR). |
| `experiment-config.fattree-rate-search.json` | 1 | First fat-tree rate search (radix 16, 48 ToRs). |
| `experiment-config.rng-presets-rate-search.json` | 12 | Rate search on the earlier RNG presets with 4 hosts per ToR ([`results/presets-4-hosts-per-tor/`](../results/presets-4-hosts-per-tor/README.md)). |
| `experiment-config.fattree-presets-rate-search.json` | 5 | The same for the earlier fat-tree presets. |
| `experiment-config.azure-presets-rate-search.json` | 8 | The same for the earlier Azure Clos presets. |
| `experiment-config.limit-test-rate-search.json` | 10 | Larger Azure and fat-tree presets, to find how much traffic the VM can send before the VM itself drops packets. |
| `experiment-config.limit-test-gate-rerun.json` | 6 | Rerun of part of the limit test after the start-gate fix. |
| `experiment-config.performance-presets.json` | 9 | Load levels of 1 to 3 times the passing rate for matching, hub (96 ToRs) and clique (24 ToRs), 16 streams per flow ([`results/presets-2-hosts-per-tor/performance/`](../results/presets-2-hosts-per-tor/performance/README.md)). |

**Earlier failure experiments** (replaced by `failure-presets-10-sets-3-graphs`):

| Config | Runs | What it does |
|---|---|---|
| `experiment-config.failure-presets.json` | 30 | First failure experiment: 96-ToR presets, 5% and 10% of switches, 5 failure seeds, one RNG graph. Made by `extra_scripts/failure_presets_config.py`. |
| `experiment-config.failure-presets-10-sets.json` | 60 | The same with 10 failure seeds. |
| `experiment-config.failure-presets-rng-graphs.json` | 20 | RNG graphs 2 and 3 only, to add to the run above. |
| `experiment-config.failure-seeds.json` | 6 | Small example (12 ToRs, fat tree and RNG, 3 seeds each). Also used by the unit tests. |
