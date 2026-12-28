"""Deterministic Anti-Strat & Cloud9 Self-Scout recommendation engine.

Every recommendation is backed by explicit sample counts (k/n), league-baseline
lift (lift_pp, z_score), temporal validation hit rate for that team/map when
available, and exact match/round evidence citations.
"""

from __future__ import annotations

from typing import Any

from holdfast.constants import CLOUD9_TEAMS


def _build_team_validation_lookup(
    temporal_eval: dict[str, Any],
) -> dict[tuple[str, str], dict[str, Any]]:
    """Aggregate out-of-sample fold hit rates per (team, map)."""
    grouped: dict[tuple[str, str], list[dict[str, Any]]] = {}
    for fold in temporal_eval.get("folds", []):
        key = (fold["team"], fold["map"])
        grouped.setdefault(key, []).append(fold)

    lookup: dict[tuple[str, str], dict[str, Any]] = {}
    for key, flist in grouped.items():
        tot_r = sum(f["test_rounds"] for f in flist)
        w_hf = sum(f["setup_hf_top2_rate"] * f["test_rounds"] for f in flist) / max(1, tot_r)
        w_lg = sum(f["setup_lg_top2_rate"] * f["test_rounds"] for f in flist) / max(1, tot_r)
        u_folds = [
            f
            for f in flist
            if f.get("util_casts_tested", 0) > 0 and f.get("util_hf_top2_rate") is not None
        ]
        tot_u = sum(f["util_casts_tested"] for f in u_folds)
        u_hf = (
            sum(f["util_hf_top2_rate"] * f["util_casts_tested"] for f in u_folds) / tot_u
            if tot_u > 0
            else None
        )
        lookup[key] = {
            "folds": len(flist),
            "test_rounds": tot_r,
            "setup_holdfast_top2_rate": round(w_hf, 4),
            "setup_league_top2_rate": round(w_lg, 4),
            "util_holdfast_top2_rate": round(u_hf, 4) if u_hf is not None else None,
        }
    return lookup


