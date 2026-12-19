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
  - [`app/services/scout.py`](app/services/scout.py) — Macro scouting aggregation, 15m gold curve, comp preference (`_infer_comp_preference`), objective timeline
  - [`app/services/draft.py`](app/services/draft.py) — 20-turn draft state machine & global Fearless Draft lock enforcement
  - [`app/services/recommend.py`](app/services/recommend.py) — Role-aware Pick recommender (`0.35*WR + 0.25*Syn + 0.25*Cnt + 0.15*Comfort`) & opponent-denial Ban recommender with Fearless scarcity alerts
- **HTTP Routers**: [`app/routers/teams.py`](app/routers/teams.py), [`app/routers/scout.py`](app/routers/scout.py), [`app/routers/draft.py`](app/routers/draft.py)
- **Frontend SPA**: [`static/index.html`](static/index.html), [`static/js/api.js`](static/js/api.js), [`static/js/app.js`](static/js/app.js), [`static/css/style.css`](static/css/style.css)
- **Spec Audit & Tests**: [`COVERAGE.md`](COVERAGE.md), [`tests/test_seed.py`](tests/test_seed.py), [`tests/test_api.py`](tests/test_api.py)

### Verify Automated Tests
```bash
python3 -m unittest discover -s tests -p "test_*.py" -v
```
Expected: `Ran 26 tests` — `OK`.

### Verify Controlled Experiment
```bash
python3 experiment.py
```
Runs in ~26 seconds against an isolated temporary SQLite database, compares `random_legal`, `global_wr_greedy`, `role_aware_wr_greedy`, and `draftlens_heuristic` across 168 BO3 games (1,680 picks/strategy) plus 168 active-ban/active-pick head-to-head games, benchmarks scouting/recommendation latencies, verifies 112/112 Fearless Draft duplicate rejections per strategy, and writes [`experiment_results.json`](experiment_results.json).
