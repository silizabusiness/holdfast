"""CLI to build and export public aggregated JSON for Holdfast.

Usage:
    python -m holdfast.export_aggregates --data-dir /path/to/grid \
        --output docs/data/holdfast-aggregates.json

Strictly outputs ONLY aggregated statistical summaries and clean custom vector
map outlines (zero raw GRID events, zero Riot map art).
"""

from __future__ import annotations

import argparse
import json
from collections import Counter, defaultdict
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from holdfast.constants import CLOUD9_TEAMS, DEFAULT_TARGET_EVENTS
from holdfast.counter_strats import build_all_counter_strats
from holdfast.ingest import build_map_frames, ingest_dataset, resolve_data_dir
from holdfast.league_lift import compute_team_map_lifts
from holdfast.models import MapFrame, RoundRecord
from holdfast.operator_profile import analyze_operator_profile
from holdfast.setups import analyze_defensive_setups
from holdfast.temporal_eval import run_temporal_validation
from holdfast.utility import analyze_team_map_utility


def _convex_hull_2d(points: list[tuple[float, float]]) -> list[list[float]]:
    """Compute Andrew's monotone chain 2D convex hull in normalized [0, 1] space."""
    pts = sorted({(round(x, 3), round(y, 3)) for x, y in points})
    if len(pts) <= 2:
        return [[p[0], p[1]] for p in pts]

    def cross(o: tuple[float, float], a: tuple[float, float], b: tuple[float, float]) -> float:
        return (a[0] - o[0]) * (b[1] - o[1]) - (a[1] - o[1]) * (b[0] - o[0])

    lower: list[tuple[float, float]] = []
    for p in pts:
        while len(lower) >= 2 and cross(lower[-2], lower[-1], p) <= 0:
            lower.pop()
        lower.append(p)

    upper: list[tuple[float, float]] = []
    for p in reversed(pts):
        while len(upper) >= 2 and cross(upper[-2], upper[-1], p) <= 0:
            upper.pop()
        upper.append(p)

    hull = lower[:-1] + upper[:-1]
    return [[round(p[0], 4), round(p[1], 4)] for p in hull]


def build_clean_vector_map_geometry(
    rounds: list[RoundRecord],
    frames: dict[str, MapFrame],
) -> dict[str, dict[str, Any]]:
    """Build original custom vector map outlines (hull + lanes + zone anchors, zero Riot art)."""
    by_map: dict[str, list[RoundRecord]] = defaultdict(list)
    for r in rounds:
        by_map[r.map_name].append(r)

    geometries: dict[str, dict[str, Any]] = {}
    for map_name, m_rounds in sorted(by_map.items()):
        frame = frames[map_name]
        all_pts: list[tuple[float, float]] = []
        zone_pts: dict[str, list[tuple[float, float]]] = defaultdict(list)
        lane_pts: dict[str, list[tuple[float, float]]] = defaultdict(list)

        for r in m_rounds:
            for p in r.defenders:
                nx, ny = frame.to_norm_xy(p.x, p.y)
                all_pts.append((nx, ny))
                zone_pts[frame.zone_id(p.x, p.y)].append((nx, ny))
                lane_pts[frame.classify_lane(p.x, p.y)].append((nx, ny))
            for p in r.attackers:
                all_pts.append(frame.to_norm_xy(p.x, p.y))
            for c in r.ability_casts:
                all_pts.append(frame.to_norm_xy(c.x, c.y))

        def_spawn_n = frame.to_norm_xy(frame.def_cx, frame.def_cy)
        atk_spawn_n = frame.to_norm_xy(frame.atk_cx, frame.atk_cy)

        zones = {}
        for zname, pts in sorted(zone_pts.items()):
            zones[zname] = {
                "nx": round(sum(p[0] for p in pts) / len(pts), 4),
                "ny": round(sum(p[1] for p in pts) / len(pts), 4),
                "observations": len(pts),
            }

        lanes = {}
        for lname in ("Left", "Mid", "Right"):
            pts = lane_pts.get(lname, [])
            if pts:
                lanes[lname] = {
                    "nx": round(sum(p[0] for p in pts) / len(pts), 4),
                    "ny": round(sum(p[1] for p in pts) / len(pts), 4),
                    "hull": _convex_hull_2d(pts),
                }

        geometries[map_name] = {
            "map": map_name,
            "source_note": (
                "Original procedural vector silhouette derived solely from aggregated play bounds "
                "(no Riot art)."
            ),
            "rounds_observed": len(m_rounds),
            "hull": _convex_hull_2d(all_pts),
            "defender_centroid": [round(def_spawn_n[0], 4), round(def_spawn_n[1], 4)],
            "attacker_centroid": [round(atk_spawn_n[0], 4), round(atk_spawn_n[1], 4)],
            "forward_axis": [round(frame.fwd_ux, 4), round(frame.fwd_uy, 4)],
            "lateral_axis": [round(frame.lat_ux, 4), round(frame.lat_uy, 4)],
            "lanes": lanes,
            "zones": zones,
        }
    return geometries


