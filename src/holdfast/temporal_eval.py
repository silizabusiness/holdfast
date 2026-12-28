"""Strict Temporal Holdout Validation (Next-Match Walk-Forward Backtest).

Evaluates whether Holdfast's scouting profiles learned strictly from PRIOR
series predict the target team's NEXT match on the same map better than a
naive League-Baseline prior (also learned strictly from prior matches).

Zero future leakage invariant:
For every test series S with timestamp T, both the team training set and the
league baseline training set contain ONLY rounds from series with
scheduled_start < T and series_id != S.
"""

from __future__ import annotations

from collections import Counter, defaultdict
from typing import Any

from holdfast.models import MapFrame, RoundRecord
from holdfast.setups import extract_round_setup


def _shrunk_distribution(
    team_counts: Counter[str],
    league_counts: Counter[str],
    prior_strength: float = 8.0,
) -> dict[str, float]:
    """Empirical-Bayes shrinkage of team distribution toward league prior."""
    team_total = sum(team_counts.values())
    league_total = sum(league_counts.values())
    keys = set(team_counts) | set(league_counts)
    if not keys:
        return {}
    if league_total == 0:
        return {k: team_counts[k] / max(1, team_total) for k in keys}

    probs: dict[str, float] = {}
    denom = team_total + prior_strength
    for k in keys:
        lg_p = league_counts[k] / league_total
        probs[k] = (team_counts[k] + prior_strength * lg_p) / denom
    return probs


def _top_k_labels(dist: dict[str, float], k: int) -> set[str]:
    if not dist:
        return set()
    ordered = sorted(dist.items(), key=lambda kv: (-kv[1], kv[0]))
    return {lbl for lbl, _ in ordered[:k]}


