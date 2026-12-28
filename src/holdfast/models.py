"""Typed data models for Holdfast ingestion and tactical analytics."""

from __future__ import annotations

from dataclasses import dataclass, field


@dataclass(slots=True)
class SeriesMeta:
    """Index record for one GRID VALORANT series from val/series.csv."""

    series_id: str
    event: str
    stage: str
    scheduled_start: str
    teams_label: str
    feed_path: str
    supplement_path: str
    circuit: str


@dataclass(slots=True)
class GameMeta:
    """Valid game metadata from meta/games.csv."""

    series_id: str
    game_id: str
    game_number: int
    map_name: str
    patch: str
    started_at: str
    finished: bool
    winner_team_id: str
    team1_id: str
    team1_name: str
    team2_id: str
    team2_name: str
    session: int
    session_valid: bool


@dataclass(slots=True)
class PlayerSnapshot:
    """One player's state at round freezetime end."""

    player_id: str
    player_name: str
    team_id: str
    team_name: str
    side: str  # "defender" | "attacker"
    agent: str
    x: float
    y: float
    has_operator: bool
    has_odin: bool
    loadout_value: int
    alive: bool = True


@dataclass(slots=True)
class AbilityCast:
    """One ability cast joined with spatial supplement when available."""

    event_id: str
    series_id: str
    game_id: str
    round_number: int
    occurred_at: str
    elapsed_sec: float
    player_id: str
    player_name: str
    team_id: str
    team_name: str
    side: str
    agent: str
    ability: str
    category: str
    x: float
    y: float
    z: float | None = None
    view_x: float | None = None
    view_y: float | None = None
    view_z: float | None = None
    yaw_deg: float | None = None
    supplement_quality: str = "grid_only"


@dataclass(slots=True)
class KillRecord:
    """One player-killed-player event within a round."""

    occurred_at: str
    elapsed_sec: float
    killer_id: str
    killer_name: str
    killer_team: str
    killer_side: str
    killer_agent: str
    killer_x: float | None
    killer_y: float | None
    victim_id: str
    victim_team: str
    victim_x: float | None
    victim_y: float | None
    weapon: str
    first_kill: bool
    killer_had_operator: bool
    killer_had_odin: bool


@dataclass(slots=True)
class RoundRecord:
    """Complete deterministic snapshot of a single VALORANT round."""

    series_id: str
    game_id: str
    event: str
    circuit: str
    scheduled_start: str
    map_name: str
    patch: str
    round_number: int
    freeze_end_at: str
    defender_team_id: str
    defender_team: str
    attacker_team_id: str
    attacker_team: str
    winner_side: str  # "defender" | "attacker" | "unknown"
    bounds_min_x: float
    bounds_min_y: float
    bounds_max_x: float
    bounds_max_y: float
    defenders: list[PlayerSnapshot] = field(default_factory=list)
    attackers: list[PlayerSnapshot] = field(default_factory=list)
    ability_casts: list[AbilityCast] = field(default_factory=list)
    kills: list[KillRecord] = field(default_factory=list)
    operator_pickups: list[tuple[str, str, float]] = field(default_factory=list)
    # operator_pickups entries: (player_id, player_name, elapsed_sec)


@dataclass(slots=True)
class MapFrame:
    """Canonical coordinate frame for one VALORANT map derived from observed spawns."""

    map_name: str
    min_x: float
    min_y: float
    max_x: float
    max_y: float
    def_cx: float
    def_cy: float
    atk_cx: float
    atk_cy: float
    fwd_ux: float
    fwd_uy: float
    lat_ux: float
    lat_uy: float
    lat_min: float
    lat_max: float
    fwd_min: float
    fwd_max: float

    @staticmethod
    def _clamp_unit(val: float, lo: float, hi: float) -> float:
        span = hi - lo or 1.0
        return max(0.0, min(1.0, (val - lo) / span))

    def to_norm_xy(self, x: float, y: float) -> tuple[float, float]:
        """Convert world (x, y) into [0, 1] x [0, 1] normalized map coordinates."""
        return self._clamp_unit(x, self.min_x, self.max_x), self._clamp_unit(
            y, self.min_y, self.max_y
        )

    def project_lat_fwd(self, x: float, y: float) -> tuple[float, float]:
        """Project world (x, y) onto normalized (lateral, forward_depth) in [0, 1]."""
        rx = x - self.def_cx
        ry = y - self.def_cy
        raw_lat = rx * self.lat_ux + ry * self.lat_uy
        raw_fwd = rx * self.fwd_ux + ry * self.fwd_uy
        return self._clamp_unit(raw_lat, self.lat_min, self.lat_max), self._clamp_unit(
            raw_fwd, self.fwd_min, self.fwd_max
        )

    def classify_lane(self, x: float, y: float) -> str:
        """Classify a position into Left / Mid / Right lateral lane."""
        lat_n, _ = self.project_lat_fwd(x, y)
        if lat_n < 0.34:
            return "Left"
        if lat_n <= 0.66:
            return "Mid"
        return "Right"

    def classify_depth(self, x: float, y: float) -> str:
        """Classify defender depth toward attacker spawn."""
        _, fwd_n = self.project_lat_fwd(x, y)
        if fwd_n >= 0.58:
            return "aggressive"
        if fwd_n >= 0.32:
            return "mid_anchor"
        return "passive_deep"

    def zone_id(self, x: float, y: float) -> str:
        """Return a 3x3 interpretable tactical zone identifier (Lane + Depth)."""
        lane = self.classify_lane(x, y)
        depth = self.classify_depth(x, y)
        depth_label = {
            "aggressive": "Front",
            "mid_anchor": "Anchor",
            "passive_deep": "Back",
        }[depth]
        return f"{lane}-{depth_label}"
