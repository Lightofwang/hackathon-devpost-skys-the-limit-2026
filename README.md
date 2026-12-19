# DraftLens — LoL Macro Scouting & Fearless Draft Management System

DraftLens is a local, zero-cost macro scouting and Fearless Draft workbench tailored for competitive League of Legends coaches and analysts. It unifies pre-match scouting, objective control profiling, gold differential analysis, and multi-game Fearless Draft simulations with a deterministic local heuristic recommendation engine.

## Controlled Experiment Headline Results (`python3 experiment.py`)

| Strategy (168 BO3 games / 1,680 picks each) | Valid 5-Role Comp Rate | Mean Ally Synergy | Player Comfort Hit Rate | Mean Player Comfort | Recommend Latency (p50 / p95) | External API Cost |
|---|---:|---:|---:|---:|---:|---:|
| `random_legal` (Baseline 1) | 8.04% (3.43 roles) | 0.0736 | 41.37% | 0.6902 | — | $0.00 |
| `global_wr_greedy` (Baseline 2: Tier-List) | 11.90% (3.67 roles) | 0.0774 | 42.32% | 0.6930 | — | $0.00 |
| `role_aware_wr_greedy` (Baseline 3: Role-Balanced Tier-List) | **100.00%** (5.00 roles) | 0.0793 | 40.65% | 0.6897 | — | $0.00 |
| **`draftlens_heuristic` (This Project)** | **100.00%** (5.00 roles) | **0.1328** (+67.5% vs Role-Balanced) | **66.61%** (+26.0 pp) | **0.7643** | **1.99 ms / 2.43 ms** | **$0.00** |

**Side-Balanced Active-Ban + Pick Head-to-Head (`draftlens_heuristic` vs stronger `role_aware_wr_greedy` baseline, 168 BO3 games / 840 picks & 840 bans per side)**: DraftLens achieved **100.00%** valid 5-role comps on both sides, **50.36%** matchup winrate, **+0.0521** counter advantage, **0.1209 vs 0.0648** ally synergy (**+86.6%**), **67.02% vs 37.50%** comfort hit rate, and **98.33% vs 36.79%** opponent comfort ban denial rate (Ban recommendation latency **0.98 ms p50 / 2.35 ms p95**). Macro scouting (`GET /api/scout/{team_id}`) measured **0.75 ms p50 / 0.79 ms p95** (80 samples), and **112/112 (100%)** cross-game Fearless Draft duplicate-pick probes per strategy were rejected with HTTP 400.

**Method & Honest Disclosure**: All 4 strategies were evaluated on the exact same 56 ordered `(blue, red)` team-pair BO3 series (3 games/series, identical seeded random bans; deterministic `blue/red/blue` game outcomes so every series exercises Game 3 Fearless locks) in an isolated temporary SQLite database (`8` fictional teams, `40` players, `60` champions, `3,540` symmetric matchup pairs). **Scope & Limitations**: Data is locally seeded synthetic sample data (not live Riot/GRID telemetry), and matchup/comfort evaluations use the same seeded tables as the heuristic scorer (measuring multi-objective draft optimization rather than real-world pro match win rates). By default, Pick recommendations enforce standard 5-role (`TOP/JUG/MID/ADC/SUP`) slot coverage (`0.00%` role collision) unless all champions in unfilled roles are exhausted or `?role=` is explicitly specified. External API cost is **$0.00**. Re-run anytime with `python3 experiment.py` (writes `experiment_results.json`).

---

## System Highlights

1. **Zero External API Dependency**: Entirely self-contained with a local SQLite database, auto-seeded on cold start with 8 fictional teams, 40 players across 5 standard roles, 60 champions with role assignments and matchup summaries, and 120 historic match records.
2. **Role-Aware Pick & Opponent-Denial Ban Engine**: Evaluates Pick turns across unfilled allied roles (`TOP/JUG/MID/ADC/SUP`) using the weighted heuristic:
   $$\text{Score} = 0.35 \cdot \text{WinRate} + 0.25 \cdot \text{Synergy} + 0.25 \cdot \text{Counter} + 0.15 \cdot \text{PlayerComfort}$$
   and switches on Ban turns to score opponent comfort denial, enemy synergy disruption, and counter threats against allied picks—returning Top 3 recommendations with contextual Chinese explanations and Fearless role-scarcity alerts.
3. **Strict Global Fearless Draft Enforcement**: Champions picked in earlier games of a series are globally locked from selection in subsequent games, validated directly by backend state transitions (`400 Bad Request`).
4. **Interactive Single-Page Interface**: Esports dark theme with collapsible mobile navigation (`<= 768px`), header series selector & game indicator, team style radar modal & recent 5 matches, HTML5 Canvas gold difference curves, objective timelines, series history strip, and JSON export for both scouting reports and draft histories.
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

# Query Top 3 Heuristic Recommendations
curl -s -X POST http://127.0.0.1:8000/api/draft/<DRAFT_ID>/recommend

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
All 26 unit tests verify seed integrity, matrix symmetry, API contracts (including champion matchup summaries, role-slot Pick recommendations, opponent-denial Ban recommendations, and scout/draft JSON exports), 400 rejection on Fearless Draft duplicate picks, UI asset coverage, and `run.json` startup schema. See [COVERAGE.md](COVERAGE.md) and [JUDGES.md](JUDGES.md) for full details.
