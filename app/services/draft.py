"""Fearless Draft State Machine and Management Service."""

from __future__ import annotations

import itertools
import json
import uuid
from datetime import datetime, timezone
from typing import Any, Dict, List, Optional, Tuple
from fastapi import HTTPException
from app.db import get_connection, row_to_dict

DRAFT_TURNS = [
    {"index": 0, "side": "blue", "action": "ban", "label": "蓝方 1 Ban"},
    {"index": 1, "side": "red", "action": "ban", "label": "红方 1 Ban"},
    {"index": 2, "side": "blue", "action": "ban", "label": "蓝方 2 Ban"},
    {"index": 3, "side": "red", "action": "ban", "label": "红方 2 Ban"},
    {"index": 4, "side": "blue", "action": "ban", "label": "蓝方 3 Ban"},
    {"index": 5, "side": "red", "action": "ban", "label": "红方 3 Ban"},
    {"index": 6, "side": "blue", "action": "pick", "label": "蓝方 1 Pick"},
    {"index": 7, "side": "red", "action": "pick", "label": "红方 1 Pick"},
    {"index": 8, "side": "red", "action": "pick", "label": "红方 2 Pick"},
    {"index": 9, "side": "blue", "action": "pick", "label": "蓝方 2 Pick"},
    {"index": 10, "side": "blue", "action": "pick", "label": "蓝方 3 Pick"},
    {"index": 11, "side": "red", "action": "pick", "label": "红方 3 Pick"},
    {"index": 12, "side": "red", "action": "ban", "label": "红方 4 Ban"},
    {"index": 13, "side": "blue", "action": "ban", "label": "蓝方 4 Ban"},
    {"index": 14, "side": "red", "action": "ban", "label": "红方 5 Ban"},
    {"index": 15, "side": "blue", "action": "ban", "label": "蓝方 5 Ban"},
    {"index": 16, "side": "red", "action": "pick", "label": "红方 4 Pick"},
    {"index": 17, "side": "blue", "action": "pick", "label": "蓝方 4 Pick"},
    {"index": 18, "side": "blue", "action": "pick", "label": "蓝方 5 Pick"},
    {"index": 19, "side": "red", "action": "pick", "label": "红方 5 Pick"},
]


def create_empty_game(game_number: int) -> Dict[str, Any]:
    return {
        "game_number": game_number,
        "blue_bans": [],
        "red_bans": [],
        "blue_picks": [],
        "red_picks": [],
        "turn_history": [],
        "status": "in_progress",
        "winner": None,
    }


def create_draft_session(
    blue_team_id: str,
    red_team_id: str,
    series_type: str = "BO3",
    series_name: str = "",
) -> Dict[str, Any]:
    if series_type not in ("BO1", "BO3", "BO5"):
        raise HTTPException(status_code=400, detail="series_type must be BO1, BO3, or BO5")
    if blue_team_id == red_team_id:
        raise HTTPException(status_code=400, detail="Blue and red teams must be different")
    series_name = series_name.strip()
    if len(series_name) > 80:
        raise HTTPException(status_code=400, detail="series_name must be 80 characters or fewer")

    conn = get_connection()
    try:
        cur = conn.cursor()
        # Verify teams exist
        cur.execute("SELECT id, name FROM teams WHERE id IN (?, ?)", (blue_team_id, red_team_id))
        found_teams = {r[0]: r[1] for r in cur.fetchall()}
        if blue_team_id not in found_teams:
            raise HTTPException(status_code=404, detail=f"Blue team '{blue_team_id}' not found")
        if red_team_id not in found_teams:
            raise HTTPException(status_code=404, detail=f"Red team '{red_team_id}' not found")

        draft_id = f"d_{uuid.uuid4().hex[:8]}"
        now = datetime.now(timezone.utc).isoformat()
        initial_games = [create_empty_game(1)]

        cur.execute("""
        INSERT INTO drafts (
            id, series_name, blue_team_id, red_team_id, series_type, current_game,
            blue_score, red_score, status, series_picked_champions,
            games, current_turn_index, created_at, updated_at
        ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
        """, (
            draft_id, series_name, blue_team_id, red_team_id, series_type, 1,
            0, 0, "in_progress", json.dumps([]),
            json.dumps(initial_games), 0, now, now
        ))
        conn.commit()
    finally:
        conn.close()

    return get_draft_state(draft_id)


