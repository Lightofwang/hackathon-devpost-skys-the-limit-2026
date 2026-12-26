"""Controlled Experiment: Static, Role-Aware, Comfort-Aware & Scarcity-Aware Baselines vs DraftLens in BO5 Fearless Draft.

Compares six drafting strategies on identical inputs (all 56 ordered team-side pairs
from the 8 seeded teams, 5 games per BO5 series = 280 games = 2,800 pick turns per strategy):
  1. random_legal: Uniform random legal pick (respecting bans & Fearless locks)
  2. global_wr_greedy: Static global champion win-rate greedy baseline (unconstrained tier-list)
  3. role_aware_wr_greedy: Role-balanced global win-rate greedy baseline (fills open roles first)
  4. role_aware_comfort_greedy: Role-balanced + player comfort-pool greedy baseline
  5. role_aware_comfort_scarcity_greedy: Role + comfort + scarce-role (`remaining == 1`) priority & self-choke ban guard (strongest baseline)
  6. draftlens_heuristic: Actual DraftLens engine via app.services.recommend.get_recommendations (balanced, scarcity_guard=True)

Also runs:
  - Scarcity-guard ablation (`scarcity_guard=False` vs `scarcity_guard=True`) and 4-profile ablation
    (balanced, synergy, counter, comfort) on the exact same 280 BO5 games.
  - Side-balanced active-ban + active-pick BO5 head-to-head (280 games each) comparing DraftLens against
    `role_aware_wr_greedy`, `role_aware_comfort_greedy` (unguarded vs guarded ablation), and the strongest
    `role_aware_comfort_scarcity_greedy` baseline — measuring `wasted_fearless_ban_rate`,
    `self_choke_ban_rate`, `lethal_pinch_ban_count`, and `game5_valid_comp_rate`.
  - Single-team scouting (80 samples) and head-to-head matchup prep briefing (56 ordered pairs) latencies.

All runs use an isolated temporary SQLite database seeded identically via app.seed.seed_database(),
leaving the repository database untouched.
"""

from __future__ import annotations

import itertools
import json
import os
import random
import statistics
import sys
import tempfile
import time
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

from fastapi import HTTPException

STANDARD_ROLES = ("TOP", "JUG", "MID", "ADC", "SUP")
BO5_OUTCOMES = ("blue", "red", "blue", "red", "blue")


def percentile(sorted_vals: List[float], p: float) -> float:
    if not sorted_vals:
        return 0.0
    idx = min(len(sorted_vals) - 1, max(0, int(round((p / 100.0) * (len(sorted_vals) - 1)))))
    return sorted_vals[idx]


def setup_isolated_db(tmpdir: str) -> None:
    db_path = Path(tmpdir) / "experiment.db"
    os.environ["DATABASE_PATH"] = str(db_path)
    import app.db as db_mod
    db_mod.DB_FILE = str(db_path)
    from app.seed import seed_database
    seed_database()
    conn = db_mod.get_connection()
    try:
        conn.execute("PRAGMA journal_mode=WAL")
    finally:
        conn.close()


def load_reference_tables() -> Tuple[
    List[Dict[str, Any]],
    Dict[str, Dict[str, Any]],
    Dict[Tuple[str, str], Tuple[float, float, float]],
    Dict[str, Dict[str, float]],
]:
    from app.db import get_connection, row_to_dict

    conn = get_connection()
    try:
        teams = [row_to_dict(r) for r in conn.execute("SELECT * FROM teams ORDER BY id").fetchall()]
        champs = [row_to_dict(r) for r in conn.execute("SELECT * FROM champions ORDER BY id").fetchall()]
        champ_map = {c["id"]: c for c in champs}

        matchup_map: Dict[Tuple[str, str], Tuple[float, float, float]] = {}
        for r in conn.execute("SELECT champion_a, champion_b, winrate, synergy, counter FROM matchups").fetchall():
            matchup_map[(r["champion_a"], r["champion_b"])] = (r["winrate"], r["synergy"], r["counter"])

        team_comforts: Dict[str, Dict[str, float]] = {}
        for r in conn.execute("SELECT team_id, champion_pool FROM players").fetchall():
            pool = json.loads(r["champion_pool"])
            t_map = team_comforts.setdefault(r["team_id"], {})
            for entry in pool:
                t_map[entry["champion_id"]] = entry["comfort"]
    finally:
        conn.close()

    return teams, champ_map, matchup_map, team_comforts


