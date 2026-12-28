"""Operator & Odin sniper tendency profiler for Holdfast.

Tracks weapon possession at freezetime end, mid-round Operator pickups/transfers,
player/agent holders, defensive aggression depth (aggressive vs mid_anchor vs
passive_deep), lane anchors, round time-window activity (0-20s / 20-40s / 40s+),
first-blood rate, kills per Op round, and round win rate.
"""

from __future__ import annotations

from collections import Counter, defaultdict
from typing import Any

from holdfast.constants import classify_time_bucket
from holdfast.models import MapFrame, RoundRecord


def analyze_operator_profile(
    rounds: list[RoundRecord],
    team_name: str,
    map_name: str,
    frame: MapFrame,
    side: str = "defender",
) -> dict[str, Any]:
    """Compute complete Operator & Odin tactical profile for (team, map, side)."""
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
            "operator_rounds": 0,
            "operator_rate": 0.0,
            "odin_rounds": 0,
            "odin_rate": 0.0,
            "holders": [],
            "transfers": 0,
            "depth_breakdown": {},
            "lane_breakdown": {},
            "window_kills": {"0-20s": 0, "20-40s": 0, "40s+": 0},
            "window_kill_shares": {"0-20s": 0.0, "20-40s": 0.0, "40s+": 0.0},
            "first_bloods": 0,
            "first_blood_rate": 0.0,
            "op_kills": 0,
            "kills_per_op_round": 0.0,
            "op_round_win_rate": 0.0,
            "risk_zones": [],
        }

    op_rounds = 0
    odin_rounds = 0
    op_round_wins = 0
    transfers = 0
    holder_rounds: Counter[tuple[str, str]] = Counter()  # (player_name, agent)
    holder_kills: Counter[tuple[str, str]] = Counter()
    holder_fb: Counter[tuple[str, str]] = Counter()
    depth_counts: Counter[str] = Counter()
    lane_counts: Counter[str] = Counter()
    zone_points: dict[str, list[tuple[float, float, str, str, int]]] = defaultdict(list)

    window_kills: Counter[str] = Counter({"0-20s": 0, "20-40s": 0, "40s+": 0})
    op_kills = 0
    op_first_bloods = 0

    for r in rel_rounds:
        roster = r.defenders if side == "defender" else r.attackers
        op_players = [p for p in roster if p.has_operator]
        odin_players = [p for p in roster if p.has_odin]

        # Count mid-round pickups by this team
        team_pids = {p.player_id for p in roster}
        round_pickups = [pk for pk in r.operator_pickups if pk[0] in team_pids]
        transfers += len(round_pickups)

        if odin_players:
            odin_rounds += 1

        if op_players:
            op_rounds += 1
            if r.winner_side == side:
                op_round_wins += 1
            for p in op_players:
                holder_rounds[(p.player_name, p.agent)] += 1
                depth = frame.classify_depth(p.x, p.y)
                lane = frame.classify_lane(p.x, p.y)
                zone = frame.zone_id(p.x, p.y)
                depth_counts[depth] += 1
                lane_counts[lane] += 1
                nx, ny = frame.to_norm_xy(p.x, p.y)
                zone_points[zone].append((nx, ny, r.series_id, r.game_id, r.round_number))

        for k in r.kills:
            if k.killer_team != team_name or k.killer_side != side:
                continue
            if k.weapon == "operator" or (k.killer_had_operator and k.weapon == "operator"):
                op_kills += 1
                holder_kills[(k.killer_name, k.killer_agent)] += 1
                if k.first_kill:
                    op_first_bloods += 1
                    holder_fb[(k.killer_name, k.killer_agent)] += 1
                bucket = classify_time_bucket(k.elapsed_sec)
                if bucket in window_kills:
                    window_kills[bucket] += 1

    holders_list = []
    for (pname, agent), r_cnt in holder_rounds.most_common(6):
        holders_list.append(
            {
                "player": pname,
                "agent": agent,
                "rounds": r_cnt,
                "share_of_op_rounds": round(r_cnt / max(1, op_rounds), 4),
                "op_kills": holder_kills[(pname, agent)],
                "first_bloods": holder_fb[(pname, agent)],
            }
        )

    total_depth = sum(depth_counts.values()) or 1
    depth_breakdown = {
        k: {"count": depth_counts.get(k, 0), "rate": round(depth_counts.get(k, 0) / total_depth, 4)}
        for k in ("aggressive", "mid_anchor", "passive_deep")
    }

    total_lane = sum(lane_counts.values()) or 1
    lane_breakdown = {
        k: {"count": lane_counts.get(k, 0), "rate": round(lane_counts.get(k, 0) / total_lane, 4)}
        for k in ("Left", "Mid", "Right")
    }

    total_wk = sum(window_kills.values()) or 1
    window_kill_shares = {
        k: round(window_kills[k] / total_wk, 4) for k in ("0-20s", "20-40s", "40s+")
    }

    risk_zones = []
    for zone, pts in sorted(zone_points.items(), key=lambda kv: -len(kv[1]))[:4]:
        cx = sum(p[0] for p in pts) / len(pts)
        cy = sum(p[1] for p in pts) / len(pts)
        risk_zones.append(
            {
                "zone": zone,
                "nx": round(cx, 4),
                "ny": round(cy, 4),
                "rounds": len(pts),
                "share": round(len(pts) / max(1, op_rounds), 4),
                "evidence_samples": [
                    {"series_id": p[2], "game_id": p[3], "round_number": p[4]} for p in pts[:4]
                ],
            }
        )

    return {
        "team": team_name,
        "map": map_name,
        "side": side,
        "total_rounds": total_rounds,
        "operator_rounds": op_rounds,
        "operator_rate": round(op_rounds / total_rounds, 4),
        "odin_rounds": odin_rounds,
        "odin_rate": round(odin_rounds / total_rounds, 4),
        "holders": holders_list,
        "transfers": transfers,
        "depth_breakdown": depth_breakdown,
        "lane_breakdown": lane_breakdown,
        "window_kills": dict(window_kills),
        "window_kill_shares": window_kill_shares,
        "first_bloods": op_first_bloods,
        "first_blood_rate": round(op_first_bloods / max(1, op_rounds), 4),
        "op_kills": op_kills,
        "kills_per_op_round": round(op_kills / max(1, op_rounds), 3),
        "op_round_win_rate": round(op_round_wins / max(1, op_rounds), 4),
        "risk_zones": risk_zones,
    }
