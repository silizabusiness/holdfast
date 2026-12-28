"""Unit tests for deterministic GRID VALORANT ingestion & edge cases."""

from __future__ import annotations

from pathlib import Path

import pytest

from holdfast.ingest import parse_series_envelopes, resolve_data_dir
from holdfast.models import GameMeta, SeriesMeta


def _make_series_meta(sid: str = "9999") -> SeriesMeta:
    return SeriesMeta(
        series_id=sid,
        event="VCT Americas - Stage 2 2025",
        stage="Playoffs",
        scheduled_start="2025-08-01T20:00:00Z",
        teams_label="Cloud9 vs G2 Esports",
        feed_path=f"val/events_{sid}_grid.jsonl.zst",
        supplement_path="",
        circuit="VCT Americas",
    )


def _make_valid_game(sid: str = "9999", gid: str = "g1", session: int = 1) -> GameMeta:
    return GameMeta(
        series_id=sid,
        game_id=gid,
        game_number=1,
        map_name="lotus",
        patch="11.00",
        started_at="2025-08-01T20:05:00Z",
        finished=True,
        winner_team_id="t1",
        team1_id="t1",
        team1_name="Cloud9",
        team2_id="t2",
        team2_name="G2 Esports",
        session=session,
        session_valid=True,
    )


def _make_freezetime_env(
    gid: str,
    rnum: int,
    occurred_at: str,
    op_on_d1: bool = False,
    odin_on_d2: bool = False,
) -> dict:
    def _player(pid: str, name: str, agent: str, x: float, y: float, weapons: list[str]) -> dict:
        return {
            "id": pid,
            "name": name,
            "character": {"id": agent, "name": agent},
            "position": {"x": x, "y": y},
            "alive": True,
            "loadoutValue": 4700 if "operator" in weapons else 3900,
            "inventory": {"items": [{"id": w, "name": w} for w in weapons]},
        }

    defenders = [
        _player("d1", "OXY", "jett", 1000.0, 1000.0, ["operator"] if op_on_d1 else ["vandal"]),
        _player("d2", "Xeppaa", "cypher", 2000.0, 1200.0, ["odin"] if odin_on_d2 else ["phantom"]),
        _player("d3", "mitch", "omen", 5000.0, 1500.0, ["phantom"]),
        _player("d4", "v1c", "viper", 8000.0, 1200.0, ["vandal"]),
        _player("d5", "neT", "sova", 8500.0, 1100.0, ["vandal"]),
    ]
    attackers = [
        _player(f"a{i}", f"atk{i}", "raze", 4500.0 + i * 200.0, 8500.0, ["vandal"])
        for i in range(1, 6)
    ]
    return {
        "occurredAt": occurred_at,
        "events": [
            {
                "id": f"ev-ft-{gid}-{rnum}",
                "type": "round-ended-freezetime",
                "includesFullState": True,
                "actor": {"type": "round", "id": f"round-{rnum}"},
                "target": {"type": "freezetime", "id": f"freezetime-{rnum}"},
                "seriesState": {
                    "games": [
                        {
                            "id": gid,
                            "map": {
                                "name": "lotus",
                                "bounds": {
                                    "min": {"x": 0.0, "y": 0.0},
                                    "max": {"x": 10000.0, "y": 10000.0},
                                },
                            },
                            "teams": [
                                {
                                    "id": "t1",
                                    "name": "Cloud9",
                                    "side": "defender",
                                    "players": defenders,
                                },
                                {
                                    "id": "t2",
                                    "name": "G2 Esports (1)",
                                    "side": "attacker",
                                    "players": attackers,
                                },
                            ],
                        }
                    ]
                },
            }
        ],
    }


