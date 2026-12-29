<p align="center"><img src="media/readme-hero.jpg" alt="Holdfast live workbench: VALORANT tactical scouting on GRID data" width="100%"></p>

<p align="center"><strong>VALORANT scouting for Cloud9: where rivals anchor Sentinels, when their Operator strikes, and where Cloud9 itself is predictable.</strong></p>

<p align="center">
  <a href="https://silizabusiness.github.io/holdfast/"><img src="https://img.shields.io/badge/Live_demo-0ea5e9?style=for-the-badge" alt="Live demo"></a>
  <a href="https://github.com/silizabusiness/holdfast/releases/download/v1.0.0/holdfast-demo.mp4"><img src="https://img.shields.io/badge/Video-Watch_demo_MP4-e11d48?style=for-the-badge" alt="Demo video"></a>
  <a href="https://github.com/silizabusiness/holdfast/blob/main/METHODOLOGY.md"><img src="https://img.shields.io/badge/Methodology-38bdf8?style=for-the-badge" alt="Methodology"></a>
  <a href="https://github.com/silizabusiness/holdfast/blob/main/docs/jetbrains-inspection.json"><img src="https://img.shields.io/badge/PyCharm_inspections-21a366?style=for-the-badge" alt="PyCharm inspections"></a>
</p>

