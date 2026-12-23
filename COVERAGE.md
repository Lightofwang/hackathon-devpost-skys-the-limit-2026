# DraftLens Spec Coverage Audit

Audited against `/home/ubuntu/HackathonHub/site/data/specs/devpost-skys-the-limit-2026/spec.md`.

Legend:
- ✅ Implemented & verified in code (all previously partial/missing items have been fixed and tested)
- Partial: none remaining (0)
- Missing: none remaining (0)

**Summary**: 28 / 28 spec requirements ✅ (0 Partial, 0 Missing).

## 1. Core Features

| Spec Item | Status | Implementation Evidence |
|---|---|---|
| 1.1 Team & Player Database (teams list/detail, style tags, win rate, objective rates; players list, role, KDA, champion pool, recent form; match records) | ✅ | `app/seed.py` (`TEAMS_DATA`, `CHAMPIONS_RAW`, `generate_players`, `generate_matches`), `app/routers/teams.py` |
| 1.2 Macro Scouting Report (opponent + last N matches, objective rates, vision, FB%, 15m gold diff, comp preference early/mid vs late, gold diff curve, objective timeline) | ✅ | `app/services/scout.py::generate_scout_report`, `_infer_comp_preference`, `_estimate_objective_timeline` (honest `objective_timeline_is_estimated` flag + deterministic `id DESC` tie-breaker); `static/index.html` `#scout-comp-pref`, `#gold-diff-canvas`, `#scout-objective-timeline`, `#scout-timeline-badge` |
| 1.3 Fearless Draft Simulator (turn-based Blue/Red Ban/Pick, BO3/BO5 multi-game global BP lock, next-game settlement & persistence) | ✅ | `app/services/draft.py` (`DRAFT_TURNS`, `create_draft_session`, `execute_action`, `undo_last_action`, `get_draft_analysis`, `advance_next_game`, `get_series_history`), `app/routers/draft.py` |
| 1.4 Local Heuristic Recommendation Engine (`matchup_winrate * w1 + synergy * w2 + counter * w3 + player_comfort * w4`, Top 3 + reasons, zero external API) | ✅ | `app/services/recommend.py::get_recommendations` (`STRATEGY_PROFILES`: `balanced`/`synergy`/`counter`/`comfort`, 4-factor `score_breakdown`, role-slot Pick + opponent-denial Ban excluding Fearless-locked champs on both turns, scarcity alerts) |
| 1.5 History & Export (series history, draft replay comparison, JSON export of reports) | ✅ | `app/routers/draft.py::api_history`, `api_export_history` (with `series_summary` retrospective metrics); `app/routers/scout.py::export_scout_report`; `static/js/app.js::loadHistoryView`, `exportScoutReport`, `exportSeries` |

## 2. REST API Endpoints & Schemas

| Method & Path | Status | Implementation Evidence |
|---|---|---|
| `GET /api/teams` (`?style=` filter, Team schema) | ✅ | `app/routers/teams.py::list_teams` |
| `GET /api/teams/{team_id}` | ✅ | `app/routers/teams.py::get_team` |
| `GET /api/players?team_id=` | ✅ | `app/routers/teams.py::list_players` |
| `GET /api/matches?team_id=&limit=` | ✅ | `app/routers/teams.py::list_matches` |
| `GET /api/champions` (role & matchup matrix summary / 对阵矩阵摘要) | ✅ | `app/routers/teams.py::list_champions` (returns `matchup_summary` with `pair_count`, `avg_matchup_winrate`, `best_synergy`, `best_counter`, `hardest_counter`) |
| `GET /api/scout/{team_id}?matches=5` (& `/export`) | ✅ | `app/routers/scout.py::get_scout_report`, `export_scout_report`; `app/services/scout.py::generate_scout_report` |
| `POST /api/draft` | ✅ | `app/routers/draft.py::api_create_draft` |
| `GET /api/draft/{draft_id}` | ✅ | `app/routers/draft.py::api_get_draft` |
| `POST /api/draft/{draft_id}/ban` | ✅ | `app/routers/draft.py::api_ban` |
| `POST /api/draft/{draft_id}/pick` (400 Fearless Draft error) | ✅ | `app/routers/draft.py::api_pick`, `app/services/draft.py::execute_action` |
| `POST /api/draft/{draft_id}/recommend` (`?role=`, `?profile=`) | ✅ | `app/routers/draft.py::api_recommend`, `app/services/recommend.py::get_recommendations` |
| `POST /api/draft/{draft_id}/undo` | ✅ | `app/routers/draft.py::api_undo`, `app/services/draft.py::undo_last_action` |
| `GET /api/draft/{draft_id}/analysis` | ✅ | `app/routers/draft.py::api_analysis`, `app/services/draft.py::get_draft_analysis` |
| `POST /api/draft/{draft_id}/next-game` | ✅ | `app/routers/draft.py::api_next_game`, `app/services/draft.py::advance_next_game` |
| `GET /api/draft/{draft_id}/history` (& `/export`) | ✅ | `app/routers/draft.py::api_history`, `api_export_history` |
| `GET /api/grid/status` | ✅ | `main.py::grid_status` |
| `GET /api/health` | ✅ | `main.py::health_check` |

