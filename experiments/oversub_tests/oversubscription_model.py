"""RNG paper oversubscription model (Model 7.3 / Appendix G.2).

Static, no Mininet and no traffic: a closed-form prediction of the mesh-layer
(router-to-router) oversubscription ratio of an RNG fabric from four
parameters, so it can be compared with the paper's LP (Fig. 11) and with the
ratio measured by the load sweep.

Definition (paper §7.3, §9.1): for a traffic matrix, the oversubscription
ratio is ``r`` if every source can send at least ``1/r`` of its full rate at
the same time without exceeding any link capacity. The worst case is a
matching; the model estimates a *random* matching ("stochastic
oversubscription").

The model splits each flow by path length ``i`` in 2..5 (``l = 1``) and
estimates ``mu_i``, the fraction of a source's ``d`` uplink capacity that can
be carried on ``i``-hop paths, filling shorter paths first:

    mu2    = d / n
    phi3   = min(p*mu2, 1 - mu2) * (1 - mu2) * (1 - (4*mu2)**h)       (6)
    kappa3 = (1-phi3)**6 / 2 + (1-phi3**2)**3 / 6 + 1/3                (7)
    mu3    = phi3 * kappa3
    sigma4 = 1 - (p+1)*d/n - exp(-p*d**2/n)                            (8)
    sigma5 = exp(-p*d**2/n)
    beta   = 1 - [1 - (1-2*mu2) * (1-(4*mu2)**h)]**h                   (9)
    mu4    = sigma4 * beta * (1 - mu2 - 2*mu3) / 4
    mu5    = sigma5 * (1 - mu2 - 2*mu3 - 3*mu4) / 5
    r_mesh = 1 / (mu2+ + mu3+ + mu4+ + mu5+),  mu+ = max(mu, 0)        (10)

Note on mu5: Appendix G.2 writes ``mu5 = sigma4 * (...)``, but §7.3 writes
``exp(-p*d**2/n) * (...)``, i.e. ``sigma5``. ``sigma5`` reproduces the
paper's stated default (n=1000, d=64, p=4, h=2 -> 3.25; this gives 3.27),
while ``sigma4`` gives 2.84, so the appendix is taken to be a typo.

The model is derived for ``d >= 2*(ln(n) + 5)`` and ``n/d**2 <= p <= d``
(§7, §7.4, §9.1). Appendix G.2 also assumes ``2d << n`` without giving a
bound; ``regime`` flags ``d/n > MAX_D_OVER_N`` (0.1, our choice), because the
stated bounds alone accept e.g. n=20, d=16 where that assumption fails.
Outside the regime the ratio is still computed and only flagged, since the
authors say the model "degrades gracefully" there; small Mininet fabrics are
almost always outside it.

End-to-end (server-to-server) ratio: the model is mesh-only. With ToR-layer
ratio ``r_tor = host capacity / fabric uplink capacity`` per switch, §7.4
treats the end-to-end target as ``r_tor * r_mesh``. If ``r_tor < 1`` the
fabric uplinks are under-used and the product can fall below 1; it is
floored at 1 because a source cannot get more than its full rate.
"""

import argparse
import json
import math
from pathlib import Path


PATH_LENGTHS = (2, 3, 4, 5)

# Appendix G.2 assumes "2d << n" (so (2d/n)**2 is negligible and 2-hop paths
# never overlap). The paper states no number; 0.1 is our threshold.
MAX_D_OVER_N = 0.1


def _check_parameters(n, d, p, h):
    for name, value in (("n", n), ("d", d), ("p", p), ("h", h)):
        if not isinstance(value, int) or isinstance(value, bool) or value < 1:
            raise ValueError(f"{name} must be a positive integer")
    if d >= n:
        raise ValueError("d must be smaller than n")


def regime(n, d, p, h):
    """Which of the paper's modeling assumptions hold for these parameters."""
    _check_parameters(n, d, p, h)
    min_degree = 2 * (math.log(n) + 5)
    p_low, p_high = n / d**2, d
    checks = {
        "degree_lower_bound": min_degree,
        "degree_ok": d >= min_degree,
        "p_range": [p_low, p_high],
        "p_ok": p_low <= p <= p_high,
        "d_over_n": d / n,
        "d_over_n_limit": MAX_D_OVER_N,
        "d_over_n_ok": d / n <= MAX_D_OVER_N,
    }
    checks["in_regime"] = (
        checks["degree_ok"] and checks["p_ok"] and checks["d_over_n_ok"]
    )
    return checks


