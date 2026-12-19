"""Draft Recommendation Engine (Heuristic-based, zero external API)."""

from __future__ import annotations

import json
from typing import Any, Dict, List, Optional, Tuple
from fastapi import HTTPException
from app.db import get_connection, row_to_dict
from app.services.draft import DRAFT_TURNS

STANDARD_ROLES = ("TOP", "JUG", "MID", "ADC", "SUP")
ROLE_LABELS_ZH = {
    "TOP": "上单",
    "JUG": "打野",
    "MID": "中单",
    "ADC": "射手",
    "SUP": "辅助",
}


def _load_team_comforts(cur, team_id: str) -> Tuple[Dict[str, float], Dict[str, str]]:
    """Return champion_id -> comfort and champion_id -> player_name for a team."""
    cur.execute("SELECT name, role, champion_pool FROM players WHERE team_id = ?", (team_id,))
    comforts: Dict[str, float] = {}
    owners: Dict[str, str] = {}
    for p_name, _r_role, r_pool in cur.fetchall():
        pool_list = json.loads(r_pool) if isinstance(r_pool, str) else r_pool
        for entry in pool_list:
            cid = entry.get("champion_id")
            if cid:
                comforts[cid] = entry.get("comfort", 0.6)
                owners[cid] = p_name
    return comforts, owners


def _load_relevant_matchups(cur, board_cids: List[str]) -> Dict[Tuple[str, str], Tuple[float, float, float]]:
    """Load matchup rows where champion_b is currently drafted on the board."""
    if not board_cids:
        return {}
    placeholders = ",".join("?" for _ in board_cids)
    cur.execute(
        f"SELECT champion_a, champion_b, winrate, synergy, counter FROM matchups WHERE champion_b IN ({placeholders})",
        board_cids,
    )
    return {(ma[0], ma[1]): (ma[2], ma[3], ma[4]) for ma in cur.fetchall()}


def _score_pick_candidate(
    champ: Dict[str, Any],
    allied_picks: List[Dict[str, Any]],
    enemy_picks: List[Dict[str, Any]],
    matchup_map: Dict[Tuple[str, str], Tuple[float, float, float]],
    allied_comforts: Dict[str, float],
    allied_owners: Dict[str, str],
    role_remaining_counts: Dict[str, int],
    is_open_role: bool,
) -> Dict[str, Any]:
    cid = champ["id"]
    base_wr = champ["win_rate"]
    role = champ["role"]

    syn_scores: List[float] = []
    syn_reasons: List[Tuple[float, str]] = []
    for ally in allied_picks:
        ally_cid = ally["champion_id"]
        if (cid, ally_cid) in matchup_map:
            _, syn, _ = matchup_map[(cid, ally_cid)]
            syn_scores.append(syn)
            if syn > 0.05:
                syn_reasons.append((syn, f"与已选{ally['champion_name']}协同 +{syn:.2f}"))

    avg_syn = sum(syn_scores) / len(syn_scores) if syn_scores else 0.0

    cnt_scores: List[float] = []
    cnt_reasons: List[Tuple[float, str]] = []
    wr_vs_enemies: List[float] = []
    for enemy in enemy_picks:
        enemy_cid = enemy["champion_id"]
        if (cid, enemy_cid) in matchup_map:
            wr, _, cnt = matchup_map[(cid, enemy_cid)]
            wr_vs_enemies.append(wr)
            cnt_scores.append(cnt)
            if cnt > 0.05:
                cnt_reasons.append((cnt, f"对阵{enemy['champion_name']}对线克制 +{cnt:.2f}"))

    avg_cnt = sum(cnt_scores) / len(cnt_scores) if cnt_scores else 0.0
    avg_wr_vs_enemy = sum(wr_vs_enemies) / len(wr_vs_enemies) if wr_vs_enemies else base_wr
    comfort = allied_comforts.get(cid, 0.60)

    # Spec formula: score = matchup_winrate * w1 + synergy * w2 + counter * w3 + player_comfort * w4
    w1, w2, w3, w4 = 0.35, 0.25, 0.25, 0.15
    norm_syn = max(0.0, min(1.0, (avg_syn + 0.15) / 0.45))
    norm_cnt = max(0.0, min(1.0, (avg_cnt + 0.25) / 0.50))
    norm_wr = avg_wr_vs_enemy

    total_score = round(norm_wr * w1 + norm_syn * w2 + norm_cnt * w3 + comfort * w4, 4)

    reasons: List[str] = []
    role_zh = ROLE_LABELS_ZH.get(role, role)
    if is_open_role:
        rem = role_remaining_counts.get(role, 0)
        if rem <= 3:
            reasons.append(f"补齐{role_zh}空缺 (全局BP仅剩 {rem} 位可用)")
        else:
            reasons.append(f"补齐{role_zh}位置空缺")

    if wr_vs_enemies:
        reasons.append(f"对阵已选胜率 {int(round(avg_wr_vs_enemy * 100))}%")
    else:
        reasons.append(f"版本基准胜率 {int(round(base_wr * 100))}%")

    if syn_reasons:
        syn_reasons.sort(key=lambda item: item[0], reverse=True)
        reasons.append(syn_reasons[0][1])
    elif cnt_reasons:
        cnt_reasons.sort(key=lambda item: item[0], reverse=True)
        reasons.append(cnt_reasons[0][1])
    elif cid in allied_comforts:
        owner = allied_owners.get(cid, "选手")
        reasons.append(f"{owner}招牌绝活 (熟练度 {int(round(comfort * 100))}%)")
    else:
        reasons.append("符合当前版本战术节奏")

    return {
        "champion_id": cid,
        "champion_name": champ["name"],
        "role": role,
        "score": total_score,
        "reasons": reasons[:3],
    }


