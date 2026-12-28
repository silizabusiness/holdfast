"""Unit tests for MapFrame, Utility, Operator Profiler, 5v5 Setups, and League Lift."""

from __future__ import annotations

from holdfast.constants import (
    classify_ability,
    classify_circuit,
    classify_time_bucket,
    normalize_team_name,
)
from holdfast.ingest import build_map_frames
from holdfast.league_lift import (
    compute_habit_lift,
    compute_team_map_lifts,
    two_proportion_z,
    wilson_interval,
)
from holdfast.models import AbilityCast, KillRecord, PlayerSnapshot, RoundRecord
from holdfast.operator_profile import analyze_operator_profile
from holdfast.setups import analyze_defensive_setups, extract_round_setup
from holdfast.utility import analyze_team_map_utility, cluster_caster_points


def _synthetic_round(
    rnum: int,
    def_team: str = "Cloud9",
    def_xs: tuple[float, ...] = (1000, 1500, 5000, 8500, 9000),
    def_ys: tuple[float, ...] = (2000, 2200, 2500, 2000, 2100),
    has_op_idx: int | None = 0,
    op_kill_sec: float | None = 12.0,
    winner_side: str = "defender",
    series_id: str = "s1",
    scheduled_start: str = "2025-05-01T18:00:00Z",
    placeable_xy: tuple[float, float] = (1400.0, 2400.0),
) -> RoundRecord:
    agents = ["jett", "cypher", "omen", "viper", "sova"]
    defenders = [
        PlayerSnapshot(
            player_id=f"d{i}",
            player_name=f"P{i}",
            team_id="t1",
            team_name=def_team,
            side="defender",
            agent=agents[i],
            x=def_xs[i],
            y=def_ys[i],
            has_operator=(has_op_idx == i),
            has_odin=False,
            loadout_value=4700 if has_op_idx == i else 3900,
        )
        for i in range(5)
    ]
    attackers = [
        PlayerSnapshot(
            player_id=f"a{i}",
            player_name=f"A{i}",
            team_id="t2",
            team_name="Rival",
            side="attacker",
            agent=agents[i],
            x=4000.0 + i * 500.0,
            y=8500.0,
            has_operator=False,
            has_odin=False,
            loadout_value=3900,
        )
        for i in range(5)
    ]
    casts = [
        AbilityCast(
            event_id=f"ev-{series_id}-{rnum}",
            series_id=series_id,
            game_id=f"g-{series_id}",
            round_number=rnum,
            occurred_at=scheduled_start,
            elapsed_sec=8.0,
            player_id="d1",
            player_name="P1",
            team_id="t1",
            team_name=def_team,
            side="defender",
            agent="cypher",
            ability="trapwire",
            category="placeable",
            x=placeable_xy[0],
            y=placeable_xy[1],
            z=100.0,
            view_x=0.0,
            view_y=1.0,
            view_z=0.0,
            yaw_deg=90.0,
            supplement_quality="ok",
        )
    ]
    kills: list[KillRecord] = []
    if has_op_idx is not None and op_kill_sec is not None:
        kills.append(
            KillRecord(
                occurred_at=scheduled_start,
                elapsed_sec=op_kill_sec,
                killer_id=f"d{has_op_idx}",
                killer_name=f"P{has_op_idx}",
                killer_team=def_team,
                killer_side="defender",
                killer_agent=agents[has_op_idx],
                killer_x=def_xs[has_op_idx],
                killer_y=def_ys[has_op_idx],
                victim_id="a0",
                victim_team="Rival",
                victim_x=4000.0,
                victim_y=7000.0,
                weapon="operator",
                first_kill=True,
                killer_had_operator=True,
                killer_had_odin=False,
            )
        )
    return RoundRecord(
        series_id=series_id,
        game_id=f"g-{series_id}",
        event="VCT Americas - Stage 2 2025",
        circuit="VCT Americas",
        scheduled_start=scheduled_start,
        map_name="lotus",
        patch="11.00",
        round_number=rnum,
        freeze_end_at=scheduled_start,
        defender_team_id="t1",
        defender_team=def_team,
        attacker_team_id="t2",
        attacker_team="Rival",
        winner_side=winner_side,
        bounds_min_x=0.0,
        bounds_min_y=0.0,
        bounds_max_x=10000.0,
        bounds_max_y=10000.0,
        defenders=defenders,
        attackers=attackers,
        ability_casts=casts,
        kills=kills,
    )


def test_constants_taxonomy_and_helpers() -> None:
    assert classify_ability("trapwire") == "placeable"
    assert classify_ability("alarmbot") == "placeable"
    assert classify_ability("recon-bolt") == "recon"
    assert classify_ability("dark-cover") == "smoke"
    assert classify_ability("snake-bite") == "stall"
    assert classify_ability("paranoia") == "flash"
    assert classify_ability("unknown-skill") == "other"
    assert classify_time_bucket(-2.0) == "pre-round"
    assert classify_time_bucket(15.0) == "0-20s"
    assert classify_time_bucket(30.0) == "20-40s"
    assert classify_time_bucket(55.0) == "40s+"
    assert classify_circuit("Game Changers NA - Split 2 2026") == "Game Changers NA"
    assert classify_circuit("VCT Americas - Stage 1 2025") == "VCT Americas"
    assert normalize_team_name("Evil Geniuses (1)") == "Evil Geniuses"
    assert normalize_team_name("Cloud9 GC") == "Cloud9 GC"