def mesh_model(n, d, p, h):
    """Model 7.3: predicted mesh-layer oversubscription for ``(n, d, p, h)``.

    Returns the ratio plus every intermediate term so a result can be checked
    against the paper by hand.
    """
    _check_parameters(n, d, p, h)

    mu2 = d / n
    phi3 = min(p * mu2, 1 - mu2) * (1 - mu2) * (1 - (4 * mu2) ** h)
    kappa3 = (1 - phi3) ** 6 / 2 + (1 - phi3**2) ** 3 / 6 + 1 / 3
    mu3 = phi3 * kappa3

    sigma5 = math.exp(-p * d**2 / n)
    sigma4 = 1 - (p + 1) * d / n - sigma5
    beta = 1 - (1 - (1 - 2 * mu2) * (1 - (4 * mu2) ** h)) ** h
    mu4 = sigma4 * beta * (1 - mu2 - 2 * mu3) / 4
    mu5 = sigma5 * (1 - mu2 - 2 * mu3 - 3 * mu4) / 5

    mu = dict(zip(PATH_LENGTHS, (mu2, mu3, mu4, mu5)))
    clipped = {length: max(value, 0.0) for length, value in mu.items()}
    carried = sum(clipped.values())
    ratio = 1 / carried if carried > 0 else None

    return {
        "n": n,
        "d": d,
        "p": p,
        "h": h,
        "mesh_oversubscription_ratio": ratio,
        "carried_fraction": carried,
        "mu": {str(length): value for length, value in mu.items()},
        "mu_clipped": {
            str(length): value for length, value in clipped.items()
        },
        "flow_fraction_by_hops": {
            str(length): (value / carried if carried > 0 else None)
            for length, value in clipped.items()
        },
        "terms": {
            "phi3": phi3,
            "kappa3": kappa3,
            "sigma4": sigma4,
            "sigma5": sigma5,
            "beta": beta,
        },
        "regime": regime(n, d, p, h),
    }


def _rng_parameters(topology):
    """Read n, d and the per-switch ToR-layer ratio from an RNG topology."""
    switches = [
        node
        for node, attributes in topology.nodes(data=True)
        if attributes.get("type") == "switch"
    ]
    if not switches or any(
        topology.nodes[node].get("layer") != "rng" for node in switches
    ):
        raise ValueError(
            "RNG oversubscription model requires the 'RNG random graph' "
            "topology (every switch in layer 'rng')"
        )

    degrees = set()
    tor_ratios = []
    for switch in switches:
        fabric = host = 0.0
        fabric_degree = 0
        for _, _, attributes in topology.edges(switch, data=True):
            if attributes.get("type") == "fabric":
                fabric += attributes["capacity"]
                fabric_degree += 1
            elif attributes.get("type") == "host_link":
                host += attributes["capacity"]
        if fabric_degree == 0:
            raise ValueError(f"Switch {switch!r} has no fabric links")
        degrees.add(fabric_degree)
        tor_ratios.append(host / fabric)

    if len(degrees) != 1:
        raise ValueError(
            f"RNG fabric is not regular: fabric degrees {sorted(degrees)}"
        )
    return len(switches), degrees.pop(), max(tor_ratios)


def predict(n, d, p, h, tor_ratio=None):
    """Model 7.3 plus the end-to-end ratio when the ToR ratio is known."""
    result = mesh_model(n, d, p, h)
    if tor_ratio is not None:
        mesh = result["mesh_oversubscription_ratio"]
        result["tor_oversubscription_ratio"] = tor_ratio
        result["end_to_end_oversubscription_ratio"] = (
            max(1.0, tor_ratio * mesh) if mesh is not None else None
        )
    return result


def run(topology, output_dir, routing):
    """Predict oversubscription for the configured RNG + Spraypoint run."""
    if routing.get("name") != "Spraypoint":
        raise ValueError(
            "RNG oversubscription model requires routing.name to be "
            "'Spraypoint' (it needs p and h)"
        )
    parameters = routing.get("parameters") or {}
    level = parameters.get("l")
    if level not in (None, 1):
        raise ValueError("RNG oversubscription model assumes l = 1")

    n, d, tor_ratio = _rng_parameters(topology)
    result = predict(n, d, parameters["p"], parameters["h"], tor_ratio)
    result["routing"] = {"name": routing["name"], "parameters": parameters}

    json_path = Path(output_dir) / "oversubscription-model.json"
    json_path.write_text(json.dumps(result, indent=2) + "\n", encoding="utf-8")
    result["json_file"] = json_path.name
    return result


def main(argv=None):
    parser = argparse.ArgumentParser(
        description="RNG paper Model 7.3: predicted oversubscription ratio"
    )
    parser.add_argument("-n", type=int, default=1000, help="ToRs (routers)")
    parser.add_argument("-d", type=int, default=64, help="fabric uplinks")
    parser.add_argument("-p", type=int, default=4, help="Spraypoint waypoints")
    parser.add_argument("--hops", "-H", dest="h", type=int, default=2,
                        help="Spraypoint next hops h")
    parser.add_argument("--tor-ratio", type=float, default=None,
                        help="ToR-layer ratio to also report end-to-end")
    args = parser.parse_args(argv)
    print(json.dumps(predict(args.n, args.d, args.p, args.h, args.tor_ratio),
                     indent=2))


if __name__ == "__main__":
    main()