def get_draft_state(draft_id: str) -> Dict[str, Any]:
    conn = get_connection()
    try:
        cur = conn.cursor()
        cur.execute("SELECT * FROM drafts WHERE id = ?", (draft_id,))
        row = cur.fetchone()
        if not row:
            raise HTTPException(status_code=404, detail=f"Draft session '{draft_id}' not found")
        data = row_to_dict(row)

        # Lookup team details
        cur.execute("SELECT id, name FROM teams WHERE id IN (?, ?)", (data["blue_team_id"], data["red_team_id"]))
        names = {r[0]: r[1] for r in cur.fetchall()}
        data["blue_team_name"] = names.get(data["blue_team_id"], "")
        data["red_team_name"] = names.get(data["red_team_id"], "")

        # Current turn info
        turn_idx = data["current_turn_index"]
        if turn_idx < len(DRAFT_TURNS):
            data["current_turn"] = DRAFT_TURNS[turn_idx]
            data["game_completed"] = False
        else:
            data["current_turn"] = None
            data["game_completed"] = True

        return data
    finally:
        conn.close()


def get_series_list(
    status: Optional[str] = None,
    team_id: Optional[str] = None,
    series_type: Optional[str] = None,
    query: Optional[str] = None,
) -> List[Dict[str, Any]]:
    conn = get_connection()
    try:
        cur = conn.cursor()
        sql = """
        SELECT d.id, d.blue_team_id, blue.name AS blue_team_name,
               d.red_team_id, red.name AS red_team_name, d.series_type,
               d.series_name, d.current_game, d.blue_score, d.red_score, d.status,
               d.created_at, d.updated_at
        FROM drafts AS d
        LEFT JOIN teams AS blue ON blue.id = d.blue_team_id
        LEFT JOIN teams AS red ON red.id = d.red_team_id
        """
        conditions = []
        params = []
        if status:
            conditions.append("d.status = ?")
            params.append(status)
        if team_id:
            conditions.append("(d.blue_team_id = ? OR d.red_team_id = ?)")
            params.extend((team_id, team_id))
        if series_type:
            conditions.append("d.series_type = ?")
            params.append(series_type)
        if query:
            conditions.append("(d.series_name LIKE ? OR blue.name LIKE ? OR red.name LIKE ?)")
            search = f"%{query.strip()}%"
            params.extend((search, search, search))
        if conditions:
            sql += " WHERE " + " AND ".join(conditions)
        sql += " ORDER BY d.updated_at DESC, d.created_at DESC"
        cur.execute(sql, params)
        return [dict(row) for row in cur.fetchall()]
    finally:
        conn.close()


def rename_series(draft_id: str, series_name: str) -> Dict[str, Any]:
    series_name = series_name.strip()
    if not series_name:
        raise HTTPException(status_code=400, detail="series_name must not be empty")
    if len(series_name) > 80:
        raise HTTPException(status_code=400, detail="series_name must be 80 characters or fewer")

    conn = get_connection()
    try:
        cur = conn.cursor()
        cur.execute("SELECT id FROM drafts WHERE id = ?", (draft_id,))
        if not cur.fetchone():
            raise HTTPException(status_code=404, detail=f"Draft session '{draft_id}' not found")
        cur.execute(
            "UPDATE drafts SET series_name = ?, updated_at = ? WHERE id = ?",
            (series_name, datetime.now(timezone.utc).isoformat(), draft_id),
        )
        conn.commit()
    finally:
        conn.close()
    return get_draft_state(draft_id)


