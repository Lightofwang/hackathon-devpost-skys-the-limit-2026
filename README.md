# DraftLens — LoL Macro Scouting & Fearless Draft Management System

DraftLens is a local, zero-cost macro scouting and Fearless Draft workbench tailored for competitive League of Legends coaches and analysts. It unifies pre-match scouting, objective control profiling, gold differential analysis, and multi-game Fearless Draft simulations with a deterministic local heuristic recommendation engine.

## Controlled Experiment Headline Results (`python3 experiment.py`)

| Strategy (280 BO5 games / 2,800 picks each) | Valid 5-Role Comp (All / G4–G5) | Mean Ally Synergy | Player Comfort Hit Rate | Mean Player Comfort | Recommend Latency (p50 / p95) | API Cost |
|---|---:|---:|---:|---:|---:|---:|
| `random_legal` (Baseline 1) | 5.54% / 5.80% | 0.0744 | 40.93% | 0.6905 | — | $0.00 |
| `global_wr_greedy` (Baseline 2: Tier-List) | 7.86% / 1.34% | 0.0767 | 43.46% | 0.6978 | — | $0.00 |
| `role_aware_wr_greedy` (Baseline 3: Role-Balanced Tier-List) | 83.93% / 59.82% | 0.0759 | 43.43% | 0.6976 | — | $0.00 |
| `role_aware_comfort_greedy` (Baseline 4: Role + Comfort Greedy) | 83.57% / 58.93% | 0.0748 | **76.11%** | **0.7802** | — | $0.00 |
| **`draftlens_heuristic` (`balanced`, This Project)** | **85.18% / 62.95%** | **0.1182** (+58.0% vs Baseline 4) | 56.82% | 0.7360 | **2.38 ms / 3.34 ms** | **$0.00** |

**Tactical Profile Ablation (same 280 BO5 games)**: Switching `?profile=` shifts the targeted objective measurably — `synergy` raises mean ally synergy from `0.1182` to **`0.1386`** (+82.6% vs `role_aware_wr_greedy`), `comfort` raises comfort hit rate from `56.82%` to **`73.61%`** (mean comfort `0.7749`, while still beating all baselines on synergy at `0.0964`), and `counter` achieves **`85.54%` / `63.84%`** valid 5-role comps (G4–G5).

**Side-Balanced Active-Ban + Active-Pick BO5 Head-to-Head (280 games / 1,400 picks & 1,400 bans per side)**:
- **vs `role_aware_wr_greedy` (`balanced`)**: **`89.64%` vs `84.64%`** valid 5-role comps, **`50.86%`** matchup winrate, **`+0.0483`** counter advantage, **`0.1145` vs `0.0602`** ally synergy (**+90.2%**), **`55.43%` vs `38.43%`** comfort hit rate, **`91.50%` vs `40.57%`** comfort ban denial, and **`0.00%` vs `30.71%`** wasted bans on Fearless-locked champions (Ban rec latency **1.28 ms p50 / 2.52 ms p95**).
- **vs stronger `role_aware_comfort_greedy` (`balanced` / `counter`)**: **`92.14%` (`93.57%`) vs `85.36%` (`85.71%`)** valid 5-role comps, **`50.60%` (`50.28%`)** matchup winrate, **`+0.0428` (`+0.0542`)** counter advantage, **`0.1215` (`0.0937`) vs `0.0667` (`0.0672`)** ally synergy, **`0.00%` vs `23.86%` (`20.64%`)** wasted Fearless bans. Baseline 4 achieves higher raw comfort hits (`65.00% vs 51.21%`) and `100.00%` raw comfort-pool bans, though `23.86%` of those bans targeted champions already locked by Fearless Draft (and ignoring synergy/counters yields a negative counter delta against DraftLens).

**Latency & Compliance**: Macro scouting (`GET /api/scout/{team_id}`) measured **1.28 ms p50 / 1.56 ms p95** (80 samples), and **224/224 (100%)** cross-game Fearless Draft duplicate-pick probes per strategy were rejected with HTTP 400.

**Method & Honest Disclosure**: All 5 strategies and 4 tactical profiles were evaluated on the exact same 56 ordered `(blue, red)` team-pair BO5 series (all 5 games/series with deterministic `blue/red/blue/red/blue` outcomes so every series enters Game 5 with 40 champions globally locked; identical seeded random bans avoiding locked picks in the main sweep) in an isolated temporary SQLite database (`8` fictional teams, `40` players, `60` champions, `3,540` symmetric matchup pairs). Because 10 bans in Game 5 remove half of the 20 unlocked champions, roles occasionally hit 0 remaining picks across all strategies in Games 4–5 (hence `< 100%` overall valid comp rate in BO5 vs `100%` in Games 1–3). **Scope & Limitations**: Data is locally seeded synthetic sample data (not live Riot/GRID telemetry), and matchup/comfort evaluations use the same seeded tables as the heuristic scorer (measuring multi-objective draft optimization rather than real-world pro match win rates). External API cost is **$0.00**. Re-run anytime with `python3 experiment.py` (writes `experiment_results.json`).

---

## System Highlights