def build_aggregates_payload(
    data_dir: Path,
    events: tuple[str, ...] | None = DEFAULT_TARGET_EVENTS,
    min_team_map_rounds: int = 12,
    max_workers: int | None = None,
) -> dict[str, Any]:
    """Run the full Holdfast analytical pipeline and return the public aggregates dict."""
    series_list, rounds = ingest_dataset(data_dir, events=events, max_workers=max_workers)
    frames = build_map_frames(rounds)

    # Group rounds by (circuit, map) for league-baseline computation
    by_circuit_map: dict[tuple[str, str], list[RoundRecord]] = defaultdict(list)
    by_team_map: dict[tuple[str, str, str], list[RoundRecord]] = defaultdict(list)
    patches_by_circuit: dict[str, set[str]] = defaultdict(set)
    games_seen: set[str] = set()
    ability_total = 0
    placeable_total = 0
    supplement_ok_total = 0
    op_rounds_total = 0

    for r in rounds:
        games_seen.add(r.game_id)
        by_circuit_map[(r.circuit, r.map_name)].append(r)
        by_team_map[(r.circuit, r.defender_team, r.map_name)].append(r)
        if r.patch:
            patches_by_circuit[r.circuit].add(r.patch)
        if any(p.has_operator for p in r.defenders):
            op_rounds_total += 1
        for c in r.ability_casts:
            ability_total += 1
            if c.category == "placeable":
                placeable_total += 1
            if c.supplement_quality == "ok":
                supplement_ok_total += 1

    # Run strict temporal holdout validation across all eligible (team, map) pairs
    temporal_eval = run_temporal_validation(rounds, frames)

    # Build team-map reports with unbiased league baseline (excluding target team)
    team_map_reports: list[dict[str, Any]] = []
    team_summary_counter: dict[tuple[str, str], Counter[str]] = defaultdict(Counter)

    for (circuit, team, map_name), t_def_rounds in sorted(by_team_map.items()):
        # Always include Cloud9 & Cloud9 GC even on smaller map samples; require min_team_map_rounds
        # for others
        if len(t_def_rounds) < min_team_map_rounds and team not in CLOUD9_TEAMS:
            continue
        frame = frames[map_name]
        cm_rounds = by_circuit_map[(circuit, map_name)]
        # League rounds strictly exclude target team on defense so lift is unbiased
        league_def_rounds = [r for r in cm_rounds if r.defender_team != team]
        if not league_def_rounds:
            continue

        # Build synthetic "__LEAGUE__" view for reusing the exact same analyzers
        t_setups = analyze_defensive_setups(cm_rounds, team, map_name, frame)
        l_setups = _analyze_league_setups(league_def_rounds, frame)

        t_op = analyze_operator_profile(cm_rounds, team, map_name, frame, side="defender")
        l_op = _analyze_league_operator(league_def_rounds, frame)

        t_util = analyze_team_map_utility(cm_rounds, team, map_name, frame, side="defender")
        l_util = _analyze_league_utility(league_def_rounds, frame)

        lifts = compute_team_map_lifts(t_setups, l_setups, t_op, l_op, t_util, l_util)

        patches = sorted({r.patch for r in t_def_rounds if r.patch})
        series_ids = sorted({r.series_id for r in t_def_rounds})
        agents = sorted({p.agent for r in t_def_rounds for p in r.defenders if p.agent})
        players = sorted(
            {p.player_name for r in t_def_rounds for p in r.defenders if p.player_name}
        )

        team_summary_counter[(circuit, team)][map_name] += len(t_def_rounds)

        team_map_reports.append(
            {
                "circuit": circuit,
                "team": team,
                "is_cloud9": team in CLOUD9_TEAMS,
                "map": map_name,
                "patches": patches,
                "series_count": len(series_ids),
                "defense_rounds": len(t_def_rounds),
                "league_baseline_rounds": len(league_def_rounds),
                "players": players,
                "agents": agents,
                "setups": t_setups,
                "operator": t_op,
                "utility": t_util,
                "lifts": lifts,
            }
        )

    c9_self_scout, top_rival_anti_strats = build_all_counter_strats(team_map_reports, temporal_eval)
    map_geometries = build_clean_vector_map_geometry(rounds, frames)

    teams_index = [
        {
            "circuit": circuit,
            "team": team,
            "is_cloud9": team in CLOUD9_TEAMS,
            "defense_rounds": sum(m_cnt.values()),
            "maps": sorted(m_cnt.keys()),
        }
        for (circuit, team), m_cnt in sorted(
            team_summary_counter.items(),
            key=lambda kv: (0 if kv[0][1] in CLOUD9_TEAMS else 1, kv[0][0], -sum(kv[1].values())),
        )
    ]

    # Compact temporal folds list (keep top 60 most informative folds + all Cloud9 folds)
    all_folds = temporal_eval["folds"]
    kept_folds = [f for f in all_folds if f["team"] in CLOUD9_TEAMS or f["test_rounds"] >= 10][:80]
    temporal_eval_public = {**temporal_eval, "folds": kept_folds}

    payload: dict[str, Any] = {
        "schema_version": "1.0.0",
        "project": "Holdfast",
        "generated_at_utc": datetime.now(UTC).strftime("%Y-%m-%dT%H:%M:%SZ"),
        "data_compliance": {
            "source": (
                "GRID Official Sky's The Limit 2026 Hackathon Dataset "
                "(read externally via GRID_DATA_DIR)"
            ),
            "contains_raw_grid_events": False,
            "contains_riot_map_art": False,
            "coordinate_disclosure": (
                "Ability coordinates represent caster position + unit aim direction (yaw) "
                "at cast time, not projectile landing point."
            ),
            "cloud9_coverage_note": (
                "Cloud9 VCT Americas series are from 2025 (Kickoff, Stage 1, Stage 2); "
                "Cloud9 GC series are 9 series from Game Changers NA Split 2 2026."
            ),
        },
        "inventory": {
            "events_included": sorted({s.event for s in series_list}),
            "circuits": sorted({s.circuit for s in series_list}),
            "series_analyzed": len(series_list),
            "games_analyzed": len(games_seen),
            "rounds_analyzed": len(rounds),
            "ability_casts_analyzed": ability_total,
            "placeable_casts_analyzed": placeable_total,
            "supplement_ok_casts": supplement_ok_total,
            "defense_operator_rounds": op_rounds_total,
            "teams_profiled": len(teams_index),
            "team_map_profiles": len(team_map_reports),
            "maps": sorted(map_geometries.keys()),
            "patches_by_circuit": {k: sorted(v) for k, v in sorted(patches_by_circuit.items())},
        },
        "temporal_validation": temporal_eval_public,
        "cloud9_self_scout": c9_self_scout,
        "top_rival_anti_strats": top_rival_anti_strats,
        "teams": teams_index,
        "map_geometries": map_geometries,
        "profiles": team_map_reports,
    }
    return payload