def delete_series(draft_id: str) -> None:
    conn = get_connection()
    try:
        cur = conn.cursor()
        cur.execute("DELETE FROM drafts WHERE id = ?", (draft_id,))
        if cur.rowcount == 0:
            raise HTTPException(status_code=404, detail=f"Draft session '{draft_id}' not found")
        conn.commit()
    finally:
        conn.close()


def execute_action(draft_id: str, side: str, action: str, champion_id: str) -> Dict[str, Any]:
    conn = get_connection()
    try:
        cur = conn.cursor()
        cur.execute("SELECT * FROM drafts WHERE id = ?", (draft_id,))
        row = cur.fetchone()
        if not row:
            raise HTTPException(status_code=404, detail=f"Draft session '{draft_id}' not found")
        data = row_to_dict(row)

        if data["status"] == "completed":
            raise HTTPException(status_code=400, detail="Series is already completed")

        turn_idx = data["current_turn_index"]
        if turn_idx >= len(DRAFT_TURNS):
            raise HTTPException(status_code=400, detail="Current game draft is already finished; proceed to next game")

        expected_turn = DRAFT_TURNS[turn_idx]
        if expected_turn["side"] != side.lower():
            raise HTTPException(
                status_code=400,
                detail=f"Turn mismatch: expected {expected_turn['side']} side turn, got {side}",
            )
        if expected_turn["action"] != action.lower():
            raise HTTPException(
                status_code=400,
                detail=f"Action mismatch: expected {expected_turn['action']}, got {action}",
            )

        # Check champion exists
        cur.execute("SELECT id, name, role FROM champions WHERE id = ?", (champion_id,))
        champ_row = cur.fetchone()
        if not champ_row:
            raise HTTPException(status_code=404, detail=f"Champion '{champion_id}' not found")
        champ_name = champ_row[1]
        champ_role = champ_row[2]

        # 1. Global Fearless Draft check for picks:
        # Previously picked champions in earlier games of the series cannot be picked again
        series_picked = data.get("series_picked_champions", [])
        if action == "pick" and champion_id in series_picked:
            raise HTTPException(
                status_code=400,
                detail="champion already picked in this series (Fearless Draft)",
            )

        # 2. Check current game picks & bans
        games = data.get("games", [])
        curr_game = games[-1]
        all_current = curr_game["blue_bans"] + curr_game["red_bans"] + curr_game["blue_picks"] + curr_game["red_picks"]
        if any(c["champion_id"] == champion_id for c in all_current):
            raise HTTPException(
                status_code=400,
                detail=f"Champion '{champ_name}' has already been banned or picked in this game",
            )

        entry = {
            "turn_index": turn_idx,
            "side": side.lower(),
            "action": action.lower(),
            "champion_id": champion_id,
            "champion_name": champ_name,
            "role": champ_role,
        }

        if action == "ban":
            if side == "blue":
                curr_game["blue_bans"].append(entry)
            else:
                curr_game["red_bans"].append(entry)
        else:
            if side == "blue":
                curr_game["blue_picks"].append(entry)
            else:
                curr_game["red_picks"].append(entry)

        curr_game["turn_history"].append(entry)
        next_turn = turn_idx + 1

        if next_turn >= len(DRAFT_TURNS):
            curr_game["status"] = "completed"

        now = datetime.now(timezone.utc).isoformat()
        cur.execute("""
        UPDATE drafts
        SET games = ?, current_turn_index = ?, updated_at = ?
        WHERE id = ?
        """, (json.dumps(games), next_turn, now, draft_id))
        conn.commit()

        return get_draft_state(draft_id)
    finally:
        conn.close()


