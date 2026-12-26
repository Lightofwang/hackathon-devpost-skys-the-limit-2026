"""Macro Scouting Analysis Service."""

from __future__ import annotations

import json
from typing import Any, Dict, List, Optional
from app.db import get_connection, row_to_dict


STYLE_LABELS_ZH = {
    "early-aggression": "前期进攻",
    "late-macro": "运营后期",
    "skirmish": "打架型",
}
STANDARD_ROLES = ("TOP", "JUG", "MID", "ADC", "SUP")
ROLE_LABELS_ZH = {
    "TOP": "上单",
    "JUG": "打野",
    "MID": "中单",
    "ADC": "射手",
    "SUP": "辅助",
}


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


def _build_style_clash(
    our_team: Dict[str, Any],
    opp_team: Dict[str, Any],
    our_report: Dict[str, Any],
    opp_report: Dict[str, Any],
    deltas: Dict[str, float],
) -> Dict[str, Any]:
    our_style = our_team["style"]
    opp_style = opp_team["style"]
    our_zh = STYLE_LABELS_ZH.get(our_style, our_style)
    opp_zh = STYLE_LABELS_ZH.get(opp_style, opp_style)

    if our_style == "early-aggression" and opp_style == "late-macro":
        headline = f"{our_zh} vs {opp_zh}：前 20 分钟控图提速，防止拖入大龙后期"
        timing_window = "5–20 分钟先锋与小龙听牌窗口"
    elif our_style == "late-macro" and opp_style == "early-aggression":
        headline = f"{our_zh} vs {opp_zh}：稳住对线期视野，25 分钟后接管团战"
        timing_window = "25 分钟后视野布控与男爵阵地战"
    elif opp_style == "skirmish":
        headline = f"{our_zh} vs {opp_zh}：防范高频小规模接团，压缩对手滚雪球空间"
        timing_window = "8–18 分钟河道与先锋碰撞期"
    else:
        headline = f"{our_zh} vs {opp_zh}：围绕资源交换与线权协同决定节奏"
        timing_window = "10–25 分钟小龙刷新与中塔争夺"

    conditions: List[str] = []
    gd15 = int(deltas["gold_diff_at_15"])
    if gd15 >= 200:
        conditions.append(f"前 15 分钟经济领先优势 {gd15:+d}，建议围绕下半区强打线权压制")
    elif gd15 <= -200:
        conditions.append(f"前 15 分钟经济预期落后 {gd15:+d}，前期需避战止损并保核发育")
    else:
        conditions.append(f"双方前 15 分钟经济接近（{gd15:+d}），BP 应优先锁定稳定对线与协同")

    vis_delta = deltas["avg_vision_score"]
    if vis_delta < -2.0:
        conditions.append(f"对手视野分高出 {abs(vis_delta):.1f}，需提前排眼并避免盲探河道草丛")
    elif vis_delta > 2.0:
        conditions.append(f"我方视野分领先 {vis_delta:+.1f}，可利用视野差逼迫男爵与边路抓单")
    else:
        conditions.append(f"双方视野控制接近（差值 {vis_delta:+.1f}），重点抢占小龙前 60 秒河道视野")

    dr_delta = deltas["dragon_rate"]
    br_delta = deltas["baron_rate"]
    if opp_report["objective_rates"]["baron"] >= 0.55 and br_delta < 0:
        conditions.append(f"对手男爵控制率达 {int(opp_report['objective_rates']['baron']*100)}%，20 分钟后需保留大龙区惩戒与开团权")
    elif dr_delta >= 0.10:
        conditions.append(f"我方小龙控制率领先 {int(dr_delta*100)}%，可依托龙魂节奏迫使对手接团")
    elif dr_delta <= -0.10:
        conditions.append(f"对手小龙控制率高出 {int(abs(dr_delta)*100)}%，必要时用先锋与边路塔皮置换前两条小龙")
    else:
        conditions.append(f"对手一血率 {int(opp_report['first_blood_rate']*100)}%，一级站位与打野首轮刷野需做针对布防")

    return {
        "our_style": our_style,
        "our_style_label": our_zh,
        "opponent_style": opp_style,
        "opponent_style_label": opp_zh,
        "headline": headline,
        "timing_window": timing_window,
        "win_conditions": conditions,
    }