def test_map_frame_lanes_and_depths() -> None:
    rounds = [_synthetic_round(i, def_ys=(1500, 2000, 3000, 4500, 5000)) for i in range(1, 6)]
    frame = build_map_frames(rounds)["lotus"]
    assert frame.fwd_uy > 0.9  # defense (y~3000) toward attack (y~8500)
    assert frame.classify_lane(1000.0, 2000.0) != frame.classify_lane(9000.0, 2000.0)
    assert frame.classify_depth(5000.0, 5000.0) == "aggressive"
    assert frame.classify_depth(5000.0, 1500.0) == "passive_deep"
    assert "-" in frame.zone_id(5000.0, 2500.0)


def test_utility_clustering_is_deterministic_and_discloses_caster_coords() -> None:
    rounds = [_synthetic_round(i, placeable_xy=(1400.0 + i * 5.0, 2400.0)) for i in range(1, 9)]
    frame = build_map_frames(rounds)["lotus"]
    casts = [c for r in rounds for c in r.ability_casts]
    c1 = cluster_caster_points(casts, frame)
    c2 = cluster_caster_points(list(reversed(casts)), frame)
    assert c1 == c2
    assert len(c1) == 1
    assert c1[0]["coordinate_kind"] == "caster_position"
    assert c1[0]["mean_yaw_deg"] == 90.0
    assert c1[0]["casts"] == 8

    prof = analyze_team_map_utility(rounds, "Cloud9", "lotus", frame)
    assert prof["placeable_rounds"] == 8
    assert prof["placeable_summary"][0]["ability"] == "trapwire"


def test_operator_profiler_windows_and_impact() -> None:
    rounds = [
        _synthetic_round(1, has_op_idx=0, op_kill_sec=10.0, winner_side="defender"),
        _synthetic_round(2, has_op_idx=0, op_kill_sec=15.0, winner_side="defender"),
        _synthetic_round(3, has_op_idx=0, op_kill_sec=32.0, winner_side="attacker"),
        _synthetic_round(4, has_op_idx=None, op_kill_sec=None, winner_side="attacker"),
    ]
    frame = build_map_frames(rounds)["lotus"]
    op = analyze_operator_profile(rounds, "Cloud9", "lotus", frame)
    assert op["operator_rounds"] == 3
    assert op["operator_rate"] == 0.75
    assert op["window_kills"]["0-20s"] == 2
    assert op["window_kills"]["20-40s"] == 1
    assert op["window_kills"]["40s+"] == 0
    assert op["first_bloods"] == 3
    assert op["op_round_win_rate"] == round(2 / 3, 4)
    assert op["holders"][0]["player"] == "P0"


def test_5v5_setup_clustering_detects_formation_and_stacks() -> None:
    # 3 defenders on one side, 1 mid, 1 opposite -> stack!
    rounds = [_synthetic_round(i, def_xs=(1000, 1200, 1400, 5000, 9000)) for i in range(1, 11)]
    frame = build_map_frames(rounds)["lotus"]
    one = extract_round_setup(rounds[0], frame)
    assert one["is_stack"] is True
    assert sum(one["lane_counts"].values()) == 5
    assert "| Util:" in one["joint_signature"] and "| Op:" in one["joint_signature"]

    summary = analyze_defensive_setups(rounds, "Cloud9", "lotus", frame)
    assert summary["total_defense_rounds"] == 10
    assert summary["stack_rate"] == 1.0
    assert len(summary["formations"]) == 1
    assert summary["formations"][0]["rounds"] == 10
    assert len(summary["formations"][0]["lane_centroids"]) == 3


def test_wilson_interval_and_two_proportion_z() -> None:
    assert wilson_interval(0, 0) == (0.0, 0.0)
    lo, hi = wilson_interval(50, 100)
    assert 0.39 < lo < 0.42 and 0.58 < hi < 0.61
    z_pos = two_proportion_z(80, 100, 40, 100)
    z_neg = two_proportion_z(40, 100, 80, 100)
    assert z_pos > 5.0
    assert z_pos == -z_neg


def test_league_lift_verdict_classification() -> None:
    tell = compute_habit_lift("Setup 3-1-1", "defensive_setup", 16, 20, 40, 200)
    assert tell["verdict"] == "confirmed_tell"
    assert tell["lift_pp"] == 60.0

    default = compute_habit_lift("Setup 2-1-2", "defensive_setup", 10, 20, 102, 200)
    assert default["verdict"] == "map_default"

    low = compute_habit_lift("Setup 4-0-1", "defensive_setup", 3, 4, 5, 200)
    assert low["verdict"] == "low_sample"