def evaluate_comp(
    blue_picks: List[str],
    red_picks: List[str],
    blue_team_id: str,
    red_team_id: str,
    champ_map: Dict[str, Dict[str, Any]],
    matchup_map: Dict[Tuple[str, str], Tuple[float, float, float]],
    team_comforts: Dict[str, Dict[str, float]],
) -> Dict[str, float]:
    synergies: List[float] = []
    counters: List[float] = []
    matchup_wrs: List[float] = []
    comfort_hits = 0
    comfort_vals: List[float] = []
    distinct_roles: List[int] = []
    valid_comps = 0

    for side_picks, opp_picks, team_id in (
        (blue_picks, red_picks, blue_team_id),
        (red_picks, blue_picks, red_team_id),
    ):
        for ca, cb in itertools.combinations(side_picks, 2):
            if (ca, cb) in matchup_map:
                synergies.append(matchup_map[(ca, cb)][1])

        for ca in side_picks:
            for cb in opp_picks:
                if (ca, cb) in matchup_map:
                    wr, _, cnt = matchup_map[(ca, cb)]
                    matchup_wrs.append(wr)
                    counters.append(cnt)

        t_pool = team_comforts.get(team_id, {})
        for cid in side_picks:
            if cid in t_pool:
                comfort_hits += 1
                comfort_vals.append(t_pool[cid])
            else:
                comfort_vals.append(0.60)

        roles = {champ_map[cid]["role"] for cid in side_picks}
        distinct_roles.append(len(roles))
        if len(roles) == len(side_picks):
            valid_comps += 1

    return {
        "ally_synergy": sum(synergies) / len(synergies) if synergies else 0.0,
        "enemy_counter": sum(counters) / len(counters) if counters else 0.0,
        "matchup_winrate": sum(matchup_wrs) / len(matchup_wrs) if matchup_wrs else 0.5,
        "comfort_hits": comfort_hits,
        "comfort_mean": sum(comfort_vals) / len(comfort_vals),
        "distinct_roles_mean": sum(distinct_roles) / len(distinct_roles),
        "valid_comps": valid_comps,
    }


def pick_role_aware_wr_greedy(
    wr_sorted_cids: List[str],
    used: set[str],
    series_locked: set[str],
    side_picks: List[Dict[str, Any]],
    champ_map: Dict[str, Dict[str, Any]],
) -> str:
    filled_roles = {p["role"] for p in side_picks if p.get("role")}
    open_roles = {r for r in STANDARD_ROLES if r not in filled_roles}
    legal = [cid for cid in wr_sorted_cids if cid not in used and cid not in series_locked]
    for cid in legal:
        if champ_map[cid]["role"] in open_roles:
            return cid
    return legal[0]


def pick_role_aware_comfort_greedy(
    all_champ_ids: List[str],
    used: set[str],
    series_locked: set[str],
    side_picks: List[Dict[str, Any]],
    champ_map: Dict[str, Dict[str, Any]],
    team_pool: Dict[str, float],
    scarcity_aware: bool = False,
) -> str:
    filled_roles = {p["role"] for p in side_picks if p.get("role")}
    open_roles = {r for r in STANDARD_ROLES if r not in filled_roles}
    legal = [cid for cid in all_champ_ids if cid not in used and cid not in series_locked]
    open_legal = [cid for cid in legal if champ_map[cid]["role"] in open_roles]
    pool_cands = open_legal if open_legal else legal
    if scarcity_aware and open_legal:
        role_rem = {r: 0 for r in STANDARD_ROLES}
        for cid in legal:
            role_rem[champ_map[cid]["role"]] += 1
        critical = [cid for cid in open_legal if role_rem[champ_map[cid]["role"]] == 1]
        if critical:
            pool_cands = critical
    pool_cands.sort(key=lambda cid: (-team_pool.get(cid, 0.0), -champ_map[cid]["win_rate"], cid))
    return pool_cands[0]