def test_parse_basic_round_with_supplement_and_operator() -> None:
    smeta = _make_series_meta()
    vgames = {("9999", 1, "g1"): _make_valid_game()}
    envelopes = [
        {"occurredAt": "2025-08-01T20:00:00Z", "events": [{"type": "grid-started-feed"}]},
        {
            "occurredAt": "2025-08-01T20:05:00Z",
            "events": [{"type": "series-started-game", "target": {"id": "g1"}}],
        },
        _make_freezetime_env("g1", 1, "2025-08-01T20:06:00Z", op_on_d1=True, odin_on_d2=True),
        {
            "occurredAt": "2025-08-01T20:06:05Z",
            "events": [
                {
                    "id": "ab-1",
                    "type": "player-used-ability",
                    "actor": {
                        "id": "d2",
                        "state": {"game": {"position": {"x": 2000.0, "y": 1200.0}}},
                    },
                    "target": {"id": "trapwire"},
                }
            ],
        },
        {
            "occurredAt": "2025-08-01T20:06:12Z",
            "events": [
                {
                    "id": "k-1",
                    "type": "player-killed-player",
                    "actor": {
                        "id": "d1",
                        "state": {"game": {"position": {"x": 1100.0, "y": 2100.0}}},
                        "stateDelta": {"game": {"weaponKills": {"operator": 1}, "firstKill": True}},
                    },
                    "target": {
                        "id": "a1",
                        "state": {"game": {"position": {"x": 1500.0, "y": 6000.0}}},
                    },
                }
            ],
        },
        {
            "occurredAt": "2025-08-01T20:06:30Z",
            "events": [{"type": "team-won-round", "actor": {"id": "t1"}}],
        },
        {
            "occurredAt": "2025-08-01T20:06:31Z",
            "events": [{"type": "game-ended-round", "target": {"id": "round-1"}}],
        },
    ]
    supp = {
        "ab-1": {
            "grid_event_id": "ab-1",
            "quality": "ok",
            "interpolated": {
                "position": {"x": 2150.0, "y": 1350.0, "z": 500.0},
                "view": {"x": 0.0, "y": 1.0, "z": 0.0},
            },
        }
    }
    rounds = parse_series_envelopes(envelopes, smeta, vgames, supp)
    assert len(rounds) == 1
    r = rounds[0]
    assert r.defender_team == "Cloud9"
    assert r.attacker_team == "G2 Esports"  # normalized numeric suffix
    assert r.winner_side == "defender"
    assert any(p.has_operator for p in r.defenders)
    assert any(p.has_odin for p in r.defenders)
    assert len(r.ability_casts) == 1
    c = r.ability_casts[0]
    assert c.x == 2150.0 and c.y == 1350.0 and c.z == 500.0
    assert c.yaw_deg == 90.0
    assert c.supplement_quality == "ok"
    assert c.category == "placeable"
    assert len(r.kills) == 1
    assert r.kills[0].weapon == "operator"
    assert r.kills[0].elapsed_sec == 12.0
    assert r.kills[0].first_kill is True


def test_undo_events_revert_ability_kill_round_and_game() -> None:
    smeta = _make_series_meta()
    vgames = {
        ("9999", 1, "g1"): _make_valid_game(gid="g1"),
        ("9999", 1, "g2"): _make_valid_game(gid="g2"),
    }
    envelopes = [
        {"occurredAt": "2025-08-01T20:00:00Z", "events": [{"type": "grid-started-feed"}]},
        _make_freezetime_env("g1", 1, "2025-08-01T20:06:00Z"),
        {
            "occurredAt": "2025-08-01T20:06:05Z",
            "events": [
                {
                    "id": "ab-u",
                    "type": "player-used-ability",
                    "actor": {"id": "d2"},
                    "target": {"id": "trapwire"},
                },
                {
                    "type": "player-!used-ability",
                    "actor": {"id": "d2"},
                    "target": {"id": "trapwire"},
                },
            ],
        },
        {
            "occurredAt": "2025-08-01T20:06:10Z",
            "events": [
                {
                    "type": "player-killed-player",
                    "actor": {"id": "d1", "stateDelta": {"game": {"weaponKills": {"vandal": 1}}}},
                    "target": {"id": "a1"},
                },
                {"type": "player-!killed-player", "actor": {"id": "d1"}, "target": {"id": "a1"}},
            ],
        },
        {
            "occurredAt": "2025-08-01T20:06:30Z",
            "events": [{"type": "game-ended-round", "target": {"id": "round-1"}}],
        },
        # Game g2 started then undone via series-!started-game
        _make_freezetime_env("g2", 1, "2025-08-01T20:10:00Z"),
        {
            "occurredAt": "2025-08-01T20:10:30Z",
            "events": [{"type": "game-ended-round", "target": {"id": "round-1"}}],
        },
        {
            "occurredAt": "2025-08-01T20:11:00Z",
            "events": [{"type": "series-!started-game", "target": {"id": "g2"}}],
        },
    ]
    rounds = parse_series_envelopes(envelopes, smeta, vgames)
    assert len(rounds) == 1
    assert rounds[0].game_id == "g1"
    assert len(rounds[0].ability_casts) == 0
    assert len(rounds[0].kills) == 0


def test_restarted_round_overwrites_aborted_attempt() -> None:
    smeta = _make_series_meta()
    vgames = {("9999", 1, "g1"): _make_valid_game()}
    envelopes = [
        {"occurredAt": "2025-08-01T20:00:00Z", "events": [{"type": "grid-started-feed"}]},
        _make_freezetime_env("g1", 3, "2025-08-01T20:06:00Z", op_on_d1=False),
        {
            "occurredAt": "2025-08-01T20:06:30Z",
            "events": [{"type": "game-ended-round", "target": {"id": "round-3"}}],
        },
        # Round 3 restarted with Operator
        _make_freezetime_env("g1", 3, "2025-08-01T20:08:00Z", op_on_d1=True),
        {
            "occurredAt": "2025-08-01T20:08:40Z",
            "events": [{"type": "game-ended-round", "target": {"id": "round-3"}}],
        },
    ]
    rounds = parse_series_envelopes(envelopes, smeta, vgames)
    assert len(rounds) == 1
    assert rounds[0].freeze_end_at == "2025-08-01T20:08:00Z"
    assert any(p.has_operator for p in rounds[0].defenders)


