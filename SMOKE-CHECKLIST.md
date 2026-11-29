# Smoke test: RNG, Clos fat-tree and Azure Clos

Two configs that exercise every experiment on one small instance of each of the
three fabrics, so you can check that results are what the topology implies.

  experiment-config.smoke-static.json   3 runs, no root, ~6 s total
  experiment-config.smoke.json          13 runs; the 3 static runs plus
                                        10 Mininet runs (need root)

Run them from the repo root:

  ~/mininet-env/bin/python3 run_experiment.py --config experiment-config.smoke-static.json

  sudo ~/mininet-env/bin/python3 run_experiment.py --config experiment-config.smoke.json

The full config starts with the same three static runs, so if those fail, stop
there. Results land in test-results/batch-<stamp>-experiment-config.smoke/,
one folder per run.

Sizes in the smoke test

  RNG          n=12, d=3, hosts_per_switch=3   12 ToRs / 36 hosts / 54 links
  Clos fat-tree radix=16, tors=24              24 ToRs / 192 hosts / 448 links
  Azure Clos   2x1x6, servers 2, tier1 2,
               spines 6, inter 1               12 ToRs / 24 hosts / 78 links

The fat tree uses radix 16 on purpose: at radix 4 and 8 Spraypoint strands
10-20% of ToR pairs (a waypoint can have no lower-level neighbour when an
aggregation switch has only 1-2 spine uplinks). At radix 16 the path-length run
reports 0 unreachable pairs. See "Known behaviours" below.

Host model per run: rng-* and fat-* use server mode (3 hosts per ToR for RNG,
8 for FAT). az-static stays on the topology's server model (24 hosts) and
az-udp uses host-scope traffic, so it also stays at 24 hosts. az-sweep and
az-fail use tor-scope matching, so the runner switches Azure to stub hosts:
12 hosts, one per ToR, 20 Mbps each, two flows per host (24 flows at f=1).
Add "host_mode": "server" to those two runs if you want 24 real hosts instead.

Expected: Static topology analysis  (exact, deterministic)

  field                          RNG        FAT        AZ
  tor_count                      12         24         12
  switch_count                   12         40         16
  link_count                     54         448        78
  maximum_oversubscription_ratio 3.0        3.0        1.0
  podset_oversubscription        null       null       2.0
  edge_disjoint_paths           3/3/3      8/8/8      2/2/2   (min/med/max)
  pair_capacity_mbps            10.0       80.0       20.0
  shortest_path_hops            1..4       2..4       2..5

  RNG max ratio is the r = 3 design (host 10 Mbps, fabric 3.333 Mbps over d=3).
  FAT is 1:1 at the ToR and 3:1 at aggregation, so the per-switch maximum is 3.0
  and the product is 3:1. AZ is 1:1 at both switch tiers; its 2:1 podset cut is
  in podset_oversubscription because the per-switch ratio cannot see a
  spine-to-spine link.

Expected: Static failure test (one fabric link, seed 1)

  baseline, all three:   disconnected_pairs = 0, min edge-disjoint paths
                         RNG 3 / FAT 8 / AZ 2, total pair capacity
                         660.0 / 10240.0 / 1320.0 Mbps

  topology  failure_id        failed element      disc  pair cap loss  worst pair  min paths
  RNG       random_links-01   link 1-8            0     0.1061          0.3333      2
  RNG       random_links-02   link 0-5            0     0.1869          0.3333      2
  RNG       random_links-03   link 2-9            0     0.1869          0.3333      2
  FAT       random_links-01   agg5-tor5           0     0.0117          0.1250      7
  FAT       random_links-02   agg2-spine1         0     0.0000          0.0000      8
  FAT       random_links-03   agg8-tor10          0     0.0068          0.1250      7
  AZ        random_links-01   spine3-spine9       0     0.0000          0.0000      2
  AZ        random_links-02   spine2-tier1_1      0     0.0000          0.0000      2
  AZ        random_links-03   spine6-tier1_1      0     0.0000          0.0000      2

  No single link disconnects anything: that is the expected result for these
  three fabrics and is what makes the failure sweep interesting (capacity, not
  reachability). The fat tree samples 128 of its 276 ToR pairs; RNG and AZ
  analyze all 66. Azure shows 0 pair-capacity loss because a pair's flow is
  limited by its ToR uplinks, not by the podset cut; the cut shows up in
  aggregate throughput at f=1, not in the per-pair metric.

Expected: Spraypoint path length distribution

  field                    RNG        FAT        AZ
  source_destination_pairs 132        552        132
  unreachable_pairs        0          0          0
  dropped_spray_fraction   0.0        0.0        0.0
  mean_hops                2.924      3.043      3.636
  max_hops                 5          4          5

  hop distribution (fraction of path probability mass)
  RNG  1: 0.0909   2: 0.1818   3: 0.4545   4: 0.2576   5: 0.0152
  FAT  2: 0.4783   4: 0.5217
  AZ   2: 0.4545   5: 0.5455

  FAT has only even hop counts because a fat-tree path is
  ToR-agg-spine-agg-ToR; 2 hops are same-pod pairs. AZ splits into same-pod
  2-hop paths and 5-hop cross-podset paths. RNG lengths vary by design.

Checks for the Mininet runs (root)

  UDP per-flow probe (rng-udp, fat-udp, az-udp, fat-udp-spray)
    - valid = true for every flow, measured_flow_count = 6, failed_flow_count = 0
    - delivered Mbps per flow ~ 1.0 (offered 1.0), packet loss ~ 0
    - loaded RTT within a few ms of idle RTT
    - fat-udp-spray is the only Spraypoint Mininet run: if it fails while
      fat-udp passes, the problem is Spraypoint deployment (static ARP,
      OpenFlow group support, arp utility), not the topology

  Load sweep (rng-sweep, fat-sweep, az-sweep; matching, f = 0.5 and 1.0)
    - valid = true, failed_flow_count = 0 on both rows
    - measured_flow_count at f=1.0: RNG 36, FAT 192, AZ 24
      (12 leaves -> 6 pairs x 2 directions x hosts per leaf 3 / 8 / 2)
    - oversubscription_ratio >= design and typically within 2x of it:
      RNG and FAT >= 3, AZ >= 2; a worse number means ECMP hash collisions
      (few flows per pair), not a routing bug
    - aggregate_offered_to_delivered_ratio <= ~1.5
    - ratio at f=1.0 should be no better than at f=0.5 (more active leaves)

  Failure sweep (rng-fail, fat-fail, az-fail; one fabric link, f = 1.0)
    - valid = true, one row, failure_id and failed_elements columns filled
    - oversubscription_ratio >= the matching load-sweep row at f=1.0
    - the failure is a capacity event, not a reachability event (see the
      static table: 0 disconnected pairs)

Known behaviours, not bugs

  - Spraypoint on radix-4/8 fat trees strands pairs (108/552 pairs at radix 4,
    3.3% at radix 8). Waypoint levels can name a switch whose only neighbours
    are in the same or a higher level, leaving it with an empty next-hop set.
    The smoke config avoids it by using radix 16.
  - Azure's podset cut lives in podset_oversubscription; the static per-switch
    maximum stays 1.0. Do not read 1.0 as "non-blocking".
  - RNG capacities print as 9.999999 because fabric_link is stored rounded to
    3.333333 Mbps; treat it as 10.0.
  - The "Not stopping OVS for teardown" lines are expected offline-teardown
    noise, not failures.