## 3. Frontend UI Layout & Interaction

| UI Element | Status | Implementation Evidence |
|---|---|---|
| Top header bar: DraftLens logo, series selector (BO3/BO5/BO1), current game indicator | ✅ | `static/index.html` (`#header-series-type`, `#header-game-indicator`), `static/js/app.js::syncSeriesTypeFromHeader`, `updateHeaderSeriesIndicator` |
| Left sidebar navigation: Overview / Teams / Scout / Draft / History | ✅ | `static/index.html` `.sidebar` |
| Overview page: stat cards (teams, players, champions, matches, series) + recent matches table | ✅ | `static/index.html` `#view-overview`, `static/js/app.js::loadOverview` |
| Teams page: team cards + detail modal (player table + style radar description + recent 5 matches) | ✅ | `static/index.html` (`#team-radar-canvas`, `#modal-style-desc`, `#modal-players-tbody`, `#modal-recent-matches-tbody`), `static/js/app.js::openTeamModal`, `renderTeamStyleRadar` |
| Scout page: opponent selector + objective bars + Canvas gold diff chart + preference table + style summary + comp preference + JSON export | ✅ | `static/index.html` `#view-scout`, `static/js/app.js::renderScoutReport`, `exportScoutReport` |
| Draft simulator page: Blue/Red Ban & Pick board, champion pool (role filter + search + lock), Top 3 recommendation panel, series history strip | ✅ | `static/index.html` `#view-draft` (`#draft-series-history-strip`), `static/js/app.js::renderDraftView`, `renderDraftSeriesHistoryStrip` |
| History page: series list & per-game draft replay (bans, picks, Fearless locked summary, export) | ✅ | `static/js/app.js::loadHistoryView` |
| Interaction details: no full reload, Chinese error toast on `fetch` failure, mobile narrow-screen collapsible navigation | ✅ | `static/js/api.js::request`; `static/index.html` `#mobile-nav-toggle`; `static/css/style.css` (`@media (max-width: 768px)`); `static/js/app.js::toggleMobileNav` |

## 4. Non-Functional & Runtime Requirements

| Requirement | Status | Implementation Evidence |
|---|---|---|
| Zero external paid APIs, local SQLite + deterministic heuristic | ✅ | `app/db.py`, `app/services/recommend.py` |
| Idempotent seed counts (8 teams, 40 players, 120 matches, 60 champions) | ✅ | `app/seed.py`, `tests/test_seed.py` |
| Local startup via `run.json` (`prepare: []`, `{python} -m uvicorn main:app`) with auto-seed on empty DB | ✅ | `run.json`, `main.py::lifespan`, `tests/test_api.py::test_run_json_contract` |
| Open-source `LICENSE` & honest fictional/GRID disclosure | ✅ | `LICENSE`, `main.py::grid_status`, `static/index.html` |

---

## Round Record — 2026-12-23