1. **Zero External API Dependency**: Entirely self-contained with a local SQLite database, auto-seeded on cold start with 8 fictional teams, 40 players across 5 standard roles, 60 champions with role assignments and matchup summaries, and 120 historic match records.
2. **Role-Aware Pick, Opponent-Denial Ban & Tactical Profiles**: Evaluates Pick turns across unfilled allied roles (`TOP/JUG/MID/ADC/SUP`) using adjustable heuristic profiles (`balanced`, `synergy`, `counter`, `comfort`; default `0.35*WR + 0.25*Synergy + 0.25*Counter + 0.15*PlayerComfort`), skips Fearless-locked champions on **both** Pick and Ban turns (`0.00%` wasted bans), returns transparent 4-factor `score_breakdown` contributions, and supports live Blue-vs-Red board analysis (`GET /api/draft/{id}/analysis`) plus turn-level undo (`POST /api/draft/{id}/undo`).
3. **Strict Global Fearless Draft Enforcement**: Champions picked in earlier games of a series are globally locked from selection in subsequent games, validated directly by backend state transitions (`400 Bad Request`).
4. **Light Editorial Multi-View Interface**: Light colour scheme with top navigation across five views (Overview / Teams / Scouting / Draft / History) and collapsible mobile navigation (`<= 768px`), header series selector & game indicator, team style radar modal & recent 5 matches, HTML5 Canvas gold difference curves, objective timelines, series history strip, and JSON export for both scouting reports and draft histories.
5. **GRID Data Ready**: Pre-configured status endpoint (`GET /api/grid/status`) honestly reporting `mode: "sample-data"` and `grid_connected: false`.

---

## JetBrains Development Workflow

Built following an AI-assisted JetBrains toolchain:
- **PyCharm**: Used for backend REST API architecture, SQLite database schema design, and unit test suites.
- **WebStorm**: Used for single-page application structure, CSS design system, and HTML5 Canvas curve rendering.
- **AI Agent Orchestration**: Multi-phase design and testing automated with local verification loops.

---

## Quick Start

### 1. Requirements
- Python 3.10+ (tested on Python 3.14)
- FastAPI, Uvicorn, Pydantic, HTTPX

```bash
pip install -r requirements.txt
```

### 2. Start Application (Auto-Seeds Empty Database)
```bash
python3 -m uvicorn main:app --host 127.0.0.1 --port 8000
```
Open your browser at `http://127.0.0.1:8000`. (You can also run `python3 -m app.seed` manually; seeding is idempotent.)

---

## API Quick Reference & Curl Examples

### 1. Health & GRID Status
```bash
curl -s http://127.0.0.1:8000/api/health
# {"status": "ok"}
curl -s http://127.0.0.1:8000/api/grid/status
```

### 2. List Teams & Champions (with Matchup Matrix Summary)
```bash
curl -s "http://127.0.0.1:8000/api/teams?style=early-aggression"
curl -s "http://127.0.0.1:8000/api/champions?role=MID"
```

### 3. Generate & Export Macro Scouting Report
```bash
curl -s "http://127.0.0.1:8000/api/scout/t01?matches=5"
curl -s "http://127.0.0.1:8000/api/scout/t01/export?matches=5" -o scout-t01.json
```

### 4. Create Fearless Draft Session (BO3) & Run Draft
```bash
curl -s -X POST http://127.0.0.1:8000/api/draft \
  -H "Content-Type: application/json" \
  -d '{"blue_team_id": "t01", "red_team_id": "t02", "series_type": "BO3"}'

# Blue side Turn 0 Ban
curl -s -X POST http://127.0.0.1:8000/api/draft/<DRAFT_ID>/ban \
  -H "Content-Type: application/json" \
  -d '{"champion_id": "c001", "side": "blue"}'

# Query Top 3 Heuristic Recommendations (optional ?profile=balanced|synergy|counter|comfort)
curl -s -X POST "http://127.0.0.1:8000/api/draft/<DRAFT_ID>/recommend?profile=synergy"

# Live Blue vs Red Board Edge & Fearless Role Pool Health
curl -s "http://127.0.0.1:8000/api/draft/<DRAFT_ID>/analysis"

# Undo Last Turn (What-If Mock Drafting)
curl -s -X POST "http://127.0.0.1:8000/api/draft/<DRAFT_ID>/undo"

# Advance to Next Game (Series Progression)
curl -s -X POST http://127.0.0.1:8000/api/draft/<DRAFT_ID>/next-game \
  -H "Content-Type: application/json" \
  -d '{"winner": "blue"}'
```

---

## Automated Test Suite & Audit

Run full automated tests:
```bash
python3 -m unittest discover -s tests -p "test_*.py" -v
```
All 32 unit tests verify seed integrity, matrix symmetry, API contracts (including champion matchup summaries, role-slot Pick recommendations, opponent-denial Ban recommendations excluding Fearless-locked picks, tactical `?profile=` weights & score breakdowns, turn undo, live Blue-vs-Red draft analysis, honest `objective_timeline_is_estimated` flagging, and scout/draft JSON exports), 400 rejection on Fearless Draft duplicate picks, zero-emoji UI asset coverage, and `run.json` startup schema. See [COVERAGE.md](COVERAGE.md) and [JUDGES.md](JUDGES.md) for full details.
