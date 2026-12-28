"""Deterministic streaming ingestion for GRID VALORANT feeds & ability supplements.

Handles all documented GRID data quirks:
- Reads val/series.csv and meta/games.csv first (index-first).
- Excludes sessions with session_valid != True and unfinished games.
- Separates multi-session feeds at grid-started-feed boundaries.
- Reverts undo ('!') events (series-!started-game, game-!started-round,
  player-!used-ability, player-!killed-player).
- Discards restarted rounds by keeping the latest completed attempt per (game_id, round_number).
- Joins val-ability-supplements/{seriesId}.jsonl.zst by grid_event_id for 3D position + aim.
"""

from __future__ import annotations

import csv
import io
import json
import math
import os
from collections import defaultdict
from collections.abc import Iterable, Iterator
from concurrent.futures import ProcessPoolExecutor
from datetime import datetime
from pathlib import Path
from typing import Any

import zstandard as zstd

from holdfast.constants import (
    DEFAULT_TARGET_EVENTS,
    classify_ability,
    classify_circuit,
    normalize_team_name,
)
from holdfast.models import (
    AbilityCast,
    GameMeta,
    KillRecord,
    MapFrame,
    PlayerSnapshot,
    RoundRecord,
    SeriesMeta,
)


def resolve_data_dir(explicit: str | Path | None = None) -> Path:
    """Resolve the external GRID dataset directory from arg or environment variables."""
    if explicit is not None:
        return Path(explicit).expanduser().resolve()
    for env_var in ("GRID_DATA_DIR", "STL_DATA_DIR"):
        val = os.environ.get(env_var)
        if val:
            return Path(val).expanduser().resolve()
    raise ValueError(
        "GRID data directory not provided. Pass --data-dir or set GRID_DATA_DIR / STL_DATA_DIR."
    )


def _parse_iso(ts: str) -> datetime:
    """Parse an ISO-8601 UTC timestamp ending in Z or offset."""
    if ts.endswith("Z"):
        ts = ts[:-1] + "+00:00"
    return datetime.fromisoformat(ts)


def _iter_jsonl_zst(path: Path) -> Iterator[dict[str, Any]]:
    """Stream-parse a .jsonl.zst (or plain .jsonl) file line by line."""
    if path.suffix == ".zst":
        dctx = zstd.ZstdDecompressor()
        with path.open("rb") as raw_fh:
            with dctx.stream_reader(raw_fh) as reader:
                text_stream = io.TextIOWrapper(reader, encoding="utf-8", errors="replace")
                for line in text_stream:
                    stripped = line.strip()
                    if stripped:
                        yield json.loads(stripped)
    else:
        with path.open("r", encoding="utf-8") as fh:
            for line in fh:
                stripped = line.strip()
                if stripped:
                    yield json.loads(stripped)


def load_series_index(
    data_dir: Path,
    events: Iterable[str] | None = DEFAULT_TARGET_EVENTS,
) -> list[SeriesMeta]:
    """Load VALORANT series metadata from val/series.csv, optionally filtered by event."""
    allowed = set(events) if events is not None else None
    series_list: list[SeriesMeta] = []
    with (data_dir / "val" / "series.csv").open("r", encoding="utf-8") as fh:
        for row in csv.DictReader(fh):
            ev_name = row["event"]
            if allowed is not None and ev_name not in allowed:
                continue
            series_list.append(
                SeriesMeta(
                    series_id=row["series_id"],
                    event=ev_name,
                    stage=row.get("stage", ""),
                    scheduled_start=row["scheduled_start"],
                    teams_label=row["teams"],
                    feed_path=row["file"],
                    supplement_path=row.get("ability_supplement", ""),
                    circuit=classify_circuit(ev_name),
                )
            )
    series_list.sort(key=lambda s: (s.scheduled_start, s.series_id))
    return series_list