### Features Added / Expanded (Code & Tests)
- **Fixed Fearless Ban-Waste Bug (`app/services/recommend.py`)**: Excluded `series_picked` (Fearless-locked) champions on **Ban** turns as well as Pick turns, returning `excluded_fearless_count` so coaches never waste a Ban slot in Games 2–5 on a champion already locked earlier in the series.
- **Tactical Recommendation Profiles & 4-Factor Score Breakdown (`app/services/recommend.py`, `app/routers/draft.py`)**: Added `?profile=balanced|synergy|counter|comfort` with explicit weight tuples (invalid profile returns HTTP 400) and per-candidate `score_breakdown` showing raw & weighted contributions (`winrate/meta`, `synergy`, `counter`, `comfort`). Added role-aware comfort owner lookup `(champion_id, role)`.
- **Live Draft Undo & Board Edge Analysis (`app/services/draft.py`, `app/routers/draft.py`)**:
  - `POST /api/draft/{draft_id}/undo` rolls back the most recent ban/pick in the active game for what-if mock drafting (rejects empty game and completed series with HTTP 400).
  - `GET /api/draft/{draft_id}/analysis` computes live Blue vs Red ally synergy, pairwise matchup winrate, counter delta, comfort hits, composite edge score, favored side, and per-role Fearless pool availability.
  - Enriched `GET /api/draft/{draft_id}/history` with `series_summary` (`completed_games`, `unique_champions_picked`, `blue_comfort_picks`, `red_comfort_picks`, `remaining_by_role`).
- **Scouting Honesty & Determinism (`app/services/scout.py`, `app/routers/teams.py`)**: Fixed `objective_timeline_is_estimated` so it returns `False` when stored timeline events exist and `True` only when falling back to `_estimate_objective_timeline`. Added `id DESC` tie-breaker to match queries sharing timestamps.
- **Tests (`tests/test_api.py`)**: Expanded from **26 → 32 tests**, adding `test_ban_recommend_excludes_fearless_locked`, `test_recommend_profiles_and_breakdown`, `test_draft_undo_turn`, `test_draft_live_analysis`, `test_scout_timeline_estimated_flag_honest`, and `test_no_emoji_in_ui_assets`, plus `series_summary` assertions.

### Controlled Experiment Upgrade (`experiment.py` — Before vs After)
- **Design change**: Upgraded from BO3 (168 games / 1,680 picks, 4 strategies, 112 Fearless probes) to **BO5 Silver Scrapes** (all 5 games × 56 ordered pairs = **280 games / 2,800 picks**, **5 strategies** adding stronger `role_aware_comfort_greedy` baseline, **4-profile ablation**, **3 active-ban/pick head-to-head BO5 suites**, and **224 Fearless probes/strategy**). Added `early_g1_g3_valid_comp_rate`, `late_g4_g5_valid_comp_rate`, and `wasted_fearless_ban_rate` metrics.
- **Before (BO3, 168 games)**: `draftlens_heuristic` achieved `100.00%` valid 5-role comps, `0.1328` ally synergy (vs `0.0793` `role_aware_wr_greedy`), `66.61%` comfort hit rate, `1.99 / 2.43 ms` recommend latency, `112/112` Fearless rejections, `0.75 / 0.79 ms` scouting latency.
- **After (BO5, 280 games)**:
  - Main sweep (`balanced`): **`85.18%` overall / `62.95%` G4–G5** valid 5-role comps (vs `83.93% / 59.82%` `role_aware_wr_greedy`, `83.57% / 58.93%` `role_aware_comfort_greedy`, `7.86% / 1.34%` `global_wr_greedy`, `5.54% / 5.80%` `random_legal`; Games 1–3 remain `100.00%` for all role-aware strategies). Ally synergy **`0.1182`** (vs `0.0759` / `0.0748`), comfort hit **`56.82%`** (vs `43.43%` WR baseline / `76.11%` comfort-greedy baseline), recommend latency **`2.38 ms p50 / 3.34 ms p95`**, scouting latency **`1.28 ms p50 / 1.56 ms p95`**, Fearless probes **`224/224` rejected (100%)**.
  - Profile ablation (same 280 BO5 games): `synergy` raised ally synergy **`0.1182 → 0.1386`**; `comfort` raised comfort hit rate **`56.82% → 73.61%`** (mean comfort `0.7749`); `counter` raised valid comps to **`85.54% / 63.84%`** (G4–G5) and H2H counter advantage vs `role_aware_comfort_greedy` from **`+0.0428 → +0.0542`**.
  - Active-ban/pick BO5 head-to-head: **`0.00%`** wasted Fearless bans across all 3 suites vs **`30.71%`** (`role_aware_wr_greedy`) and **`23.86%` / `20.64%`** (`role_aware_comfort_greedy`). Versus `role_aware_wr_greedy`: `89.64% vs 84.64%` valid comps, `50.86%` matchup WR, `+0.0483` counter adv, `0.1145 vs 0.0602` synergy, `91.50% vs 40.57%` comfort ban denial. Versus `role_aware_comfort_greedy`: `92.14% vs 85.36%` valid comps, `50.60%` matchup WR, `+0.0428` counter adv, `0.1215 vs 0.0667` synergy.

