# DraftLens — Project Implementation Result

## Overview

- **Project**: DraftLens — LoL Macro Scouting & Fearless Draft Management System
- **Category**: Category 2: LoL Macro Scouting & Draft Management System
- **Entry Slug**: `devpost-skys-the-limit-2026`
- **Tech Stack**: Python 3.11/3.14 + FastAPI + SQLite3 + Vanilla HTML5/CSS3/ES6 (Zero build step)
- **External API Dependencies**: 0 (Fully self-contained local SQLite storage and deterministic heuristic computation)

---

## What Was Built

### 1. Data Layer (`app/db.py`, `app/seed.py`)
- SQLite schema with 6 relational tables: `teams`, `players`, `champions`, `matches`, `matchups`, `drafts`.
- Idempotent seed data generator providing:
  - **8 Fictional Teams**: Across tactical styles (`early-aggression`, `late-macro`, `skirmish`).
  - **40 Players**: 5 players per team mapped to standard roles (`TOP`, `JUG`, `MID`, `ADC`, `SUP`) with comfort champion pools and KDA stats.
  - **60 Champions**: 12 champions per role with balanced win rates, pick rates, and distinct aesthetic palettes.
  - **120 Match Records**: Complete with duration, first blood flags, vision scores, neutral objectives (dragons, barons, heralds, towers), and time-stamped gold differential curves (minutes 5, 10, 15, 20, 25, 30).
  - **3,540 Matchup Pairs**: Mathematical symmetry enforced ($WinRate_{A,B} + WinRate_{B,A} = 1.0$, $Synergy_{A,B} = Synergy_{B,A}$, $Counter_{A,B} = -Counter_{B,A}$).

### 2. REST API Endpoints (`app/routers/`)
- `GET /api/health`: Health status.
- `GET /api/grid/status`: GRID official telemetry readiness status (`mode: sample-data`).
- `GET /api/teams` & `GET /api/teams/{id}`: Roster lookup, style filtering, and match histories.
- `GET /api/players`: Role-based player pool search.
- `GET /api/matches`: Match history with pagination.
- `GET /api/champions`: Champion pool filtering by role.
- `GET /api/scout/{team_id}`: Macro scouting report aggregation.
- `POST /api/draft`: Series creation (`BO1`, `BO3`, `BO5`).
- `GET /api/draft/{id}`: Live session state inspection.
- `POST /api/draft/{id}/ban`: Turn-validated champion ban.
- `POST /api/draft/{id}/pick`: Turn-validated champion pick with Fearless rule enforcement.
- `POST /api/draft/{id}/recommend`: Real-time heuristic candidate scoring.
- `POST /api/draft/{id}/next-game`: Multi-game series advancement and global pool locking.
- `GET /api/draft/{id}/history`: Completed series retrospective.

### 3. Core Business Engines (`app/services/`)
- **Macro Scouting Engine (`app/services/scout.py`)**:
  - Aggregates neutral objective rates (dragon, herald, baron).
  - Computes 15-minute gold differential and builds average gold curve.
  - Generates Chinese tactical style analysis templates based on statistical thresholds.
  - Identifies top 5 signature champion preferences for target opponents.
- **Fearless Draft State Machine (`app/services/draft.py`)**:
  - Full 20-turn competitive draft sequence (10 bans, 10 picks across alternating phases).
  - Enforces turn ownership, action types, and single-game selection exclusivity.
  - Enforces global **Fearless Draft** rule: Any champion selected in earlier games of a series is locked across all future games, returning HTTP 400 (`champion already picked in this series (Fearless Draft)`).
  - Coordinates multi-game series progression (BO3/BO5) and game win tracking.
- **Local Heuristic Recommendation Engine (`app/services/recommend.py`)**:
  - Deterministic evaluation using:
    $$Score = 0.35 \times WinRate + 0.25 \times Synergy + 0.25 \times Counter + 0.15 \times PlayerComfort$$
  - Returns Top 3 candidate champions in descending score order with actionable explanations.
  - Automatically filters out all banned, selected, and Fearless-locked champions.