def ban_comfort_scarcity_greedy(
    all_champ_ids: List[str],
    used: set[str],
    series_locked: set[str],
    allied_picks: List[Dict[str, Any]],
    enemy_picks: List[Dict[str, Any]],
    champ_map: Dict[str, Dict[str, Any]],
    enemy_pool: Dict[str, float],
) -> str:
    """Stronger baseline ban: excludes Fearless-locked champs and guards allied open scarce roles."""
    allied_open = {r for r in STANDARD_ROLES if r not in {p["role"] for p in allied_picks if p.get("role")}}
    enemy_open = {r for r in STANDARD_ROLES if r not in {p["role"] for p in enemy_picks if p.get("role")}}
    legal = [cid for cid in all_champ_ids if cid not in used and cid not in series_locked]
    if not legal:
        legal = [cid for cid in all_champ_ids if cid not in used]
    rem = {r: sum(1 for cid in legal if champ_map[cid]["role"] == r) for r in STANDARD_ROLES}

    def _self_choke(cid: str) -> bool:
        r = champ_map[cid]["role"]
        if r not in allied_open:
            return False
        needed = 1 + (1 if r in enemy_open else 0)
        return (rem[r] - 1) < needed

    open_enemy_cands = [cid for cid in legal if champ_map[cid]["role"] in enemy_open] or legal
    safe_cands = [cid for cid in open_enemy_cands if not _self_choke(cid)]
    if not safe_cands:
        safe_cands = [cid for cid in legal if not _self_choke(cid)] or open_enemy_cands
    safe_cands.sort(key=lambda cid: (-enemy_pool.get(cid, 0.0), -champ_map[cid]["win_rate"], cid))
    return safe_cands[0]


