"""League-Baseline Lift statistics with Wilson 95% CIs and two-proportion z-tests.

Compares a target team's habits against all OTHER teams in the same
(circuit, map) so coaches distinguish genuine opponent tells from map defaults.
"""

from __future__ import annotations

import math
from typing import Any


def wilson_interval(successes: int, total: int, z: float = 1.96) -> tuple[float, float]:
    """Compute the Wilson score confidence interval for a binomial proportion."""
    if total <= 0:
        return 0.0, 0.0
    p = successes / total
    denom = 1.0 + (z * z) / total
    center = (p + (z * z) / (2.0 * total)) / denom
    half = (z * math.sqrt((p * (1.0 - p) + (z * z) / (4.0 * total)) / total)) / denom
    return round(max(0.0, center - half), 4), round(min(1.0, center + half), 4)


def two_proportion_z(k1: int, n1: int, k2: int, n2: int) -> float:
    """Compute two-proportion z-score comparing k1/n1 vs k2/n2."""
    if n1 <= 0 or n2 <= 0:
        return 0.0
    p1 = k1 / n1
    p2 = k2 / n2
    pooled = (k1 + k2) / (n1 + n2)
    se = math.sqrt(max(1e-12, pooled * (1.0 - pooled) * (1.0 / n1 + 1.0 / n2)))
    return round((p1 - p2) / se, 3)


def compute_habit_lift(
    metric_name: str,
    category: str,
    team_k: int,
    team_n: int,
    league_k: int,
    league_n: int,
) -> dict[str, Any]:
    """Compute team vs league-baseline lift, Wilson CI, z-score, and tell classification."""
    team_rate = team_k / team_n if team_n > 0 else 0.0
    league_rate = league_k / league_n if league_n > 0 else 0.0
    lift_pp = round((team_rate - league_rate) * 100.0, 2)
    ci_low, ci_high = wilson_interval(team_k, team_n)
    z_score = two_proportion_z(team_k, team_n, league_k, league_n)

    if team_n < 5:
        verdict = "low_sample"
    elif team_n >= 8 and abs(lift_pp) >= 8.0 and abs(z_score) >= 1.65:
        verdict = "confirmed_tell"
    elif team_n >= 5 and abs(lift_pp) >= 5.0 and abs(z_score) >= 1.0:
        verdict = "emerging_tendency"
    else:
        verdict = "map_default"

    return {
        "metric": metric_name,
        "category": category,
        "team_k": team_k,
        "team_n": team_n,
        "team_rate": round(team_rate, 4),
        "wilson_ci_95": [ci_low, ci_high],
        "league_k": league_k,
        "league_n": league_n,
        "league_rate": round(league_rate, 4),
        "lift_pp": lift_pp,
        "z_score": z_score,
        "verdict": verdict,
    }


def compute_team_map_lifts(
    team_setup: dict[str, Any],
    league_setup: dict[str, Any],
    team_op: dict[str, Any],
    league_op: dict[str, Any],
    team_util: dict[str, Any],
    league_util: dict[str, Any],
) -> list[dict[str, Any]]:
    """Compare a team's setup, Operator, and placeable utility habits vs league baseline."""
    lifts: list[dict[str, Any]] = []

    # 1. Formation lifts (top 3 team formations)
    t_def_n = team_setup.get("total_defense_rounds", 0)
    l_def_n = league_setup.get("total_defense_rounds", 0)
    league_form_map = {f["label"]: f["rounds"] for f in league_setup.get("formations", [])}
    for f in team_setup.get("formations", [])[:3]:
        lifts.append(
            compute_habit_lift(
                metric_name=f"Setup {f['label']}",
                category="defensive_setup",
                team_k=f["rounds"],
                team_n=t_def_n,
                league_k=league_form_map.get(f["label"], 0),
                league_n=l_def_n,
            )
        )

    # 2. Stack rate lift
    t_stacks = round(team_setup.get("stack_rate", 0.0) * t_def_n)
    l_stacks = round(league_setup.get("stack_rate", 0.0) * l_def_n)
    lifts.append(
        compute_habit_lift(
            metric_name="Defensive Stack (3+ in one lane)",
            category="defensive_setup",
            team_k=t_stacks,
            team_n=t_def_n,
            league_k=l_stacks,
            league_n=l_def_n,
        )
    )

    # 3. Operator possession rate lift
    lifts.append(
        compute_habit_lift(
            metric_name="Defense Operator Possession",
            category="operator",
            team_k=team_op.get("operator_rounds", 0),
            team_n=team_op.get("total_rounds", 0),
            league_k=league_op.get("operator_rounds", 0),
            league_n=league_op.get("total_rounds", 0),
        )
    )

    # 4. Operator aggressive angle lift (when team actually uses Operator)
    t_op_n = team_op.get("operator_rounds", 0)
    l_op_n = league_op.get("operator_rounds", 0)
    if t_op_n >= 3 and l_op_n >= 5:
        t_agg = (team_op.get("depth_breakdown", {}).get("aggressive") or {}).get("count", 0)
        l_agg = (league_op.get("depth_breakdown", {}).get("aggressive") or {}).get("count", 0)
        lifts.append(
            compute_habit_lift(
                metric_name="Aggressive Forward Operator Hold",
                category="operator",
                team_k=t_agg,
                team_n=t_op_n,
                league_k=l_agg,
                league_n=l_op_n,
            )
        )

    # 5. Top placeable utility zone lifts
    t_zones = team_util.get("zone_counts") or {}
    l_zones = league_util.get("zone_counts") or {}
    t_p_n = team_util.get("placeable_rounds", 0)
    l_p_n = league_util.get("placeable_rounds", 0)
    for zone_name, zinfo in list(t_zones.items())[:3]:
        l_k = (l_zones.get(zone_name) or {}).get("rounds", 0)
        lifts.append(
            compute_habit_lift(
                metric_name=f"Placeable Utility in {zone_name}",
                category="placeable_utility",
                team_k=zinfo["rounds"],
                team_n=t_p_n,
                league_k=l_k,
                league_n=l_p_n,
            )
        )

    lifts.sort(key=lambda x: (-abs(x["lift_pp"]), -x["team_n"]))
    return lifts