def advance_next_game(draft_id: str, winner: Optional[str] = None) -> Dict[str, Any]:
    conn = get_connection()
    try:
        cur = conn.cursor()
        cur.execute("SELECT * FROM drafts WHERE id = ?", (draft_id,))
        row = cur.fetchone()
        if not row:
            raise HTTPException(status_code=404, detail=f"Draft session '{draft_id}' not found")
        data = row_to_dict(row)

        if data["status"] == "completed":
            raise HTTPException(status_code=400, detail="Series is already completed")

        games = data.get("games", [])
        curr_game = games[-1]

        # Require current game draft to be finished
        if data["current_turn_index"] < len(DRAFT_TURNS):
            raise HTTPException(status_code=400, detail="Cannot advance: current game draft is not finished yet")

        # Record winner
        if winner in ("blue", "red"):
            curr_game["winner"] = winner
            if winner == "blue":
                data["blue_score"] += 1
            else:
                data["red_score"] += 1
        else:
            # Default to blue if unspecified
            curr_game["winner"] = "blue"
            data["blue_score"] += 1

        # Accumulate picked champions into series_picked_champions for Fearless rule
        series_picked = set(data.get("series_picked_champions", []))
        for p in curr_game["blue_picks"] + curr_game["red_picks"]:
            series_picked.add(p["champion_id"])
        new_series_picked = sorted(list(series_picked))

        # Check win condition
        win_threshold = 2 if data["series_type"] == "BO3" else (3 if data["series_type"] == "BO5" else 1)
        if data["blue_score"] >= win_threshold or data["red_score"] >= win_threshold:
            data["status"] = "completed"
        else:
            # Start next game
            next_game_num = len(games) + 1
            games.append(create_empty_game(next_game_num))
            data["current_game"] = next_game_num
            data["current_turn_index"] = 0

        now = datetime.now(timezone.utc).isoformat()
        cur.execute("""
        UPDATE drafts
        SET games = ?, current_game = ?, current_turn_index = ?,
            blue_score = ?, red_score = ?, status = ?,
            series_picked_champions = ?, updated_at = ?
        WHERE id = ?
        """, (
            json.dumps(games), data["current_game"], data["current_turn_index"],
            data["blue_score"], data["red_score"], data["status"],
            json.dumps(new_series_picked), now, draft_id
        ))
        conn.commit()

        return get_draft_state(draft_id)
    finally:
        conn.close()


STANDARD_ROLES = ("TOP", "JUG", "MID", "ADC", "SUP")


def undo_last_action(draft_id: str) -> Dict[str, Any]:
    """Undo the most recent ban or pick in the current game of a draft session."""
    conn = get_connection()
    try:
        cur = conn.cursor()
        cur.execute("SELECT * FROM drafts WHERE id = ?", (draft_id,))
        row = cur.fetchone()
        if not row:
            raise HTTPException(status_code=404, detail=f"Draft session '{draft_id}' not found")
        data = row_to_dict(row)

        if data["status"] == "completed":
            raise HTTPException(status_code=400, detail="Series is already completed; cannot undo")

        games = data.get("games", [])
        if not games:
            raise HTTPException(status_code=400, detail="No active game in this draft session")
        curr_game = games[-1]
        turn_history = curr_game.get("turn_history", [])
        if data["current_turn_index"] <= 0 or not turn_history:
            raise HTTPException(status_code=400, detail="No actions to undo in the current game")

        last_entry = turn_history.pop()
        bucket_key = f"{last_entry['side']}_{last_entry['action']}s"
        bucket = curr_game.get(bucket_key, [])
        if bucket and bucket[-1].get("champion_id") == last_entry.get("champion_id"):
            bucket.pop()
        else:
            curr_game[bucket_key] = [
                item for item in bucket if item.get("turn_index") != last_entry.get("turn_index")
            ]

        curr_game["status"] = "in_progress"
        new_turn_idx = max(0, data["current_turn_index"] - 1)
        now = datetime.now(timezone.utc).isoformat()
        cur.execute(
            """
            UPDATE drafts
            SET games = ?, current_turn_index = ?, updated_at = ?
            WHERE id = ?
            """,
            (json.dumps(games), new_turn_idx, now, draft_id),
        )
        conn.commit()
    finally:
        conn.close()

    return get_draft_state(draft_id)


def _compute_side_comfort_map(cur, team_id: str) -> Dict[str, float]:
    cur.execute("SELECT champion_pool FROM players WHERE team_id = ?", (team_id,))
    comforts: Dict[str, float] = {}
    for (r_pool,) in cur.fetchall():
        pool_list = json.loads(r_pool) if isinstance(r_pool, str) else r_pool
        for entry in pool_list:
            cid = entry.get("champion_id")
            if cid:
                val = float(entry.get("comfort", 0.6))
                if cid not in comforts or val > comforts[cid]:
                    comforts[cid] = val
    return comforts


