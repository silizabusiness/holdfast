"""Domain constants, ability taxonomy, and circuit definitions for Holdfast."""

from __future__ import annotations

# Default tournaments covering Cloud9 (VCT Americas 2025) + Cloud9 GC (GC NA 2026)
# along with their direct league rivals for unbiased league-baseline lift.
DEFAULT_TARGET_EVENTS: tuple[str, ...] = (
    "VCT Americas - Kickoff 2025",
    "VCT Americas - Stage 1 2025",
    "VCT Americas - Stage 2 2025",
    "Game Changers NA - Split 1 2026",
    "Game Changers NA - Split 2 2026",
)

CLOUD9_TEAMS: frozenset[str] = frozenset({"Cloud9", "Cloud9 GC"})

# Tier-1 priority: placeable Sentinel / anchor utility
PLACEABLE_ABILITIES: frozenset[str] = frozenset(
    {
        "trapwire",
        "alarmbot",
        "trademark",
        "razorvine",
        "turret",
        "sonic-sensor",
        "cyber-cage",
        "spycam",
        "shear",
        "barrier-mesh",
        "nanoswarm",
        "arc-rose",
        "rendezvous",
    }
)

RECON_ABILITIES: frozenset[str] = frozenset(
    {
        "recon-bolt",
        "haunt",
        "owl-drone",
        "zero-point",
        "prowler",
        "trailblazer",
        "boom-bot",
        "wingman",
        "dizzy",
        "stealth-drone",
    }
)

SMOKE_ABILITIES: frozenset[str] = frozenset(
    {
        "dark-cover",
        "toxic-screen",
        "poison-cloud",
        "sky-smoke",
        "nebula-dissipate",
        "cloudburst",
        "stars",
        "fast-lane",
        "ruse",
        "high-tide",
        "cascade",
        "cove",
    }
)

STALL_ABILITIES: frozenset[str] = frozenset(
    {
        "snake-bite",
        "paint-shells",
        "frag-ment",
        "incendiary",
        "hot-hands",
        "mosh-pit",
        "aftershock",
        "seize",
        "slow-orb",
        "barrier-orb",
        "gravnet",
        "shock-bolt",
        "relay-bolt",
        "fault-line",
    }
)

FLASH_ABILITIES: frozenset[str] = frozenset(
    {
        "paranoia",
        "flash-drive",
        "guiding-light",
        "curveball",
        "blindside",
        "leer",
        "flashpoint",
        "flash-bang",
    }
)

SENTINEL_AGENTS: frozenset[str] = frozenset(
    {
        "cypher",
        "killjoy",
        "vyse",
        "chamber",
        "deadlock",
        "sage",
    }
)

HEAVY_SNIPER_WEAPONS: frozenset[str] = frozenset({"operator", "odin"})

TIME_BUCKETS: tuple[tuple[str, float, float], ...] = (
    ("0-20s", 0.0, 20.0),
    ("20-40s", 20.0, 40.0),
    ("40s+", 40.0, 9999.0),
)

LANE_NAMES: tuple[str, str, str] = ("Left", "Mid", "Right")


def classify_ability(ability_id: str | None) -> str:
    """Classify a GRID ability identifier into its tactical utility tier."""
    if not ability_id:
        return "other"
    norm = ability_id.strip().lower()
    if norm in PLACEABLE_ABILITIES:
        return "placeable"
    if norm in RECON_ABILITIES:
        return "recon"
    if norm in SMOKE_ABILITIES:
        return "smoke"
    if norm in STALL_ABILITIES:
        return "stall"
    if norm in FLASH_ABILITIES:
        return "flash"
    return "other"


def classify_time_bucket(elapsed_sec: float) -> str:
    """Map round elapsed seconds (relative to freezetime end) to a tactical window."""
    if elapsed_sec < 0.0:
        return "pre-round"
    if elapsed_sec < 20.0:
        return "0-20s"
    if elapsed_sec < 40.0:
        return "20-40s"
    return "40s+"


def classify_circuit(event_name: str) -> str:
    """Group tournaments into comparable competitive circuits for league baselines."""
    low = event_name.lower()
    if "game changers" in low:
        return "Game Changers NA"
    if "vct americas" in low:
        return "VCT Americas"
    if "masters" in low:
        return "VCT Masters"
    return event_name


def normalize_team_name(name: str) -> str:
    """Normalize GRID numeric suffixes like 'Evil Geniuses (1)' -> 'Evil Geniuses'."""
    cleaned = name.strip()
    if cleaned.endswith(")") and " (" in cleaned:
        prefix, suffix = cleaned.rsplit(" (", 1)
        if suffix[:-1].isdigit():
            return prefix.strip()
    return cleaned