def _score_ban_candidate(
    champ: Dict[str, Any],
    allied_picks: List[Dict[str, Any]],
    enemy_picks: List[Dict[str, Any]],
    matchup_map: Dict[Tuple[str, str], Tuple[float, float, float]],
    enemy_comforts: Dict[str, float],
    enemy_owners: Dict[str, str],
    is_enemy_open_role: bool,
) -> Dict[str, Any]:
    """Score how valuable it is to BAN this champion to deny the opponent."""
    cid = champ["id"]
    base_wr = champ["win_rate"]
    pick_priority = min(1.0, champ.get("pick_rate", 0.2) * 1.5 + champ.get("ban_rate", 0.1))
    role = champ["role"]

    # Enemy synergy with champions the enemy already picked (relevant in Ban Phase 2)
    enemy_syn_scores: List[float] = []
    enemy_syn_reasons: List[Tuple[float, str]] = []
    for enemy in enemy_picks:
        enemy_cid = enemy["champion_id"]
        if (cid, enemy_cid) in matchup_map:
            _, syn, _ = matchup_map[(cid, enemy_cid)]
            enemy_syn_scores.append(syn)
            if syn > 0.05:
                enemy_syn_reasons.append((syn, f"阻断敌方{enemy['champion_name']}体系协同 +{syn:.2f}"))

    avg_enemy_syn = sum(enemy_syn_scores) / len(enemy_syn_scores) if enemy_syn_scores else 0.0

    # Counter threat against our already-picked champions
    threat_scores: List[float] = []
    threat_reasons: List[Tuple[float, str]] = []
    for ally in allied_picks:
        ally_cid = ally["champion_id"]
        if (cid, ally_cid) in matchup_map:
            _, _, cnt = matchup_map[(cid, ally_cid)]
            threat_scores.append(cnt)
            if cnt > 0.05:
                threat_reasons.append((cnt, f"防止克制我方{ally['champion_name']} (+{cnt:.2f})"))

    avg_threat = sum(threat_scores) / len(threat_scores) if threat_scores else 0.0
    enemy_comfort = enemy_comforts.get(cid, 0.55)

    # Denial heuristic weights: opponent comfort + meta threat + counter threat + enemy synergy
    norm_enemy_syn = max(0.0, min(1.0, (avg_enemy_syn + 0.15) / 0.45))
    norm_threat = max(0.0, min(1.0, (avg_threat + 0.25) / 0.50))
    meta_threat = 0.65 * base_wr + 0.35 * pick_priority

    total_score = round(
        meta_threat * 0.25 + norm_enemy_syn * 0.20 + norm_threat * 0.25 + enemy_comfort * 0.30,
        4,
    )

    reasons: List[str] = []
    role_zh = ROLE_LABELS_ZH.get(role, role)
    if cid in enemy_comforts:
        owner = enemy_owners.get(cid, f"对手{role_zh}")
        reasons.append(f"封锁对手{owner}绝活 (熟练度 {int(round(enemy_comfort * 100))}%)")
    elif is_enemy_open_role:
        reasons.append(f"压缩对手{role_zh}未选位置池")

    if threat_reasons:
        threat_reasons.sort(key=lambda item: item[0], reverse=True)
        reasons.append(threat_reasons[0][1])
    elif enemy_syn_reasons:
        enemy_syn_reasons.sort(key=lambda item: item[0], reverse=True)
        reasons.append(enemy_syn_reasons[0][1])

    reasons.append(f"版本高优先级威胁 (胜率 {int(round(base_wr * 100))}%)")

    return {
        "champion_id": cid,
        "champion_name": champ["name"],
        "role": role,
        "score": total_score,
        "reasons": reasons[:3],
    }