### 4. Esports Web Interface (`static/`)
- **Esports Dark Theme**: Custom modern dark theme with glowing neon side indicators and responsive navigation.
- **5 Comprehensive Views**:
  1. *Overview*: Macro league metrics and recent match log.
  2. *Teams & Rosters*: Card grid with style filters and detail modal displaying player champion pools and recent form.
  3. *Macro Scouting*: Interactive query panel, objective progress bars, and custom HTML5 Canvas gold difference chart.
  4. *Fearless Draft Simulator*: Interactive Ban/Pick board, real-time turn pulse banner, live champion search/role filter grid, Fearless locked badges, Top 3 recommendation panel, and post-game transition controls.
  5. *Series History*: Review of past series drafts with per-game rosters.
- **Toast Notifications**: Chinese floating toast notifications for user interactions and validation errors.

---

## How to Run

### Installation
```bash
cd projects/devpost-skys-the-limit-2026
pip install -r requirements.txt
```

### Database Initialization
```bash
python3 -m app.seed
```

### Start Server
```bash
uvicorn main:app --host 0.0.0.0 --port 8000 --reload
```
Navigate to `http://127.0.0.1:8000` to interact with the full single-page application.

---

## Test Results

### 1. Automated Unit Test Suite
Ran via `python3 -m unittest discover -s tests -p "test_*.py" -v`:

```
test_champions_endpoint (test_api.TestDraftLensAPI.test_champions_endpoint) ... ok
test_draft_session_and_recommendations (test_api.TestDraftLensAPI.test_draft_session_and_recommendations) ... ok
test_fearless_draft_rule_across_games (test_api.TestDraftLensAPI.test_fearless_draft_rule_across_games) ... ok
test_grid_status (test_api.TestDraftLensAPI.test_grid_status) ... ok
test_health_check (test_api.TestDraftLensAPI.test_health_check) ... ok
test_matches_endpoint (test_api.TestDraftLensAPI.test_matches_endpoint) ... ok
test_players_endpoint (test_api.TestDraftLensAPI.test_players_endpoint) ... ok
test_scout_report (test_api.TestDraftLensAPI.test_scout_report) ... ok
test_static_assets (test_api.TestDraftLensAPI.test_static_assets) ... ok
test_team_detail_and_404 (test_api.TestDraftLensAPI.test_team_detail_and_404) ... ok
test_teams_list_and_filter (test_api.TestDraftLensAPI.test_teams_list_and_filter) ... ok
test_champion_role_distribution (test_seed.TestSeedIntegrity.test_champion_role_distribution) ... ok
test_entity_counts (test_seed.TestSeedIntegrity.test_entity_counts) ... ok
test_idempotence (test_seed.TestSeedIntegrity.test_idempotence) ... ok
test_matchup_matrix_symmetry (test_seed.TestSeedIntegrity.test_matchup_matrix_symmetry) ... ok
test_team_roster_composition (test_seed.TestSeedIntegrity.test_team_roster_composition) ... ok

----------------------------------------------------------------------
Ran 16 tests in 0.69s

OK
```

### 2. Performance Verification
Measured over 25 samples on local test runner:
- **Macro Scouting API (`GET /api/scout/t01?matches=5`)**:
  - $p_{50}$: 5.94 ms
  - $p_{95}$: 7.10 ms (Specification requirement: $< 200$ ms)
- **Heuristic Recommendation API (`POST /api/draft/{id}/recommend`)**:
  - $p_{50}$: 11.61 ms
  - $p_{95}$: 14.47 ms (Specification requirement: $< 200$ ms)

### 3. Fearless Rule Compliance
- Validated via `test_fearless_draft_rule_across_games` and `experiment.py` (56/56 cross-game probes rejected): Game 1 picks were locked in Game 2/3. Attempts to pick previously chosen champions triggered immediate HTTP 400 rejection with `{"detail": "champion already picked in this series (Fearless Draft)"}`.

---

## Retrofit Update (Coverage Audit, Fixes & Controlled Experiment)