def run_strategy(
    strategy: str,
    team_pairs: List[Tuple[str, str]],
    champ_map: Dict[str, Dict[str, Any]],
    matchup_map: Dict[Tuple[str, str], Tuple[float, float, float]],
    team_comforts: Dict[str, Dict[str, float]],
    profile: Optional[str] = None,
    scarcity_guard: bool = True,
    label_override: Optional[str] = None,
) -> Dict[str, Any]:
    from app.services.draft import DRAFT_TURNS, advance_next_game, create_draft_session, execute_action
    from app.services.recommend import get_recommendations

    all_champ_ids = sorted(champ_map.keys())
    wr_sorted_cids = sorted(all_champ_ids, key=lambda cid: (-champ_map[cid]["win_rate"], cid))

    comp_metrics: List[Tuple[int, Dict[str, float]]] = []
    rec_latencies_ms: List[float] = []
    pick_latencies_ms: List[float] = []
    fearless_rejections_verified = 0
    fearless_probes = 0
    total_picks = 0

    for pair_idx, (blue_id, red_id) in enumerate(team_pairs):
        draft = create_draft_session(blue_id, red_id, series_type="BO5", series_name=f"exp_{strategy}_{pair_idx}")
        draft_id = draft["id"]

        for game_idx, forced_winner in enumerate(BO5_OUTCOMES):
            rng = random.Random(202600 + pair_idx * 10 + game_idx)

            for turn in DRAFT_TURNS:
                curr_game = draft["games"][-1]
                used = {
                    c["champion_id"]
                    for c in (
                        curr_game["blue_bans"]
                        + curr_game["red_bans"]
                        + curr_game["blue_picks"]
                        + curr_game["red_picks"]
                    )
                }
                series_locked = set(draft.get("series_picked_champions", []))

                if turn["action"] == "ban":
                    # Avoid wasting bans on already Fearless-locked champs so Game 5 stresses pool exhaustion
                    legal_bans = [cid for cid in all_champ_ids if cid not in used and cid not in series_locked]
                    if not legal_bans:
                        legal_bans = [cid for cid in all_champ_ids if cid not in used]
                    chosen_cid = rng.choice(legal_bans)
                    draft = execute_action(draft_id, turn["side"], "ban", chosen_cid)
                    continue

                legal_picks = [cid for cid in all_champ_ids if cid not in used and cid not in series_locked]

                if game_idx > 0 and turn["index"] == 6 and series_locked:
                    fearless_probes += 1
                    locked_probe = sorted(series_locked)[0]
                    try:
                        execute_action(draft_id, turn["side"], "pick", locked_probe)
                    except HTTPException as exc:
                        if exc.status_code == 400 and "Fearless Draft" in exc.detail:
                            fearless_rejections_verified += 1

                t0 = time.perf_counter()
                if strategy == "random_legal":
                    chosen_cid = rng.choice(legal_picks)
                elif strategy == "global_wr_greedy":
                    chosen_cid = next(cid for cid in wr_sorted_cids if cid not in used and cid not in series_locked)
                elif strategy == "role_aware_wr_greedy":
                    side_picks = curr_game["blue_picks"] if turn["side"] == "blue" else curr_game["red_picks"]
                    chosen_cid = pick_role_aware_wr_greedy(wr_sorted_cids, used, series_locked, side_picks, champ_map)
                elif strategy == "role_aware_comfort_greedy":
                    side_picks = curr_game["blue_picks"] if turn["side"] == "blue" else curr_game["red_picks"]
                    side_team = blue_id if turn["side"] == "blue" else red_id
                    chosen_cid = pick_role_aware_comfort_greedy(
                        all_champ_ids, used, series_locked, side_picks, champ_map, team_comforts.get(side_team, {}), scarcity_aware=False
                    )
                elif strategy == "role_aware_comfort_scarcity_greedy":
                    side_picks = curr_game["blue_picks"] if turn["side"] == "blue" else curr_game["red_picks"]
                    side_team = blue_id if turn["side"] == "blue" else red_id
                    chosen_cid = pick_role_aware_comfort_greedy(
                        all_champ_ids, used, series_locked, side_picks, champ_map, team_comforts.get(side_team, {}), scarcity_aware=True
                    )
                elif strategy == "draftlens_heuristic":
                    rec = get_recommendations(draft_id, profile=profile, scarcity_guard=scarcity_guard)
                    rec_latencies_ms.append((time.perf_counter() - t0) * 1000.0)
                    chosen_cid = rec["recommendations"][0]["champion_id"]
                else:
                    raise ValueError(f"Unknown strategy: {strategy}")

                tp0 = time.perf_counter()
                draft = execute_action(draft_id, turn["side"], "pick", chosen_cid)
                pick_latencies_ms.append((time.perf_counter() - tp0) * 1000.0)
                total_picks += 1

            completed_game = draft["games"][-1]
            blue_picks = [p["champion_id"] for p in completed_game["blue_picks"]]
            red_picks = [p["champion_id"] for p in completed_game["red_picks"]]
            comp_metrics.append(
                (game_idx + 1, evaluate_comp(blue_picks, red_picks, blue_id, red_id, champ_map, matchup_map, team_comforts))
            )
            draft = advance_next_game(draft_id, winner=forced_winner)

    n_games = len(comp_metrics)
    n_comps = n_games * 2
    early = [m for gnum, m in comp_metrics if gnum <= 3]
    late = [m for gnum, m in comp_metrics if gnum >= 4]
    game5 = [m for gnum, m in comp_metrics if gnum == 5]
    rec_sorted = sorted(rec_latencies_ms)
    pick_sorted = sorted(pick_latencies_ms)
    valid_comp_rate = round(sum(m["valid_comps"] for _, m in comp_metrics) / n_comps, 4)

    return {
        "strategy": label_override or (strategy if not profile else f"draftlens_{profile}"),
        "scarcity_guard": scarcity_guard if strategy == "draftlens_heuristic" else (strategy == "role_aware_comfort_scarcity_greedy"),
        "series_count": len(team_pairs),
        "games_count": n_games,
        "total_picks": total_picks,
        "valid_comp_rate": valid_comp_rate,
        "early_g1_g3_valid_comp_rate": round(sum(m["valid_comps"] for m in early) / (len(early) * 2), 4),
        "late_g4_g5_valid_comp_rate": round(sum(m["valid_comps"] for m in late) / (len(late) * 2), 4),
        "game5_valid_comp_rate": round(sum(m["valid_comps"] for m in game5) / (len(game5) * 2), 4),
        "role_collision_comp_rate": round(1.0 - valid_comp_rate, 4),
        "mean_distinct_roles_per_5": round(statistics.mean(m["distinct_roles_mean"] for _, m in comp_metrics), 2),
        "mean_ally_synergy": round(statistics.mean(m["ally_synergy"] for _, m in comp_metrics), 4),
        "mean_enemy_counter": round(statistics.mean(m["enemy_counter"] for _, m in comp_metrics), 4),
        "mean_matchup_winrate": round(statistics.mean(m["matchup_winrate"] for _, m in comp_metrics), 4),
        "comfort_hit_rate": round(sum(m["comfort_hits"] for _, m in comp_metrics) / total_picks, 4),
        "mean_player_comfort": round(statistics.mean(m["comfort_mean"] for _, m in comp_metrics), 4),
        "fearless_probes": fearless_probes,
        "fearless_rejections_verified": fearless_rejections_verified,
        "recommend_p50_ms": round(percentile(rec_sorted, 50), 2) if rec_sorted else None,
        "recommend_p95_ms": round(percentile(rec_sorted, 95), 2) if rec_sorted else None,
        "pick_p50_ms": round(percentile(pick_sorted, 50), 2),
        "pick_p95_ms": round(percentile(pick_sorted, 95), 2),
        "external_api_cost_usd": 0.0,
    }


