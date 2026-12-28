"""Placeable utility and ability spatial analysis for Holdfast.

Prioritizes Tier-1 placeable Sentinel utility (trapwire, alarmbot, trademark,
razorvine, turret, sonic-sensor, cyber-cage, spycam, shear, barrier-mesh,
nanoswarm, arc-rose), followed by recon, smoke, stall, and flash abilities.

Honesty note: GRID and the ability spatial supplement report the CASTER's
position and unit aim direction (view vector / yaw) at cast time — not the
projectile landing coordinate. Every cluster explicitly labels coordinates as
caster_position + aim_direction.
"""

from __future__ import annotations

import math
from collections import Counter, defaultdict
from typing import Any

from holdfast.constants import classify_time_bucket
from holdfast.models import AbilityCast, MapFrame, RoundRecord

TIER_PRIORITY: dict[str, int] = {
    "placeable": 0,
    "recon": 1,
    "smoke": 2,
    "stall": 3,
    "flash": 4,
    "other": 5,
}


def _circular_mean_deg(angles_deg: list[float]) -> float | None:
    """Compute circular mean of yaw angles in degrees."""
    if not angles_deg:
        return None
    sin_sum = sum(math.sin(math.radians(a)) for a in angles_deg)
    cos_sum = sum(math.cos(math.radians(a)) for a in angles_deg)
    if abs(sin_sum) < 1e-9 and abs(cos_sum) < 1e-9:
        return None
    return round(math.degrees(math.atan2(sin_sum, cos_sum)), 1)


def cluster_caster_points(
    casts: list[AbilityCast],
    frame: MapFrame,
    radius_norm: float = 0.095,
    max_clusters: int = 3,
) -> list[dict[str, Any]]:
    """Deterministic greedy density clustering of ability casts in normalized [0, 1] space."""
    if not casts:
        return []

    pts = [(c, *frame.to_norm_xy(c.x, c.y)) for c in casts]
    # Sort deterministically by (zone, rounded coords, event_id) for reproducibility
    pts.sort(key=lambda item: (round(item[1], 3), round(item[2], 3), item[0].event_id))

    assigned = [False] * len(pts)
    raw_clusters: list[list[tuple[AbilityCast, float, float]]] = []

    while True:
        # Pick unassigned point with most unassigned neighbors within radius_norm
        best_idx = -1
        best_neighbors: list[int] = []
        for i, (_, nx_i, ny_i) in enumerate(pts):
            if assigned[i]:
                continue
            nbrs = [
                j
                for j, (_, nx_j, ny_j) in enumerate(pts)
                if not assigned[j] and math.hypot(nx_j - nx_i, ny_j - ny_i) <= radius_norm
            ]
            if len(nbrs) > len(best_neighbors):
                best_idx = i
                best_neighbors = nbrs
        if best_idx == -1 or not best_neighbors:
            break
        group = [pts[j] for j in best_neighbors]
        for j in best_neighbors:
            assigned[j] = True
        raw_clusters.append(group)
        if len(raw_clusters) >= max_clusters:
            break

    total_casts = len(casts)
    total_rounds = len({(c.series_id, c.game_id, c.round_number) for c in casts}) or 1
    results: list[dict[str, Any]] = []

    for idx, group in enumerate(raw_clusters, start=1):
        cx = sum(item[1] for item in group) / len(group)
        cy = sum(item[2] for item in group) / len(group)
        # Re-project centroid back to world space for zone classification
        wx = frame.min_x + cx * (frame.max_x - frame.min_x)
        wy = frame.min_y + cy * (frame.max_y - frame.min_y)
        zone = frame.zone_id(wx, wy)
        lane = frame.classify_lane(wx, wy)

        yaws = [item[0].yaw_deg for item in group if item[0].yaw_deg is not None]
        mean_yaw = _circular_mean_deg(yaws)
        vxs = [item[0].view_x for item in group if item[0].view_x is not None]
        vys = [item[0].view_y for item in group if item[0].view_y is not None]
        mean_vx = round(sum(vxs) / len(vxs), 3) if vxs else None
        mean_vy = round(sum(vys) / len(vys), 3) if vys else None

        window_counts = Counter(classify_time_bucket(item[0].elapsed_sec) for item in group)
        top_window = window_counts.most_common(1)[0][0]
        uniq_rounds = {(item[0].series_id, item[0].game_id, item[0].round_number) for item in group}
        supplement_ok = sum(1 for item in group if item[0].supplement_quality == "ok")

        sample_evidence = [
            {
                "series_id": item[0].series_id,
                "game_id": item[0].game_id,
                "round_number": item[0].round_number,
                "elapsed_sec": item[0].elapsed_sec,
            }
            for item in group[:3]
        ]

        results.append(
            {
                "cluster_id": idx,
                "zone": zone,
                "lane": lane,
                "caster_nx": round(cx, 4),
                "caster_ny": round(cy, 4),
                "coordinate_kind": "caster_position",
                "mean_aim_vx": mean_vx,
                "mean_aim_vy": mean_vy,
                "mean_yaw_deg": mean_yaw,
                "casts": len(group),
                "total_casts": total_casts,
                "cast_share": round(len(group) / total_casts, 4),
                "rounds_seen": len(uniq_rounds),
                "total_ability_rounds": total_rounds,
                "round_rate": round(len(uniq_rounds) / total_rounds, 4),
                "primary_window": top_window,
                "window_breakdown": dict(window_counts),
                "supplement_ok_casts": supplement_ok,
                "evidence_samples": sample_evidence,
            }
        )

    results.sort(key=lambda c: (-c["casts"], c["cluster_id"]))
    return results