def generate_counter_strats(
    team_name: str,
    map_name: str,
    setups: dict[str, Any],
    operator_profile: dict[str, Any],
    utility_profile: dict[str, Any],
    lifts: list[dict[str, Any]],
    validation_summary: dict[str, Any] | None = None,
) -> list[dict[str, Any]]:
    """Generate evidence-backed Anti-Strats (for rivals) or Self-Scout advisories (for Cloud9)."""
    is_self_scout = team_name in CLOUD9_TEAMS
    mode = "self_scout" if is_self_scout else "anti_strat"
    val_rate = (validation_summary or {}).get("setup_holdfast_top2_rate")
    cards: list[dict[str, Any]] = []

    # Map evidence samples by metric category
    form_evidence = {
        f"Setup {f['label']}": f.get("evidence_samples", []) for f in setups.get("formations", [])
    }
    op_evidence = (
        operator_profile.get("risk_zones", [{}])[0].get("evidence_samples", [])
        if operator_profile.get("risk_zones")
        else []
    )

    for lift in lifts:
        if lift["verdict"] not in ("confirmed_tell", "emerging_tendency"):
            continue
        if lift["lift_pp"] <= 0:
            # Focus actionable cards on positive over-indexed habits
            continue

        metric = lift["metric"]
        cat = lift["category"]
        k, n = lift["team_k"], lift["team_n"]
        pct = round(lift["team_rate"] * 100.0, 1)
        lg_pct = round(lift["league_rate"] * 100.0, 1)
        delta = lift["lift_pp"]

        evidence: list[dict[str, Any]] = []

        if cat == "defensive_setup" and metric.startswith("Setup "):
            formation = metric.replace("Setup ", "")
            evidence = form_evidence.get(metric, [])
            parts = formation.split("-")
            weak_lane = "Mid"
            if len(parts) == 3 and all(p.isdigit() for p in parts):
                nums = [int(p) for p in parts]
                lane_names = ["Left", "Mid", "Right"]
                weak_lane = lane_names[nums.index(min(nums))]
                strong_lane = lane_names[nums.index(max(nums))]
            else:
                strong_lane = "primary lane"

            if is_self_scout:
                title = (
                    f"Self-Scout Exposure: Over-indexed on {formation} ({pct}% vs {lg_pct}% league)"
                )
                action = (
                    f"Opponents scouting {team_name} on {map_name.title()} will expect {formation} "
                    f"({k}/{n} defense rounds, +{delta:.1f} pp vs league). Mix a "
                    f"counter-rotation into "
                    f"{weak_lane} lane to punish default anti-strats targeting the "
                    f"{strong_lane}-heavy shell."
                )
            else:
                title = f"Exploit {formation} Defense Shell (+{delta:.1f} pp vs league)"
                action = (
                    f"{team_name} opens in {formation} on {k}/{n} defense rounds ({pct}% vs "
                    f"{lg_pct}% league). "
                    f"Default early pressure away from {strong_lane} and scale fast through the "
                    f"lightly defended "
                    f"{weak_lane} lane before their rotation arrives."
                )

        elif cat == "defensive_setup" and "Stack" in metric:
            evidence = (
                setups.get("formations", [{}])[0].get("evidence_samples", [])
                if setups.get("formations")
                else []
            )
            if is_self_scout:
                title = f"Self-Scout Exposure: Heavy Lane Stacking ({pct}% vs {lg_pct}% league)"
                action = (
                    f"{team_name} commits 3+ defenders to one lane in {k}/{n} rounds "
                    f"(+{delta:.1f} pp). "
                    f"Add early info-denial fakes so rivals cannot freely default-split the "
                    f"opposite site."
                )
            else:
                title = f"Punish High Defensive Stack Rate ({k}/{n} rounds)"
                action = (
                    f"{team_name} stacks 3+ defenders in one lane {pct}% of rounds "
                    f"(+{delta:.1f} pp vs league). "
                    f"Use early recon to identify the stacked lane in the first 15s and execute "
                    f"opposite-site split."
                )

        elif cat == "operator":
            evidence = op_evidence
            top_holder = (
                f"{operator_profile['holders'][0]['player']} "
                f"({operator_profile['holders'][0]['agent']})"
                if operator_profile.get("holders")
                else "primary sniper"
            )
            top_zone = (
                operator_profile["risk_zones"][0]["zone"]
                if operator_profile.get("risk_zones")
                else "primary sightline"
            )
            early_share = round(
                operator_profile.get("window_kill_shares", {}).get("0-20s", 0.0) * 100.0, 1
            )

            if is_self_scout:
                title = f"Self-Scout Exposure: Predictable Operator Rhythm ({top_holder})"
                action = (
                    f"{team_name} fields the Operator in {k}/{n} defense rounds ({pct}% vs "
                    f"{lg_pct}% league, "
                    f"primary anchor {top_zone}, {early_share}% of Op kills in 0-20s). Vary "
                    f"off-angles or "
                    f"swap Operator lane after first contact to avoid pre-planned "
                    f"flash/jump-peek clears."
                )
            else:
                title = f"Neutralize {top_holder} Operator Anchor at {top_zone}"
                action = (
                    f"{team_name} runs Operator at +{delta:.1f} pp above league ({k}/{n} "
                    f"rounds, {early_share}% "
                    f"of Op kills in 0-20s). Deny {top_zone} with jump-spot + smoke/flash "
                    f"utility in the first 20s "
                    f"and force retake fights where their Operator value drops."
                )

        elif cat == "placeable_utility":
            zone_name = metric.replace("Placeable Utility in ", "")
            # Find matching ability profile evidence
            for prof in utility_profile.get("placeable_summary", []):
                for cl in prof.get("clusters", []):
                    if cl["zone"] == zone_name:
                        evidence = cl.get("evidence_samples", [])
                        break
                if evidence:
                    break
            if is_self_scout:
                title = f"Self-Scout Exposure: Repeated Placeable Utility in {zone_name}"
                action = (
                    f"{team_name} anchors Sentinel placeables in {zone_name} in {k}/{n} "
                    f"placeable rounds "
                    f"({pct}% vs {lg_pct}% league). Rotate trapwire/alarmbot placement to avoid "
                    f"pre-round spam clears."
                )
            else:
                title = f"Pre-Clear Sentinel Placeables in {zone_name} (+{delta:.1f} pp)"
                action = (
                    f"{team_name} repeatedly places Sentinel utility from {zone_name} ({k}/{n} "
                    f"rounds, "
                    f"{pct}% vs {lg_pct}% league). Budget one shock/nade/recon piece for "
                    f"{zone_name} "
                    f"before committing to the execute."
                )
        else:
            continue

        cards.append(
            {
                "mode": mode,
                "verdict": lift["verdict"],
                "category": cat,
                "title": title,
                "action": action,
                "evidence": {
                "metric": metric,
                "k": k,
                "n": n,
                "team_rate": lift["team_rate"],
                "league_rate": lift["league_rate"],
                "lift_pp": delta,
                "z_score": lift["z_score"],
                "wilson_ci_95": lift["wilson_ci_95"],
                "validation_setup_top2_rate": val_rate,
                "sample_rounds": evidence[:4],
                },
            }
        )

    cards.sort(
        key=lambda c: (
            0 if c["verdict"] == "confirmed_tell" else 1,
            -c["evidence"]["lift_pp"],
            -c["evidence"]["n"],
        )
    )
    return cards[:6]


def build_all_counter_strats(
    team_map_reports: list[dict[str, Any]],
    temporal_eval: dict[str, Any],
) -> tuple[list[dict[str, Any]], list[dict[str, Any]]]:
    """Attach anti-strats and Cloud9 self-scout advisories to all team-map reports."""
    val_lookup = _build_team_validation_lookup(temporal_eval)
    c9_self_scout: list[dict[str, Any]] = []
    top_rival_anti_strats: list[dict[str, Any]] = []

    for rep in team_map_reports:
        team = rep["team"]
        map_name = rep["map"]
        val_info = val_lookup.get((team, map_name))
        rep["temporal_validation"] = val_info
        cards = generate_counter_strats(
            team_name=team,
            map_name=map_name,
            setups=rep["setups"],
            operator_profile=rep["operator"],
            utility_profile=rep["utility"],
            lifts=rep["lifts"],
            validation_summary=val_info,
        )
        rep["recommendations"] = cards
        for card in cards:
            enriched = {"team": team, "map": map_name, "circuit": rep["circuit"], **card}
            if team in CLOUD9_TEAMS:
                c9_self_scout.append(enriched)
            elif card["verdict"] == "confirmed_tell":
                top_rival_anti_strats.append(enriched)

    c9_self_scout.sort(key=lambda c: (-c["evidence"]["lift_pp"], -c["evidence"]["n"]))
    top_rival_anti_strats.sort(key=lambda c: (-c["evidence"]["lift_pp"], -c["evidence"]["n"]))
    return c9_self_scout[:20], top_rival_anti_strats[:24]