def run_head_to_head(
    ordered_pairs: List[Tuple[str, str]],
    champ_map: Dict[str, Dict[str, Any]],
    matchup_map: Dict[Tuple[str, str], Tuple[float, float, float]],
    team_comforts: Dict[str, Dict[str, float]],
    opponent_baseline: str = "role_aware_wr_greedy",
    dl_profile: str = "balanced",
    scarcity_guard: bool = True,
) -> Dict[str, Any]:
    """Side-balanced active-ban + active-pick BO5 head-to-head."""
    from app.services.draft import DRAFT_TURNS, advance_next_game, create_draft_session, execute_action
    from app.services.recommend import get_recommendations

    all_champ_ids = sorted(champ_map.keys())
    wr_sorted_cids = sorted(all_champ_ids, key=lambda cid: (-champ_map[cid]["win_rate"], cid))

    dl_wrs: List[float] = []
    dl_cnts: List[float] = []
    dl_syns: List[float] = []
    base_syns: List[float] = []
    dl_comfort_hits = 0
    base_comfort_hits = 0
    dl_valid_comps = 0
    base_valid_comps = 0
    dl_g5_valid = 0
    base_g5_valid = 0
    g5_games = 0
    dl_ban_comfort_denials = 0
    base_ban_comfort_denials = 0
    dl_wasted_fearless_bans = 0
    base_wasted_fearless_bans = 0
    dl_self_choke_bans = 0
    base_self_choke_bans = 0
    dl_lethal_pinch_bans = 0
    base_lethal_pinch_bans = 0
    ban_rec_latencies_ms: List[float] = []
    side_picks_total = 0
    side_bans_total = 0
    games_played = 0

    for pair_idx, (blue_id, red_id) in enumerate(ordered_pairs):
        dl_side = "blue" if pair_idx % 2 == 0 else "red"
        draft = create_draft_session(blue_id, red_id, series_type="BO5", series_name=f"h2h_{opponent_baseline}_{pair_idx}")
        draft_id = draft["id"]

        for game_idx, forced_winner in enumerate(BO5_OUTCOMES):
            prior_locked = set(draft.get("series_picked_champions", []))
            for turn in DRAFT_TURNS:
                curr_game = draft["games"][-1]
                used = {
                    c["champion_id"]
                    for c in (
                        curr_game["blue_bans"]
                        + curr_game["red_bans"]
                        + curr_game["blue_picks"]
                        + curr_game["red_picks"]
                    )
                }
                series_locked = set(draft.get("series_picked_champions", []))
                is_dl_turn = (turn["side"] == dl_side)

                if turn["action"] == "ban":
                    allied_p = curr_game["blue_picks"] if turn["side"] == "blue" else curr_game["red_picks"]
                    enemy_p = curr_game["red_picks"] if turn["side"] == "blue" else curr_game["blue_picks"]
                    allied_open = {r for r in STANDARD_ROLES if r not in {p["role"] for p in allied_p if p.get("role")}}
                    enemy_open = {r for r in STANDARD_ROLES if r not in {p["role"] for p in enemy_p if p.get("role")}}
                    rem = {
                        r: sum(1 for cid in all_champ_ids if champ_map[cid]["role"] == r and cid not in used and cid not in series_locked)
                        for r in STANDARD_ROLES
                    }
                    if is_dl_turn:
                        tb0 = time.perf_counter()
                        chosen_cid = get_recommendations(draft_id, profile=dl_profile, scarcity_guard=scarcity_guard)["recommendations"][0]["champion_id"]
                        ban_rec_latencies_ms.append((time.perf_counter() - tb0) * 1000.0)
                        if chosen_cid in prior_locked:
                            dl_wasted_fearless_bans += 1
                        else:
                            cr = champ_map[chosen_cid]["role"]
                            needed = (1 if cr in allied_open else 0) + (1 if cr in enemy_open else 0)
                            if cr in allied_open and (rem[cr] - 1) < needed:
                                dl_self_choke_bans += 1
                            if cr not in allied_open and cr in enemy_open and rem[cr] == 1:
                                dl_lethal_pinch_bans += 1
                    else:
                        dl_team_id = blue_id if dl_side == "blue" else red_id
                        if opponent_baseline == "role_aware_comfort_scarcity_greedy":
                            chosen_cid = ban_comfort_scarcity_greedy(
                                all_champ_ids, used, series_locked, allied_p, enemy_p, champ_map, team_comforts.get(dl_team_id, {})
                            )
                        elif opponent_baseline == "role_aware_comfort_greedy":
                            chosen_cid = pick_role_aware_comfort_greedy(
                                all_champ_ids, used, set(), enemy_p, champ_map, team_comforts.get(dl_team_id, {}), scarcity_aware=False
                            )
                        else:
                            chosen_cid = pick_role_aware_wr_greedy(wr_sorted_cids, used, set(), enemy_p, champ_map)
                        if chosen_cid in prior_locked:
                            base_wasted_fearless_bans += 1
                        else:
                            cr = champ_map[chosen_cid]["role"]
                            needed = (1 if cr in allied_open else 0) + (1 if cr in enemy_open else 0)
                            if cr in allied_open and (rem[cr] - 1) < needed:
                                base_self_choke_bans += 1
                            if cr not in allied_open and cr in enemy_open and rem[cr] == 1:
                                base_lethal_pinch_bans += 1
                    draft = execute_action(draft_id, turn["side"], "ban", chosen_cid)
                    continue

                if is_dl_turn:
                    chosen_cid = get_recommendations(draft_id, profile=dl_profile, scarcity_guard=scarcity_guard)["recommendations"][0]["champion_id"]
                else:
                    side_picks = curr_game["blue_picks"] if turn["side"] == "blue" else curr_game["red_picks"]
                    base_team_id = red_id if dl_side == "blue" else blue_id
                    if opponent_baseline == "role_aware_comfort_scarcity_greedy":
                        chosen_cid = pick_role_aware_comfort_greedy(
                            all_champ_ids, used, series_locked, side_picks, champ_map, team_comforts.get(base_team_id, {}), scarcity_aware=True
                        )
                    elif opponent_baseline == "role_aware_comfort_greedy":
                        chosen_cid = pick_role_aware_comfort_greedy(
                            all_champ_ids, used, series_locked, side_picks, champ_map, team_comforts.get(base_team_id, {}), scarcity_aware=False
                        )
                    else:
                        chosen_cid = pick_role_aware_wr_greedy(wr_sorted_cids, used, series_locked, side_picks, champ_map)

                draft = execute_action(draft_id, turn["side"], "pick", chosen_cid)

            g = draft["games"][-1]
            blue_p = [p["champion_id"] for p in g["blue_picks"]]
            red_p = [p["champion_id"] for p in g["red_picks"]]
            blue_b = [b["champion_id"] for b in g["blue_bans"]]
            red_b = [b["champion_id"] for b in g["red_bans"]]

            dl_picks, base_picks = (blue_p, red_p) if dl_side == "blue" else (red_p, blue_p)
            dl_bans, base_bans = (blue_b, red_b) if dl_side == "blue" else (red_b, blue_b)
            dl_team = blue_id if dl_side == "blue" else red_id
            base_team = red_id if dl_side == "blue" else blue_id

            for ca in dl_picks:
                for cb in base_picks:
                    wr, _, cnt = matchup_map[(ca, cb)]
                    dl_wrs.append(wr)
                    dl_cnts.append(cnt)

            for ca, cb in itertools.combinations(dl_picks, 2):
                dl_syns.append(matchup_map[(ca, cb)][1])
            for ca, cb in itertools.combinations(base_picks, 2):
                base_syns.append(matchup_map[(ca, cb)][1])

            dl_pool = team_comforts.get(dl_team, {})
            base_pool = team_comforts.get(base_team, {})
            dl_comfort_hits += sum(1 for cid in dl_picks if cid in dl_pool)
            base_comfort_hits += sum(1 for cid in base_picks if cid in base_pool)
            dl_ban_comfort_denials += sum(1 for cid in dl_bans if cid in base_pool)
            base_ban_comfort_denials += sum(1 for cid in base_bans if cid in dl_pool)

            dl_ok = len({champ_map[cid]["role"] for cid in dl_picks}) == 5
            base_ok = len({champ_map[cid]["role"] for cid in base_picks}) == 5
            if dl_ok:
                dl_valid_comps += 1
            if base_ok:
                base_valid_comps += 1
            if game_idx == 4:
                g5_games += 1
                if dl_ok:
                    dl_g5_valid += 1
                if base_ok:
                    base_g5_valid += 1

            side_picks_total += 5
            side_bans_total += 5
            games_played += 1

            draft = advance_next_game(draft_id, winner=forced_winner)

    ban_sorted = sorted(ban_rec_latencies_ms)
    return {
        "opponent_baseline": opponent_baseline,
        "draftlens_profile": dl_profile,
        "scarcity_guard": scarcity_guard,
        "games_count": games_played,
        "picks_per_side": side_picks_total,
        "bans_per_side": side_bans_total,
        "draftlens_vs_baseline_matchup_winrate": round(statistics.mean(dl_wrs), 4),
        "draftlens_vs_baseline_counter_adv": round(statistics.mean(dl_cnts), 4),
        "draftlens_ally_synergy": round(statistics.mean(dl_syns), 4),
        "baseline_ally_synergy": round(statistics.mean(base_syns), 4),
        "draftlens_comfort_hit_rate": round(dl_comfort_hits / side_picks_total, 4),
        "baseline_comfort_hit_rate": round(base_comfort_hits / side_picks_total, 4),
        "draftlens_ban_comfort_denial_rate": round(dl_ban_comfort_denials / side_bans_total, 4),
        "baseline_ban_comfort_denial_rate": round(base_ban_comfort_denials / side_bans_total, 4),
        "draftlens_wasted_fearless_ban_rate": round(dl_wasted_fearless_bans / side_bans_total, 4),
        "baseline_wasted_fearless_ban_rate": round(base_wasted_fearless_bans / side_bans_total, 4),
        "draftlens_self_choke_ban_rate": round(dl_self_choke_bans / side_bans_total, 4),
        "baseline_self_choke_ban_rate": round(base_self_choke_bans / side_bans_total, 4),
        "draftlens_lethal_pinch_bans": dl_lethal_pinch_bans,
        "baseline_lethal_pinch_bans": base_lethal_pinch_bans,
        "draftlens_valid_comp_rate": round(dl_valid_comps / games_played, 4),
        "baseline_valid_comp_rate": round(base_valid_comps / games_played, 4),
        "draftlens_game5_valid_comp_rate": round(dl_g5_valid / max(1, g5_games), 4),
        "baseline_game5_valid_comp_rate": round(base_g5_valid / max(1, g5_games), 4),
        "ban_recommend_p50_ms": round(percentile(ban_sorted, 50), 2),
        "ban_recommend_p95_ms": round(percentile(ban_sorted, 95), 2),
    }