def analyze_team_map_utility(
    rounds: list[RoundRecord],
    team_name: str,
    map_name: str,
    frame: MapFrame,
    side: str = "defender",
) -> dict[str, Any]:
    """Analyze utility placement habits for one (team, map, side)."""
    rel_rounds = [
        r
        for r in rounds
        if r.map_name == map_name
        and (
            (side == "defender" and r.defender_team == team_name)
            or (side == "attacker" and r.attacker_team == team_name)
        )
    ]
    total_rounds = len(rel_rounds)
    if total_rounds == 0:
        return {
            "team": team_name,
            "map": map_name,
            "side": side,
            "total_rounds": 0,
            "placeable_summary": [],
            "ability_profiles": [],
            "zone_counts": {},
        }

    # Group casts by (agent, ability, category)
    grouped: dict[tuple[str, str, str], list[AbilityCast]] = defaultdict(list)
    agent_rounds: dict[str, set[tuple[str, str, int]]] = defaultdict(set)
    placeable_zone_rounds: dict[str, set[tuple[str, str, int]]] = defaultdict(set)
    all_placeable_rounds: set[tuple[str, str, int]] = set()

    for r in rel_rounds:
        rkey = (r.series_id, r.game_id, r.round_number)
        roster = r.defenders if side == "defender" else r.attackers
        for p in roster:
            if p.agent:
                agent_rounds[p.agent].add(rkey)
        for c in r.ability_casts:
            if c.team_name != team_name or c.side != side:
                continue
            grouped[(c.agent, c.ability, c.category)].append(c)
            if c.category == "placeable":
                z = frame.zone_id(c.x, c.y)
                placeable_zone_rounds[z].add(rkey)
                all_placeable_rounds.add(rkey)

    profiles: list[dict[str, Any]] = []
    for (agent, ability, category), casts in grouped.items():
        if len(casts) < 3:
            continue
        clusters = cluster_caster_points(casts, frame)
        a_rounds = len(agent_rounds.get(agent, set())) or total_rounds
        ab_rounds = len({(c.series_id, c.game_id, c.round_number) for c in casts})
        profiles.append(
            {
                "agent": agent,
                "ability": ability,
                "category": category,
                "casts": len(casts),
                "rounds_used": ab_rounds,
                "agent_rounds": a_rounds,
                "usage_rate_on_agent": round(ab_rounds / a_rounds, 4),
                "top_zone": clusters[0]["zone"] if clusters else None,
                "top_cluster_share": clusters[0]["cast_share"] if clusters else 0.0,
                "clusters": clusters,
            }
        )

    profiles.sort(
        key=lambda prof: (TIER_PRIORITY.get(prof["category"], 9), -prof["casts"], prof["ability"])
    )
    placeables = [prof for prof in profiles if prof["category"] == "placeable"]

    zone_counts = {
        z: {
            "rounds": len(rset),
            "total_placeable_rounds": len(all_placeable_rounds),
            "rate": round(len(rset) / max(1, len(all_placeable_rounds)), 4),
        }
        for z, rset in sorted(placeable_zone_rounds.items(), key=lambda kv: -len(kv[1]))
    }

    return {
        "team": team_name,
        "map": map_name,
        "side": side,
        "total_rounds": total_rounds,
        "placeable_rounds": len(all_placeable_rounds),
        "placeable_summary": placeables[:8],
        "ability_profiles": [prof for prof in profiles if prof["category"] != "placeable"][:8],
        "zone_counts": zone_counts,
    }