def load_valid_games(
    data_dir: Path,
    series_ids: set[str] | None = None,
) -> dict[tuple[str, int, str], GameMeta]:
    """Load valid, finished VALORANT games keyed by (series_id, session, game_id)."""
    games: dict[tuple[str, int, str], GameMeta] = {}
    with (data_dir / "meta" / "games.csv").open("r", encoding="utf-8") as fh:
        for row in csv.DictReader(fh):
            if row.get("title") != "val":
                continue
            sid = row["series_id"]
            if series_ids is not None and sid not in series_ids:
                continue
            session_valid = row.get("session_valid") == "True"
            finished = row.get("finished") == "True"
            if not session_valid or not finished:
                continue
            session_num = int(row.get("session") or 1)
            meta = GameMeta(
                series_id=sid,
                game_id=row["game_id"],
                game_number=int(row.get("game_number") or 0),
                map_name=row["map"].strip().lower(),
                patch=row.get("patch", ""),
                started_at=row.get("started_at", ""),
                finished=finished,
                winner_team_id=row.get("winner_team_id", ""),
                team1_id=row.get("team1_id", ""),
                team1_name=normalize_team_name(row.get("team1_name", "")),
                team2_id=row.get("team2_id", ""),
                team2_name=normalize_team_name(row.get("team2_name", "")),
                session=session_num,
                session_valid=session_valid,
            )
            games[(sid, session_num, meta.game_id)] = meta
    return games


def load_supplement_index(supplement_file: Path) -> dict[str, dict[str, Any]]:
    """Load spatial ability supplement records indexed by grid_event_id."""
    if not supplement_file.exists():
        return {}
    index: dict[str, dict[str, Any]] = {}
    for rec in _iter_jsonl_zst(supplement_file):
        gid = rec.get("grid_event_id")
        if gid:
            index[str(gid)] = rec
    return index


def _extract_round_num(target_id: str) -> int:
    """Parse GRID round target IDs like 'round-14' into integer 14."""
    if not target_id:
        return 0
    if "-" in target_id:
        tail = target_id.rsplit("-", 1)[-1]
        if tail.isdigit():
            return int(tail)
    return int(target_id) if target_id.isdigit() else 0


def _inventory_weapon_ids(player_obj: dict[str, Any]) -> set[str]:
    items = ((player_obj.get("inventory") or {}).get("items")) or []
    return {str(it.get("id", "")).lower() for it in items if it.get("id")}


