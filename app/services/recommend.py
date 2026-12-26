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

STRATEGY_PROFILES: Dict[str, Dict[str, Any]] = {
    "balanced": {
        "label_zh": "均衡默认",
        "pick_weights": (0.35, 0.25, 0.25, 0.15),   # winrate, synergy, counter, comfort
        "ban_weights": (0.25, 0.20, 0.25, 0.30),    # meta, enemy_synergy, counter_threat, enemy_comfort
    },
    "synergy": {
        "label_zh": "体系协同",
        "pick_weights": (0.20, 0.50, 0.15, 0.15),
        "ban_weights": (0.15, 0.45, 0.20, 0.20),
    },
    "counter": {
        "label_zh": "对线克制",
        "pick_weights": (0.20, 0.15, 0.50, 0.15),
        "ban_weights": (0.15, 0.15, 0.50, 0.20),
    },
    "comfort": {
        "label_zh": "绝活优先",
        "pick_weights": (0.20, 0.15, 0.15, 0.50),
        "ban_weights": (0.15, 0.15, 0.15, 0.55),
    },
}


def _resolve_profile(profile: Optional[str]) -> Tuple[str, Dict[str, Any]]:
    key = (profile or "balanced").strip().lower()
    if key not in STRATEGY_PROFILES:
        valid = ", ".join(STRATEGY_PROFILES.keys())
        raise HTTPException(status_code=400, detail=f"Invalid recommendation profile '{profile}'. Expected one of: {valid}")
    return key, STRATEGY_PROFILES[key]


def _load_team_comforts(cur, team_id: str) -> Tuple[Dict[str, float], Dict[str, str], Dict[str, Tuple[float, str]]]:
    """Return champion_id -> comfort, champion_id -> player_name, and (champion_id, role) -> (comfort, name)."""
    cur.execute("SELECT name, role, champion_pool FROM players WHERE team_id = ?", (team_id,))
    comforts: Dict[str, float] = {}
    owners: Dict[str, str] = {}
    by_role: Dict[Tuple[str, str], Tuple[float, str]] = {}
    for p_name, r_role, r_pool in cur.fetchall():
        pool_list = json.loads(r_pool) if isinstance(r_pool, str) else r_pool
        for entry in pool_list:
            cid = entry.get("champion_id")
            if cid:
                val = float(entry.get("comfort", 0.6))
                if cid not in comforts or val > comforts[cid]:
                    comforts[cid] = val
                    owners[cid] = p_name
                by_role[(cid, r_role)] = (val, p_name)
    return comforts, owners, by_role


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


def _is_self_choke_ban(
    role: str,
    allied_open_roles: List[str],
    enemy_open_roles: List[str],
    role_remaining_counts: Dict[str, int],
) -> bool:
    """Return True if banning a champion in `role` risks starving our own unfilled role."""
    if role not in allied_open_roles:
        return False
    slots_needed = 1 + (1 if role in enemy_open_roles else 0)
    return (role_remaining_counts.get(role, 0) - 1) < slots_needed