### Design Problems Fixed (Headless Chromium Audit: `docs/screenshot-home.png` + Draft Preview)
1. **Removed all emoji icons** across `static/index.html`, `static/js/api.js`, and `static/js/app.js` (replaced sidebar, hero, toast, timeline, and lock emojis with uniform `1.75px` stroke inline SVG icons and monospaced `D/H/B` objective chips).
2. **Fixed orphan 5th KPI card on Overview**: The previous screenshot had 4 stat cards on Row 1 and 1 lone card (`系列赛档案 0`) dangling on Row 2. Replaced with an asymmetric hero CTA panel, a clickable 3-step workflow strip (`STEP 01 → 02 → 03`), and a balanced 4-column stat grid (`8`, `40 / 60`, `120`, `0`).
3. **Fixed empty Recent Matches table on initial load**: Previous `docs/screenshot-home.png` rendered table headers with zero rows. Eliminated sequential waterfall in `initApp()` by fetching matches and stats in parallel, added skeletal loading rows, and added quick `侦察主队` action buttons per row.
4. **Refined typography, glow restraint, and Draft workspace density**: Removed outer neon box-shadow glows, added `tabular-nums`, anchored the sidebar footer with `position: sticky`, compacted the active-series resume bar to one row, kept the champion role filter bar + search input on a single desktop row, and fixed a confusing Edge Strip readout where `46%` vs `55%` raw matchup WR clashed with `蓝方阵容占优` (now displays `蓝方综合 59.1 · 对阵胜率 46%` vs `红方综合 56.2 · 对阵胜率 54%` with complementary rounding).
5. **Wired new backend features into UI**: Undo button (`#draft-undo-btn`), Live Edge Analysis + Fearless pool pills (`#draft-analysis-strip`), Tactical Profile selector (`#recommend-profile-select`), 4-factor score breakdown bars on Top 3 cards, dynamic `#scout-timeline-badge`, and History `series_summary` mini-grid.

### Failures, Costs & Limitations Disclosed
- **BO5 Game 4–5 pool exhaustion**: With 60 champions (12/role) and 40 locked entering Game 5, 10 unpicked bans leave only 10 picks; individual roles occasionally hit 0 remaining champions, causing `late_g4_g5_valid_comp_rate` to drop to `62.95%` (balanced) / `63.84%` (counter) across all role-aware strategies (vs `100.00%` in Games 1–3).
- **Stronger baseline trade-off**: `role_aware_comfort_greedy` achieves higher raw comfort hits (`76.11% vs 56.82%` sweep; `65.00% vs 51.21%` H2H) and `100.00%` raw comfort-pool bans, because it ignores synergy/counters and wastes `20.64%–23.86%` of its bans on already Fearless-locked champions.
- **Synthetic dataset scope**: All metrics come from seeded fictional data (not live Riot/GRID match telemetry); matchup/comfort tables evaluate multi-objective draft optimization rather than real pro win rates.
- **Compute & runtime cost**: Running all 12 BO5 sweeps (5 strategies + 4 profiles + 3 H2H suites) in `experiment.py` took ~2m33s locally due to per-turn SQLite commits. External API cost remains **`$0.00`**.
- **Test DB hygiene note**: Prior repeated `unittest` runs wrote test drafts into `data/draftlens.db` (90 accumulated rows spotted in initial screenshot); reset locally before capturing `docs/screenshot-home.png` and running final verification with isolated `DATABASE_PATH`.

---

## Design Rewrite Round — 2026-12-23

Owner-requested design rewrite following homepage screenshot review: **(1) remove left tab/sidebar navigation**; **(2) replace dark esports theme with a light editorial theme** (multi-view top navigation direction matching sibling CallDesk / ContractDiff redesigns).