def test_compute_team_map_lifts_end_to_end() -> None:
    t_setup = {
        "total_defense_rounds": 20,
        "stack_rate": 0.75,
        "formations": [{"label": "3-1-1", "rounds": 15}],
    }
    l_setup = {
        "total_defense_rounds": 200,
        "stack_rate": 0.25,
        "formations": [{"label": "3-1-1", "rounds": 40}],
    }
    t_op = {
        "total_rounds": 20,
        "operator_rounds": 12,
        "depth_breakdown": {"aggressive": {"count": 9}},
    }
    l_op = {
        "total_rounds": 200,
        "operator_rounds": 40,
        "depth_breakdown": {"aggressive": {"count": 10}},
    }
    t_util = {"placeable_rounds": 18, "zone_counts": {"Left-Anchor": {"rounds": 14}}}
    l_util = {"placeable_rounds": 180, "zone_counts": {"Left-Anchor": {"rounds": 36}}}
    lifts = compute_team_map_lifts(t_setup, l_setup, t_op, l_op, t_util, l_util)
    assert any(
        item["verdict"] == "confirmed_tell" and item["category"] == "defensive_setup"
        for item in lifts
    )
    assert any(
        item["verdict"] == "confirmed_tell" and item["category"] == "operator" for item in lifts
    )
    assert any(
        item["verdict"] == "confirmed_tell" and item["category"] == "placeable_utility"
        for item in lifts
    )


def test_empty_team_queries_return_safe_zero_structures() -> None:
    rounds = [_synthetic_round(1)]
    frame = build_map_frames(rounds)["lotus"]
    assert analyze_team_map_utility(rounds, "NonExistent", "lotus", frame)["total_rounds"] == 0
    assert analyze_operator_profile(rounds, "NonExistent", "lotus", frame)["total_rounds"] == 0
    assert (
        analyze_defensive_setups(rounds, "NonExistent", "lotus", frame)["total_defense_rounds"] == 0
    )


def test_utility_clustering_separates_two_distinct_anchor_zones() -> None:
    left_rounds = [_synthetic_round(i, placeable_xy=(1200.0, 2200.0)) for i in range(1, 6)]
    right_rounds = [_synthetic_round(i, placeable_xy=(8800.0, 2200.0)) for i in range(6, 10)]
    rounds = left_rounds + right_rounds
    frame = build_map_frames(rounds)["lotus"]
    casts = [c for r in rounds for c in r.ability_casts]
    clusters = cluster_caster_points(casts, frame)
    assert len(clusters) == 2
    assert clusters[0]["casts"] == 5
    assert clusters[1]["casts"] == 4
    assert clusters[0]["lane"] != clusters[1]["lane"]


def test_operator_profiler_zero_operator_rounds_and_odin_tracking() -> None:
    r1 = _synthetic_round(1, has_op_idx=None, op_kill_sec=None)
    r1.defenders[1].has_odin = True
    r2 = _synthetic_round(2, has_op_idx=None, op_kill_sec=None)
    frame = build_map_frames([r1, r2])["lotus"]
    op = analyze_operator_profile([r1, r2], "Cloud9", "lotus", frame)
    assert op["operator_rounds"] == 0
    assert op["operator_rate"] == 0.0
    assert op["odin_rounds"] == 1
    assert op["odin_rate"] == 0.5


def test_league_lift_handles_negative_tell_and_emerging_tendency() -> None:
    neg = compute_habit_lift("Setup 2-1-2", "defensive_setup", 2, 20, 120, 200)
    assert neg["verdict"] == "confirmed_tell"
    assert neg["lift_pp"] == -50.0
    assert neg["z_score"] < -4.0

    emg = compute_habit_lift("Setup 1-3-1", "defensive_setup", 2, 6, 30, 200)
    assert emg["verdict"] == "emerging_tendency"


def test_counter_strats_ignores_map_defaults_and_low_samples() -> None:
    from holdfast.counter_strats import generate_counter_strats

    lifts = [
        {
            "metric": "Setup 2-1-2",
            "category": "defensive_setup",
            "team_k": 10,
            "team_n": 20,
            "team_rate": 0.5,
            "league_rate": 0.49,
            "lift_pp": 1.0,
            "z_score": 0.1,
            "wilson_ci_95": [0.3, 0.7],
            "verdict": "map_default",
        },
        {
            "metric": "Setup 4-0-1",
            "category": "defensive_setup",
            "team_k": 3,
            "team_n": 3,
            "team_rate": 1.0,
            "league_rate": 0.05,
            "lift_pp": 95.0,
            "z_score": 6.0,
            "wilson_ci_95": [0.44, 1.0],
            "verdict": "low_sample",
        },
    ]
    cards = generate_counter_strats("G2 Esports", "lotus", {}, {}, {}, lifts)
    assert cards == []