def _analyze_league_setups(
    league_rounds: list[RoundRecord],
    frame: MapFrame,
) -> dict[str, Any]:
    """Compute league-wide defensive setup baseline over already-filtered rounds."""
    # Temporarily tag defender_team as __LEAGUE__ via lightweight wrappers without mutating
    # originals
    from holdfast.setups import extract_round_setup

    total = len(league_rounds)
    if total == 0:
        return {"total_defense_rounds": 0, "stack_rate": 0.0, "formations": []}
    form_counts: Counter[str] = Counter()
    stacks = 0
    for r in league_rounds:
        d = extract_round_setup(r, frame)
        form_counts[d["formation"]] += 1
        if d["is_stack"]:
            stacks += 1
    return {
        "total_defense_rounds": total,
        "stack_rate": round(stacks / total, 4),
        "formations": [{"label": lbl, "rounds": cnt} for lbl, cnt in form_counts.most_common()],
    }


def _analyze_league_operator(
    league_rounds: list[RoundRecord],
    frame: MapFrame,
) -> dict[str, Any]:
    total = len(league_rounds)
    op_rounds = 0
    agg_count = 0
    for r in league_rounds:
        ops = [p for p in r.defenders if p.has_operator]
        if ops:
            op_rounds += 1
            for p in ops:
                if frame.classify_depth(p.x, p.y) == "aggressive":
                    agg_count += 1
    return {
        "total_rounds": total,
        "operator_rounds": op_rounds,
        "depth_breakdown": {"aggressive": {"count": agg_count}},
    }


