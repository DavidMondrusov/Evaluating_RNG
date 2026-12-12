# Packet loss under load, by share of active ToRs

Packet loss of the RNG, the fat tree and the Azure Clos (2 hosts per ToR)
with matching, Hub and Clique traffic, as the share of active ToRs grows
from 10% to 100%. Measured in Mininet on the test VM on 8 December 2026.
The report's performance figures are the four charts for matching and Hub.

A different test of the same fabrics, with load levels of 1 to 3 times the
passing rate, is in
[`../presets-2-hosts-per-tor/performance/`](../presets-2-hosts-per-tor/performance/README.md).

## Experiment

Six configs in [`performance_experiments/`](performance_experiments/), one
batch each:

| Config | Fabrics | Rate divisor of every flow |
|---|---|---|
| `configs/experiment-config.96tor-matching-1p3to1.json` | AZ-07, FAT-07, RNG-07 on graphs 1, 2, 3 | Azure Clos 1.185, fat tree 2.823, RNG 6.423 / 6.785 / 7.085 |
| `configs/experiment-config.96tor-matching-common-divisor.json` | the same | 1.185 for all |
| `configs/experiment-config.96tor-hub-1p3to1.json` | the same | Azure Clos 95, fat tree 99, RNG 117.692 / 112.692 / 134.0 |
| `configs/experiment-config.96tor-hub-common-divisor.json` | the same | 95 for all |
| `configs/experiment-config.24tor-clique-1p3to1.json` | FAT-02, RNG-02 on graphs 1, 2, 3 | fat tree 2.308, RNG 5.231 / 5.738 / 5.738 |
| `configs/experiment-config.24tor-clique-common-divisor.json` | AZ-02, FAT-02, RNG-02 on graphs 1, 2, 3 | 1.43 for all |

- **1.3:1 configs** (`1p3to1`): each fabric is offered 1.3 times the rate of
  its passing divisor from the
  [binary search](../presets-2-hosts-per-tor/binary-search/README.md), so
  its rate divisor is the passing divisor divided by 1.3. The table
  "Load-sweep divisors at 10 Mbps host links" there lists them. With Hub the
  Azure Clos is at the host link divisor of 95, which is 1.297 times its
  passing rate. The Azure Clos is left out of the Clique 1.3:1 config,
  because its passing divisor is the host link divisor.
- **Common divisor configs**: every fabric is offered the same rate. The
  divisor is 1.185 for matching, which is the Azure Clos's 1.3:1 divisor,
  and the host link divisor for Hub (95) and Clique (1.43).
- Experiment: `Load sweep` with 10%, 20%, ... 100% of the ToRs active,
  5 seconds, 5 traffic matrices per share of active ToRs
  (`matrix_repetitions`), traffic seed 1.
- One iperf3 stream per flow (`streams_per_flow` is 1, the load sweep's
  default). The passing divisors of the binary search were measured with 16
  streams per flow. With one stream a flow follows one path, so two flows of
  a ToR can share one uplink.
- No wait for empty queues between measurements
  (`wait_for_empty_queues` is not set).
- Queues: 1,000 packets on every link of every fabric. Host links 10 Mbps.
- Routing: ECMP shortest path for the fat tree and the Azure Clos,
  Spraypoint for the RNG (p=4, h=2 with 96 ToRs; p=4, h=1 with 24), all with
  `per_switch_hash`.
- The batches ran from `/home/rng/Evaluating_RNG` on the test VM. The
  result files do not record the commit.

To repeat one batch:

```bash
sudo /home/rng/mininet-env/bin/python run_experiment.py --wait \
  --config results/performance/performance_experiments/experiment-config.96tor-matching-1p3to1.json
```

## Files

- `performance_results/batch-<time>-<config>/<run>/`: `load-sweep.csv` (one
  row per share of active ToRs, the mean over the 5 matrices),
  `results.json`, `status.log`, `traffic-matrix.xml` and the iperf3 log
  `load-sweep.log.gz`.
- `performance_plots/<config name>/packet-loss-by-active-fraction.png`: one
  chart per batch, made by
  [`extra_scripts/plot_batch_load_sweep.py`](../../extra_scripts/plot_batch_load_sweep.py)
  with the batch folder and the plot folder as arguments. The RNG line is
  the mean of its three graphs.

```bash
~/rng-oversubscription/plot-env/bin/python extra_scripts/plot_batch_load_sweep.py \
  results/performance/performance_results/batch-20261208T052955276972Z-experiment-config.96tor-matching-1p3to1 \
  results/performance/performance_plots/96tor-matching-1p3to1
```

## Packet loss

Share of the sent traffic that did not arrive, in percent, with 10%, 50%
and 100% of the ToRs active. The RNG value is the mean of its three graphs.
The values for the other shares are in each run's `load-sweep.csv`.

| Batch | Azure Clos | Fat tree | RNG |
|---|---|---|---|
| Matching, 1.3:1 | 29.4 / 34.7 / 39.5 | 0.3 / 9.1 / 21.2 | 16.1 / 27.8 / 34.1 |
| Matching, common divisor | 27.3 / 36.7 / 40.4 | 30.2 / 42.6 / 46.5 | 81.9 / 82.4 / 83.4 |
| Hub, 1.3:1 | 0.0 / 0.0 / 16.8 | 0.0 / 0.0 / 14.0 | 0.0 / 0.5 / 10.9 |
| Hub, common divisor | 0.0 / 0.0 / 16.9 | 0.0 / 0.0 / 16.9 | 0.0 / 1.7 / 16.3 |
| Clique, 1.3:1 | not run | 2.1 / 1.2 / 4.1 | 1.0 / 1.1 / 2.8 |
| Clique, common divisor | 24.0 / 5.0 / 1.3 | 13.7 / 12.1 / 9.2 | 33.7 / 29.4 / 18.8 |

## Reading the results

- The Azure Clos has the same rate divisor (1.185) in both matching
  batches. Its two runs differ by up to 2.2 points of packet loss, which
  shows how much one run varies from the next.
- With matching traffic at 1.3:1 the Azure Clos loses 29% with 10% of its
  ToRs active. A ToR's two hosts each send one stream of 8.4 Mbps, and a ToR
  has two uplinks of 10 Mbps. When both streams hash to the same uplink,
  that uplink is offered 16.9 Mbps.
- With the common divisor of 1.185 the RNG is offered 5.4 to 6 times the
  rate of its 1.3:1 run, and it loses 82% to 83% at every share of active
  ToRs.
- Some flows did not start in the batches with heavy loss, most of them in
  the RNG runs with the common divisor (matching and Clique).
  `failed_flow_count` in `load-sweep.csv` has the number for each
  measurement.