def benchmark_scouting(team_ids: List[str]) -> Dict[str, Any]:
    from app.services.scout import generate_matchup_scout, generate_scout_report

    latencies_ms: List[float] = []
    for _ in range(10):
        for tid in team_ids:
            t0 = time.perf_counter()
            report = generate_scout_report(tid, matches_requested=5)
            latencies_ms.append((time.perf_counter() - t0) * 1000.0)
            assert report is not None and report["team_id"] == tid

    matchup_latencies_ms: List[float] = []
    for a in team_ids:
        for b in team_ids:
            if a == b:
                continue
            t0 = time.perf_counter()
            m_report = generate_matchup_scout(a, b, matches_requested=10)
            matchup_latencies_ms.append((time.perf_counter() - t0) * 1000.0)
            assert m_report is not None and m_report["team_id"] == a and m_report["opponent_id"] == b

    lat_sorted = sorted(latencies_ms)
    mlat_sorted = sorted(matchup_latencies_ms)
    return {
        "samples": len(lat_sorted),
        "scout_p50_ms": round(percentile(lat_sorted, 50), 2),
        "scout_p95_ms": round(percentile(lat_sorted, 95), 2),
        "matchup_samples": len(mlat_sorted),
        "matchup_scout_p50_ms": round(percentile(mlat_sorted, 50), 2),
        "matchup_scout_p95_ms": round(percentile(mlat_sorted, 95), 2),
    }