def generate_matchup_scout(team_id: str, opponent_id: str, matches_requested: int = 10) -> Optional[Dict[str, Any]]:
    """Build a pre-match head-to-head scouting briefing comparing our team vs an opponent."""
    if team_id == opponent_id:
        raise ValueError("team_id and opponent_id must be different")

    our_report = generate_scout_report(team_id, matches_requested=matches_requested)
    opp_report = generate_scout_report(opponent_id, matches_requested=matches_requested)
    if our_report is None or opp_report is None:
        return None

    conn = get_connection()
    try:
        cur = conn.cursor()
        cur.execute("SELECT * FROM teams WHERE id IN (?, ?)", (team_id, opponent_id))
        teams_map = {r["id"]: row_to_dict(r) for r in cur.fetchall()}
        our_team = teams_map[team_id]
        opp_team = teams_map[opponent_id]

        # Direct H2H match history across the full matches table
        cur.execute(
            """
            SELECT * FROM matches
            WHERE (team_id = ? AND opponent_id = ?)
               OR (team_id = ? AND opponent_id = ?)
            ORDER BY played_at DESC, id DESC
            """,
            (team_id, opponent_id, opponent_id, team_id),
        )
        h2h_rows = [row_to_dict(r) for r in cur.fetchall()]

        # Load players & champions for role-by-role comfort matrix
        cur.execute("SELECT * FROM players WHERE team_id IN (?, ?)", (team_id, opponent_id))
        player_rows = [row_to_dict(r) for r in cur.fetchall()]

        cur.execute("SELECT id, name, role, win_rate, pick_rate, ban_rate FROM champions")
        champ_map = {r["id"]: dict(r) for r in cur.fetchall()}
    finally:
        conn.close()

    # Compute H2H perspective strictly from `team_id`
    h2h_wins = 0
    h2h_losses = 0
    h2h_durations: List[float] = []
    h2h_gd15: List[int] = []
    recent_meetings: List[Dict[str, Any]] = []

    for m in h2h_rows:
        is_home = m["team_id"] == team_id
        team_won = (m["result"] == "win") if is_home else (m["result"] == "loss")
        if team_won:
            h2h_wins += 1
        else:
            h2h_losses += 1
        h2h_durations.append(float(m.get("duration_minutes", 30.0)))

        gd15 = None
        for pt in m.get("gold_diff_curve") or []:
            if pt.get("minute") == 15:
                gd15 = int(pt.get("diff", 0)) if is_home else -int(pt.get("diff", 0))
                h2h_gd15.append(gd15)
                break

        if len(recent_meetings) < 5:
            objs = m.get("objectives") or {}
            timeline = objs.get("timeline") or []
            if is_home:
                own_dr = objs.get("dragons", 0)
                own_br = objs.get("barons", 0)
                own_hr = objs.get("heralds", 0)
            elif timeline:
                own_dr = sum(1 for ev in timeline if ev.get("team_id") == team_id and ev.get("objective") == "dragon")
                own_br = sum(1 for ev in timeline if ev.get("team_id") == team_id and ev.get("objective") == "baron")
                own_hr = sum(1 for ev in timeline if ev.get("team_id") == team_id and ev.get("objective") == "herald")
            else:
                own_dr = max(0, 4 - objs.get("dragons", 0)) if team_won else min(1, objs.get("dragons", 0))
                own_br = 1 if team_won and objs.get("barons", 0) == 0 else 0
                own_hr = 1 if team_won and objs.get("heralds", 0) == 0 else 0

            recent_meetings.append({
                "match_id": m["id"],
                "played_at": m["played_at"],
                "result": "win" if team_won else "loss",
                "duration_minutes": m["duration_minutes"],
                "gold_diff_at_15": gd15,
                "objectives": {"dragons": own_dr, "heralds": own_hr, "barons": own_br},
            })

    h2h_count = len(h2h_rows)
    head_to_head = {
        "matches_count": h2h_count,
        "wins": h2h_wins,
        "losses": h2h_losses,
        "win_rate": round(h2h_wins / h2h_count, 2) if h2h_count else None,
        "avg_duration_minutes": round(sum(h2h_durations) / h2h_count, 1) if h2h_count else None,
        "avg_gold_diff_at_15": int(sum(h2h_gd15) / len(h2h_gd15)) if h2h_gd15 else None,
        "recent_meetings": recent_meetings,
        "note": (
            f"已命中 {h2h_count} 场历史直接交手记录（视角：{our_team['name']}）。"
            if h2h_count
            else "当前样例库暂无两队直接交手记录；宏观差值与 Ban 位蓝图基于各自近期对局及选手英雄池。"
        ),
    }

    macro_deltas = {
        "gold_diff_at_15": int(our_report["gold_diff_at_15"] - opp_report["gold_diff_at_15"]),
        "avg_vision_score": round(our_report["avg_vision_score"] - opp_report["avg_vision_score"], 1),
        "first_blood_rate": round(our_report["first_blood_rate"] - opp_report["first_blood_rate"], 2),
        "dragon_rate": round(our_report["objective_rates"]["dragon"] - opp_report["objective_rates"]["dragon"], 2),
        "herald_rate": round(our_report["objective_rates"]["herald"] - opp_report["objective_rates"]["herald"], 2),
        "baron_rate": round(our_report["objective_rates"]["baron"] - opp_report["objective_rates"]["baron"], 2),
    }

    style_clash = _build_style_clash(our_team, opp_team, our_report, opp_report, macro_deltas)

    # Build role-by-role comfort matrix & pre-series target ban blueprint
    our_by_role = {p["role"]: p for p in player_rows if p["team_id"] == team_id}
    opp_by_role = {p["role"]: p for p in player_rows if p["team_id"] == opponent_id}

    role_matchups: List[Dict[str, Any]] = []
    ban_candidates: List[Dict[str, Any]] = []

    for role in STANDARD_ROLES:
        our_p = our_by_role.get(role)
        opp_p = opp_by_role.get(role)
        our_pool = {e["champion_id"]: float(e.get("comfort", 0.6)) for e in ((our_p or {}).get("champion_pool") or []) if e.get("champion_id")}
        opp_pool = {e["champion_id"]: float(e.get("comfort", 0.6)) for e in ((opp_p or {}).get("champion_pool") or []) if e.get("champion_id")}

        contested_ids = sorted(set(our_pool) & set(opp_pool), key=lambda cid: -(opp_pool[cid] + our_pool[cid]))
        opp_excl_ids = sorted(set(opp_pool) - set(our_pool), key=lambda cid: -(opp_pool[cid] * champ_map.get(cid, {}).get("win_rate", 0.5)))
        our_excl_ids = sorted(set(our_pool) - set(opp_pool), key=lambda cid: -(our_pool[cid] * champ_map.get(cid, {}).get("win_rate", 0.5)))

        def _entry(cid: str, pool: Dict[str, float]) -> Dict[str, Any]:
            ch = champ_map.get(cid, {"name": cid, "win_rate": 0.5, "role": role})
            return {
                "champion_id": cid,
                "champion_name": ch["name"],
                "role": ch["role"],
                "comfort": pool[cid],
                "win_rate": ch["win_rate"],
            }

        contested = [
            {
                "champion_id": cid,
                "champion_name": champ_map.get(cid, {}).get("name", cid),
                "role": role,
                "our_comfort": our_pool[cid],
                "opponent_comfort": opp_pool[cid],
                "win_rate": champ_map.get(cid, {}).get("win_rate", 0.5),
            }
            for cid in contested_ids
        ]

        our_kda = float((our_p or {}).get("kda", 0.0))
        opp_kda = float((opp_p or {}).get("kda", 0.0))
        role_matchups.append({
            "role": role,
            "role_label": ROLE_LABELS_ZH[role],
            "our_player": (our_p or {}).get("name", "--"),
            "opponent_player": (opp_p or {}).get("name", "--"),
            "our_kda": our_kda,
            "opponent_kda": opp_kda,
            "kda_delta": round(our_kda - opp_kda, 2),
            "our_pool_size": len(our_pool),
            "opponent_pool_size": len(opp_pool),
            "contested_champions": contested,
            "opponent_threats": [_entry(cid, opp_pool) for cid in opp_excl_ids[:3]],
            "our_comfort_edges": [_entry(cid, our_pool) for cid in our_excl_ids[:3]],
        })

        for cid, opp_c in opp_pool.items():
            ch = champ_map.get(cid, {"name": cid, "win_rate": 0.5, "pick_rate": 0.2, "ban_rate": 0.1})
            is_contested = cid in our_pool
            # Favor denying high-comfort exclusive opponent signatures (slight edge over contested picks we could take)
            exclusivity = 0.06 if not is_contested else 0.02
            threat_score = round(0.55 * opp_c + 0.30 * ch["win_rate"] + 0.15 * min(1.0, ch.get("pick_rate", 0.2) * 2.0) + exclusivity, 4)
            reasons = [f"封锁对手{(opp_p or {}).get('name', role)}招牌绝活 (熟练度 {int(round(opp_c*100))}%)"]
            if is_contested:
                reasons.append(f"双方均擅长（我方熟练度 {int(round(our_pool[cid]*100))}%），亦可抢先 Pick")
            else:
                reasons.append("对手独有熟练英雄，放给对手缺乏镜像回应")
            reasons.append(f"版本基准胜率 {int(round(ch['win_rate']*100))}%")
            ban_candidates.append({
                "champion_id": cid,
                "champion_name": ch["name"],
                "role": role,
                "player_name": (opp_p or {}).get("name", role),
                "opponent_comfort": opp_c,
                "contested": is_contested,
                "threat_score": threat_score,
                "reasons": reasons,
            })

    ban_candidates.sort(key=lambda item: (-item["threat_score"], item["champion_id"]))
    target_ban_blueprint = ban_candidates[:3]

    return {
        "team_id": team_id,
        "team_name": our_team["name"],
        "opponent_id": opponent_id,
        "opponent_name": opp_team["name"],
        "matches_requested": matches_requested,
        "our_summary": {
            "style": our_team["style"],
            "matches_analyzed": our_report["matches_analyzed"],
            "win_rate": our_team["win_rate"],
            "gold_diff_at_15": our_report["gold_diff_at_15"],
            "avg_vision_score": our_report["avg_vision_score"],
            "first_blood_rate": our_report["first_blood_rate"],
            "objective_rates": our_report["objective_rates"],
            "comp_preference": our_report["comp_preference"],
        },
        "opponent_summary": {
            "style": opp_team["style"],
            "matches_analyzed": opp_report["matches_analyzed"],
            "win_rate": opp_team["win_rate"],
            "gold_diff_at_15": opp_report["gold_diff_at_15"],
            "avg_vision_score": opp_report["avg_vision_score"],
            "first_blood_rate": opp_report["first_blood_rate"],
            "objective_rates": opp_report["objective_rates"],
            "comp_preference": opp_report["comp_preference"],
        },
        "macro_deltas": macro_deltas,
        "head_to_head": head_to_head,
        "style_clash": style_clash,
        "role_matchups": role_matchups,
        "target_ban_blueprint": target_ban_blueprint,
    }
