"""Macro Scouting Analysis Service."""

from __future__ import annotations

import json
from typing import Any, Dict, List, Optional
from app.db import get_connection, row_to_dict


def _estimate_objective_timeline(match: Dict[str, Any]) -> List[Dict[str, Any]]:
    objectives = match.get("objectives") or {}
    duration = max(2, int(match.get("duration_minutes") or 2))
    max_minute = max(1, duration - 1)
    rules = [
        ("dragon", "dragons", 4, 6, 5),
        ("herald", "heralds", 2, 9, 7),
        ("baron", "barons", 2, 21, 8),
    ]
    events = []
    for objective, count_key, maximum, first_minute, interval in rules:
        own_count = max(0, min(maximum, int(objectives.get(count_key, 0) or 0)))
        counts = ((match["team_id"], own_count), (match["opponent_id"], maximum - own_count))
        for team_index, (team_id, count) in enumerate(counts):
            for index in range(count):
                minute = min(first_minute + interval * index + team_index * 2, max_minute)
                events.append({
                    "objective": objective,
                    "minute": minute,
                    "team_id": team_id,
                    "estimated": True,
                })
    return sorted(events, key=lambda event: event["minute"])


def _infer_comp_preference(style: str, avg_gold_15: int, avg_baron_rate: float) -> str:
    if avg_gold_15 >= 400 or style == "early-aggression":
        return "前中期进攻阵容（偏重对线压制与先锋滚雪球）"
    if avg_gold_15 <= -200 or style == "late-macro" or avg_baron_rate >= 0.55:
        return "后期团战阵容（偏重发育运营与大龙阵地战）"
    return "前中期小规模团战阵容（偏重资源拉扯与中期接团）"