def parse_series_envelopes(
    envelopes: Iterable[dict[str, Any]],
    series_meta: SeriesMeta,
    valid_games: dict[tuple[str, int, str], GameMeta],
    supplement_by_event: dict[str, dict[str, Any]] | None = None,
) -> list[RoundRecord]:
    """Parse an ordered stream of GRID envelopes into validated RoundRecords.

    Pure function over an envelope iterable so unit tests can exercise all edge cases
    on tiny synthetic fixtures without touching real GRID files.
    """
    supp = supplement_by_event or {}
    session_idx = 0
    undone_games: set[tuple[int, str]] = set()
    # Active round state per (session_idx, game_id)
    active_round: dict[tuple[int, str], RoundRecord | None] = {}
    active_freeze_dt: dict[tuple[int, str], datetime | None] = {}
    active_players: dict[tuple[int, str], dict[str, PlayerSnapshot]] = {}
    # Completed rounds keyed by (session_idx, game_id, round_number) so restarted rounds overwrite
    completed_rounds: dict[tuple[int, str, int], RoundRecord] = {}
    current_game_id: str = ""

    for env in envelopes:
        occ_str = str(env.get("occurredAt") or "")
        for ev in env.get("events") or []:
            ev_type = str(ev.get("type") or "")
            if not ev_type:
                continue

            # 1. Multi-session boundary
            if ev_type == "grid-started-feed":
                session_idx += 1
                current_game_id = ""
                continue

            # Ensure session_idx >= 1 if feed didn't emit grid-started-feed first
            if session_idx == 0:
                session_idx = 1

            # 2. Undo ('!') events
            if "!" in ev_type:
                if ev_type == "series-!started-game":
                    gid = str((ev.get("target") or {}).get("id") or "")
                    if gid:
                        undone_games.add((session_idx, gid))
                        active_round.pop((session_idx, gid), None)
                        for k in list(completed_rounds):
                            if k[0] == session_idx and k[1] == gid:
                                completed_rounds.pop(k, None)
                elif ev_type == "game-!started-round":
                    gid = str((ev.get("actor") or {}).get("id") or current_game_id)
                    rnum = _extract_round_num(str((ev.get("target") or {}).get("id") or ""))
                    key = (session_idx, gid)
                    cur = active_round.get(key)
                    if cur is not None and cur.round_number == rnum:
                        active_round[key] = None
                    completed_rounds.pop((session_idx, gid, rnum), None)
                elif ev_type == "player-!used-ability":
                    pid = str((ev.get("actor") or {}).get("id") or "")
                    ab = str((ev.get("target") or {}).get("id") or "").lower()
                    cur = active_round.get((session_idx, current_game_id))
                    if cur is not None:
                        for i in range(len(cur.ability_casts) - 1, -1, -1):
                            c = cur.ability_casts[i]
                            if c.player_id == pid and c.ability == ab:
                                cur.ability_casts.pop(i)
                                break
                elif ev_type == "player-!killed-player":
                    kid = str((ev.get("actor") or {}).get("id") or "")
                    vid = str((ev.get("target") or {}).get("id") or "")
                    cur = active_round.get((session_idx, current_game_id))
                    if cur is not None:
                        for i in range(len(cur.kills) - 1, -1, -1):
                            kr = cur.kills[i]
                            if kr.killer_id == kid and kr.victim_id == vid:
                                cur.kills.pop(i)
                                break
                continue

            if ev_type == "series-started-game":
                current_game_id = str((ev.get("target") or {}).get("id") or "")
                continue

            if ev_type == "game-started-round":
                gid = str((ev.get("actor") or {}).get("id") or current_game_id)
                current_game_id = gid
                continue

            # 3. Round freezetime end — full state snapshot of 5v5 positions + Operator/Odin
            # inventory
            if ev_type == "round-ended-freezetime":
                st = ev.get("seriesState") or {}
                games_list = st.get("games") or []
                if not games_list:
                    continue
                g_state = games_list[-1]
                gid = str(g_state.get("id") or current_game_id)
                current_game_id = gid
                if (session_idx, gid) in undone_games:
                    continue
                g_meta = valid_games.get((series_meta.series_id, session_idx, gid))
                if g_meta is None:
                    continue

                rnum = _extract_round_num(str((ev.get("actor") or {}).get("id") or ""))
                if rnum <= 0:
                    continue

                map_obj = g_state.get("map") or {}
                bounds = map_obj.get("bounds") or {}
                bmin = bounds.get("min") or {}
                bmax = bounds.get("max") or {}
                min_x = float(bmin.get("x", 0.0))
                min_y = float(bmin.get("y", 0.0))
                max_x = float(bmax.get("x", 10000.0))
                max_y = float(bmax.get("y", 10000.0))

                defenders: list[PlayerSnapshot] = []
                attackers: list[PlayerSnapshot] = []
                def_tid, def_tname = "", ""
                atk_tid, atk_tname = "", ""
                pmap: dict[str, PlayerSnapshot] = {}

                for tm in g_state.get("teams") or []:
                    side = str(tm.get("side") or "").lower()
                    tid = str(tm.get("id") or "")
                    tname = normalize_team_name(str(tm.get("name") or ""))
                    if side == "defender":
                        def_tid, def_tname = tid, tname
                    elif side == "attacker":
                        atk_tid, atk_tname = tid, tname

                    for p in tm.get("players") or []:
                        pos = p.get("position") or {}
                        if pos.get("x") is None or pos.get("y") is None:
                            continue
                        inv = _inventory_weapon_ids(p)
                        char_obj = p.get("character") or {}
                        snap = PlayerSnapshot(
                            player_id=str(p.get("id") or ""),
                            player_name=str(p.get("name") or ""),
                            team_id=tid,
                            team_name=tname,
                            side=side,
                            agent=str(char_obj.get("name") or char_obj.get("id") or "").lower(),
                            x=float(pos["x"]),
                            y=float(pos["y"]),
                            has_operator="operator" in inv,
                            has_odin="odin" in inv,
                            loadout_value=int(p.get("loadoutValue") or 0),
                            alive=bool(p.get("alive", True)),
                        )
                        pmap[snap.player_id] = snap
                        if side == "defender":
                            defenders.append(snap)
                        elif side == "attacker":
                            attackers.append(snap)

                if not defenders or not attackers:
                    continue

                rec = RoundRecord(
                    series_id=series_meta.series_id,
                    game_id=gid,
                    event=series_meta.event,
                    circuit=series_meta.circuit,
                    scheduled_start=series_meta.scheduled_start,
                    map_name=g_meta.map_name or str(map_obj.get("name") or "").lower(),
                    patch=g_meta.patch,
                    round_number=rnum,
                    freeze_end_at=occ_str,
                    defender_team_id=def_tid,
                    defender_team=def_tname,
                    attacker_team_id=atk_tid,
                    attacker_team=atk_tname,
                    winner_side="unknown",
                    bounds_min_x=min_x,
                    bounds_min_y=min_y,
                    bounds_max_x=max_x,
                    bounds_max_y=max_y,
                    defenders=defenders,
                    attackers=attackers,
                )
                key = (session_idx, gid)
                active_round[key] = rec
                active_freeze_dt[key] = _parse_iso(occ_str) if occ_str else None
                active_players[key] = pmap
                continue

            # Events inside an active round
            key = (session_idx, current_game_id)
            cur = active_round.get(key)
            if cur is None:
                continue

            freeze_dt = active_freeze_dt.get(key)
            elapsed = 0.0
            if freeze_dt is not None and occ_str:
                elapsed = (_parse_iso(occ_str) - freeze_dt).total_seconds()

            if ev_type == "player-used-ability":
                pid = str((ev.get("actor") or {}).get("id") or "")
                snap = active_players.get(key, {}).get(pid)
                if snap is None:
                    continue
                ab = str((ev.get("target") or {}).get("id") or "").lower()
                ev_id = str(ev.get("id") or "")

                # Prefer spatial supplement (3D interpolated position + unit view direction)
                supp_rec = supp.get(ev_id)
                x: float | None = None
                y: float | None = None
                z: float | None = None
                vx: float | None = None
                vy: float | None = None
                vz: float | None = None
                yaw_deg: float | None = None
                quality = "grid_only"

                if supp_rec is not None:
                    interp = supp_rec.get("interpolated") or {}
                    s_pos = interp.get("position") or {}
                    s_view = interp.get("view") or {}
                    if s_pos.get("x") is not None and s_pos.get("y") is not None:
                        x = float(s_pos["x"])
                        y = float(s_pos["y"])
                        z = float(s_pos["z"]) if s_pos.get("z") is not None else None
                        quality = str(supp_rec.get("quality") or "ok")
                    if s_view.get("x") is not None and s_view.get("y") is not None:
                        vx = float(s_view["x"])
                        vy = float(s_view["y"])
                        vz = float(s_view["z"]) if s_view.get("z") is not None else None
                        yaw_deg = round(math.degrees(math.atan2(vy, vx)), 1)

                if x is None or y is None:
                    g_pos = (((ev.get("actor") or {}).get("state") or {}).get("game") or {}).get(
                        "position"
                    ) or {}
                    if g_pos.get("x") is not None and g_pos.get("y") is not None:
                        x = float(g_pos["x"])
                        y = float(g_pos["y"])
                    else:
                        x, y = snap.x, snap.y

                cur.ability_casts.append(
                    AbilityCast(
                        event_id=ev_id,
                        series_id=cur.series_id,
                        game_id=cur.game_id,
                        round_number=cur.round_number,
                        occurred_at=occ_str,
                        elapsed_sec=round(elapsed, 2),
                        player_id=pid,
                        player_name=snap.player_name,
                        team_id=snap.team_id,
                        team_name=snap.team_name,
                        side=snap.side,
                        agent=snap.agent,
                        ability=ab,
                        category=classify_ability(ab),
                        x=x,
                        y=y,
                        z=z,
                        view_x=vx,
                        view_y=vy,
                        view_z=vz,
                        yaw_deg=yaw_deg,
                        supplement_quality=quality,
                    )
                )

            elif ev_type == "player-pickedUp-item":
                item_id = str((ev.get("target") or {}).get("id") or "").lower()
                if item_id == "operator":
                    pid = str((ev.get("actor") or {}).get("id") or "")
                    snap = active_players.get(key, {}).get(pid)
                    if snap is not None and not snap.has_operator:
                        snap.has_operator = True
                        cur.operator_pickups.append((pid, snap.player_name, round(elapsed, 2)))

            elif ev_type == "player-killed-player":
                kid = str((ev.get("actor") or {}).get("id") or "")
                vid = str((ev.get("target") or {}).get("id") or "")
                k_snap = active_players.get(key, {}).get(kid)
                v_snap = active_players.get(key, {}).get(vid)
                if k_snap is None or v_snap is None:
                    continue

                actor_delta = ((ev.get("actor") or {}).get("stateDelta") or {}).get("game") or {}
                wk = actor_delta.get("weaponKills") or {}
                weapon = next(iter(wk.keys()), "unknown").lower() if wk else "unknown"
                first_kill = bool(actor_delta.get("firstKill")) or (len(cur.kills) == 0)

                k_pos = (((ev.get("actor") or {}).get("state") or {}).get("game") or {}).get(
                    "position"
                ) or {}
                v_pos = (((ev.get("target") or {}).get("state") or {}).get("game") or {}).get(
                    "position"
                ) or {}
                kx = float(k_pos["x"]) if k_pos.get("x") is not None else k_snap.x
                ky = float(k_pos["y"]) if k_pos.get("y") is not None else k_snap.y
                vx_pos = float(v_pos["x"]) if v_pos.get("x") is not None else v_snap.x
                vy_pos = float(v_pos["y"]) if v_pos.get("y") is not None else v_snap.y

                cur.kills.append(
                    KillRecord(
                        occurred_at=occ_str,
                        elapsed_sec=round(elapsed, 2),
                        killer_id=kid,
                        killer_name=k_snap.player_name,
                        killer_team=k_snap.team_name,
                        killer_side=k_snap.side,
                        killer_agent=k_snap.agent,
                        killer_x=kx,
                        killer_y=ky,
                        victim_id=vid,
                        victim_team=v_snap.team_name,
                        victim_x=vx_pos,
                        victim_y=vy_pos,
                        weapon=weapon,
                        first_kill=first_kill,
                        killer_had_operator=k_snap.has_operator or weapon == "operator",
                        killer_had_odin=k_snap.has_odin or weapon == "odin",
                    )
                )

            elif ev_type == "team-won-round":
                wtid = str((ev.get("actor") or {}).get("id") or "")
                if wtid == cur.defender_team_id:
                    cur.winner_side = "defender"
                elif wtid == cur.attacker_team_id:
                    cur.winner_side = "attacker"

            elif ev_type == "game-ended-round":
                completed_rounds[(session_idx, cur.game_id, cur.round_number)] = cur
                active_round[key] = None

    # Sort deterministically by (scheduled_start, series_id, game_id, round_number)
    result = list(completed_rounds.values())
    result.sort(key=lambda r: (r.scheduled_start, r.series_id, r.game_id, r.round_number))
    return result