def _score_pick_candidate(
    champ: Dict[str, Any],
    allied_picks: List[Dict[str, Any]],
    enemy_picks: List[Dict[str, Any]],
    matchup_map: Dict[Tuple[str, str], Tuple[float, float, float]],
    allied_comforts: Dict[str, float],
    allied_owners: Dict[str, str],
    allied_comforts_by_role: Dict[Tuple[str, str], Tuple[float, str]],
    role_remaining_counts: Dict[str, int],
    is_open_role: bool,
    is_scarcity_priority: bool = False,
    weights: Tuple[float, float, float, float] = (0.35, 0.25, 0.25, 0.15),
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
    if (cid, role) in allied_comforts_by_role:
        comfort, owner = allied_comforts_by_role[(cid, role)]
        has_comfort = True
    elif cid in allied_comforts:
        comfort = allied_comforts[cid]
        owner = allied_owners.get(cid, "选手")
        has_comfort = True
    else:
        comfort = 0.60
        owner = "选手"
        has_comfort = False

    # Spec formula: score = matchup_winrate * w1 + synergy * w2 + counter * w3 + player_comfort * w4
    w1, w2, w3, w4 = weights
    norm_syn = max(0.0, min(1.0, (avg_syn + 0.15) / 0.45))
    norm_cnt = max(0.0, min(1.0, (avg_cnt + 0.25) / 0.50))
    norm_wr = avg_wr_vs_enemy

    total_score = round(norm_wr * w1 + norm_syn * w2 + norm_cnt * w3 + comfort * w4, 4)

    reasons: List[str] = []
    role_zh = ROLE_LABELS_ZH.get(role, role)
    rem = role_remaining_counts.get(role, 0)
    if is_scarcity_priority:
        reasons.append(f"紧急保底：{role_zh}仅剩 {rem} 位可用英雄，避免位置真空")
    elif is_open_role:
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
    elif has_comfort:
        reasons.append(f"{owner}招牌绝活 (熟练度 {int(round(comfort * 100))}%)")
    else:
        reasons.append("符合当前版本战术节奏")

    return {
        "champion_id": cid,
        "champion_name": champ["name"],
        "role": role,
        "score": total_score,
        "scarcity_priority": is_scarcity_priority,
        "pinch_target": False,
        "score_breakdown": {
            "mode": "pick",
            "winrate": {"raw": round(norm_wr, 4), "weight": w1, "contribution": round(norm_wr * w1, 4)},
            "synergy": {"raw": round(norm_syn, 4), "raw_signed": round(avg_syn, 4), "weight": w2, "contribution": round(norm_syn * w2, 4)},
            "counter": {"raw": round(norm_cnt, 4), "raw_signed": round(avg_cnt, 4), "weight": w3, "contribution": round(norm_cnt * w3, 4)},
            "comfort": {"raw": round(comfort, 4), "weight": w4, "contribution": round(comfort * w4, 4)},
        },
        "reasons": reasons[:3],
    }


def _score_ban_candidate(
    champ: Dict[str, Any],
    allied_picks: List[Dict[str, Any]],
    enemy_picks: List[Dict[str, Any]],
    matchup_map: Dict[Tuple[str, str], Tuple[float, float, float]],
    enemy_comforts: Dict[str, float],
    enemy_owners: Dict[str, str],
    enemy_comforts_by_role: Dict[Tuple[str, str], Tuple[float, str]],
    is_enemy_open_role: bool,
    is_pinch_target: bool = False,
    role_remaining_counts: Optional[Dict[str, int]] = None,
    weights: Tuple[float, float, float, float] = (0.25, 0.20, 0.25, 0.30),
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
    role_zh = ROLE_LABELS_ZH.get(role, role)
    if (cid, role) in enemy_comforts_by_role:
        enemy_comfort, owner = enemy_comforts_by_role[(cid, role)]
        has_enemy_comfort = True
    elif cid in enemy_comforts:
        enemy_comfort = enemy_comforts[cid]
        owner = enemy_owners.get(cid, f"对手{role_zh}")
        has_enemy_comfort = True
    else:
        enemy_comfort = 0.55
        owner = f"对手{role_zh}"
        has_enemy_comfort = False

    # Denial heuristic weights: meta threat + enemy synergy + counter threat + opponent comfort
    norm_enemy_syn = max(0.0, min(1.0, (avg_enemy_syn + 0.15) / 0.45))
    norm_threat = max(0.0, min(1.0, (avg_threat + 0.25) / 0.50))
    meta_threat = 0.65 * base_wr + 0.35 * pick_priority
    bw1, bw2, bw3, bw4 = weights

    total_score = round(
        meta_threat * bw1 + norm_enemy_syn * bw2 + norm_threat * bw3 + enemy_comfort * bw4,
        4,
    )

    reasons: List[str] = []
    if is_pinch_target:
        reasons.append(f"全局BP绝杀封锁：封锁对手最后一位{role_zh}")
    elif has_enemy_comfort:
        reasons.append(f"封锁对手{owner}绝活 (熟练度 {int(round(enemy_comfort * 100))}%)")
    elif is_enemy_open_role:
        rem = (role_remaining_counts or {}).get(role, 0)
        if rem and rem <= 2:
            reasons.append(f"全局BP压制：对手{role_zh}仅剩 {rem} 位可用")
        else:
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
        "scarcity_priority": False,
        "pinch_target": is_pinch_target,
        "score_breakdown": {
            "mode": "ban",
            "meta_threat": {"raw": round(meta_threat, 4), "weight": bw1, "contribution": round(meta_threat * bw1, 4)},
            "enemy_synergy": {"raw": round(norm_enemy_syn, 4), "raw_signed": round(avg_enemy_syn, 4), "weight": bw2, "contribution": round(norm_enemy_syn * bw2, 4)},
            "counter_threat": {"raw": round(norm_threat, 4), "raw_signed": round(avg_threat, 4), "weight": bw3, "contribution": round(norm_threat * bw3, 4)},
            "enemy_comfort": {"raw": round(enemy_comfort, 4), "weight": bw4, "contribution": round(enemy_comfort * bw4, 4)},
        },
        "reasons": reasons[:3],
    }


def get_recommendations(
    draft_id: str,
    role_filter: Optional[str] = None,
    profile: Optional[str] = None,
    scarcity_guard: bool = True,
) -> Dict[str, Any]:
    profile_key, profile_cfg = _resolve_profile(profile)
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
            return {"draft_id": draft_id, "profile": profile_key, "recommendations": []}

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

        # Exclude both current-game used AND Fearless-locked champions for BOTH picks and bans
        # (never recommend wasting a ban on a champion already locked from earlier games in the series).
        excluded_cids = current_used_cids | series_picked
        excluded_fearless_count = len(series_picked - current_used_cids)

        allied_picks = curr_game.get("blue_picks" if current_side == "blue" else "red_picks", [])
        enemy_picks = curr_game.get("red_picks" if current_side == "blue" else "blue_picks", [])

        allied_filled_roles = {c.get("role") for c in allied_picks if c.get("role")}
        enemy_filled_roles = {c.get("role") for c in enemy_picks if c.get("role")}
        allied_open_roles = [r for r in STANDARD_ROLES if r not in allied_filled_roles]
        enemy_open_roles = [r for r in STANDARD_ROLES if r not in enemy_filled_roles]

        allied_comforts, allied_owners, allied_by_role = _load_team_comforts(cur, current_team_id)
        enemy_comforts, enemy_owners, enemy_by_role = _load_team_comforts(cur, enemy_team_id)

        cur.execute("SELECT id, name, title, role, win_rate, pick_rate, ban_rate FROM champions")
        champs = [dict(c) for c in cur.fetchall()]
        legal_candidates = [c for c in champs if c["id"] not in excluded_cids]
        if not legal_candidates:
            # Extreme fallback for custom/manual bans exhausting pool
            legal_candidates = [c for c in champs if c["id"] not in current_used_cids]

        # Count remaining legal champions per role (excluding Fearless locks for scarcity alerts)
        pick_unavailable = current_used_cids | series_picked
        role_remaining_counts: Dict[str, int] = {r: 0 for r in STANDARD_ROLES}
        for c in champs:
            if c["id"] not in pick_unavailable and c["role"] in role_remaining_counts:
                role_remaining_counts[c["role"]] += 1

        # Apply explicit role filter if requested, otherwise enforce open-role targeting when available
        target_roles = allied_open_roles if current_action == "pick" else enemy_open_roles
        role_filter_applied = False
        explicit_role = bool(role_filter and role_filter.upper() in STANDARD_ROLES)
        if explicit_role:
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

        # Fearless Self-Choke Ban Guard: never recommend banning out our own remaining unfilled role
        # unless every legal candidate would self-choke.
        self_choke_guarded_count = 0
        if current_action == "ban" and scarcity_guard:
            safe_candidates = [
                c for c in candidate_champs
                if not _is_self_choke_ban(c["role"], allied_open_roles, enemy_open_roles, role_remaining_counts)
            ]
            if safe_candidates:
                self_choke_guarded_count = len(candidate_champs) - len(safe_candidates)
                candidate_champs = safe_candidates
            elif not explicit_role:
                all_safe_legal = [
                    c for c in legal_candidates
                    if not _is_self_choke_ban(c["role"], allied_open_roles, enemy_open_roles, role_remaining_counts)
                ]
                if all_safe_legal:
                    self_choke_guarded_count = len(candidate_champs)
                    candidate_champs = all_safe_legal
                    role_filter_applied = False

        # Identify critical scarce roles on Pick turns (only 1 champion left for our open role)
        # and lethal pinch-ban roles on Ban turns (we filled role, enemy hasn't, only 1 champion left).
        critical_pick_roles = {
            r for r in allied_open_roles if role_remaining_counts.get(r, 0) == 1
        } if (current_action == "pick" and scarcity_guard and not explicit_role) else set()
        pinch_target_roles = [
            r for r in enemy_open_roles
            if r not in allied_open_roles and role_remaining_counts.get(r, 0) == 1
        ] if (current_action == "ban" and scarcity_guard and not explicit_role) else []
        pinch_role_set = set(pinch_target_roles)

        board_cids = [c["champion_id"] for c in allied_picks] + [c["champion_id"] for c in enemy_picks]
        matchup_map = _load_relevant_matchups(cur, board_cids)

        active_weights = profile_cfg["pick_weights"] if current_action == "pick" else profile_cfg["ban_weights"]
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
                        allied_comforts_by_role=allied_by_role,
                        role_remaining_counts=role_remaining_counts,
                        is_open_role=(c["role"] in allied_open_roles),
                        is_scarcity_priority=(c["role"] in critical_pick_roles),
                        weights=active_weights,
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
                        enemy_comforts_by_role=enemy_by_role,
                        is_enemy_open_role=(c["role"] in enemy_open_roles),
                        is_pinch_target=(c["role"] in pinch_role_set),
                        role_remaining_counts=role_remaining_counts,
                        weights=active_weights,
                    )
                )

        if scarcity_guard and not explicit_role:
            scored_candidates.sort(
                key=lambda x: (
                    -int(x.get("scarcity_priority", False)),
                    -int(x.get("pinch_target", False)),
                    -x["score"],
                    x["champion_id"],
                )
            )
        else:
            scored_candidates.sort(key=lambda x: (-x["score"], x["champion_id"]))
        top3 = scored_candidates[:3]
        scarcity_alert_roles = [r for r in target_roles if role_remaining_counts.get(r, 0) <= 3]

        return {
            "draft_id": draft_id,
            "turn_index": turn_idx,
            "side": current_side,
            "action": current_action,
            "profile": profile_key,
            "profile_label": profile_cfg["label_zh"],
            "weights": list(active_weights),
            "scarcity_guard": scarcity_guard,
            "target_roles": target_roles,
            "role_filter_applied": role_filter_applied,
            "excluded_fearless_count": excluded_fearless_count,
            "self_choke_guarded_count": self_choke_guarded_count,
            "scarcity_alert_roles": scarcity_alert_roles,
            "pinch_target_roles": pinch_target_roles,
            "recommendations": top3,
        }
    finally:
        conn.close()
