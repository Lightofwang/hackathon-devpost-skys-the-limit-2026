# DraftLens — LoL Macro Scouting & Fearless Draft Management System

DraftLens is a local, zero-cost macro scouting and Fearless Draft workbench tailored for competitive League of Legends coaches and analysts. It unifies pre-match scouting, objective control profiling, gold differential analysis, and multi-game Fearless Draft simulations with a deterministic local heuristic recommendation engine.

## Controlled Experiment Headline Results (`python3 experiment.py`)

| Strategy (280 BO5 games / 2,800 picks each) | Valid 5-Role Comp (All / G4–G5 / G5) | Mean Ally Synergy | Player Comfort Hit Rate | Mean Player Comfort | Recommend Latency (p50 / p95) | API Cost |
|---|---:|---:|---:|---:|---:|---:|
| `random_legal` (Baseline 1) | 5.54% / 5.80% / 7.14% | 0.0744 | 41.46% | 0.6911 | — | $0.00 |
| `global_wr_greedy` (Baseline 2: Tier-List) | 7.86% / 1.34% / 2.68% | 0.0767 | 40.21% | 0.6887 | — | $0.00 |
| `role_aware_wr_greedy` (Baseline 3: Role Tier-List) | 83.93% / 59.82% / 22.32% | 0.0759 | 39.64% | 0.6863 | — | $0.00 |
| `role_aware_comfort_greedy` (Baseline 4: Role + Comfort) | 83.75% / 59.38% / 24.11% | 0.0762 | **76.04%** | **0.7799** | — | $0.00 |
| `role_aware_comfort_scarcity_greedy` (Baseline 5: + Scarcity Guard) | 85.18% / 62.95% / 30.36% | 0.0766 | 75.82% | 0.7796 | — | $0.00 |
| `draftlens_no_guard` (Ablation: `scarcity_guard=False`) | 83.75% / 59.38% / 21.43% | **0.1181** | 56.18% | 0.7353 | 2.33 ms / 2.80 ms | $0.00 |
| **`draftlens_heuristic` (`balanced`, `scarcity_guard=True`, This Project)** | **87.14% / 67.86% / 37.50%** | 0.1165 (+52.1% vs Baseline 5) | 56.36% | 0.7355 | **2.42 ms / 3.97 ms** | **$0.00** |

**Tactical Profile Ablation (same 280 BO5 games, `scarcity_guard=True`)**: Switching `?profile=` shifts the targeted objective measurably — `synergy` raises mean ally synergy from `0.1165` to **`0.1392`** (+81.7% vs Baseline 5), `comfort` raises comfort hit rate from `56.36%` to **`72.68%`** (mean comfort `0.7735`, synergy `0.0967`), and `counter` keeps `85.71% / 64.29% / 34.82%` valid comps while boosting counter advantage in H2H.

**Side-Balanced Active-Ban + Active-Pick BO5 Head-to-Head (280 games / 1,400 picks & 1,400 bans per side)**:
- **Scarcity-Guard Ablation vs `role_aware_comfort_greedy` (`balanced`)**: Enabling `scarcity_guard` eliminates self-choking bans (**`3.57%` → `0.00%`**), jumps valid 5-role comps from **`88.57%` → `99.29%`**, jumps **Game 5 valid comps from `44.64%` → `96.43%`** (vs `23.21%` baseline), and raises lethal role-pinch bans **`27` → `43`** (vs `1` baseline) — with `0.00%` wasted Fearless bans (vs `21.57%` baseline), `0.1196 vs 0.0684` ally synergy, and `+0.0442` counter advantage (Ban rec latency **2.06 ms p50 / 4.21 ms p95**).
- **vs `role_aware_wr_greedy` (`balanced`, guarded)**: **`100.00%` vs `85.36%`** valid 5-role comps (**`100.00%` vs `26.79%` in Game 5**), **`42` vs `0`** lethal pinch bans, **`50.55%`** matchup WR, **`+0.0490`** counter advantage, **`0.1175` vs `0.0680`** ally synergy, **`93.29%` vs `28.79%`** comfort ban denial, **`0.00%` vs `31.21%`** wasted Fearless bans, and **`0.00%`** self-choke bans.
- **vs strongest Fearless-aware `role_aware_comfort_scarcity_greedy` (`balanced` / `counter`)**: **`90.36%` (`92.14%`) vs `86.43%` (`87.50%`)** valid comps (**`51.79%` (`60.71%`) vs `39.29%` in Game 5**), **`38` (`34`) vs `25` (`21`)** lethal pinch bans, **`50.46%` (`50.29%`)** matchup WR, **`+0.0430` (`+0.0528`)** counter advantage, **`0.1180` (`0.0960`) vs `0.0685` (`0.0757`)** ally synergy; both sides achieve **`0.00%`** wasted Fearless and self-choke bans. Baseline 5 still scores higher raw comfort hits (`66.36% vs 47.29%`) and comfort ban denials (`94.00% vs 73.36%`) because it ignores synergy and counters completely.

