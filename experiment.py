"""Controlled Experiment: Static & Role-Aware Baselines vs DraftLens Heuristic Engine in BO3 Fearless Draft.

Compares four drafting strategies on identical inputs (all 56 ordered team-side pairs
from the 8 seeded teams, 3 games per BO3 series = 168 games = 1,680 pick turns per strategy):
  1. random_legal: Uniform random legal pick (respecting bans & Fearless locks)
  2. global_wr_greedy: Static global champion win-rate greedy baseline (unconstrained tier-list)
  3. role_aware_wr_greedy: Role-balanced global win-rate greedy baseline (fills open roles first)
  4. draftlens_heuristic: Actual DraftLens engine via app.services.recommend.get_recommendations

Also runs a side-balanced active-ban + active-pick head-to-head across all 56 ordered
matchups (168 BO3 games) comparing `draftlens_heuristic` against `role_aware_wr_greedy`,
measuring matchup winrate, counter advantage, ally synergy, player comfort hit rate,
valid 5-role composition rate, and opponent comfort ban denial rate.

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
from typing import Any, Dict, List, Tuple

from fastapi import HTTPException

STANDARD_ROLES = ("TOP", "JUG", "MID", "ADC", "SUP")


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


def run_strategy(
    strategy: str,
    team_pairs: List[Tuple[str, str]],
    champ_map: Dict[str, Dict[str, Any]],
    matchup_map: Dict[Tuple[str, str], Tuple[float, float, float]],
    team_comforts: Dict[str, Dict[str, float]],
) -> Dict[str, Any]:
    from app.services.draft import DRAFT_TURNS, advance_next_game, create_draft_session, execute_action
    from app.services.recommend import get_recommendations

    all_champ_ids = sorted(champ_map.keys())
    wr_sorted_cids = sorted(all_champ_ids, key=lambda cid: (-champ_map[cid]["win_rate"], cid))

    comp_metrics: List[Dict[str, float]] = []
    rec_latencies_ms: List[float] = []
    pick_latencies_ms: List[float] = []
    fearless_rejections_verified = 0
    fearless_probes = 0
    total_picks = 0

    for pair_idx, (blue_id, red_id) in enumerate(team_pairs):
        draft = create_draft_session(blue_id, red_id, series_type="BO3", series_name=f"exp_{strategy}_{pair_idx}")
        draft_id = draft["id"]

        for game_idx, forced_winner in enumerate(("blue", "red", "blue")):
            rng = random.Random(202600 + pair_idx * 10 + game_idx)

            for turn in DRAFT_TURNS:
                state = draft
                curr_game = state["games"][-1]
                used = {
                    c["champion_id"]
                    for c in (
                        curr_game["blue_bans"]
                        + curr_game["red_bans"]
                        + curr_game["blue_picks"]
                        + curr_game["red_picks"]
                    )
                }
                series_locked = set(state.get("series_picked_champions", []))

                if turn["action"] == "ban":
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
                elif strategy == "draftlens_heuristic":
                    rec = get_recommendations(draft_id)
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
                evaluate_comp(blue_picks, red_picks, blue_id, red_id, champ_map, matchup_map, team_comforts)
            )
            draft = advance_next_game(draft_id, winner=forced_winner)

    n_games = len(comp_metrics)
    n_comps = n_games * 2
    rec_sorted = sorted(rec_latencies_ms)
    pick_sorted = sorted(pick_latencies_ms)
    valid_comp_rate = round(sum(m["valid_comps"] for m in comp_metrics) / n_comps, 4)

    return {
        "strategy": strategy,
        "series_count": len(team_pairs),
        "games_count": n_games,
        "total_picks": total_picks,
        "valid_comp_rate": valid_comp_rate,
        "role_collision_comp_rate": round(1.0 - valid_comp_rate, 4),
        "mean_distinct_roles_per_5": round(statistics.mean(m["distinct_roles_mean"] for m in comp_metrics), 2),
        "mean_ally_synergy": round(statistics.mean(m["ally_synergy"] for m in comp_metrics), 4),
        "mean_enemy_counter": round(statistics.mean(m["enemy_counter"] for m in comp_metrics), 4),
        "mean_matchup_winrate": round(statistics.mean(m["matchup_winrate"] for m in comp_metrics), 4),
        "comfort_hit_rate": round(sum(m["comfort_hits"] for m in comp_metrics) / total_picks, 4),
        "mean_player_comfort": round(statistics.mean(m["comfort_mean"] for m in comp_metrics), 4),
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
) -> Dict[str, Any]:
    """Side-balanced active-ban + active-pick BO3 head-to-head: draftlens_heuristic vs role_aware_wr_greedy."""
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
    dl_ban_comfort_denials = 0
    base_ban_comfort_denials = 0
    ban_rec_latencies_ms: List[float] = []
    side_picks_total = 0
    side_bans_total = 0
    games_played = 0

    for pair_idx, (blue_id, red_id) in enumerate(ordered_pairs):
        dl_side = "blue" if pair_idx % 2 == 0 else "red"
        draft = create_draft_session(blue_id, red_id, series_type="BO3", series_name=f"h2h_{pair_idx}")
        draft_id = draft["id"]

        for forced_winner in ("blue", "red", "blue"):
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
                    if is_dl_turn:
                        tb0 = time.perf_counter()
                        chosen_cid = get_recommendations(draft_id)["recommendations"][0]["champion_id"]
                        ban_rec_latencies_ms.append((time.perf_counter() - tb0) * 1000.0)
                    else:
                        opp_picks = curr_game["blue_picks"] if turn["side"] == "red" else curr_game["red_picks"]
                        chosen_cid = pick_role_aware_wr_greedy(wr_sorted_cids, used, set(), opp_picks, champ_map)
                    draft = execute_action(draft_id, turn["side"], "ban", chosen_cid)
                    continue

                if is_dl_turn:
                    chosen_cid = get_recommendations(draft_id)["recommendations"][0]["champion_id"]
                else:
                    side_picks = curr_game["blue_picks"] if turn["side"] == "blue" else curr_game["red_picks"]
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

            if len({champ_map[cid]["role"] for cid in dl_picks}) == 5:
                dl_valid_comps += 1
            if len({champ_map[cid]["role"] for cid in base_picks}) == 5:
                base_valid_comps += 1

            side_picks_total += 5
            side_bans_total += 5
            games_played += 1

            draft = advance_next_game(draft_id, winner=forced_winner)

    ban_sorted = sorted(ban_rec_latencies_ms)
    return {
        "opponent_baseline": "role_aware_wr_greedy",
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
        "draftlens_valid_comp_rate": round(dl_valid_comps / games_played, 4),
        "baseline_valid_comp_rate": round(base_valid_comps / games_played, 4),
        "ban_recommend_p50_ms": round(percentile(ban_sorted, 50), 2),
        "ban_recommend_p95_ms": round(percentile(ban_sorted, 95), 2),
    }


def benchmark_scouting(team_ids: List[str]) -> Dict[str, float]:
    from app.services.scout import generate_scout_report

    latencies_ms: List[float] = []
    for _ in range(10):
        for tid in team_ids:
            t0 = time.perf_counter()
            report = generate_scout_report(tid, matches_requested=5)
            latencies_ms.append((time.perf_counter() - t0) * 1000.0)
            assert report is not None and report["team_id"] == tid

    lat_sorted = sorted(latencies_ms)
    return {
        "samples": len(lat_sorted),
        "scout_p50_ms": round(percentile(lat_sorted, 50), 2),
        "scout_p95_ms": round(percentile(lat_sorted, 95), 2),
    }


def main() -> int:
    with tempfile.TemporaryDirectory() as tmpdir:
        setup_isolated_db(tmpdir)
        teams, champ_map, matchup_map, team_comforts = load_reference_tables()
        team_ids = [t["id"] for t in teams]
        ordered_pairs = [(a, b) for a in team_ids for b in team_ids if a != b]  # 56 ordered pairs -> 168 BO3 games

        strategies = ["random_legal", "global_wr_greedy", "role_aware_wr_greedy", "draftlens_heuristic"]
        results = [
            run_strategy(s, ordered_pairs, champ_map, matchup_map, team_comforts)
            for s in strategies
        ]
        h2h = run_head_to_head(ordered_pairs, champ_map, matchup_map, team_comforts)
        scout_bench = benchmark_scouting(team_ids)

    payload = {
        "design": {
            "teams": len(team_ids),
            "ordered_pairs": len(ordered_pairs),
            "games_per_strategy": len(ordered_pairs) * 3,
            "picks_per_strategy": len(ordered_pairs) * 3 * 10,
            "dataset": "Local synthetic SQLite seed (8 teams, 40 players, 60 champions, 3,540 matchup pairs)",
        },
        "draft_strategies": results,
        "head_to_head_vs_role_aware_wr_greedy": h2h,
        "scouting_latency": scout_bench,
    }

    print(json.dumps(payload, indent=2))
    out_path = Path(__file__).resolve().parent / "experiment_results.json"
    out_path.write_text(json.dumps(payload, indent=2) + "\n", encoding="utf-8")
    return 0


if __name__ == "__main__":
    sys.exit(main())