- **Coverage Audit (`COVERAGE.md`)**: Audited all 28 spec items in `spec.md` and resolved every partial/missing item (28/28 ✅):
  - Auto-seeded empty SQLite DB on cold start in `main.py::lifespan` and added `run.json` (`prepare: []`, `{python} -m uvicorn main:app --host {host} --port {port}`, `health_url: /api/health`).
  - Added `matchup_summary` to `GET /api/champions`, explicit `comp_preference` to `GET /api/scout/{team_id}`, and `GET /api/scout/{team_id}/export` JSON download.
  - Added header series selector & current game indicator, collapsible mobile navigation (`<= 768px`), team modal 5-axis style radar & recent 5 matches table, in-draft per-game series history strip, and bans/Fearless comparison in history replay.
- **Test Suite**: Expanded to **26 tests** (`python3 -m unittest discover -s tests -p "test_*.py" -v` — all 26 passing), covering same-team 400 validation, 5-role distinct Pick coverage, opponent-comfort Ban targeting, explicit `?role=` filtering, and timeline-accurate opponent scouting.
- **Controlled Experiment (`experiment.py`)**: Compared `random_legal`, `global_wr_greedy`, `role_aware_wr_greedy` (stronger role-balanced tier-list baseline), and `draftlens_heuristic` across 56 ordered pairs (168 BO3 games / 1,680 picks per strategy) plus 168 active-ban/active-pick head-to-head games:
  - Valid 5-role composition rate: **100.00%** (`5.00` distinct roles/comp) vs `11.90%` (`global_wr_greedy`) and `8.04%` (`random_legal`).
  - Ally synergy: **0.1328** (DraftLens) vs **0.0793** (`role_aware_wr_greedy`), **0.0774** (`global_wr_greedy`), and **0.0736** (`random_legal`).
  - Comfort pool hit rate: **66.61%** vs **40.65%** (`role_aware_wr_greedy`).
  - Active-ban/pick head-to-head vs `role_aware_wr_greedy`: **50.36%** matchup winrate, **+0.0521** counter advantage, **0.1209 vs 0.0648** ally synergy, **67.02% vs 37.50%** comfort hit rate, and **98.33% vs 36.79%** opponent comfort ban denial rate.
  - Latency & compliance: Pick recommend **1.99 ms p50 / 2.43 ms p95**, Ban recommend **0.98 ms p50 / 2.35 ms p95**, scouting **0.75 ms p50 / 0.79 ms p95** (80 samples), **112/112** Fearless cross-game probes rejected per strategy, `$0.00` external API cost.
- **Judge Guide**: Added [`JUDGES.md`](JUDGES.md) with one-command run and verification paths.

---

## Improvement Round (2026-12-23)

- **Core Feature Deepening**:
  - Fixed Fearless ban-waste bug in `app/services/recommend.py` (excludes `series_picked` on Ban turns as well as Pick turns; `0.00%` wasted bans verified).
  - Added tactical strategy profiles (`balanced`, `synergy`, `counter`, `comfort`) and transparent 4-factor `score_breakdown` on `POST /api/draft/{draft_id}/recommend?profile=...`.
  - Added `POST /api/draft/{draft_id}/undo` (turn rollback for live mock drafting), `GET /api/draft/{draft_id}/analysis` (Blue vs Red live edge & Fearless role pool health), and `series_summary` inside `GET /api/draft/{draft_id}/history`.
  - Fixed `objective_timeline_is_estimated` honesty flag and added `id DESC` tie-breaker in `app/services/scout.py` and `app/routers/teams.py`.
