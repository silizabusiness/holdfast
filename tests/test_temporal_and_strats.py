"""Unit tests for strict temporal holdout validation (zero future leakage) and anti-strats."""

from __future__ import annotations

from holdfast.counter_strats import build_all_counter_strats, generate_counter_strats
from holdfast.export_aggregates import _convex_hull_2d
from holdfast.ingest import build_map_frames
from holdfast.temporal_eval import run_temporal_validation
from tests.test_analytics import _synthetic_round


def _build_chronological_corpus() -> list:
    rounds = []
    # Series 1 (early): League teams play balanced 2-1-2, TeamA plays heavy 3-1-1 stack
    for i in range(1, 13):
        rounds.append(
            _synthetic_round(
                i,
                def_team="TeamA",
                def_xs=(1000, 1200, 1400, 5000, 9000),
                placeable_xy=(1200.0, 2200.0),
                has_op_idx=0,
                series_id="s1",
                scheduled_start="2025-05-01T18:00:00Z",
            )
        )
        rounds.append(
            _synthetic_round(
                i,
                def_team="LeagueB",
                def_xs=(1000, 1500, 5000, 8500, 9000),
                placeable_xy=(8500.0, 2200.0),
                has_op_idx=None,
                series_id="s1b",
                scheduled_start="2025-05-01T19:00:00Z",
            )
        )
    # Series 2 (later): TeamA repeats its 3-1-1 + placeable zone tell
    for i in range(1, 13):
        rounds.append(
            _synthetic_round(
                i,
                def_team="TeamA",
                def_xs=(1000, 1200, 1400, 5000, 9000),
                placeable_xy=(1200.0, 2200.0),
                has_op_idx=0,
                series_id="s2",
                scheduled_start="2025-05-10T18:00:00Z",
            )
        )
    return rounds


def test_temporal_validation_beats_baseline_on_repeatable_tell() -> None:
    rounds = _build_chronological_corpus()
    frames = build_map_frames(rounds)
    res = run_temporal_validation(rounds, frames, prior_strength=4.0)
    assert res["folds_evaluated"] == 1
    assert res["setup_top2"]["holdfast_hit_rate"] == 1.0
    assert res["setup_top2"]["holdfast_hit_rate"] >= res["setup_top2"]["league_baseline_hit_rate"]
    assert res["operator_prediction"]["brier_improvement"] > 0.0


def test_temporal_validation_has_zero_future_leakage() -> None:
    base_rounds = _build_chronological_corpus()
    frames = build_map_frames(base_rounds)
    res1 = run_temporal_validation(base_rounds, frames)
    fold1 = res1["folds"][0]

    # Append a radically different FUTURE Series 3 — Fold 1 (testing s2) must be 100% identical!
    future_rounds = list(base_rounds)
    for i in range(1, 13):
        future_rounds.append(
            _synthetic_round(
                i,
                def_team="TeamA",
                def_xs=(5000, 5100, 5200, 8800, 9000),
                series_id="s3",
                scheduled_start="2025-06-01T18:00:00Z",
            )
        )
    res2 = run_temporal_validation(future_rounds, frames)
    fold1_after = next(f for f in res2["folds"] if f["test_series_id"] == "s2")
    assert fold1 == fold1_after


def test_temporal_validation_excludes_same_timestamp_series() -> None:
    rounds = (
        [
            _synthetic_round(
                i, def_team="TeamA", series_id="s1", scheduled_start="2025-05-01T18:00:00Z"
            )
            for i in range(1, 10)
        ]
        + [
            _synthetic_round(
                i, def_team="TeamA", series_id="s2", scheduled_start="2025-05-01T18:00:00Z"
            )
            for i in range(1, 10)
        ]
        + [
            _synthetic_round(
                i, def_team="LeagueB", series_id="s3", scheduled_start="2025-04-20T18:00:00Z"
            )
            for i in range(1, 15)
        ]
    )
    frames = build_map_frames(rounds)
    res = run_temporal_validation(rounds, frames)
    # Because s1 and s2 share exact scheduled_start, s1 is NOT strictly earlier than s2
    assert res["folds_evaluated"] == 0


def test_counter_strats_self_scout_vs_anti_strat_and_evidence() -> None:
    lifts = [
        {
            "metric": "Setup 3-1-1",
            "category": "defensive_setup",
            "team_k": 15,
            "team_n": 20,
            "team_rate": 0.75,
            "league_rate": 0.20,
            "lift_pp": 55.0,
            "z_score": 4.9,
            "wilson_ci_95": [0.53, 0.89],
            "verdict": "confirmed_tell",
        },
        {
            "metric": "Defense Operator Possession",
            "category": "operator",
            "team_k": 10,
            "team_n": 20,
            "team_rate": 0.50,
            "league_rate": 0.20,
            "lift_pp": 30.0,
            "z_score": 2.9,
            "wilson_ci_95": [0.30, 0.70],
            "verdict": "confirmed_tell",
        },
    ]
    setups = {
        "formations": [
            {"label": "3-1-1", "evidence_samples": [{"series_id": "s1", "round_number": 4}]}
        ]
    }
    op = {
        "holders": [{"player": "OXY", "agent": "jett"}],
        "risk_zones": [
            {"zone": "Left-Front", "evidence_samples": [{"series_id": "s1", "round_number": 5}]}
        ],
        "window_kill_shares": {"0-20s": 0.75, "20-40s": 0.25, "40s+": 0.0},
    }
    util = {"placeable_summary": []}

    c9_cards = generate_counter_strats(
        "Cloud9", "lotus", setups, op, util, lifts, {"setup_holdfast_top2_rate": 0.52}
    )
    rival_cards = generate_counter_strats(
        "G2 Esports", "lotus", setups, op, util, lifts, {"setup_holdfast_top2_rate": 0.52}
    )

    assert len(c9_cards) == 2 and all(c["mode"] == "self_scout" for c in c9_cards)
    assert len(rival_cards) == 2 and all(c["mode"] == "anti_strat" for c in rival_cards)
    assert c9_cards[0]["evidence"]["validation_setup_top2_rate"] == 0.52
    assert len(c9_cards[0]["evidence"]["sample_rounds"]) >= 1

    # Also test build_all_counter_strats separation
    reports = [
        {
            "team": "Cloud9",
            "map": "lotus",
            "circuit": "VCT Americas",
            "setups": setups,
            "operator": op,
            "utility": util,
            "lifts": lifts,
        },
        {
            "team": "G2 Esports",
            "map": "lotus",
            "circuit": "VCT Americas",
            "setups": setups,
            "operator": op,
            "utility": util,
            "lifts": lifts,
        },
    ]
    c9_sc, rival_as = build_all_counter_strats(reports, {"folds": []})
    assert all(c["team"] == "Cloud9" for c in c9_sc)
    assert all(c["team"] == "G2 Esports" for c in rival_as)


def test_convex_hull_2d_returns_clean_polygon() -> None:
    pts = [(0.1, 0.1), (0.9, 0.1), (0.9, 0.9), (0.1, 0.9), (0.5, 0.5), (0.3, 0.4)]
    hull = _convex_hull_2d(pts)
    assert len(hull) == 4
    assert [0.5, 0.5] not in hull
