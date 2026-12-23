"""Teams, Players, Matches, and Champions endpoints."""

from __future__ import annotations

from typing import List, Optional
from fastapi import APIRouter, HTTPException, Query
from app.db import get_connection, row_to_dict
from app.services.overview import get_overview_stats

router = APIRouter()


@router.get("/stats")
def get_dashboard_stats():
    return get_overview_stats()


@router.get("/teams")
def list_teams(style: Optional[str] = Query(None, description="Filter by team style")):
    conn = get_connection()
    try:
        cur = conn.cursor()
        if style:
            cur.execute("SELECT * FROM teams WHERE style = ?", (style,))
        else:
            cur.execute("SELECT * FROM teams ORDER BY win_rate DESC")
        rows = cur.fetchall()
        return [row_to_dict(r) for r in rows]
    finally:
        conn.close()


@router.get("/teams/{team_id}")
def get_team(team_id: str):
    conn = get_connection()
    try:
        cur = conn.cursor()
        cur.execute("SELECT * FROM teams WHERE id = ?", (team_id,))
        row = cur.fetchone()
        if not row:
            raise HTTPException(status_code=404, detail=f"Team '{team_id}' not found")
        team = row_to_dict(row)

        # Also attach roster players and recent 5 matches
        cur.execute("SELECT * FROM players WHERE team_id = ? ORDER BY id ASC", (team_id,))
        team["players"] = [row_to_dict(p) for p in cur.fetchall()]

        cur.execute(
            "SELECT * FROM matches WHERE team_id = ? OR opponent_id = ? ORDER BY played_at DESC, id DESC LIMIT 5",
            (team_id, team_id),
        )
        team["recent_matches"] = [row_to_dict(m) for m in cur.fetchall()]
        return team
    finally:
        conn.close()


@router.get("/players")
def list_players(team_id: Optional[str] = Query(None, description="Filter by team ID")):
    conn = get_connection()
    try:
        cur = conn.cursor()
        if team_id:
            cur.execute("SELECT * FROM players WHERE team_id = ? ORDER BY id ASC", (team_id,))
        else:
            cur.execute("SELECT * FROM players ORDER BY team_id, id ASC")
        rows = cur.fetchall()
        return [row_to_dict(r) for r in rows]
    finally:
        conn.close()


@router.get("/matches")
def list_matches(
    team_id: Optional[str] = Query(None, description="Filter by team ID"),
    limit: int = Query(20, ge=1, le=100, description="Page limit, default 20, max 100"),
):
    conn = get_connection()
    try:
        cur = conn.cursor()
        if team_id:
            cur.execute(
                "SELECT * FROM matches WHERE team_id = ? OR opponent_id = ? ORDER BY played_at DESC, id DESC LIMIT ?",
                (team_id, team_id, limit),
            )
        else:
            cur.execute("SELECT * FROM matches ORDER BY played_at DESC, id DESC LIMIT ?", (limit,))
        rows = cur.fetchall()
        return [row_to_dict(r) for r in rows]
    finally:
        conn.close()


@router.get("/champions")
def list_champions(role: Optional[str] = Query(None, description="Filter by role")):
    conn = get_connection()
    try:
        cur = conn.cursor()
        cur.execute("SELECT id, name FROM champions")
        champ_names = {row["id"]: row["name"] for row in cur.fetchall()}

        cur.execute("SELECT champion_a, champion_b, winrate, synergy, counter FROM matchups")
        matchup_stats: dict[str, dict] = {}
        for row in cur.fetchall():
            ca = row["champion_a"]
            cb = row["champion_b"]
            entry = matchup_stats.setdefault(ca, {
                "wr_sum": 0.0,
                "count": 0,
                "best_syn": None,
                "best_cnt": None,
                "worst_cnt": None,
            })
            entry["wr_sum"] += row["winrate"]
            entry["count"] += 1
            if entry["best_syn"] is None or row["synergy"] > entry["best_syn"]["synergy"]:
                entry["best_syn"] = {
                    "champion_id": cb,
                    "champion_name": champ_names.get(cb, cb),
                    "synergy": row["synergy"],
                }
            if entry["best_cnt"] is None or row["counter"] > entry["best_cnt"]["counter"]:
                entry["best_cnt"] = {
                    "champion_id": cb,
                    "champion_name": champ_names.get(cb, cb),
                    "counter": row["counter"],
                }
            if entry["worst_cnt"] is None or row["counter"] < entry["worst_cnt"]["counter"]:
                entry["worst_cnt"] = {
                    "champion_id": cb,
                    "champion_name": champ_names.get(cb, cb),
                    "counter": row["counter"],
                }

        if role:
            cur.execute("SELECT * FROM champions WHERE role = ? ORDER BY win_rate DESC", (role.upper(),))
        else:
            cur.execute("SELECT * FROM champions ORDER BY role, win_rate DESC")
        rows = cur.fetchall()
        results = []
        for r in rows:
            champ = row_to_dict(r)
            stats = matchup_stats.get(champ["id"])
            if stats and stats["count"] > 0:
                champ["matchup_summary"] = {
                    "pair_count": stats["count"],
                    "avg_matchup_winrate": round(stats["wr_sum"] / stats["count"], 3),
                    "best_synergy": stats["best_syn"],
                    "best_counter": stats["best_cnt"],
                    "hardest_counter": stats["worst_cnt"],
                }
            else:
                champ["matchup_summary"] = {
                    "pair_count": 0,
                    "avg_matchup_winrate": champ["win_rate"],
                    "best_synergy": None,
                    "best_counter": None,
                    "hardest_counter": None,
                }
            results.append(champ)
        return results
    finally:
        conn.close()
