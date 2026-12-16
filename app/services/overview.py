"""Overview dashboard statistics service."""

from __future__ import annotations

from typing import Dict
from app.db import get_connection


def get_overview_stats() -> Dict[str, int]:
    conn = get_connection()
    try:
        row = conn.execute("""
        SELECT
            (SELECT COUNT(*) FROM teams) AS team_count,
            (SELECT COUNT(*) FROM players) AS player_count,
            (SELECT COUNT(*) FROM champions) AS champion_count,
            (SELECT COUNT(*) FROM matches) AS match_count,
            (SELECT COUNT(*) FROM drafts) AS series_count,
            (SELECT COUNT(*) FROM drafts WHERE status = 'completed') AS completed_series_count,
            (SELECT COUNT(*) FROM drafts WHERE status = 'in_progress') AS in_progress_series_count
        """).fetchone()
        return dict(row)
    finally:
        conn.close()