def test_multi_session_feed_respects_valid_session_only() -> None:
    smeta = _make_series_meta()
    # Session 1 is NOT in valid_games (invalid), Session 2 IS valid
    vgames = {("9999", 2, "g1"): _make_valid_game(gid="g1", session=2)}
    envelopes = [
        {"occurredAt": "2025-08-01T20:00:00Z", "events": [{"type": "grid-started-feed"}]},
        _make_freezetime_env("g1", 1, "2025-08-01T20:01:00Z", op_on_d1=False),
        {
            "occurredAt": "2025-08-01T20:01:30Z",
            "events": [{"type": "game-ended-round", "target": {"id": "round-1"}}],
        },
        # Second feed session starts
        {"occurredAt": "2025-08-01T20:10:00Z", "events": [{"type": "grid-started-feed"}]},
        _make_freezetime_env("g1", 1, "2025-08-01T20:11:00Z", op_on_d1=True),
        {
            "occurredAt": "2025-08-01T20:11:30Z",
            "events": [{"type": "game-ended-round", "target": {"id": "round-1"}}],
        },
    ]
    rounds = parse_series_envelopes(envelopes, smeta, vgames)
    assert len(rounds) == 1
    assert rounds[0].freeze_end_at == "2025-08-01T20:11:00Z"
    assert any(p.has_operator for p in rounds[0].defenders)


def test_operator_mid_round_pickup_tracked() -> None:
    smeta = _make_series_meta()
    vgames = {("9999", 1, "g1"): _make_valid_game()}
    envelopes = [
        {"occurredAt": "2025-08-01T20:00:00Z", "events": [{"type": "grid-started-feed"}]},
        _make_freezetime_env("g1", 2, "2025-08-01T20:06:00Z", op_on_d1=False),
        {
            "occurredAt": "2025-08-01T20:06:25Z",
            "events": [
                {
                    "type": "player-pickedUp-item",
                    "actor": {"id": "d3"},
                    "target": {"id": "operator"},
                }
            ],
        },
        {
            "occurredAt": "2025-08-01T20:06:45Z",
            "events": [{"type": "game-ended-round", "target": {"id": "round-2"}}],
        },
    ]
    rounds = parse_series_envelopes(envelopes, smeta, vgames)
    assert len(rounds) == 1
    assert len(rounds[0].operator_pickups) == 1
    assert rounds[0].operator_pickups[0][0] == "d3"
    assert rounds[0].operator_pickups[0][2] == 25.0


def test_resolve_data_dir_env_fallback(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    monkeypatch.delenv("GRID_DATA_DIR", raising=False)
    monkeypatch.setenv("STL_DATA_DIR", str(tmp_path))
    assert resolve_data_dir() == tmp_path.resolve()
    monkeypatch.setenv("GRID_DATA_DIR", str(tmp_path / "override"))
    assert resolve_data_dir() == (tmp_path / "override").resolve()
    monkeypatch.delenv("GRID_DATA_DIR", raising=False)
    monkeypatch.delenv("STL_DATA_DIR", raising=False)
    with pytest.raises(ValueError):
        resolve_data_dir()


def test_game_undo_round_discards_active_and_completed_round() -> None:
    smeta = _make_series_meta()
    vgames = {("9999", 1, "g1"): _make_valid_game()}
    envelopes = [
        {"occurredAt": "2025-08-01T20:00:00Z", "events": [{"type": "grid-started-feed"}]},
        _make_freezetime_env("g1", 1, "2025-08-01T20:06:00Z"),
        {
            "occurredAt": "2025-08-01T20:06:30Z",
            "events": [{"type": "game-ended-round", "target": {"id": "round-1"}}],
        },
        {
            "occurredAt": "2025-08-01T20:06:35Z",
            "events": [
                {"type": "game-!started-round", "actor": {"id": "g1"}, "target": {"id": "round-1"}}
            ],
        },
        _make_freezetime_env("g1", 2, "2025-08-01T20:07:00Z"),
        {
            "occurredAt": "2025-08-01T20:07:30Z",
            "events": [{"type": "game-ended-round", "target": {"id": "round-2"}}],
        },
    ]
    rounds = parse_series_envelopes(envelopes, smeta, vgames)
    assert [r.round_number for r in rounds] == [2]