def generate_scout_report(team_id: str, matches_requested: int = 5) -> Dict[str, Any]:
    conn = get_connection()
    try:
        cur = conn.cursor()
        # Verify team
        cur.execute("SELECT * FROM teams WHERE id = ?", (team_id,))
        team_row = cur.fetchone()
        if not team_row:
            return None

        team = row_to_dict(team_row)

        # Fetch recent matches for this team (deterministic tie-breaker on id)
        cur.execute(
            """
            SELECT * FROM matches
            WHERE team_id = ? OR opponent_id = ?
            ORDER BY played_at DESC, id DESC
            LIMIT ?
            """,
            (team_id, team_id, matches_requested),
        )
        matches = [row_to_dict(m) for m in cur.fetchall()]
        analyzed_count = len(matches)

        if analyzed_count == 0:
            # Fallback to team baseline stats
            obj_rates = team.get("objective_rates", {"dragon": 0.5, "herald": 0.5, "baron": 0.5})
            return {
                "team_id": team_id,
                "team_name": team["name"],
                "matches_analyzed": 0,
                "matches_requested": matches_requested,
                "warning": "No match records found; returning baseline stats.",
                "objective_rates": obj_rates,
                "avg_vision_score": team["avg_vision_score"],
                "first_blood_rate": team["first_blood_rate"],
                "gold_diff_at_15": 0,
                "comp_preference": _infer_comp_preference(team["style"], 0, obj_rates.get("baron", 0.5)),
                "style_summary": f"基础战队风格：{team['style']}",
                "champion_preferences": [],
                "gold_diff_curve": [],
                "recent_matches": [],
                "objective_timeline": [],
                "objective_timeline_is_estimated": True,
            }

        # Calculate statistics across analyzed matches
        total_dragons = 0
        total_barons = 0
        total_heralds = 0
        total_fb = 0
        total_vision = 0.0
        gold_diff_15_list = []

        minute_diffs: Dict[int, List[int]] = {5: [], 10: [], 15: [], 20: [], 25: [], 30: []}

        for m in matches:
            is_main_team = (m["team_id"] == team_id)
            objs = m.get("objectives", {})
            dragons = objs.get("dragons", 0)
            barons = objs.get("barons", 0)
            heralds = objs.get("heralds", 0)

            # Invert perspective if team was the opponent
            if not is_main_team:
                timeline = objs.get("timeline") or []
                if timeline:
                    team_dragons = sum(1 for ev in timeline if ev.get("team_id") == team_id and ev.get("objective") == "dragon")
                    team_barons = sum(1 for ev in timeline if ev.get("team_id") == team_id and ev.get("objective") == "baron")
                    team_heralds = sum(1 for ev in timeline if ev.get("team_id") == team_id and ev.get("objective") == "herald")
                else:
                    team_won = (m["result"] == "loss")
                    team_dragons = max(0, 4 - dragons) if team_won else min(1, dragons)
                    team_barons = 1 if team_won and barons == 0 else 0
                    team_heralds = 1 if team_won and heralds == 0 else 0
                team_fb = 1 - m.get("first_blood", 0)
                team_vision = round(150.0 - m.get("vision_score", 75.0), 1)
            else:
                team_fb = m.get("first_blood", 0)
                team_dragons = dragons
                team_barons = barons
                team_heralds = heralds
                team_vision = m.get("vision_score", 75.0)

            total_dragons += team_dragons
            total_barons += team_barons
            total_heralds += team_heralds
            total_fb += team_fb
            total_vision += team_vision

            curve = m.get("gold_diff_curve", [])
            for pt in curve:
                m_num = pt.get("minute")
                diff = pt.get("diff", 0)
                if not is_main_team:
                    diff = -diff
                if m_num in minute_diffs:
                    minute_diffs[m_num].append(diff)
                if m_num == 15:
                    gold_diff_15_list.append(diff)

        avg_dragons_rate = round(min(1.0, total_dragons / (analyzed_count * 3.5)), 2)
        avg_baron_rate = round(min(1.0, total_barons / (analyzed_count * 1.5)), 2)
        avg_herald_rate = round(min(1.0, total_heralds / (analyzed_count * 1.5)), 2)
        avg_vision = round(total_vision / analyzed_count, 1)
        fb_rate = round(total_fb / analyzed_count, 2)
        avg_gold_15 = int(sum(gold_diff_15_list) / len(gold_diff_15_list)) if gold_diff_15_list else 0

        # Build aggregated gold diff curve
        avg_curve = []
        for m_num in sorted(minute_diffs.keys()):
            diffs = minute_diffs[m_num]
            if diffs:
                avg_curve.append({
                    "minute": m_num,
                    "diff": int(sum(diffs) / len(diffs)),
                })

        cur.execute("SELECT id, name FROM teams")
        team_names = {row[0]: row[1] for row in cur.fetchall()}
        objective_timeline = []
        timeline_has_estimated = False
        for match in matches:
            opponent_id = match["opponent_id"] if match["team_id"] == team_id else match["team_id"]
            raw_events = (match.get("objectives") or {}).get("timeline", [])
            if not raw_events:
                events = _estimate_objective_timeline(match)
                if events:
                    timeline_has_estimated = True
            else:
                events = raw_events
                if any(ev.get("estimated") for ev in events):
                    timeline_has_estimated = True
            objective_timeline.append({
                "match_id": match["id"],
                "played_at": match["played_at"],
                "duration_minutes": match["duration_minutes"],
                "opponent_id": opponent_id,
                "opponent_name": team_names.get(opponent_id, opponent_id),
                "events": [
                    {
                        **event,
                        "team_name": team_names.get(event.get("team_id"), event.get("team_id", "")),
                        "is_target_team": event.get("team_id") == team_id,
                    }
                    for event in sorted(events, key=lambda event: event.get("minute", 0))
                ],
            })

        # Fetch champion preferences from player champion pools
        cur.execute("SELECT champion_pool FROM players WHERE team_id = ?", (team_id,))
        player_rows = cur.fetchall()
        champ_counts: Dict[str, float] = {}
        for pr in player_rows:
            pool = json.loads(pr[0]) if isinstance(pr[0], str) else pr[0]
            for c_entry in pool:
                cid = c_entry.get("champion_id")
                comfort = c_entry.get("comfort", 0.5)
                champ_counts[cid] = champ_counts.get(cid, 0.0) + comfort

        # Lookup champion names
        cur.execute("SELECT id, name, role FROM champions")
        all_champs = {r[0]: (r[1], r[2]) for r in cur.fetchall()}

        sorted_champs = sorted(champ_counts.items(), key=lambda x: x[1], reverse=True)[:5]
        champion_preferences = [
            {
                "champion_id": cid,
                "champion": all_champs.get(cid, (cid, ""))[0],
                "role": all_champs.get(cid, (cid, ""))[1],
                "pick_rate": round(min(0.95, score / 4.0), 2),
            }
            for cid, score in sorted_champs
        ]

        # Style summary generated via rule template
        if avg_gold_15 >= 600:
            style_str = f"前期进攻型：15 分钟平均领先 {avg_gold_15} 经济，一血率 {int(fb_rate*100)}%，优先控小龙与先锋推进"
        elif avg_gold_15 <= -300:
            style_str = f"防守反击型：15 分钟平均落后 {abs(avg_gold_15)} 经济，后期大龙控制率 {int(avg_baron_rate*100)}%，重心在 25 分钟后阵地团战"
        else:
            style_str = f"均衡运营型：15 分钟经济差距平稳（{avg_gold_15:+d}），平均视野分 {avg_vision}，擅长资源拉扯与兵线调配"

        comp_pref = _infer_comp_preference(team["style"], avg_gold_15, avg_baron_rate)

        result = {
            "team_id": team_id,
            "team_name": team["name"],
            "matches_analyzed": analyzed_count,
            "matches_requested": matches_requested,
            "objective_rates": {
                "dragon": avg_dragons_rate,
                "herald": avg_herald_rate,
                "baron": avg_baron_rate,
            },
            "avg_vision_score": avg_vision,
            "first_blood_rate": fb_rate,
            "gold_diff_at_15": avg_gold_15,
            "comp_preference": comp_pref,
            "style_summary": style_str,
            "champion_preferences": champion_preferences,
            "gold_diff_curve": avg_curve,
            "recent_matches": matches,
            "objective_timeline": objective_timeline,
            "objective_timeline_is_estimated": timeline_has_estimated,
        }
        if analyzed_count < matches_requested:
            result["warning"] = f"matches_analyzed ({analyzed_count}) < requested ({matches_requested})"

        return result
    finally:
        conn.close()