def _parse_single_series_worker(
    args: tuple[str, SeriesMeta, dict[tuple[str, int, str], GameMeta]],
) -> list[RoundRecord]:
    """ProcessPool worker to parse one series feed + its ability supplement."""
    data_dir_str, series_meta, valid_games = args
    data_dir = Path(data_dir_str)
    feed_file = data_dir / series_meta.feed_path
    if not feed_file.exists():
        return []
    supp_index: dict[str, dict[str, Any]] = {}
    if series_meta.supplement_path:
        supp_index = load_supplement_index(data_dir / series_meta.supplement_path)
    return parse_series_envelopes(
        _iter_jsonl_zst(feed_file),
        series_meta=series_meta,
        valid_games=valid_games,
        supplement_by_event=supp_index,
    )


def ingest_dataset(
    data_dir: Path,
    events: Iterable[str] | None = DEFAULT_TARGET_EVENTS,
    max_workers: int | None = None,
) -> tuple[list[SeriesMeta], list[RoundRecord]]:
    """Stream-ingest all valid VALORANT series in the selected tournaments."""
    series_list = load_series_index(data_dir, events=events)
    series_ids = {s.series_id for s in series_list}
    valid_games = load_valid_games(data_dir, series_ids=series_ids)

    # Filter series that have at least one valid finished game
    valid_sids = {k[0] for k in valid_games}
    active_series = [s for s in series_list if s.series_id in valid_sids]

    tasks = []
    for s in active_series:
        s_games = {k: v for k, v in valid_games.items() if k[0] == s.series_id}
        tasks.append((str(data_dir), s, s_games))

    all_rounds: list[RoundRecord] = []
    workers = max_workers if max_workers is not None else min(os.cpu_count() or 4, 8)
    if workers <= 1 or len(tasks) <= 2:
        for t in tasks:
            all_rounds.extend(_parse_single_series_worker(t))
    else:
        with ProcessPoolExecutor(max_workers=workers) as pool:
            for chunk in pool.map(_parse_single_series_worker, tasks):
                all_rounds.extend(chunk)

    all_rounds.sort(key=lambda r: (r.scheduled_start, r.series_id, r.game_id, r.round_number))
    return active_series, all_rounds


