# Judge Guide — DraftLens

## 1. Zero-Install / Hosted Demo Path
- There is no hosted cloud deployment; DraftLens is intentionally designed as a **100% local, zero-paid-API, zero-build-step** application (FastAPI + SQLite + native HTML/CSS/JS).
- All 8 teams, 40 players, 60 champions, 120 matches, and 3,540 matchup pairs are bundled locally and auto-seeded on first server startup (`main.py::lifespan`), requiring no external credentials or npm build.

## 2. One-Command Local Run
From the repository root:
```bash
pip install -r requirements.txt && python3 -m uvicorn main:app --host 127.0.0.1 --port 8000
```
Or execute via `run.json` (`health_url`: `/api/health`):
- `http://127.0.0.1:8000/` — Full Single-Page Application (Overview, Teams & Style Radar, Macro Scouting + JSON Export, Fearless Draft Simulator + Top 3 Recommendations, Series History).
- `http://127.0.0.1:8000/api/health` — Returns `{"status": "ok"}`.

## 3. Deep-Dive Path & Verification

### Key Files
- **Entrypoint & Auto-Seed**: [`main.py`](main.py) (`lifespan`, `/api/health`, `/api/grid/status`) and [`run.json`](run.json)
- **Database & Seed Data**: [`app/db.py`](app/db.py), [`app/seed.py`](app/seed.py)
- **Core Business Logic**:
  - [`app/services/scout.py`](app/services/scout.py) — Single-team macro scouting aggregation, 15m gold curve, objective timeline with honest `objective_timeline_is_estimated` flag, and pre-match head-to-head briefing (`generate_matchup_scout`) with perspective-inverted H2H history, macro deltas, 5-role comfort/contested matrix, and Top 3 target ban blueprint
  - [`app/services/draft.py`](app/services/draft.py) — 20-turn draft state machine, global Fearless Draft lock enforcement, turn undo (`undo_last_action`), live board analysis (`get_draft_analysis`), and history `series_summary`
  - [`app/services/recommend.py`](app/services/recommend.py) — Role-aware Pick recommender, opponent-denial Ban recommender (skipping Fearless-locked champs on both turns), Fearless self-choke ban guard, lethal role-pinch bans, scarce-role pick protection (`?scarcity_guard=`), tactical profiles (`balanced`/`synergy`/`counter`/`comfort`), and exact 4-factor `score_breakdown`
- **HTTP Routers**: [`app/routers/teams.py`](app/routers/teams.py), [`app/routers/scout.py`](app/routers/scout.py), [`app/routers/draft.py`](app/routers/draft.py)
- **Frontend SPA**: [`static/index.html`](static/index.html), [`static/js/api.js`](static/js/api.js), [`static/js/app.js`](static/js/app.js), [`static/css/style.css`](static/css/style.css)
- **Spec Audit & Tests**: [`COVERAGE.md`](COVERAGE.md), [`tests/test_seed.py`](tests/test_seed.py), [`tests/test_api.py`](tests/test_api.py)

### Verify Automated Tests
```bash
python3 -m unittest discover -s tests -p "test_*.py" -v
```
Expected: `Ran 35 tests` — `OK`.

### Verify Controlled Experiment
```bash
python3 experiment.py
```
Runs against an isolated temporary SQLite database (BO5, 280 games / 2,800 picks per strategy across 56 ordered pairs), compares `random_legal`, `global_wr_greedy`, `role_aware_wr_greedy`, `role_aware_comfort_greedy`, `role_aware_comfort_scarcity_greedy`, `draftlens_no_guard`, and `draftlens_heuristic` plus 4-profile ablation and 5 active-ban/active-pick BO5 head-to-head suites, benchmarks single-team and H2H matchup scouting latencies, verifies 224/224 Fearless Draft duplicate rejections per strategy and `0.00%` wasted / self-choke bans, and writes [`experiment_results.json`](experiment_results.json).