**Demo video:** [https://github.com/silizabusiness/holdfast/releases/download/v1.0.0/holdfast-demo.mp4](https://github.com/silizabusiness/holdfast/releases/download/v1.0.0/holdfast-demo.mp4)

### Verify in 30 seconds

| # | Check | Open | What you should see |
|---|---|---|---|
| 1 | Live workbench | [silizabusiness.github.io/holdfast](https://silizabusiness.github.io/holdfast/) | Tactical command, anti-strat and self-scout, Operator and Sentinel lab, walk-forward validation and the JetBrains workflow view |
| 2 | Methodology | [METHODOLOGY.md](https://github.com/silizabusiness/holdfast/blob/main/METHODOLOGY.md) | Data scope, league baselines, significance tests and the walk-forward design |
| 3 | JetBrains inspection telemetry | [docs/jetbrains-inspection.json](https://github.com/silizabusiness/holdfast/blob/main/docs/jetbrains-inspection.json) | PyCharm inspection results recorded for the project |
| 4 | Pitch deck (PDF) | [holdfast-pitch-deck.pdf](https://silizabusiness.github.io/holdfast/profile/holdfast-pitch-deck.pdf) | The submission deck |

---

<p align="center">
  <img src="docs/logo.png" alt="Holdfast 3D Studio Emblem" width="128" />
</p>

<h1 align="center">HOLDFAST</h1>

<p align="center">
  <strong>VALORANT Tactical Scouting, Anti-Strat &amp; Self-Scout Workbench for Cloud9</strong><br/>
  Built for the <strong>Cloud9 × JetBrains Hackathon (Category 1 — VALORANT / Game Changers)</strong>
</p>

<p align="center">
  <a href="https://silizabusiness.github.io/holdfast/"><strong>Live Interactive Workbench</strong></a> ·
  <a href="docs/profile/holdfast-pitch-deck.pdf"><strong>Pitch Deck (PDF)</strong></a> ·
  <a href="https://github.com/silizabusiness/holdfast/releases/tag/v1.0.0"><strong>Demo Video &amp; Release v1.0.0</strong></a> ·
  <a href="METHODOLOGY.md"><strong>Methodology</strong></a>
</p>

---

## Executive Summary

**Holdfast** is an end-to-end VALORANT defensive scouting and anti-strat workbench engineered for **Cloud9** and **Cloud9 GC** coaching staffs on the official **GRID Sky's The Limit 2026** dataset (**172 series**, **416 finished games**, **8,633 rounds**, **226,674 ability casts**, **22,846 Tier-1 Sentinel placeable casts**, and **2,059 defense Operator rounds** across **34 teams** and **13 maps**).

Unlike generic stat dashboards, Holdfast answers the exact questions coaches need before a match:
1. **Where do rivals anchor Sentinel placeables — and where are they aiming?** Interpolated caster positions + unit sightline aim-yaw vectors (99.1% spatial supplement match rate) with zero false claims of projectile landing coordinates.
2. **When and where does the opponent's Operator strike?** Player-level Operator profiles segmented by round-clock windows (`0–20s`, `20–40s`, `40s+`), hold depth, lane split, pickups/transfers, and Odin rounds.
3. **What 5v5 defensive setups actually deviate from the league norm?** Every tendency is scored against its circuit **League Baseline** with exact `k/n`, `+pp` lift, two-proportion `z-score`, and **Wilson 95% confidence intervals**.
4. **Do these scouting reads hold up on the next unseen match?** Verified via **555 strict chronological walk-forward folds** (train strictly earlier series → test next unseen series, zero future leakage).
5. **Where are Cloud9 and Cloud9 GC exposed to rival anti-strats?** Dedicated **Self-Scout Exposure Mode** surfacing Cloud9's own predictable tells alongside rival playbooks, with one-click Markdown & JSON coaching brief export.

---

## Verified Scouting Highlights (Real GRID Data)

### Cloud9 & Cloud9 GC Self-Scout Exposures
| Team | Map | Exposure Signal | Sample | Lift vs League | z-score |
| --- | --- | --- | ---: | ---: | ---: |
| **Cloud9 GC** | Ascent | Repeated Sentinel Placeables in `Right-Anchor` | 8 / 9 (88.9% vs 16.1%) | **+72.8 pp** | 5.34 |
| **Cloud9 GC** | Split | Repeated Sentinel Placeables in `Mid-Front` | 10 / 19 (52.6% vs 17.4%) | **+35.2 pp** | 3.54 |
| **Cloud9** | Bind | Predictable Operator Rhythm (`OXY` on Raze) | 12 / 24 (50.0% vs 19.6%) | **+30.4 pp** | 3.53 |
| **Cloud9 GC** | Pearl | Repeated Sentinel Placeables in `Right-Back` | 12 / 19 (63.2% vs 35.9%) | **+27.3 pp** | 2.34 |

### Top Rival Anti-Strats (VCT Americas & Game Changers NA)
| Rival | Map | Actionable Anti-Strat | Sample | Lift vs League | z-score |
| --- | --- | --- | ---: | ---: | ---: |
| **KRÜ Esports** | Icebox | Pre-clear Killjoy Alarmbot / Sentinel placeables in `Mid-Front` | 32 / 43 (74.4% vs 13.8%) | **+60.6 pp** | **8.76** |
| **Evil Geniuses** | Pearl | Budget shock/nade for `Right-Front` Sentinel placeables | 46 / 51 (90.2% vs 38.2%) | **+52.0 pp** | **7.04** |
| **G2 Esports** | Icebox | Pre-clear Sentinel utility anchored in `Mid-Anchor` | 9 / 12 (75.0% vs 22.3%) | **+52.7 pp** | **4.16** |
| **Wadadaa** | Lotus | Counter `Right-Front` placeable trap setups | 20 / 23 (87.0% vs 30.8%) | **+56.1 pp** | **5.49** |

---

## 555-Fold Strict Walk-Forward Validation (Zero Future Leakage)

Every metric below is computed strictly out-of-sample across **555 chronological holdout folds** (**5,851 defense rounds**, **4,979 unseen placeable casts**):

| Benchmark | Holdfast | League Baseline | Delta | Interpretation |
| --- | ---: | ---: | ---: | --- |
| **5v5 Setup Top-2 Accuracy** | **45.91%** | 43.92% | **+1.98 pp** | Outperforms league norm on next-series formations |
| **5v5 Setup Brier Score** (lower is better) | **0.6881** | 0.7145 | **−0.0264** | Substantially sharper probability calibration |
| **Placeable Utility Top-2 Accuracy** | **49.89%** | 48.80% | **+1.08 pp** | Sticky Sentinel anchor zones transfer across series |
| **Operator Presence Brier** (lower is better) | **0.1725** | 0.1743 | **−0.0018** | Better next-match Operator buy/presence probability |
| **Operator Lane Top-1** *(honest report)* | 45.70% | **46.61%** | −0.90 pp | Pro AWPers intentionally rotate lanes round-to-round; surfaced honestly rather than overfit |

---

## JetBrains PyCharm 2025.3 + AI Workflow Story ($1,000 Bonus Track)

Holdfast was engineered with an integrated **AI + JetBrains PyCharm 2025.3** loop, backed by checked-in `.idea/` run configurations, a shared inspection profile (`.idea/inspectionProfiles/Project_Default.xml`), and real headless inspection telemetry (`docs/jetbrains-inspection.json`) generated via:

```bash
pycharm/bin/inspect.sh <project> .idea/inspectionProfiles/Project_Default.xml <out> -d src -format json -v1
```

| PyCharm Inspection (`src/holdfast/`, 9 modules) | Pass 1 (Before) | Pass 2 (After) | Concrete Fix |
| --- | ---: | ---: | --- |
| `PyUnusedLocalInspection` | 5 | **0** | Removed unused `map_name` params in `export_aggregates.py` and dead vars in `counter_strats.py` |
| `PyShadowingNamesInspection` | 1 | **0** | Renamed shadowed comprehension variable `p → prof` in `utility.py` |
| `PyRedundantParenthesesInspection` | 4 | **0** | Simplified tuple returns in `league_lift.py` and `models.py` |
| `DuplicatedCode` | 4 | **2** | Extracted shared `MapFrame._clamp_unit` in `models.py` (2 intentional weak warnings documented in `ingest.py`) |
| `PyUnresolvedReferencesInspection` / `PyTypeCheckerInspection` | 0 | **0** | Typed dataclasses & clean imports across all 9 modules |

---

## GRID Data License Compliance & Original Vector Maps

- **Zero raw GRID files in repository:** Raw `.zst`, `.jsonl`, `meta/`, and `series.csv` files are strictly read from an external `GRID_DATA_DIR`, blocked by `.gitignore`, and enforced automatically by `tests/test_export_and_compliance.py`.
- **Zero Riot Games artwork:** All 13 tactical map canvases are original procedural SVG vector geometries (convex hull, lane corridors, DEF → ATK canonical axis) derived solely from aggregated normalized play bounds.

---

## Reproducible Commands

```bash
# 1. Install package & dev dependencies
pip install -e ".[dev]"

# 2. Run the full 30-test verification & GRID compliance suite
pytest -v

# 3. Regenerate public aggregates from an external GRID dataset directory
GRID_DATA_DIR=/path/to/grid-valorant python -m holdfast.export_aggregates --out docs/data/holdfast-aggregates.json

# 4. Serve the interactive studio workbench locally
python -m http.server 8000 --directory docs
```

---

## License

MIT License — see [LICENSE](LICENSE). Official esports telemetry aggregated under the Sky's The Limit 2026 GRID Data License terms.
