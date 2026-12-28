"""Schema verification and strict GRID Data License compliance tests."""

from __future__ import annotations

import json
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[1]
AGG_PATH = REPO_ROOT / "docs" / "data" / "holdfast-aggregates.json"

FORBIDDEN_SUFFIXES = (".zst", ".jsonl", ".parquet", ".db", ".sqlite", ".sqlite3")
FORBIDDEN_NAMES = ("series.csv", "games.csv", "rosters.csv", "players.csv", "teams.csv")


def test_exported_aggregates_schema_and_cloud9_presence() -> None:
    assert AGG_PATH.exists(), "docs/data/holdfast-aggregates.json must be generated"
    data = json.loads(AGG_PATH.read_text(encoding="utf-8"))

    required_top = {
        "schema_version",
        "project",
        "generated_at_utc",
        "data_compliance",
        "inventory",
        "temporal_validation",
        "cloud9_self_scout",
        "top_rival_anti_strats",
        "teams",
        "map_geometries",
        "profiles",
    }
    assert required_top.issubset(data.keys())
    assert data["data_compliance"]["contains_raw_grid_events"] is False
    assert data["data_compliance"]["contains_riot_map_art"] is False

    inv = data["inventory"]
    assert inv["series_analyzed"] >= 100
    assert inv["rounds_analyzed"] >= 5000
    assert inv["placeable_casts_analyzed"] >= 10000

    team_names = {t["team"] for t in data["teams"]}
    assert "Cloud9" in team_names
    assert "Cloud9 GC" in team_names
    assert len(data["cloud9_self_scout"]) >= 1
    assert len(data["top_rival_anti_strats"]) >= 1


def test_temporal_validation_metrics_present_and_bounded() -> None:
    data = json.loads(AGG_PATH.read_text(encoding="utf-8"))
    tv = data["temporal_validation"]
    assert tv["folds_evaluated"] > 100
    for key in ("holdfast_hit_rate", "league_baseline_hit_rate"):
        assert 0.0 <= tv["setup_top2"][key] <= 1.0
        assert 0.0 <= tv["placeable_utility_top2"][key] <= 1.0


def test_map_geometries_are_normalized_and_riot_free() -> None:
    data = json.loads(AGG_PATH.read_text(encoding="utf-8"))
    geoms = data["map_geometries"]
    assert len(geoms) >= 8
    for g in geoms.values():
        assert len(g["hull"]) >= 3
        for x, y in g["hull"]:
            assert 0.0 <= x <= 1.0 and 0.0 <= y <= 1.0
        assert "no Riot art" in g["source_note"]


def test_repo_contains_zero_raw_grid_data_files() -> None:
    offenders: list[str] = []
    for path in REPO_ROOT.rglob("*"):
        if ".git" in path.parts or "__pycache__" in path.parts or ".pytest_cache" in path.parts:
            continue
        if path.is_file():
            if path.suffix.lower() in FORBIDDEN_SUFFIXES or path.name in FORBIDDEN_NAMES:
                offenders.append(str(path.relative_to(REPO_ROOT)))
    assert offenders == [], f"Raw GRID data files found inside repo: {offenders}"


def test_gitignore_blocks_grid_data_and_aggregates_have_no_raw_envelopes() -> None:
    gi = (REPO_ROOT / ".gitignore").read_text(encoding="utf-8")
    for pattern in ("*.zst", "*.jsonl", "*.parquet", "meta/", "series.csv"):
        assert pattern in gi

    raw_text = AGG_PATH.read_text(encoding="utf-8")
    for forbidden_key in (
        '"seriesState"',
        '"seriesStateDelta"',
        '"sequenceNumber"',
        '"correlationId"',
    ):
        assert forbidden_key not in raw_text