**Latency & Compliance**: Single-team scouting (`GET /api/scout/{team_id}`) measured **0.85 ms p50 / 0.91 ms p95** (80 samples); head-to-head matchup prep (`GET /api/scout/matchup`) measured **3.14 ms p50 / 3.22 ms p95** (56 ordered pairs). **224/224 (100%)** cross-game Fearless Draft duplicate-pick probes per strategy were rejected with HTTP 400.

**Method & Honest Disclosure**: All 6 strategies (plus `draftlens_no_guard` ablation) and 4 tactical profiles were evaluated on the exact same 56 ordered `(blue, red)` team-pair BO5 series (all 5 games/series with deterministic `blue/red/blue/red/blue` outcomes so every series enters Game 5 with 40 champions globally locked; identical seeded random bans avoiding locked picks in the main sweep) in an isolated temporary SQLite database (`8` fictional teams, `40` players, `60` champions, `3,540` symmetric matchup pairs). Because 10 random bans in Game 5 remove half of the 20 unlocked champions, roles can still hit 0 remaining picks mathematically across all strategies in the main sweep (`37.50%` G5 valid comps vs `100.00%` in G1–G3), whereas under active drafting DraftLens reaches `96.43%–100.00%` G5 valid comps against unguarded baselines and `51.79%–60.71%` against the scarcity-guarded baseline. **Scope & Limitations**: Data is locally seeded synthetic sample data (not live Riot/GRID telemetry), and matchup/comfort evaluations use the same seeded tables as the heuristic scorer (measuring multi-objective draft optimization rather than real-world pro match win rates). Note: `generate_players` samples comfort pools without a fixed seed per run, so exact baseline comfort hit rates shift slightly across re-seeds while all strategies within a run share identical tables. External API cost is **$0.00**. Re-run anytime with `python3 experiment.py` (writes `experiment_results.json`).

---

## System Highlights

1. **Zero External API Dependency**: Entirely self-contained with a local SQLite database, auto-seeded on cold start with 8 fictional teams, 40 players across 5 standard roles, 60 champions with role assignments and matchup summaries, and 120 historic match records.
2. **Role-Aware Pick, Opponent-Denial Ban, Fearless Scarcity Guard & Tactical Profiles**: Evaluates Pick turns across unfilled allied roles (`TOP/JUG/MID/ADC/SUP`) with adjustable profiles (`balanced`, `synergy`, `counter`, `comfort`), skips Fearless-locked champions on **both** Pick and Ban turns (`0.00%` wasted bans), guards Ban turns against self-choking open allied roles (`0.00%` self-choke bans), prioritizes lethal role-pinch Bans & `remaining == 1` Pick rescues, returns transparent 4-factor `score_breakdown` contributions, and supports live Blue-vs-Red board analysis (`GET /api/draft/{id}/analysis`) plus turn-level undo (`POST /api/draft/{id}/undo`).
3. **Pre-Match Head-to-Head Scouting Prep (`GET /api/scout/matchup`)**: Side-by-side comparison of our team vs opponent with direct H2H history (perspective-inverted), macro deltas (`gold@15`, vision, dragon/herald/baron, FB%), timing-window clash narrative, 5-role comfort/contested matrix, Top 3 pre-series target ban blueprint, JSON export, and one-click handoff into the Draft simulator.
4. **Strict Global Fearless Draft Enforcement**: Champions picked in earlier games of a series are globally locked from selection in subsequent games, validated directly by backend state transitions (`400 Bad Request`).
5. **Light Editorial Multi-View Interface**: Light colour scheme with top navigation across five views (Overview / Teams / Scouting [Single + H2H] / Draft / History) and collapsible mobile navigation (`<= 768px`), header series selector & game indicator, team style radar modal & recent 5 matches, HTML5 Canvas gold difference curves, objective timelines, compact archive replay rows, and JSON export.
6. **GRID Data Ready**: Pre-configured status endpoint (`GET /api/grid/status`) honestly reporting `mode: "sample-data"` and `grid_connected: false`.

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

### 3. Generate & Export Macro Scouting Report (Single Team or H2H Matchup Prep)
```bash
curl -s "http://127.0.0.1:8000/api/scout/t01?matches=5"
curl -s "http://127.0.0.1:8000/api/scout/t01/export?matches=5" -o scout-t01.json
curl -s "http://127.0.0.1:8000/api/scout/matchup?team_id=t01&opponent_id=t02&matches=10"
curl -s "http://127.0.0.1:8000/api/scout/matchup/export?team_id=t01&opponent_id=t02&matches=10" -o matchup-t01-vs-t02.json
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
All 35 unit tests verify seed integrity, matrix symmetry, API contracts (including champion matchup summaries, H2H matchup scouting perspective inversion & 0-meeting fallback, role-slot Pick recommendations, Fearless self-choke ban guard, lethal role-pinch ban targeting, scarce-role pick protection, tactical `?profile=` weights & score breakdowns, turn undo, live Blue-vs-Red draft analysis, honest `objective_timeline_is_estimated` flagging, and scout/matchup/draft JSON exports), 400 rejection on Fearless Draft duplicate picks, zero-emoji UI asset coverage, and `run.json` startup schema. See [COVERAGE.md](COVERAGE.md) and [JUDGES.md](JUDGES.md) for full details.