- **Test Suite**: Expanded to **32 tests** (all passing), adding unit tests for Fearless ban exclusion, profile weight breakdown, undo rollback, live analysis symmetry, honest timeline flag, and zero-emoji UI assets.
- **Controlled Experiment (BO5)**: Upgraded `experiment.py` from 168 BO3 games (4 strategies) to **280 BO5 games / 2,800 picks per strategy** (5 strategies including stronger `role_aware_comfort_greedy`, 4-profile ablation, 3 BO5 head-to-head suites, 224 Fearless probes/strategy). Key results: `draftlens_heuristic` (`balanced`) achieved **85.18% overall / 62.95% G4–G5** valid 5-role comps (100% G1–G3), **0.1182** ally synergy (`0.1386` with `synergy` profile), **73.61%** comfort hit rate with `comfort` profile, **0.00%** wasted Fearless bans (vs `30.71%` WR-greedy / `23.86%` comfort-greedy), **2.38 ms p50 / 3.34 ms p95** Pick rec, **1.28 ms p50 / 2.52 ms p95** Ban rec, **1.28 ms p50 / 1.56 ms p95** scouting, **224/224** Fearless rejections, **$0.00** API cost.
- **UI & Screenshot Audit**: Removed all emoji icons (inline SVG icons + `D/H/B` chips), fixed orphan 5th KPI card with an asymmetric hero + 3-step workflow strip + balanced 4-column stat grid, fixed empty initial Recent Matches table (parallel init fetch + skeleton rows), removed outer neon glows, added `tabular-nums`, sticky sidebar footer, compact resume/filter bars, and wired Undo / Edge Analysis / Profile / Score Breakdown / History Summary controls. Refreshed `docs/screenshot-home.png`.

---

## Improvement Round (2026-12-26)

- **Core Feature Deepening**:
  - Added Fearless **self-choke ban guard**, **lethal role-pinch ban** priority, and **scarce-role (`remaining == 1`) Pick** protection in `app/services/recommend.py` with `?scarcity_guard=true|false` toggle in `app/routers/draft.py` (keeping the 4-factor `score_breakdown` sum exact).
  - Added **Pre-Match Head-to-Head Scouting Prep** (`GET /api/scout/matchup` and `/export`) in `app/services/scout.py` and `app/routers/scout.py`: perspective-inverted direct H2H history (honest `0`-meeting fallback), anti-symmetric `macro_deltas`, timing-window `style_clash` narrative, 5-role comfort/contested matrix, and Top 3 pre-series `target_ban_blueprint`.
- **Test Suite**: Expanded from **32 → 35 tests** (all passing on isolated temp DB).
- **Controlled Experiment (BO5 + Strongest Baseline & Guard Ablation)**: Added Baseline 5 (`role_aware_comfort_scarcity_greedy`), `scarcity_guard=False` vs `True` ablation, `game5_valid_comp_rate`, `self_choke_ban_rate`, `lethal_pinch_bans`, and H2H matchup scout latency. Key measured highlights:
  - Main BO5 sweep: valid comps **`87.14% / 67.86% G4–G5 / 37.50% G5`** (vs `83.75% / 59.38% / 21.43%` unguarded and `85.18% / 62.95% / 30.36%` Baseline 5); ally synergy **`0.1165`** (`0.1392` with `synergy` profile); rec latency **`2.42 / 3.97 ms`**.
  - H2H scarcity-guard ablation vs `role_aware_comfort_greedy`: self-choke bans **`3.57% → 0.00%`**, valid comps **`88.57% → 99.29%`**, **Game 5 `44.64% → 96.43%`**, lethal pinch bans **`27 → 43`** (vs `1`).
  - H2H vs `role_aware_wr_greedy`: **`100.00%`** valid comps across all 280 BO5 games including **`100.00%` Game 5** (`42 vs 0` lethal pinch bans).
  - H2H vs strongest Baseline 5 (`role_aware_comfort_scarcity_greedy`): `balanced` **`90.36% vs 86.43%`** (`51.79% vs 39.29%` G5), **`+0.0430`** counter adv, **`0.1180 vs 0.0685`** synergy; `counter` **`92.14% vs 87.50%`** (`60.71% vs 39.29%` G5), **`+0.0528`** counter adv.
  - Scouting latencies: single-team **`0.85 / 0.91 ms`**, H2H matchup prep **`3.14 / 3.22 ms`**. External API cost: **`$0.00`**.
- **UI & Screenshot Verification**: Preserved light editorial top-nav design (no left sidebar, no dark theme, zero emojis). Added H2H segmented tab in Scouting with one-click Draft handoff, converted History archive into sleek single-line scrollable rows exposing the replay panel above the fold, compacted Draft's paired meta strips & aligned champion grid, relocated toast notifications to bottom-right, scaled the gold-diff curve dynamically, added inline SVG timeline legend, and refreshed `docs/screenshot-home.png`.