def _analyze_league_utility(
    league_rounds: list[RoundRecord],
    frame: MapFrame,
) -> dict[str, Any]:
    zone_rounds: dict[str, set[tuple[str, str, int]]] = defaultdict(set)
    all_p_rounds: set[tuple[str, str, int]] = set()
    for r in league_rounds:
        rkey = (r.series_id, r.game_id, r.round_number)
        for c in r.ability_casts:
            if c.side == "defender" and c.category == "placeable":
                zone_rounds[frame.zone_id(c.x, c.y)].add(rkey)
                all_p_rounds.add(rkey)
    return {
        "placeable_rounds": len(all_p_rounds),
        "zone_counts": {z: {"rounds": len(s)} for z, s in zone_rounds.items()},
    }


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Export Holdfast public tactical aggregates JSON.")
    parser.add_argument(
        "--data-dir",
        type=str,
        default=None,
        help="Path to external GRID starter repo (or set GRID_DATA_DIR).",
    )
    parser.add_argument(
        "--output", type=str, default="docs/data/holdfast-aggregates.json", help="Output JSON path."
    )
    parser.add_argument(
        "--all-events",
        action="store_true",
        help="Process all VALORANT events in series.csv instead of default VCT Americas + GC NA.",
    )
    parser.add_argument(
        "--min-rounds",
        type=int,
        default=12,
        help="Minimum defense rounds per non-Cloud9 (team, map) profile.",
    )
    parser.add_argument("--workers", type=int, default=None, help="Parallel worker processes.")
    args = parser.parse_args(argv)

    data_dir = resolve_data_dir(args.data_dir)
    events = None if args.all_events else DEFAULT_TARGET_EVENTS
    payload = build_aggregates_payload(
        data_dir=data_dir,
        events=events,
        min_team_map_rounds=args.min_rounds,
        max_workers=args.workers,
    )

    out_path = Path(args.output)
    out_path.parent.mkdir(parents=True, exist_ok=True)
    out_path.write_text(json.dumps(payload, separators=(",", ":")), encoding="utf-8")
    inv = payload["inventory"]
    tv = payload["temporal_validation"]
    print(
        f"Exported {out_path} ({out_path.stat().st_size / 1024:.1f} KB) | "
        f"{inv['series_analyzed']} series, {inv['games_analyzed']} games, "
        f"{inv['rounds_analyzed']} rounds, "
        f"{inv['team_map_profiles']} team-map profiles | "
        f"Setup Top-2: {tv['setup_top2']['holdfast_hit_rate'] * 100:.1f}% vs "
        f"{tv['setup_top2']['league_baseline_hit_rate'] * 100:.1f}% league"
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
