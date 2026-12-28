"""Joint 5v5 defensive setup clustering for Holdfast.

Never isolates players into single-player heatmaps: every defensive round is
represented as a joint 5-player lane formation (Left-Mid-Right, e.g. '2-1-2',
'3-1-1', '1-3-1'), paired with Sentinel placeable utility anchor lane and
Operator anchor lane when present.
"""

from __future__ import annotations

from collections import Counter, defaultdict
from typing import Any

from holdfast.models import MapFrame, RoundRecord


def extract_round_setup(round_rec: RoundRecord, frame: MapFrame) -> dict[str, Any]:
    """Extract the full 5v5 defensive setup descriptor for one round."""
    lane_counts = {"Left": 0, "Mid": 0, "Right": 0}
    lane_positions: dict[str, list[tuple[float, float, str]]] = defaultdict(list)
    depths: list[float] = []
    op_lanes: list[str] = []

    for p in round_rec.defenders:
        lane = frame.classify_lane(p.x, p.y)
        _, fwd_n = frame.project_lat_fwd(p.x, p.y)
        nx, ny = frame.to_norm_xy(p.x, p.y)
        lane_counts[lane] += 1
        lane_positions[lane].append((nx, ny, p.agent))
        depths.append(fwd_n)
        if p.has_operator:
            op_lanes.append(lane)

    formation = f"{lane_counts['Left']}-{lane_counts['Mid']}-{lane_counts['Right']}"
    is_stack = max(lane_counts.values()) >= 3
    stack_lane = max(lane_counts, key=lane_counts.__getitem__) if is_stack else None

    # Placeable utility anchor lane in this round (defenders only)
    placeable_lanes = Counter(
        frame.classify_lane(c.x, c.y)
        for c in round_rec.ability_casts
        if c.side == "defender" and c.category == "placeable"
    )
    util_anchor = placeable_lanes.most_common(1)[0][0] if placeable_lanes else "None"
    op_anchor = op_lanes[0] if op_lanes else "None"

    joint_signature = f"{formation} | Util:{util_anchor} | Op:{op_anchor}"

    return {
        "formation": formation,
        "lane_counts": lane_counts,
        "is_stack": is_stack,
        "stack_lane": stack_lane,
        "mean_depth": round(sum(depths) / max(1, len(depths)), 4),
        "util_anchor": util_anchor,
        "op_anchor": op_anchor,
        "joint_signature": joint_signature,
        "defender_points": [
            {
                "agent": p.agent,
                "lane": frame.classify_lane(p.x, p.y),
                "nx": round(frame.to_norm_xy(p.x, p.y)[0], 4),
                "ny": round(frame.to_norm_xy(p.x, p.y)[1], 4),
                "has_operator": p.has_operator,
            }
            for p in round_rec.defenders
        ],
    }


def analyze_defensive_setups(
    rounds: list[RoundRecord],
    team_name: str,
    map_name: str,
    frame: MapFrame,
) -> dict[str, Any]:
    """Cluster joint 5v5 defensive setups for (team, map)."""
    def_rounds = [r for r in rounds if r.map_name == map_name and r.defender_team == team_name]
    total = len(def_rounds)
    if total == 0:
        return {
            "team": team_name,
            "map": map_name,
            "total_defense_rounds": 0,
            "stack_rate": 0.0,
            "mean_aggression_depth": 0.0,
            "formations": [],
            "joint_setups": [],
        }

    form_rounds: dict[str, list[tuple[RoundRecord, dict[str, Any]]]] = defaultdict(list)
    joint_rounds: dict[str, list[tuple[RoundRecord, dict[str, Any]]]] = defaultdict(list)
    stacks = 0
    all_depths: list[float] = []

    for r in def_rounds:
        desc = extract_round_setup(r, frame)
        form_rounds[desc["formation"]].append((r, desc))
        joint_rounds[desc["joint_signature"]].append((r, desc))
        if desc["is_stack"]:
            stacks += 1
        all_depths.append(desc["mean_depth"])

    def _summarize_group(
        label: str, items: list[tuple[RoundRecord, dict[str, Any]]]
    ) -> dict[str, Any]:
        wins = sum(1 for r, _ in items if r.winner_side == "defender")
        avg_depth = sum(d["mean_depth"] for _, d in items) / len(items)
        # Aggregate 5-player lane centroids for tactical table rendering
        lane_pts: dict[str, list[tuple[float, float]]] = defaultdict(list)
        agent_lanes: Counter[tuple[str, str]] = Counter()
        for _, d in items:
            for pt in d["defender_points"]:
                lane_pts[pt["lane"]].append((pt["nx"], pt["ny"]))
                if pt["agent"]:
                    agent_lanes[(pt["lane"], pt["agent"])] += 1

        centroids = {}
        for lane in ("Left", "Mid", "Right"):
            pts = lane_pts.get(lane, [])
            if pts:
                centroids[lane] = {
                    "nx": round(sum(p[0] for p in pts) / len(pts), 4),
                    "ny": round(sum(p[1] for p in pts) / len(pts), 4),
                    "avg_players": round(len(pts) / len(items), 2),
                }

        top_util = Counter(d["util_anchor"] for _, d in items).most_common(1)[0][0]
        top_op = Counter(d["op_anchor"] for _, d in items).most_common(1)[0][0]

        return {
            "label": label,
            "rounds": len(items),
            "total_rounds": total,
            "rate": round(len(items) / total, 4),
            "win_rate": round(wins / len(items), 4),
            "mean_depth": round(avg_depth, 4),
            "is_stack": items[0][1]["is_stack"],
            "primary_util_anchor": top_util,
            "primary_op_anchor": top_op,
            "lane_centroids": centroids,
            "evidence_samples": [
                {
                    "series_id": r.series_id,
                    "game_id": r.game_id,
                    "round_number": r.round_number,
                }
                for r, _ in items[:3]
            ],
        }

    formations = [
        _summarize_group(label, items)
        for label, items in sorted(form_rounds.items(), key=lambda kv: -len(kv[1]))[:5]
    ]
    joint_setups = [
        _summarize_group(label, items)
        for label, items in sorted(joint_rounds.items(), key=lambda kv: -len(kv[1]))[:5]
    ]

    return {
        "team": team_name,
        "map": map_name,
        "total_defense_rounds": total,
        "stack_rate": round(stacks / total, 4),
        "mean_aggression_depth": round(sum(all_depths) / total, 4),
        "formations": formations,
        "joint_setups": joint_setups,
    }