def get_draft_analysis(draft_id: str) -> Dict[str, Any]:
    """Compute live Blue vs Red draft edge and Fearless role-pool depletion."""
    state = get_draft_state(draft_id)
    curr_game = state["games"][-1]
    blue_picks = curr_game.get("blue_picks", [])
    red_picks = curr_game.get("red_picks", [])
    blue_cids = [p["champion_id"] for p in blue_picks]
    red_cids = [p["champion_id"] for p in red_picks]
    picked_all = blue_cids + red_cids

    conn = get_connection()
    try:
        cur = conn.cursor()
        blue_comforts = _compute_side_comfort_map(cur, state["blue_team_id"])
        red_comforts = _compute_side_comfort_map(cur, state["red_team_id"])

        matchup_map: Dict[Tuple[str, str], Tuple[float, float, float]] = {}
        if len(picked_all) >= 2:
            placeholders = ",".join("?" for _ in picked_all)
            cur.execute(
                f"""
                SELECT champion_a, champion_b, winrate, synergy, counter
                FROM matchups
                WHERE champion_a IN ({placeholders}) AND champion_b IN ({placeholders})
                """,
                picked_all + picked_all,
            )
            for ca, cb, wr, syn, cnt in cur.fetchall():
                matchup_map[(ca, cb)] = (wr, syn, cnt)

        cur.execute("SELECT id, role FROM champions")
        all_champs = [(r[0], r[1]) for r in cur.fetchall()]
    finally:
        conn.close()

    def _side_metrics(side_picks: List[Dict[str, Any]], opp_picks: List[Dict[str, Any]], comforts: Dict[str, float]) -> Dict[str, Any]:
        cids = [p["champion_id"] for p in side_picks]
        opp_cids = [p["champion_id"] for p in opp_picks]
        syns = [matchup_map[(ca, cb)][1] for ca, cb in itertools.combinations(cids, 2) if (ca, cb) in matchup_map]
        wrs = [matchup_map[(ca, cb)][0] for ca in cids for cb in opp_cids if (ca, cb) in matchup_map]
        cnts = [matchup_map[(ca, cb)][2] for ca in cids for cb in opp_cids if (ca, cb) in matchup_map]
        comfort_hits = sum(1 for cid in cids if cid in comforts)
        comfort_vals = [comforts.get(cid, 0.60) for cid in cids]

        avg_syn = round(sum(syns) / len(syns), 4) if syns else 0.0
        avg_wr = round(sum(wrs) / len(wrs), 4) if wrs else 0.5
        avg_cnt = round(sum(cnts) / len(cnts), 4) if cnts else 0.0
        avg_comfort = round(sum(comfort_vals) / len(comfort_vals), 4) if comfort_vals else 0.0

        roles_list = [p.get("role") for p in side_picks if p.get("role")]
        filled_roles = [r for r in STANDARD_ROLES if r in roles_list]
        open_roles = [r for r in STANDARD_ROLES if r not in filled_roles]

        norm_syn = max(0.0, min(1.0, (avg_syn + 0.15) / 0.45))
        norm_cnt = max(0.0, min(1.0, (avg_cnt + 0.25) / 0.50))
        edge_score = round(0.35 * avg_wr + 0.25 * norm_syn + 0.25 * norm_cnt + 0.15 * (avg_comfort if cids else 0.60), 4)

        return {
            "picks_count": len(cids),
            "filled_roles": filled_roles,
            "open_roles": open_roles,
            "valid_role_spread": len(set(roles_list)) == len(roles_list),
            "ally_synergy": avg_syn,
            "matchup_winrate": avg_wr,
            "counter_delta": avg_cnt,
            "comfort_hits": comfort_hits,
            "mean_comfort": avg_comfort,
            "edge_score": edge_score,
        }

    blue_metrics = _side_metrics(blue_picks, red_picks, blue_comforts)
    red_metrics = _side_metrics(red_picks, blue_picks, red_comforts)

    if len(blue_cids) == 0 and len(red_cids) == 0:
        favored = "even"
    elif blue_metrics["edge_score"] > red_metrics["edge_score"] + 0.01:
        favored = "blue"
    elif red_metrics["edge_score"] > blue_metrics["edge_score"] + 0.01:
        favored = "red"
    else:
        favored = "even"

    series_locked = set(state.get("series_picked_champions", []))
    current_used = {
        c["champion_id"]
        for c in (
            curr_game.get("blue_bans", [])
            + curr_game.get("red_bans", [])
            + blue_picks
            + red_picks
        )
    }

    fearless_pool = []
    for role in STANDARD_ROLES:
        role_cids = [cid for cid, r in all_champs if r == role]
        locked_cnt = sum(1 for cid in role_cids if cid in series_locked)
        used_cnt = sum(1 for cid in role_cids if cid in current_used and cid not in series_locked)
        avail_cnt = len(role_cids) - locked_cnt - used_cnt
        fearless_pool.append({
            "role": role,
            "total": len(role_cids),
            "series_locked": locked_cnt,
            "current_used": used_cnt,
            "available": max(0, avail_cnt),
            "scarcity": avail_cnt <= 3,
        })

    return {
        "draft_id": draft_id,
        "current_game": state["current_game"],
        "blue": {"team_id": state["blue_team_id"], "team_name": state["blue_team_name"], **blue_metrics},
        "red": {"team_id": state["red_team_id"], "team_name": state["red_team_name"], **red_metrics},
        "favored_side": favored,
        "edge_diff": round(blue_metrics["edge_score"] - red_metrics["edge_score"], 4),
        "series_locked_count": len(series_locked),
        "fearless_pool": fearless_pool,
    }