def run_temporal_validation(
    rounds: list[RoundRecord],
    frames: dict[str, MapFrame],
    prior_strength: float = 8.0,
) -> dict[str, Any]:
    """Run strict walk-forward next-match validation across all (team, map) pairs."""
    # Precompute round-level targets once for speed
    round_features: list[tuple[RoundRecord, str, list[str], bool, str | None]] = []
    for r in rounds:
        frame = frames.get(r.map_name)
        if frame is None:
            continue
        setup = extract_round_setup(r, frame)
        formation = setup["formation"]
        placeable_zones = [
            frame.zone_id(c.x, c.y)
            for c in r.ability_casts
            if c.side == "defender" and c.category == "placeable"
        ]
        op_players = [p for p in r.defenders if p.has_operator]
        has_op = bool(op_players)
        op_lane = frame.classify_lane(op_players[0].x, op_players[0].y) if op_players else None
        round_features.append((r, formation, placeable_zones, has_op, op_lane))

    # Index by (circuit, map) for strictly-prior league baselines
    by_circuit_map: dict[
        tuple[str, str], list[tuple[RoundRecord, str, list[str], bool, str | None]]
    ] = defaultdict(list)
    by_team_map: dict[
        tuple[str, str, str], dict[str, list[tuple[RoundRecord, str, list[str], bool, str | None]]]
    ] = defaultdict(lambda: defaultdict(list))

    for item in round_features:
        r = item[0]
        by_circuit_map[(r.circuit, r.map_name)].append(item)
        by_team_map[(r.circuit, r.defender_team, r.map_name)][r.series_id].append(item)

    # Aggregate evaluation counters
    setup_n = 0
    setup_hf_top2 = 0
    setup_lg_top2 = 0
    setup_hf_brier = 0.0
    setup_lg_brier = 0.0

    util_n = 0
    util_hf_top2 = 0
    util_lg_top2 = 0

    op_rate_n = 0
    op_hf_brier = 0.0
    op_lg_brier = 0.0
    op_lane_n = 0
    op_hf_lane_hit = 0
    op_lg_lane_hit = 0

    folds: list[dict[str, Any]] = []

    for (circuit, team, map_name), series_dict in sorted(by_team_map.items()):
        # Order distinct series strictly chronologically
        ordered_sids = sorted(
            series_dict.keys(),
            key=lambda sid: (series_dict[sid][0][0].scheduled_start, sid),
        )
        if len(ordered_sids) < 2:
            continue

        cm_items = by_circuit_map[(circuit, map_name)]

        for idx in range(1, len(ordered_sids)):
            test_sid = ordered_sids[idx]
            test_items = series_dict[test_sid]
            test_start = test_items[0][0].scheduled_start

            # Strictly prior team rounds (scheduled_start < test_start and series_id != test_sid)
            train_team = [
                it
                for prev_sid in ordered_sids[:idx]
                for it in series_dict[prev_sid]
                if it[0].scheduled_start < test_start and it[0].series_id != test_sid
            ]
            if len(train_team) < 6:
                continue

            # Strictly prior league rounds excluding this team
            train_league = [
                it
                for it in cm_items
                if it[0].scheduled_start < test_start
                and it[0].series_id != test_sid
                and it[0].defender_team != team
            ]
            if len(train_league) < 10:
                continue

            # 1. Setup distributions
            t_forms = Counter(it[1] for it in train_team)
            l_forms = Counter(it[1] for it in train_league)
            hf_form_dist = _shrunk_distribution(t_forms, l_forms, prior_strength=prior_strength)
            lg_form_dist = _shrunk_distribution(Counter(), l_forms, prior_strength=1.0)
            hf_top2 = _top_k_labels(hf_form_dist, 2)
            lg_top2 = _top_k_labels(lg_form_dist, 2)

            # 2. Placeable utility zone distributions
            t_uz = Counter(z for it in train_team for z in it[2])
            l_uz = Counter(z for it in train_league for z in it[2])
            hf_uz_dist = _shrunk_distribution(t_uz, l_uz, prior_strength=prior_strength)
            lg_uz_dist = _shrunk_distribution(Counter(), l_uz, prior_strength=1.0)
            hf_uz_top2 = _top_k_labels(hf_uz_dist, 2)
            lg_uz_top2 = _top_k_labels(lg_uz_dist, 2)

            # 3. Operator possession probability + lane distribution
            l_op_rate = sum(1 for it in train_league if it[3]) / len(train_league)
            t_op_k = sum(1 for it in train_team if it[3])
            hf_op_rate = (t_op_k + prior_strength * l_op_rate) / (len(train_team) + prior_strength)

            t_op_lanes = Counter(it[4] for it in train_team if it[4] is not None)
            l_op_lanes = Counter(it[4] for it in train_league if it[4] is not None)
            hf_opl_dist = _shrunk_distribution(
                t_op_lanes, l_op_lanes, prior_strength=prior_strength
            )
            lg_opl_dist = _shrunk_distribution(Counter(), l_op_lanes, prior_strength=1.0)
            hf_opl_top1 = _top_k_labels(hf_opl_dist, 1)
            lg_opl_top1 = _top_k_labels(lg_opl_dist, 1)

            fold_s_hf = 0
            fold_s_lg = 0
            fold_u_n = 0
            fold_u_hf = 0
            fold_u_lg = 0

            for _, actual_form, actual_uz, actual_op, actual_op_lane in test_items:
                setup_n += 1
                if actual_form in hf_top2:
                    setup_hf_top2 += 1
                    fold_s_hf += 1
                if actual_form in lg_top2:
                    setup_lg_top2 += 1
                    fold_s_lg += 1

                p_hf = hf_form_dist.get(actual_form, 0.0)
                p_lg = lg_form_dist.get(actual_form, 0.0)
                setup_hf_brier += (1.0 - p_hf) ** 2
                setup_lg_brier += (1.0 - p_lg) ** 2

                for z in actual_uz:
                    util_n += 1
                    fold_u_n += 1
                    if z in hf_uz_top2:
                        util_hf_top2 += 1
                        fold_u_hf += 1
                    if z in lg_uz_top2:
                        util_lg_top2 += 1
                        fold_u_lg += 1

                op_rate_n += 1
                y_op = 1.0 if actual_op else 0.0
                op_hf_brier += (y_op - hf_op_rate) ** 2
                op_lg_brier += (y_op - l_op_rate) ** 2

                if actual_op_lane is not None and hf_opl_top1 and lg_opl_top1:
                    op_lane_n += 1
                    if actual_op_lane in hf_opl_top1:
                        op_hf_lane_hit += 1
                    if actual_op_lane in lg_opl_top1:
                        op_lg_lane_hit += 1

            folds.append(
                {
                    "circuit": circuit,
                    "team": team,
                    "map": map_name,
                    "test_series_id": test_sid,
                    "test_date": test_start,
                    "train_rounds": len(train_team),
                    "test_rounds": len(test_items),
                    "setup_hf_top2_rate": round(fold_s_hf / len(test_items), 4),
                    "setup_lg_top2_rate": round(fold_s_lg / len(test_items), 4),
                    "util_casts_tested": fold_u_n,
                    "util_hf_top2_rate": round(fold_u_hf / fold_u_n, 4) if fold_u_n else None,
                    "util_lg_top2_rate": round(fold_u_lg / fold_u_n, 4) if fold_u_n else None,
                }
            )

    summary = {
        "protocol": (
            "Strict chronological walk-forward holdout "
            "(train strictly earlier series -> test next series, zero future leakage)"
        ),
        "folds_evaluated": len(folds),
        "setup_top2": {
            "rounds_evaluated": setup_n,
            "holdfast_hit_rate": round(setup_hf_top2 / max(1, setup_n), 4),
            "league_baseline_hit_rate": round(setup_lg_top2 / max(1, setup_n), 4),
            "delta_pp": round(((setup_hf_top2 - setup_lg_top2) / max(1, setup_n)) * 100.0, 2),
            "holdfast_brier": round(setup_hf_brier / max(1, setup_n), 4),
            "league_baseline_brier": round(setup_lg_brier / max(1, setup_n), 4),
        },
        "placeable_utility_top2": {
            "casts_evaluated": util_n,
            "holdfast_hit_rate": round(util_hf_top2 / max(1, util_n), 4),
            "league_baseline_hit_rate": round(util_lg_top2 / max(1, util_n), 4),
            "delta_pp": round(((util_hf_top2 - util_lg_top2) / max(1, util_n)) * 100.0, 2),
        },
        "operator_prediction": {
            "rounds_evaluated": op_rate_n,
            "holdfast_brier": round(op_hf_brier / max(1, op_rate_n), 4),
            "league_baseline_brier": round(op_lg_brier / max(1, op_rate_n), 4),
            "brier_improvement": round((op_lg_brier - op_hf_brier) / max(1, op_rate_n), 4),
            "lane_rounds_evaluated": op_lane_n,
            "holdfast_lane_top1_rate": round(op_hf_lane_hit / max(1, op_lane_n), 4),
            "league_baseline_lane_top1_rate": round(op_lg_lane_hit / max(1, op_lane_n), 4),
            "lane_delta_pp": round(
                ((op_hf_lane_hit - op_lg_lane_hit) / max(1, op_lane_n)) * 100.0, 2
            ),
        },
        "folds": folds,
    }
    return summary