def main() -> int:
    tmp_parent = "/dev/shm" if Path("/dev/shm").exists() and os.access("/dev/shm", os.W_OK) else None
    with tempfile.TemporaryDirectory(dir=tmp_parent) as tmpdir:
        setup_isolated_db(tmpdir)
        teams, champ_map, matchup_map, team_comforts = load_reference_tables()
        team_ids = [t["id"] for t in teams]
        ordered_pairs = [(a, b) for a in team_ids for b in team_ids if a != b]  # 56 ordered pairs -> 280 BO5 games

        strategies = [
            ("random_legal", True, None),
            ("global_wr_greedy", True, None),
            ("role_aware_wr_greedy", True, None),
            ("role_aware_comfort_greedy", False, None),
            ("role_aware_comfort_scarcity_greedy", True, None),
            ("draftlens_heuristic", False, "draftlens_no_guard"),
            ("draftlens_heuristic", True, "draftlens_heuristic"),
        ]
        results = [
            run_strategy(s, ordered_pairs, champ_map, matchup_map, team_comforts, scarcity_guard=guard, label_override=lbl)
            for s, guard, lbl in strategies
        ]
        profile_ablation = [
            run_strategy("draftlens_heuristic", ordered_pairs, champ_map, matchup_map, team_comforts, profile=p, scarcity_guard=True)
            for p in ("balanced", "synergy", "counter", "comfort")
        ]
        h2h_wr = run_head_to_head(
            ordered_pairs, champ_map, matchup_map, team_comforts,
            opponent_baseline="role_aware_wr_greedy", dl_profile="balanced", scarcity_guard=True,
        )
        h2h_comfort_unguarded = run_head_to_head(
            ordered_pairs, champ_map, matchup_map, team_comforts,
            opponent_baseline="role_aware_comfort_greedy", dl_profile="balanced", scarcity_guard=False,
        )
        h2h_comfort_guarded = run_head_to_head(
            ordered_pairs, champ_map, matchup_map, team_comforts,
            opponent_baseline="role_aware_comfort_greedy", dl_profile="balanced", scarcity_guard=True,
        )
        h2h_strongest_baseline = run_head_to_head(
            ordered_pairs, champ_map, matchup_map, team_comforts,
            opponent_baseline="role_aware_comfort_scarcity_greedy", dl_profile="balanced", scarcity_guard=True,
        )
        h2h_counter_strongest = run_head_to_head(
            ordered_pairs, champ_map, matchup_map, team_comforts,
            opponent_baseline="role_aware_comfort_scarcity_greedy", dl_profile="counter", scarcity_guard=True,
        )
        scout_bench = benchmark_scouting(team_ids)

    payload = {
        "design": {
            "format": "BO5 (all 5 games per series)",
            "teams": len(team_ids),
            "ordered_pairs": len(ordered_pairs),
            "games_per_strategy": len(ordered_pairs) * 5,
            "picks_per_strategy": len(ordered_pairs) * 5 * 10,
            "fearless_probes_per_strategy": len(ordered_pairs) * 4,
            "dataset": "Local synthetic SQLite seed (8 teams, 40 players, 60 champions, 3,540 matchup pairs)",
        },
        "draft_strategies": results,
        "profile_ablation": profile_ablation,
        "head_to_head_vs_role_aware_wr_greedy": h2h_wr,
        "head_to_head_no_guard_vs_comfort_greedy": h2h_comfort_unguarded,
        "head_to_head_guarded_vs_comfort_greedy": h2h_comfort_guarded,
        "head_to_head_vs_comfort_scarcity_greedy": h2h_strongest_baseline,
        "head_to_head_counter_vs_comfort_scarcity_greedy": h2h_counter_strongest,
        "scouting_latency": scout_bench,
    }

    print(json.dumps(payload, indent=2))
    out_path = Path(__file__).resolve().parent / "experiment_results.json"
    out_path.write_text(json.dumps(payload, indent=2) + "\n", encoding="utf-8")
    return 0


if __name__ == "__main__":
    sys.exit(main())
