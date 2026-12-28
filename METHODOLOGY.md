# Holdfast — Analytical Methodology & JetBrains AI-Powered Workflow Story

> **Bonus prize entry — Best AI-Powered Workflow Story (USD 1,000).** This document is the write-up of how Holdfast was built with **JetBrains PyCharm 2025.3** and an **AI-assisted development loop**, verified by real `inspect.sh` telemetry and a 30-test `pytest` suite. The short version is in [Section 4](#4-jetbrains-pycharm-20253--ai-powered-workflow-story-bonus-prize).


## 1. Data Scope & GRID License Compliance

Holdfast reads the official **Sky's The Limit 2026** GRID VALORANT dataset strictly from an external directory via `GRID_DATA_DIR` (or `STL_DATA_DIR` fallback). Zero raw GRID files (`.zst`, `.jsonl`, `meta/`, `series.csv`) or event-level derived databases are ever stored inside this repository (enforced by `.gitignore` and verified automatically by `tests/test_export_and_compliance.py`).

### Verified Dataset Coverage (Default Public Export)
- **Circuits included:** VCT Americas 2025 (Kickoff, Stage 1, Stage 2) + Game Changers NA 2026 (Split 1, Split 2).
- **Volume:** **172** valid series, **416** valid finished games, **8,633** rounds, **226,674** ability casts (**22,846** Tier-1 placeable Sentinel casts, **224,608** spatial-supplement `quality == "ok"` casts = 99.1%), and **2,059** defense Operator rounds across **34** teams (**228** team-map profiles, **13** maps, **15** patches).
- **Cloud9 coverage disclosure:** **Cloud9** appears in VCT Americas 2025 (19 series, 45 maps); **Cloud9 GC** appears in Game Changers NA Split 2 2026 (9 series, 21 maps). Both are included for full Self-Scout analysis alongside all direct league rivals.

### Deterministic Parser Guarantees (`src/holdfast/ingest.py`)
1. **Index-first filtering:** Loads `val/series.csv` and `meta/games.csv` first, excluding `session_valid != True` and unfinished games.
2. **Multi-session separation:** Splits feed sessions cleanly at `grid-started-feed` boundaries.
3. **Undo (`!`) event reversion:** Reverts `series-!started-game`, `game-!started-round`, `player-!used-ability`, and `player-!killed-player`.
4. **Restarted round deduplication:** Keeps the latest completed attempt per `(session, game_id, round_number)`.
5. **Spatial supplement join:** Joins `val-ability-supplements/{seriesId}.jsonl.zst` on `grid_event_id` to attach interpolated 3D caster position and unit aim direction (`view` vector / yaw degrees). All coordinates are explicitly labeled as **caster position + aim direction** (never falsely claiming projectile landing coordinates).

---

## 2. Analytical Architecture

### Canonical Map Frame & Original Vector Map Outlines (Zero Riot Art)
For each map, `build_map_frames` derives a canonical defense-to-attack axis `u_fwd` from observed defender and attacker spawn centroids and its perpendicular lateral axis `u_lat`. Every position projects into:
- **Lateral lane:** `Left` / `Mid` / `Right`
- **Defensive depth:** `aggressive` (Front), `mid_anchor` (Anchor), `passive_deep` (Back)
- **Original map geometry:** Procedural 2D convex hull + lane corridors + zone centroids in normalized `[0, 1]` coordinates (zero Riot Games artwork).

### Core Modules
- **Placeable Utility (`utility.py`):** Deterministic density clustering of caster positions + circular mean yaw, prioritizing Sentinel placeables (`trapwire`, `alarmbot`, `trademark`, `razorvine`, `turret`, `sonic-sensor`, `cyber-cage`, `spycam`, `shear`, `barrier-mesh`, `nanoswarm`, `arc-rose`).
- **Operator & Odin Profiler (`operator_profile.py`):** Tracks freezetime possession, mid-round Operator pickups/transfers, primary/secondary holders, depth breakdown, lane breakdown, round time-window kills (`0-20s`, `20-40s`, `40s+`), first-blood rate, kills per Op round, and round win rate.
- **Joint 5v5 Defensive Setups (`setups.py`):** Clusters full 5-defender formations (`L-M-R`, e.g., `2-1-2`, `3-1-1`, `1-3-1`) paired with Sentinel placeable anchor lane and Operator anchor lane, plus stack rate and 5-player lane centroids.
- **League-Baseline Lift (`league_lift.py`):** Compares each team's habit against all *other* teams in the same `(circuit, map)` (excluding the target team from the baseline) with Wilson 95% confidence intervals and two-proportion z-scores, classifying every habit as `confirmed_tell`, `emerging_tendency`, `map_default`, or `low_sample`.
- **Anti-Strats & Cloud9 Self-Scout (`counter_strats.py`):** Deterministic coaching cards citing exact `k/n`, `lift_pp`, `z_score`, `wilson_ci_95`, temporal validation hit rate, and sample `(series_id, round_number)` evidence.

---

## 3. Strict Temporal Holdout Validation (Next-Match Backtest)

To verify that scouted habits actually repeat in the next match, `src/holdfast/temporal_eval.py` runs a strict chronological walk-forward evaluation across **555** out-of-sample team-map folds (zero future leakage: for every test series `S` at timestamp `T`, both the team prior and league baseline are trained exclusively on series with `scheduled_start < T` and `series_id != S`).

| Prediction Task | Sample Evaluated | Holdfast (Empirical Bayes) | Naive League Baseline | Delta |
| --- | ---: | ---: | ---: | ---: |
| **5v5 Defensive Setup Top-2 Hit Rate** | 5,851 rounds | **45.91%** | 43.92% | **+1.98 pp** |
| **5v5 Defensive Setup Brier Score** (lower is better) | 5,851 rounds | **0.6881** | 0.7145 | **-0.0264** |
| **Placeable Utility Zone Top-2 Hit Rate** | 4,979 casts | **49.89%** | 48.80% | **+1.08 pp** |
| **Operator Possession Brier Score** (lower is better) | 5,851 rounds | **0.1725** | 0.1743 | **-0.0018** |
| **Operator Lane Top-1 Hit Rate** (honest caveat) | 1,326 Op rounds | 45.70% | **46.61%** | -0.90 pp |

**Honest takeaway for coaches:** Team-specific 5v5 defensive setups, placeable Sentinel utility zones, and Operator buy rates all generalize out-of-sample above the league baseline. Single-round Operator *lane* selection is noisier match-to-match (-0.90 pp vs league), so Holdfast surfaces Operator lane habits as secondary context rather than over-claiming deterministic lane prediction.

---

## 4. JetBrains PyCharm 2025.3 + AI-Powered Workflow Story (Bonus Prize)

Holdfast was configured and audited with **JetBrains PyCharm 2025.3 (Build #PY-253.28294.336)** using a versioned `.idea/` project setup (`holdfast.iml`, `modules.xml`, `inspectionProfiles/Project_Default.xml`, and run configurations for `Holdfast Export Aggregates` and `Holdfast Pytest Suite`).

We ran PyCharm's real static analysis engine (`bin/inspect.sh`) directly on `src/holdfast/` before and after refactoring, archiving the machine-readable report in `docs/jetbrains-inspection.json`:

| PyCharm Inspection | Before Refactor | After Refactor | Concrete Fix Applied |
| --- | ---: | ---: | --- |
| `PyUnusedLocalInspection` | 5 | **0** | Removed 3 unused `map_name` parameters in `export_aggregates.py` league helpers and 2 dead variable initializations in `counter_strats.py`. |
| `PyShadowingNamesInspection` | 1 | **0** | Renamed shadowed lambda/comprehension variable `p -> prof` in `utility.py`. |
| `PyRedundantParenthesesInspection` | 4 | **0** | Cleaned redundant tuple return parentheses in `league_lift.py` and `models.py`. |
| `DuplicatedCode` | 4 | **2** | Extracted shared `MapFrame._clamp_unit` helper in `models.py`, eliminating duplicated coordinate-clamping logic. |
| `PyUnresolvedReferencesInspection` / `PyTypeCheckerInspection` | 0 | **0** | Clean typed dataclasses and imports across all 9 modules. |

Combining PyCharm's static code inspections with our 30-test `pytest` suite (covering GRID parser edge cases, zero-leakage temporal validation, and GRID license compliance) gave us a fast, deterministic loop from raw compressed GRID feeds to verified public aggregates.

### 4.1 The AI-assisted loop inside PyCharm

Holdfast was built by one developer working with an AI coding assistant, with **JetBrains PyCharm 2025.3** as the project IDE and the verification authority. The division of labour was deliberate:

1. **AI-assisted implementation.** The assistant drafted and iterated the nine Python modules in `src/holdfast/` (GRID ingestion, canonical map frames, placeable-utility clustering, Operator profiling, joint 5v5 setups, league-baseline lift, anti-strat cards, temporal evaluation and aggregate export), the static workbench in `docs/`, and the test suite. It also drafted the coaching copy, which was then checked line by line against the computed aggregates.
2. **PyCharm as the quality gate.** The checked-in project (`.idea/holdfast.iml`, `.idea/modules.xml`, `.idea/inspectionProfiles/Project_Default.xml`) and the two shared run configurations, `Holdfast Export Aggregates` and `Holdfast Pytest Suite`, made every AI-proposed change reproducible from the same IDE setup. PyCharm's own inspection engine, run headless with `bin/inspect.sh`, was executed before and after the refactoring pass; the machine-readable result is archived in `docs/jetbrains-inspection.json`.
3. **Tests as the acceptance rule.** No AI-generated analytical change was accepted unless the full `pytest` suite stayed green (**30/30**), including `test_temporal_validation_has_zero_future_leakage`, the GRID parser edge cases (undo events, restarted rounds, multi-session feeds, invalid series) and the GRID license-compliance checks.

### 4.2 What the loop caught and fixed (real `inspect.sh` telemetry)

The inspection pass turned review of AI-written code into a mechanical checklist instead of a manual read-through:

- `PyUnusedLocalInspection` **5 → 0**: 3 unused `map_name` parameters in `export_aggregates.py` league helpers and 2 dead variable initializations in `counter_strats.py`.
- `PyShadowingNamesInspection` **1 → 0**: shadowed comprehension variable `p` renamed to `prof` in `utility.py`.
- `PyRedundantParenthesesInspection` **4 → 0**: redundant tuple-return parentheses removed in `league_lift.py` and `models.py`.
- `DuplicatedCode` **4 → 2**: shared `MapFrame._clamp_unit` helper extracted in `models.py`. The 2 remaining findings are weak warnings inside `ingest.py` (lines 239–245 and 249–255) and are left documented rather than hidden.
- `PyUnresolvedReferencesInspection` and `PyTypeCheckerInspection`: **0 → 0**.

### 4.3 How it accelerated building and validating the 555-fold engine

The hardest correctness requirement was temporal honesty: for every test series `S` at time `T`, both the team prior and the league baseline had to be trained only on series with `scheduled_start < T` and `series_id != S`. The AI assistant made it fast to write the chronological walk-forward evaluator in `src/holdfast/temporal_eval.py`, to add the leakage guard test, and to re-run the evaluation after each change, while PyCharm inspections and `pytest` decided whether the change was correct. The result is the **555-fold** out-of-sample evaluation reported in Section 3, including the honest negative on Operator lane prediction (45.70% vs 46.61% league baseline), which was kept in the report instead of being tuned away.

The same loop produced the public workbench: aggregated JSON only (`docs/data/holdfast-aggregates.json`), zero raw GRID files in the repository, and a JetBrains & AI Workflow view in the live demo that shows the inspection table above.