def get_recommendations(draft_id: str, role_filter: Optional[str] = None) -> Dict[str, Any]:
    conn = get_connection()
    try:
        cur = conn.cursor()
        cur.execute("SELECT * FROM drafts WHERE id = ?", (draft_id,))
        row = cur.fetchone()
        if not row:
            raise HTTPException(status_code=404, detail=f"Draft session '{draft_id}' not found")
        data = row_to_dict(row)

        turn_idx = data["current_turn_index"]
        if turn_idx >= len(DRAFT_TURNS):
            return {"recommendations": []}

        curr_turn = DRAFT_TURNS[turn_idx]
        current_side = curr_turn["side"]
        current_action = curr_turn["action"]
        current_team_id = data["blue_team_id"] if current_side == "blue" else data["red_team_id"]
        enemy_team_id = data["red_team_id"] if current_side == "blue" else data["blue_team_id"]

        series_picked = set(data.get("series_picked_champions", []))
        games = data.get("games", [])
        curr_game = games[-1] if games else {"blue_bans": [], "red_bans": [], "blue_picks": [], "red_picks": []}

        all_current = (
            curr_game.get("blue_bans", [])
            + curr_game.get("red_bans", [])
            + curr_game.get("blue_picks", [])
            + curr_game.get("red_picks", [])
        )
        current_used_cids = {c["champion_id"] for c in all_current}

        excluded_cids = current_used_cids.copy()
        if current_action == "pick":
            excluded_cids.update(series_picked)

        allied_picks = curr_game.get("blue_picks" if current_side == "blue" else "red_picks", [])
        enemy_picks = curr_game.get("red_picks" if current_side == "blue" else "blue_picks", [])

        allied_filled_roles = {c.get("role") for c in allied_picks if c.get("role")}
        enemy_filled_roles = {c.get("role") for c in enemy_picks if c.get("role")}
        allied_open_roles = [r for r in STANDARD_ROLES if r not in allied_filled_roles]
        enemy_open_roles = [r for r in STANDARD_ROLES if r not in enemy_filled_roles]

        allied_comforts, allied_owners = _load_team_comforts(cur, current_team_id)
        enemy_comforts, enemy_owners = _load_team_comforts(cur, enemy_team_id)

        cur.execute("SELECT id, name, title, role, win_rate, pick_rate, ban_rate FROM champions")
        champs = [dict(c) for c in cur.fetchall()]
        legal_candidates = [c for c in champs if c["id"] not in excluded_cids]

        # Count remaining legal champions per role (excluding Fearless locks for scarcity alerts)
        pick_unavailable = current_used_cids | series_picked
        role_remaining_counts: Dict[str, int] = {r: 0 for r in STANDARD_ROLES}
        for c in champs:
            if c["id"] not in pick_unavailable and c["role"] in role_remaining_counts:
                role_remaining_counts[c["role"]] += 1

        # Apply explicit role filter if requested, otherwise enforce open-role targeting when available
        target_roles = allied_open_roles if current_action == "pick" else enemy_open_roles
        role_filter_applied = False
        if role_filter and role_filter.upper() in STANDARD_ROLES:
            requested = role_filter.upper()
            role_matched = [c for c in legal_candidates if c["role"] == requested]
            candidate_champs = role_matched if role_matched else legal_candidates
            role_filter_applied = bool(role_matched)
        elif target_roles:
            role_matched = [c for c in legal_candidates if c["role"] in target_roles]
            if role_matched:
                candidate_champs = role_matched
                role_filter_applied = True
            else:
                candidate_champs = legal_candidates
        else:
            candidate_champs = legal_candidates

        board_cids = [c["champion_id"] for c in allied_picks] + [c["champion_id"] for c in enemy_picks]
        matchup_map = _load_relevant_matchups(cur, board_cids)

        scored_candidates: List[Dict[str, Any]] = []
        for c in candidate_champs:
            if current_action == "pick":
                scored_candidates.append(
                    _score_pick_candidate(
                        champ=c,
                        allied_picks=allied_picks,
                        enemy_picks=enemy_picks,
                        matchup_map=matchup_map,
                        allied_comforts=allied_comforts,
                        allied_owners=allied_owners,
                        role_remaining_counts=role_remaining_counts,
                        is_open_role=(c["role"] in allied_open_roles),
                    )
                )
            else:
                scored_candidates.append(
                    _score_ban_candidate(
                        champ=c,
                        allied_picks=allied_picks,
                        enemy_picks=enemy_picks,
                        matchup_map=matchup_map,
                        enemy_comforts=enemy_comforts,
                        enemy_owners=enemy_owners,
                        is_enemy_open_role=(c["role"] in enemy_open_roles),
                    )
                )

        scored_candidates.sort(key=lambda x: (-x["score"], x["champion_id"]))
        top3 = scored_candidates[:3]
        scarcity_alert_roles = [r for r in target_roles if role_remaining_counts.get(r, 0) <= 3]

        return {
            "draft_id": draft_id,
            "turn_index": turn_idx,
            "side": current_side,
            "action": current_action,
            "target_roles": target_roles,
            "role_filter_applied": role_filter_applied,
            "scarcity_alert_roles": scarcity_alert_roles,
            "recommendations": top3,
        }
    finally:
        conn.close()