def build_map_frames(rounds: list[RoundRecord]) -> dict[str, MapFrame]:
    """Derive canonical geometric frames (bounds + defense-to-attack axes) per map."""
    by_map: dict[str, list[RoundRecord]] = defaultdict(list)
    for r in rounds:
        by_map[r.map_name].append(r)

    frames: dict[str, MapFrame] = {}
    for map_name, m_rounds in by_map.items():
        min_x = min(r.bounds_min_x for r in m_rounds)
        min_y = min(r.bounds_min_y for r in m_rounds)
        max_x = max(r.bounds_max_x for r in m_rounds)
        max_y = max(r.bounds_max_y for r in m_rounds)

        def_xs = [p.x for r in m_rounds for p in r.defenders]
        def_ys = [p.y for r in m_rounds for p in r.defenders]
        atk_xs = [p.x for r in m_rounds for p in r.attackers]
        atk_ys = [p.y for r in m_rounds for p in r.attackers]

        def_cx = sum(def_xs) / len(def_xs)
        def_cy = sum(def_ys) / len(def_ys)
        atk_cx = sum(atk_xs) / len(atk_xs)
        atk_cy = sum(atk_ys) / len(atk_ys)

        dx = atk_cx - def_cx
        dy = atk_cy - def_cy
        norm = math.hypot(dx, dy) or 1.0
        fwd_ux, fwd_uy = dx / norm, dy / norm
        lat_ux, lat_uy = -fwd_uy, fwd_ux

        # Use 5th–95th percentile of defender projections so outliers don't compress lanes
        raw_lats = sorted(
            (x - def_cx) * lat_ux + (y - def_cy) * lat_uy
            for x, y in zip(def_xs, def_ys, strict=True)
        )
        raw_fwds = sorted(
            (x - def_cx) * fwd_ux + (y - def_cy) * fwd_uy
            for x, y in zip(def_xs, def_ys, strict=True)
        )
        lo_i = max(0, int(0.05 * (len(raw_lats) - 1)))
        hi_i = min(len(raw_lats) - 1, int(0.95 * (len(raw_lats) - 1)))

        frames[map_name] = MapFrame(
            map_name=map_name,
            min_x=min_x,
            min_y=min_y,
            max_x=max_x,
            max_y=max_y,
            def_cx=def_cx,
            def_cy=def_cy,
            atk_cx=atk_cx,
            atk_cy=atk_cy,
            fwd_ux=fwd_ux,
            fwd_uy=fwd_uy,
            lat_ux=lat_ux,
            lat_uy=lat_uy,
            lat_min=raw_lats[lo_i],
            lat_max=raw_lats[hi_i],
            fwd_min=raw_fwds[lo_i],
            fwd_max=raw_fwds[hi_i],
        )
    return frames