def get_series_history(draft_id: str) -> Dict[str, Any]:
    state = get_draft_state(draft_id)
    conn = get_connection()
    try:
        cur = conn.cursor()
        blue_comforts = _compute_side_comfort_map(cur, state["blue_team_id"])
        red_comforts = _compute_side_comfort_map(cur, state["red_team_id"])
        cur.execute("SELECT id, role FROM champions")
        all_champs = [(r[0], r[1]) for r in cur.fetchall()]
    finally:
        conn.close()

    games = state["games"]
    blue_comfort_picks = sum(
        1 for g in games for p in g.get("blue_picks", []) if p.get("champion_id") in blue_comforts
    )
    red_comfort_picks = sum(
        1 for g in games for p in g.get("red_picks", []) if p.get("champion_id") in red_comforts
    )
    unique_picked = {
        p.get("champion_id")
        for g in games
        for p in (g.get("blue_picks", []) + g.get("red_picks", []))
        if p.get("champion_id")
    }
    completed_games = sum(1 for g in games if g.get("winner") in ("blue", "red"))
    locked_set = set(state["series_picked_champions"]) | unique_picked
    remaining_by_role = {
        role: sum(1 for cid, r in all_champs if r == role and cid not in locked_set)
        for role in STANDARD_ROLES
    }

    return {
        "draft_id": state["id"],
        "series_name": state.get("series_name", ""),
        "series_type": state["series_type"],
        "blue_team": {"id": state["blue_team_id"], "name": state["blue_team_name"], "score": state["blue_score"]},
        "red_team": {"id": state["red_team_id"], "name": state["red_team_name"], "score": state["red_score"]},
        "status": state["status"],
        "series_picked_champions": state["series_picked_champions"],
        "total_games": len(games),
        "series_summary": {
            "completed_games": completed_games,
            "unique_champions_picked": len(unique_picked),
            "total_champion_pool": len(all_champs),
            "blue_comfort_picks": blue_comfort_picks,
            "red_comfort_picks": red_comfort_picks,
            "remaining_by_role": remaining_by_role,
        },
        "games": games,
    }