### What Changed
1. **Structural Multi-View Top Navigation (`655dd15`)**:
   - Removed `<aside class="sidebar">`, `.app-layout`, and all left-rail navigation styles from `static/index.html`, `static/css/style.css`, and `static/js/app.js`.
   - Added sticky horizontal `<nav id="top-nav" class="top-nav">` inside `.top-header` with 5 single-job views (`总览` -> `战队` -> `侦察` -> `选角` -> `历史`), active bottom hairline indicator, `aria-current="page"`, and collapsible mobile dropdown via `#mobile-nav-toggle`.
   - Moved operational/data disclosure metadata (`本地启发式引擎就绪 · 虚构示例数据 · GRID 未连接 · 零付费 API`) into a quiet `.app-footer`.
   - Rebuilt `#view-overview` as an asymmetric 2-column editorial landing: left column with specific person+moment headline (`职业教练在赛前两小时，看清对手并锁死全局 BP`), concise lead, and two primary CTAs; right column with a hairline-ruled live data snapshot ledger (`#stat-teams`, `#stat-players`, `#stat-champions`, `#stat-matches`, `#stat-series`); followed by a borderless 3-step workflow strip (`01` / `02` / `03`) and the Recent Matches table.
   - Preserved all APIs, functionality, DOM IDs checked by `tests/test_api.py`, and untouched protected files (`.idea`, `.junie`, `LICENSE`, `run.json`).
2. **Light Editorial Visual Theme & Polish**:
   - Replaced all dark slate/esports design tokens in `static/css/style.css` with a cool architectural paper palette: `#f6f7f9` page ground, `#ffffff` elevated surfaces, `#eef1f5` recessed inset, `#dde3ec` hairlines, `#141923` charcoal ink (never `#000000`), and a single primary accent (`#1e56a0` Deep Steel Cobalt), with restrained matte semantic inks reserved strictly for domain Blue/Red draft sides, Win/Loss badges, and Top-1/caution cues.
   - Updated canvas/JS colors for light backgrounds in `static/js/api.js` (`TOAST_ICONS`) and `static/js/app.js` (`renderTeamStyleRadar`, `drawGoldDiffCurve` with white hollow points & emerald/crimson washes, `renderPickSlots` empty avatars, `renderChampionsPool` light `ban-warning` tags, `renderScoreBreakdown` bars, and History row cards).
   - Added inline SVG favicon data-URI in `static/index.html` to eliminate `/favicon.ico` 404 console errors.
   - Removed emojis (0 matches verified by `test_no_emoji_in_ui_assets`); all icons use uniform `1.75px`–`2px` stroke inline SVG.
   - Replaced nested double-bordered History list buttons with clean `.history-row-card` + `.history-row-trigger` rows and refined `.btn-ghost-danger` hover states.

### Headless Chromium Screenshot Self-Check Result
- Captured and visually inspected across desktop (`1440×960` Overview saved to `docs/screenshot-home.png`, `1440×900` Teams & Scout, `1440×1720` full Draft board + Top-3 Recommendation Panel, `1440×1000` History) and mobile (`390×844` Overview).
- **Issues found and fixed during inspection**:
  1. **Mobile hero orphan line wrap (`390×844`)**: `职业教练在赛前两小 / 时，` wrapped awkwardly. Added `@media (max-width: 480px)` scaling (`.hero-title` `26px`) so it now breaks cleanly into two balanced lines (`职业教练在赛前两小时，` / `看清对手并锁死全局 BP`).
  2. **Lagging active tab underline on synchronous `#scout` navigation**: Removing `border-color` transition lag on `.nav-link` fixed the underline paint immediately on `#scout`.
  3. **History double border**: Removed nested `.btn-secondary` box inside each bordered series row card.
  4. **Above-the-fold density & duplicate ledger rule**: Slightly tightened hero/workflow vertical padding so 3 full Recent Matches rows sit comfortably above the fold at `1440×960`, and dropped `.snapshot-row:last-child` `border-bottom` to eliminate the double hairline above `.overview-hero`'s divider.
  5. **Draft column alignment**: Raised `.champions-pool-grid` `max-height` from `360px` to `410px` to align cleanly with the 5 Blue/Red pick slots.
  6. **Remaining minor items**: None blocking; zero dark panels, zero orphan KPI cards, zero empty tables, zero `/favicon.ico` 404s. Note: `#scout` empty prompt view renders cleanly; generated gold curve / objective timeline colors were updated in JS and should continue to render high-contrast on light surfaces when triggered interactively.
- **Verification**: Full test suite passed (`python3 -m unittest discover -s tests -p "test_*.py" -v` against isolated temp `DATABASE_PATH`: **32/32 OK** in 2.431s).
