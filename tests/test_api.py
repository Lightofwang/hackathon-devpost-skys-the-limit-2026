"""Comprehensive FastAPI HTTP endpoints and Fearless Draft rule tests."""

from __future__ import annotations

import sqlite3
import unittest
from fastapi.testclient import TestClient
from main import app
from app.db import init_db
from app.seed import seed_database
from app.services.draft import DRAFT_TURNS
from app.services.scout import _estimate_objective_timeline


class TestDatabaseMigrations(unittest.TestCase):
    def test_existing_drafts_get_default_series_name(self):
        conn = sqlite3.connect(":memory:")
        conn.row_factory = sqlite3.Row
        try:
            conn.execute("""
            CREATE TABLE drafts (
                id TEXT PRIMARY KEY,
                blue_team_id TEXT NOT NULL,
                red_team_id TEXT NOT NULL,
                series_type TEXT NOT NULL,
                current_game INTEGER NOT NULL,
                blue_score INTEGER NOT NULL,
                red_score INTEGER NOT NULL,
                status TEXT NOT NULL,
                series_picked_champions TEXT NOT NULL,
                games TEXT NOT NULL,
                current_turn_index INTEGER NOT NULL,
                created_at TEXT NOT NULL,
                updated_at TEXT NOT NULL
            )
            """)
            conn.execute("""
            INSERT INTO drafts VALUES (
                'old_draft', 't01', 't02', 'BO3', 1, 0, 0, 'in_progress',
                '[]', '[]', 0, 'created', 'updated'
            )
            """)

            init_db(conn)

            row = conn.execute("SELECT series_name FROM drafts WHERE id = 'old_draft'").fetchone()
            self.assertEqual(row["series_name"], "")
        finally:
            conn.close()


class TestDraftLensAPI(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        init_db()
        seed_database()
        cls.client = TestClient(app)

    # -------------------------------------------------------------
    # 1. System & Info Endpoints
    # -------------------------------------------------------------
    def test_health_check(self):
        resp = self.client.get("/api/health")
        self.assertEqual(resp.status_code, 200)
        self.assertEqual(resp.json(), {"status": "ok"})

    def test_grid_status(self):
        resp = self.client.get("/api/grid/status")
        self.assertEqual(resp.status_code, 200)
        data = resp.json()
        self.assertEqual(data.get("mode"), "sample-data")
        self.assertFalse(data.get("grid_connected"))

    # -------------------------------------------------------------
    # 2. Teams, Players, Matches, Champions
    # -------------------------------------------------------------
    def test_teams_list_and_filter(self):
        # All teams
        resp = self.client.get("/api/teams")
        self.assertEqual(resp.status_code, 200)
        teams = resp.json()
        self.assertEqual(len(teams), 8)

        # Filter by style
        resp = self.client.get("/api/teams?style=early-aggression")
        self.assertEqual(resp.status_code, 200)
        filtered = resp.json()
        self.assertGreaterEqual(len(filtered), 1)
        for t in filtered:
            self.assertEqual(t["style"], "early-aggression")

    def test_team_detail_and_404(self):
        resp = self.client.get("/api/teams/t01")
        self.assertEqual(resp.status_code, 200)
        data = resp.json()
        self.assertEqual(data["id"], "t01")
        self.assertIn("players", data)
        self.assertEqual(len(data["players"]), 5)
        self.assertIn("recent_matches", data)

        # 404 for unknown
        resp_404 = self.client.get("/api/teams/unknown_team_xyz")
        self.assertEqual(resp_404.status_code, 404)

    def test_overview_stats_are_database_backed(self):
        before = self.client.get("/api/stats")
        self.assertEqual(before.status_code, 200)
        stats = before.json()
        self.assertEqual(stats["team_count"], 8)
        self.assertEqual(stats["player_count"], 40)
        self.assertEqual(stats["champion_count"], 60)
        self.assertEqual(stats["match_count"], 120)

        created = self.client.post("/api/draft", json={
            "blue_team_id": "t01",
            "red_team_id": "t02",
            "series_type": "BO3",
        })
        self.assertEqual(created.status_code, 200)
        after = self.client.get("/api/stats").json()
        self.assertEqual(after["series_count"], stats["series_count"] + 1)
        self.assertEqual(after["in_progress_series_count"], stats["in_progress_series_count"] + 1)

    def test_players_endpoint(self):
        resp = self.client.get("/api/players")
        self.assertEqual(resp.status_code, 200)
        self.assertEqual(len(resp.json()), 40)

        resp_team = self.client.get("/api/players?team_id=t01")
        self.assertEqual(resp_team.status_code, 200)
        self.assertEqual(len(resp_team.json()), 5)

    def test_matches_endpoint(self):
        # Default limit 20
        resp = self.client.get("/api/matches")
        self.assertEqual(resp.status_code, 200)
        self.assertEqual(len(resp.json()), 20)

        # Custom limit
        resp_custom = self.client.get("/api/matches?limit=5")
        self.assertEqual(resp_custom.status_code, 200)
        self.assertEqual(len(resp_custom.json()), 5)

        # Filter by team
        resp_team = self.client.get("/api/matches?team_id=t01&limit=10")
        self.assertEqual(resp_team.status_code, 200)
        for m in resp_team.json():
            self.assertTrue(m["team_id"] == "t01" or m["opponent_id"] == "t01")

    def test_champions_endpoint(self):
        resp = self.client.get("/api/champions")
        self.assertEqual(resp.status_code, 200)
        champs = resp.json()
        self.assertEqual(len(champs), 60)
        self.assertIn("matchup_summary", champs[0])
        summary = champs[0]["matchup_summary"]
        self.assertEqual(summary["pair_count"], 59)
        self.assertIn("avg_matchup_winrate", summary)
        self.assertIn("best_synergy", summary)
        self.assertIn("best_counter", summary)
        self.assertIn("hardest_counter", summary)

        resp_mid = self.client.get("/api/champions?role=MID")
        self.assertEqual(resp_mid.status_code, 200)
        self.assertEqual(len(resp_mid.json()), 12)
        for c in resp_mid.json():
            self.assertEqual(c["role"], "MID")

    # -------------------------------------------------------------
    # 3. Macro Scouting Report
    # -------------------------------------------------------------
    def test_scout_report(self):
        resp = self.client.get("/api/scout/t01?matches=5")
        self.assertEqual(resp.status_code, 200)
        report = resp.json()

        self.assertEqual(report["team_id"], "t01")
        self.assertIn("matches_analyzed", report)
        self.assertIn("objective_rates", report)
        self.assertIn("dragon", report["objective_rates"])
        self.assertIn("baron", report["objective_rates"])
        self.assertIn("herald", report["objective_rates"])
        self.assertIn("avg_vision_score", report)
        self.assertIn("first_blood_rate", report)
        self.assertIn("gold_diff_at_15", report)
        self.assertIn("gold_diff_curve", report)
        self.assertIn("style_summary", report)
        self.assertTrue(len(report["style_summary"]) > 5)
        self.assertIn("comp_preference", report)
        self.assertTrue(len(report["comp_preference"]) > 4)
        self.assertIn("champion_preferences", report)
        self.assertLessEqual(len(report["champion_preferences"]), 5)
        self.assertIn("objective_timeline", report)
        # Seeded matches carry stored synthetic timeline events, so flag should honestly report False
        self.assertFalse(report["objective_timeline_is_estimated"])
        self.assertTrue(report["objective_timeline"])
        event_matches = [match for match in report["objective_timeline"] if match["events"]]
        self.assertTrue(event_matches)
        timeline_match = event_matches[0]
        self.assertIn("events", timeline_match)
        self.assertIn("minute", timeline_match["events"][0])
        self.assertIn("objective", timeline_match["events"][0])
        self.assertIn("is_target_team", timeline_match["events"][0])

        # 404 for unknown team
        resp_404 = self.client.get("/api/scout/t99999")
        self.assertEqual(resp_404.status_code, 404)

    def test_scout_report_export(self):
        resp = self.client.get("/api/scout/t01/export?matches=5")
        self.assertEqual(resp.status_code, 200)
        self.assertIn("attachment", resp.headers.get("content-disposition", ""))
        data = resp.json()
        self.assertEqual(data["team_id"], "t01")
        self.assertIn("comp_preference", data)

        resp_404 = self.client.get("/api/scout/t99999/export")
        self.assertEqual(resp_404.status_code, 404)

    def test_matchup_scout_report_and_symmetry(self):
        """Verify H2H scouting briefing, perspective inversion, role comfort matrix, and validation."""
        # Same team rejected with 400
        same = self.client.get("/api/scout/matchup?team_id=t01&opponent_id=t01")
        self.assertEqual(same.status_code, 400)
        # Unknown team returns 404
        missing = self.client.get("/api/scout/matchup?team_id=t01&opponent_id=t99999")
        self.assertEqual(missing.status_code, 404)

        ab = self.client.get("/api/scout/matchup?team_id=t01&opponent_id=t02&matches=10")
        ba = self.client.get("/api/scout/matchup?team_id=t02&opponent_id=t01&matches=10")
        self.assertEqual(ab.status_code, 200)
        self.assertEqual(ba.status_code, 200)
        d_ab = ab.json()
        d_ba = ba.json()

        # Macro deltas must be exact anti-symmetric inverses when teams swap perspective
        self.assertEqual(d_ab["macro_deltas"]["gold_diff_at_15"], -d_ba["macro_deltas"]["gold_diff_at_15"])
        self.assertAlmostEqual(
            d_ab["macro_deltas"]["avg_vision_score"] + d_ba["macro_deltas"]["avg_vision_score"], 0.0, places=1
        )
        self.assertAlmostEqual(
            d_ab["macro_deltas"]["dragon_rate"] + d_ba["macro_deltas"]["dragon_rate"], 0.0, places=2
        )

        # Direct H2H record flips wins/losses cleanly
        self.assertEqual(d_ab["head_to_head"]["matches_count"], d_ba["head_to_head"]["matches_count"])
        self.assertEqual(d_ab["head_to_head"]["wins"], d_ba["head_to_head"]["losses"])
        self.assertEqual(d_ab["head_to_head"]["losses"], d_ba["head_to_head"]["wins"])

        # Role comfort matrix covers all 5 standard roles & Top 3 target ban blueprint
        self.assertEqual([r["role"] for r in d_ab["role_matchups"]], ["TOP", "JUG", "MID", "ADC", "SUP"])
        self.assertEqual(len(d_ab["target_ban_blueprint"]), 3)
        self.assertGreaterEqual(d_ab["target_ban_blueprint"][0]["threat_score"], d_ab["target_ban_blueprint"][1]["threat_score"])
        self.assertEqual(len(d_ab["style_clash"]["win_conditions"]), 3)

        # Export endpoint
        exp = self.client.get("/api/scout/matchup/export?team_id=t01&opponent_id=t02&matches=10")
        self.assertEqual(exp.status_code, 200)
        self.assertIn("attachment", exp.headers.get("content-disposition", ""))
        self.assertEqual(exp.json()["team_id"], "t01")
        self.assertEqual(exp.json()["opponent_id"], "t02")

    def test_matchup_scout_zero_h2h_honest_note(self):
        """When two teams have 0 direct meetings, report 0 cleanly without fabricating H2H stats."""
        from app.db import get_connection
        from app.services.scout import generate_matchup_scout

        conn = get_connection()
        try:
            saved = conn.execute(
                "SELECT * FROM matches WHERE (team_id='t07' AND opponent_id='t08') OR (team_id='t08' AND opponent_id='t07')"
            ).fetchall()
            with conn:
                conn.execute(
                    "DELETE FROM matches WHERE (team_id='t07' AND opponent_id='t08') OR (team_id='t08' AND opponent_id='t07')"
                )
            report = generate_matchup_scout("t07", "t08", matches_requested=5)
            self.assertEqual(report["head_to_head"]["matches_count"], 0)
            self.assertIsNone(report["head_to_head"]["win_rate"])
            self.assertIn("暂无两队直接交手记录", report["head_to_head"]["note"])
        finally:
            with conn:
                for row in saved:
                    cols = row.keys()
                    placeholders = ",".join("?" for _ in cols)
                    conn.execute(f"INSERT INTO matches ({','.join(cols)}) VALUES ({placeholders})", tuple(row))
            conn.close()

    def test_legacy_objectives_get_estimated_timeline(self):
        events = _estimate_objective_timeline({
            "team_id": "t01",
            "opponent_id": "t02",
            "duration_minutes": 30,
            "objectives": {"dragons": 2, "heralds": 1, "barons": 1},
        })
        self.assertTrue(events)
        self.assertTrue(all(event["estimated"] for event in events))
        self.assertTrue(all(event["minute"] < 30 for event in events))

    def test_scout_timeline_estimated_flag_honest(self):
        """Verify objective_timeline_is_estimated turns True when a match lacks stored timeline events."""
        import json
        from app.db import get_connection
        from app.services.scout import generate_scout_report

        conn = get_connection()
        try:
            row = conn.execute(
                "SELECT id, objectives FROM matches WHERE team_id = 't01' OR opponent_id = 't01' ORDER BY played_at DESC, id DESC LIMIT 1"
            ).fetchone()
            original_objs = row["objectives"]
            stripped = json.loads(original_objs)
            stripped.pop("timeline", None)
            with conn:
                conn.execute("UPDATE matches SET objectives = ? WHERE id = ?", (json.dumps(stripped), row["id"]))

            report = generate_scout_report("t01", matches_requested=5)
            self.assertTrue(report["objective_timeline_is_estimated"])
        finally:
            with conn:
                conn.execute("UPDATE matches SET objectives = ? WHERE id = ?", (original_objs, row["id"]))
            conn.close()

    # -------------------------------------------------------------
    # 4. Draft Simulator & Fearless Draft Rules
    # -------------------------------------------------------------
    def test_draft_series_list(self):
        draft_ids = set()
        for _ in range(2):
            resp = self.client.post("/api/draft", json={
                "blue_team_id": "t01",
                "red_team_id": "t02",
                "series_type": "BO3",
            })
            self.assertEqual(resp.status_code, 200)
            draft_ids.add(resp.json()["id"])

        list_resp = self.client.get("/api/draft")
        self.assertEqual(list_resp.status_code, 200)
        series = list_resp.json()
        listed_ids = {draft["id"] for draft in series}
        self.assertTrue(draft_ids.issubset(listed_ids))

        listed_draft = next(draft for draft in series if draft["id"] in draft_ids)
        team_names = {team["id"]: team["name"] for team in self.client.get("/api/teams").json()}
        self.assertEqual(listed_draft["blue_team_name"], team_names["t01"])
        self.assertEqual(listed_draft["red_team_name"], team_names["t02"])
        self.assertEqual(listed_draft["status"], "in_progress")

    def test_draft_can_be_restored_and_managed(self):
        created = self.client.post("/api/draft", json={
            "blue_team_id": "t01",
            "red_team_id": "t02",
            "series_type": "BO3",
        })
        self.assertEqual(created.status_code, 200)
        draft_id = created.json()["id"]

        action = self.client.post(f"/api/draft/{draft_id}/ban", json={
            "champion_id": "c001",
            "side": "blue",
        })
        self.assertEqual(action.status_code, 200)
        restored = self.client.get(f"/api/draft/{draft_id}")
        self.assertEqual(restored.status_code, 200)
        self.assertEqual(restored.json()["current_turn_index"], 1)
        self.assertEqual(restored.json()["games"][0]["blue_bans"][0]["champion_id"], "c001")

        renamed = self.client.patch(f"/api/draft/{draft_id}", json={"series_name": "决赛复盘"})
        self.assertEqual(renamed.status_code, 200)
        self.assertEqual(renamed.json()["series_name"], "决赛复盘")
        filtered = self.client.get("/api/draft", params={
            "status": "in_progress",
            "team_id": "t01",
            "series_type": "BO3",
            "query": "决赛复盘",
        })
        self.assertTrue(any(series["id"] == draft_id for series in filtered.json()))

        exported = self.client.get(f"/api/draft/{draft_id}/history/export")
        self.assertEqual(exported.status_code, 200)
        self.assertIn("attachment", exported.headers.get("content-disposition", ""))
        self.assertEqual(exported.json()["draft_id"], draft_id)
        self.assertEqual(exported.json()["games"][0]["blue_bans"][0]["champion_id"], "c001")

        deleted = self.client.delete(f"/api/draft/{draft_id}")
        self.assertEqual(deleted.status_code, 204)
        self.assertEqual(self.client.get(f"/api/draft/{draft_id}").status_code, 404)

    def test_draft_same_team_rejected(self):
        resp = self.client.post("/api/draft", json={
            "blue_team_id": "t01",
            "red_team_id": "t01",
            "series_type": "BO3",
        })
        self.assertEqual(resp.status_code, 400)
        self.assertIn("must be different", resp.json()["detail"])

    def test_draft_recommendations_role_coverage_and_ban_denial(self):
        """Verify Ban recommendations target opponent comfort and Pick recommendations fill 5 distinct roles."""
        resp = self.client.post("/api/draft", json={
            "blue_team_id": "t01",
            "red_team_id": "t02",
            "series_type": "BO3",
        })
        self.assertEqual(resp.status_code, 200)
        draft = resp.json()
        draft_id = draft["id"]

        # Load t02 (Red) comfort champions to verify Blue's Ban 1 targets opponent comfort
        red_players = self.client.get("/api/players?team_id=t02").json()
        red_comfort_cids = {
            entry["champion_id"]
            for p in red_players
            for entry in p.get("champion_pool", [])
        }

        ban_rec_resp = self.client.post(f"/api/draft/{draft_id}/recommend")
        self.assertEqual(ban_rec_resp.status_code, 200)
        ban_rec = ban_rec_resp.json()
        self.assertEqual(ban_rec["action"], "ban")
        self.assertTrue(ban_rec["role_filter_applied"])
        self.assertIn(ban_rec["recommendations"][0]["champion_id"], red_comfort_cids)
        self.assertTrue(any("对手" in reason for reason in ban_rec["recommendations"][0]["reasons"]))

        # Play full 20-turn game choosing Top-1 recommendation each turn
        for turn in DRAFT_TURNS:
            rec_data = self.client.post(f"/api/draft/{draft_id}/recommend").json()
            chosen_cid = rec_data["recommendations"][0]["champion_id"]
            endpoint = "/ban" if turn["action"] == "ban" else "/pick"
            act_resp = self.client.post(f"/api/draft/{draft_id}{endpoint}", json={
                "champion_id": chosen_cid,
                "side": turn["side"],
            })
            self.assertEqual(act_resp.status_code, 200)
            draft = act_resp.json()

        game1 = draft["games"][0]
        blue_roles = {p["role"] for p in game1["blue_picks"]}
        red_roles = {p["role"] for p in game1["red_picks"]}
        self.assertEqual(blue_roles, {"TOP", "JUG", "MID", "ADC", "SUP"})
        self.assertEqual(red_roles, {"TOP", "JUG", "MID", "ADC", "SUP"})

    def test_draft_recommend_explicit_role_query(self):
        resp = self.client.post("/api/draft", json={
            "blue_team_id": "t03",
            "red_team_id": "t04",
            "series_type": "BO3",
        })
        draft_id = resp.json()["id"]
        rec_resp = self.client.post(f"/api/draft/{draft_id}/recommend?role=MID")
        self.assertEqual(rec_resp.status_code, 200)
        recs = rec_resp.json()["recommendations"]
        self.assertEqual(len(recs), 3)
        for r in recs:
            self.assertEqual(r["role"], "MID")

    def test_draft_session_and_recommendations(self):
        # Create draft session
        resp = self.client.post("/api/draft", json={
            "blue_team_id": "t01",
            "red_team_id": "t02",
            "series_type": "BO3",
        })
        self.assertEqual(resp.status_code, 200)
        draft = resp.json()
        draft_id = draft["id"]
        self.assertEqual(draft["current_game"], 1)
        self.assertEqual(draft["current_turn_index"], 0)
        self.assertEqual(draft["status"], "in_progress")

        # Turn 0 is Blue Ban
        # Illegal action: Red attempts to ban out of turn
        resp_err = self.client.post(f"/api/draft/{draft_id}/ban", json={
            "champion_id": "c001",
            "side": "red",
        })
        self.assertEqual(resp_err.status_code, 400)
        self.assertIn("Turn mismatch", resp_err.json()["detail"])

        # Illegal action: Blue attempts to pick instead of ban
        resp_err_act = self.client.post(f"/api/draft/{draft_id}/pick", json={
            "champion_id": "c001",
            "side": "blue",
        })
        self.assertEqual(resp_err_act.status_code, 400)
        self.assertIn("Action mismatch", resp_err_act.json()["detail"])

        # Legal Turn 0: Blue Bans c001
        resp_ok = self.client.post(f"/api/draft/{draft_id}/ban", json={
            "champion_id": "c001",
            "side": "blue",
        })
        self.assertEqual(resp_ok.status_code, 200)
        draft = resp_ok.json()
        self.assertEqual(draft["current_turn_index"], 1)

        # Recommendation Engine Check for Turn 1 (Red Ban)
        rec_resp = self.client.post(f"/api/draft/{draft_id}/recommend")
        self.assertEqual(rec_resp.status_code, 200)
        rec_data = rec_resp.json()
        recs = rec_data.get("recommendations", [])
        self.assertEqual(len(recs), 3, "Expected Top 3 recommendations")
        self.assertGreaterEqual(recs[0]["score"], recs[1]["score"])
        self.assertGreaterEqual(recs[1]["score"], recs[2]["score"])
        for r in recs:
            self.assertTrue(len(r["reasons"]) > 0, "Reasons should be non-empty")
            self.assertNotEqual(r["champion_id"], "c001", "Banned champion c001 should not be recommended")

    def test_fearless_draft_rule_across_games(self):
        """Simulate Game 1 completely, advance to Game 2, and ensure Fearless Draft locks Game 1 picks."""
        resp = self.client.post("/api/draft", json={
            "blue_team_id": "t01",
            "red_team_id": "t02",
            "series_type": "BO3",
        })
        self.assertEqual(resp.status_code, 200)
        draft_id = resp.json()["id"]

        # 20 distinct champions for Game 1
        # c001..c010 for bans, c011..c020 for picks
        game1_picks = []
        for i, turn in enumerate(DRAFT_TURNS):
            cid = f"c{i+1:03d}"
            endpoint = "/ban" if turn["action"] == "ban" else "/pick"
            res = self.client.post(f"/api/draft/{draft_id}{endpoint}", json={
                "champion_id": cid,
                "side": turn["side"],
            })
            self.assertEqual(res.status_code, 200, f"Turn {i} ({turn['label']}) failed: {res.text}")
            if turn["action"] == "pick":
                game1_picks.append(cid)

        self.assertEqual(len(game1_picks), 10, "10 picks expected in Game 1")

        # Advance to Game 2 (Blue wins Game 1)
        res_next = self.client.post(f"/api/draft/{draft_id}/next-game", json={"winner": "blue"})
        self.assertEqual(res_next.status_code, 200)
        state_g2 = res_next.json()
        self.assertEqual(state_g2["current_game"], 2)
        self.assertEqual(state_g2["blue_score"], 1)
        self.assertEqual(state_g2["red_score"], 0)
        self.assertEqual(state_g2["current_turn_index"], 0)

        # Confirm all 10 picks are in series_picked_champions
        for p in game1_picks:
            self.assertIn(p, state_g2["series_picked_champions"])

        # Play 6 bans in Game 2 (c021..c026)
        for i in range(6):
            turn = DRAFT_TURNS[i]
            cid = f"c{21+i:03d}"
            res = self.client.post(f"/api/draft/{draft_id}/ban", json={
                "champion_id": cid,
                "side": turn["side"],
            })
            self.assertEqual(res.status_code, 200)

        # Now Turn 6: Blue Pick 1!
        # Attempt to pick any champion from Game 1 picks -> MUST fail with 400 Fearless Draft!
        locked_cid = game1_picks[0]
        res_illegal = self.client.post(f"/api/draft/{draft_id}/pick", json={
            "champion_id": locked_cid,
            "side": "blue",
        })
        self.assertEqual(res_illegal.status_code, 400)
        self.assertIn("champion already picked in this series (Fearless Draft)", res_illegal.json()["detail"])

        # Attempting a valid fresh pick (e.g. c030) should succeed!
        res_legal = self.client.post(f"/api/draft/{draft_id}/pick", json={
            "champion_id": "c030",
            "side": "blue",
        })
        self.assertEqual(res_legal.status_code, 200)

        # Verify series history includes summary metrics
        hist_resp = self.client.get(f"/api/draft/{draft_id}/history")
        self.assertEqual(hist_resp.status_code, 200)
        hist = hist_resp.json()
        self.assertEqual(hist["total_games"], 2)
        self.assertEqual(hist["blue_team"]["score"], 1)
        self.assertIn("series_summary", hist)
        summary = hist["series_summary"]
        self.assertEqual(summary["completed_games"], 1)
        self.assertEqual(summary["unique_champions_picked"], 11)
        self.assertEqual(summary["total_champion_pool"], 60)
        self.assertIn("remaining_by_role", summary)
        self.assertEqual(sum(summary["remaining_by_role"].values()), 49)

    def test_ban_recommend_excludes_fearless_locked(self):
        """Game 2 Ban recommendations must never waste a ban on Fearless-locked champions."""
        draft_id = self.client.post("/api/draft", json={
            "blue_team_id": "t01",
            "red_team_id": "t02",
            "series_type": "BO3",
        }).json()["id"]

        game1_picks = set()
        for turn in DRAFT_TURNS:
            rec_data = self.client.post(f"/api/draft/{draft_id}/recommend").json()
            cid = rec_data["recommendations"][0]["champion_id"]
            endpoint = "/ban" if turn["action"] == "ban" else "/pick"
            res = self.client.post(f"/api/draft/{draft_id}{endpoint}", json={
                "champion_id": cid,
                "side": turn["side"],
            })
            self.assertEqual(res.status_code, 200)
            if turn["action"] == "pick":
                game1_picks.add(cid)

        self.client.post(f"/api/draft/{draft_id}/next-game", json={"winner": "blue"})

        # Check all 6 Phase-1 bans in Game 2 exclude every Game 1 picked champion
        for i in range(6):
            rec = self.client.post(f"/api/draft/{draft_id}/recommend").json()
            self.assertEqual(rec["action"], "ban")
            self.assertEqual(rec["excluded_fearless_count"], 10)
            for item in rec["recommendations"]:
                self.assertNotIn(
                    item["champion_id"],
                    game1_picks,
                    f"Ban recommendation wasted slot on Fearless-locked {item['champion_id']}",
                )
            chosen = rec["recommendations"][0]["champion_id"]
            turn = DRAFT_TURNS[i]
            self.assertEqual(
                self.client.post(
                    f"/api/draft/{draft_id}/ban",
                    json={"champion_id": chosen, "side": turn["side"]},
                ).status_code,
                200,
            )

    def test_recommend_profiles_and_breakdown(self):
        """Recommendation profiles return matching weights and transparent factor breakdown."""
        draft_id = self.client.post("/api/draft", json={
            "blue_team_id": "t01",
            "red_team_id": "t02",
            "series_type": "BO3",
        }).json()["id"]

        # Invalid profile returns 400
        bad = self.client.post(f"/api/draft/{draft_id}/recommend?profile=invalid_mode")
        self.assertEqual(bad.status_code, 400)
        self.assertIn("Invalid recommendation profile", bad.json()["detail"])

        # Test ban turn breakdown
        ban_rec = self.client.post(f"/api/draft/{draft_id}/recommend?profile=comfort").json()
        self.assertEqual(ban_rec["profile"], "comfort")
        self.assertEqual(ban_rec["weights"], [0.15, 0.15, 0.15, 0.55])
        top_ban = ban_rec["recommendations"][0]
        bd = top_ban["score_breakdown"]
        self.assertEqual(bd["mode"], "ban")
        reconstructed = sum(bd[k]["contribution"] for k in ("meta_threat", "enemy_synergy", "counter_threat", "enemy_comfort"))
        self.assertAlmostEqual(reconstructed, top_ban["score"], places=3)

        # Advance through Phase 1 bans to Turn 6 (Blue Pick 1)
        for i in range(6):
            turn = DRAFT_TURNS[i]
            cid = f"c{i+1:03d}"
            self.client.post(f"/api/draft/{draft_id}/ban", json={"champion_id": cid, "side": turn["side"]})

        for profile in ("balanced", "synergy", "counter", "comfort"):
            rec = self.client.post(f"/api/draft/{draft_id}/recommend?profile={profile}").json()
            self.assertEqual(rec["profile"], profile)
            self.assertEqual(len(rec["recommendations"]), 3)
            top = rec["recommendations"][0]
            pbd = top["score_breakdown"]
            self.assertEqual(pbd["mode"], "pick")
            reconstructed = sum(pbd[k]["contribution"] for k in ("winrate", "synergy", "counter", "comfort"))
            self.assertAlmostEqual(reconstructed, top["score"], places=3)

    def test_draft_undo_turn(self):
        """Undo rolls back bans and picks cleanly and rejects empty/completed games."""
        draft_id = self.client.post("/api/draft", json={
            "blue_team_id": "t01",
            "red_team_id": "t02",
            "series_type": "BO1",
        }).json()["id"]

        # Nothing to undo yet
        empty_undo = self.client.post(f"/api/draft/{draft_id}/undo")
        self.assertEqual(empty_undo.status_code, 400)

        # Ban c001, undo, re-ban c002
        self.client.post(f"/api/draft/{draft_id}/ban", json={"champion_id": "c001", "side": "blue"})
        undone = self.client.post(f"/api/draft/{draft_id}/undo")
        self.assertEqual(undone.status_code, 200)
        state = undone.json()
        self.assertEqual(state["current_turn_index"], 0)
        self.assertEqual(len(state["games"][0]["blue_bans"]), 0)
        # Re-banning c001 must succeed now
        reban = self.client.post(f"/api/draft/{draft_id}/ban", json={"champion_id": "c001", "side": "blue"})
        self.assertEqual(reban.status_code, 200)
        self.assertEqual(reban.json()["current_turn_index"], 1)

        # Finish BO1 and verify undo is blocked after series completion
        for i in range(1, len(DRAFT_TURNS)):
            turn = DRAFT_TURNS[i]
            ep = "/ban" if turn["action"] == "ban" else "/pick"
            self.client.post(f"/api/draft/{draft_id}{ep}", json={"champion_id": f"c{i+1:03d}", "side": turn["side"]})
        # Undo allowed before settling winner (turn 20 -> turn 19)
        pre_settle_undo = self.client.post(f"/api/draft/{draft_id}/undo")
        self.assertEqual(pre_settle_undo.status_code, 200)
        self.assertEqual(pre_settle_undo.json()["current_turn_index"], 19)
        self.assertFalse(pre_settle_undo.json()["game_completed"])
        # Re-pick last turn and settle BO1
        self.client.post(f"/api/draft/{draft_id}/pick", json={"champion_id": "c020", "side": "red"})
        self.client.post(f"/api/draft/{draft_id}/next-game", json={"winner": "blue"})
        completed_undo = self.client.post(f"/api/draft/{draft_id}/undo")
        self.assertEqual(completed_undo.status_code, 400)

    def test_draft_live_analysis(self):
        """Analysis endpoint returns symmetric matchup winrate, counter delta, and Fearless pool health."""
        draft_id = self.client.post("/api/draft", json={
            "blue_team_id": "t01",
            "red_team_id": "t02",
            "series_type": "BO3",
        }).json()["id"]

        for i in range(12):  # 6 bans + 6 picks (3 per side)
            turn = DRAFT_TURNS[i]
            ep = "/ban" if turn["action"] == "ban" else "/pick"
            cid = f"c{i+1:03d}"
            res = self.client.post(f"/api/draft/{draft_id}{ep}", json={"champion_id": cid, "side": turn["side"]})
            self.assertEqual(res.status_code, 200)

        analysis_resp = self.client.get(f"/api/draft/{draft_id}/analysis")
        self.assertEqual(analysis_resp.status_code, 200)
        data = analysis_resp.json()
        self.assertEqual(data["blue"]["picks_count"], 3)
        self.assertEqual(data["red"]["picks_count"], 3)
        self.assertAlmostEqual(data["blue"]["matchup_winrate"] + data["red"]["matchup_winrate"], 1.0, places=2)
        self.assertAlmostEqual(data["blue"]["counter_delta"] + data["red"]["counter_delta"], 0.0, places=2)
        self.assertIn(data["favored_side"], ("blue", "red", "even"))
        self.assertEqual(len(data["fearless_pool"]), 5)
        self.assertEqual(sum(row["available"] for row in data["fearless_pool"]), 48)

    def test_fearless_self_choke_guard_pinch_and_scarcity_pick(self):
        """Verify self-choke ban guard, lethal role-pinch ban targeting, and scarce-role pick protection."""
        import json
        from app.db import get_connection

        # Case A: Both sides open TOP with only 2 TOP remaining (c011, c012).
        # Ban turn must guard TOP so neither side chokes its own unfilled TOP slot.
        draft_id = self.client.post("/api/draft", json={
            "blue_team_id": "t01",
            "red_team_id": "t02",
            "series_type": "BO5",
        }).json()["id"]

        locked_tops = [f"c{i:03d}" for i in range(1, 11)]  # c001..c010 locked
        conn = get_connection()
        try:
            with conn:
                conn.execute(
                    "UPDATE drafts SET series_picked_champions = ? WHERE id = ?",
                    (json.dumps(locked_tops), draft_id),
                )
        finally:
            conn.close()

        guarded = self.client.post(f"/api/draft/{draft_id}/recommend?profile=balanced").json()
        self.assertTrue(guarded["scarcity_guard"])
        self.assertEqual(guarded["self_choke_guarded_count"], 2)
        for rec in guarded["recommendations"]:
            self.assertNotEqual(rec["role"], "TOP", "Ban guard must avoid self-choking open TOP slot")

        # Disable guard explicitly to prove ablation switch works
        unguarded = self.client.post(
            f"/api/draft/{draft_id}/recommend?role=TOP&scarcity_guard=false"
        ).json()
        self.assertFalse(unguarded["scarcity_guard"])
        self.assertEqual(unguarded["self_choke_guarded_count"], 0)
        self.assertTrue(all(r["role"] == "TOP" for r in unguarded["recommendations"]))

        # Case B: Only 1 TOP left (c012); Blue still needs TOP on Turn 6 Pick -> Top 1 scarcity_priority
        locked_11_tops = [f"c{i:03d}" for i in range(1, 12)]  # leaves only c012 in TOP
        conn = get_connection()
        try:
            with conn:
                conn.execute(
                    "UPDATE drafts SET series_picked_champions = ? WHERE id = ?",
                    (json.dumps(locked_11_tops), draft_id),
                )
        finally:
            conn.close()

        # Execute 6 non-TOP bans (c013..c018 are JUG)
        for i in range(6):
            turn = DRAFT_TURNS[i]
            res = self.client.post(f"/api/draft/{draft_id}/ban", json={
                "champion_id": f"c{13+i:03d}",
                "side": turn["side"],
            })
            self.assertEqual(res.status_code, 200)

        pick_rec = self.client.post(f"/api/draft/{draft_id}/recommend?profile=balanced").json()
        self.assertEqual(pick_rec["action"], "pick")
        top1 = pick_rec["recommendations"][0]
        self.assertEqual(top1["champion_id"], "c012")
        self.assertTrue(top1["scarcity_priority"])
        self.assertTrue(any("紧急保底" in rs for rs in top1["reasons"]))
        # Exact 4-factor breakdown still sums to score
        bd = top1["score_breakdown"]
        reconstructed = sum(bd[k]["contribution"] for k in ("winrate", "synergy", "counter", "comfort"))
        self.assertAlmostEqual(reconstructed, top1["score"], places=3)

        # Case C: Lethal pinch ban — Blue picks c011 (TOP), Red has NOT picked TOP, only c012 remains
        pinch_draft_id = self.client.post("/api/draft", json={
            "blue_team_id": "t01",
            "red_team_id": "t02",
            "series_type": "BO5",
        }).json()["id"]
        conn = get_connection()
        try:
            with conn:
                conn.execute(
                    "UPDATE drafts SET series_picked_champions = ? WHERE id = ?",
                    (json.dumps(locked_tops), pinch_draft_id),
                )
        finally:
            conn.close()
        for i in range(6):
            turn = DRAFT_TURNS[i]
            self.client.post(f"/api/draft/{pinch_draft_id}/ban", json={"champion_id": f"c{13+i:03d}", "side": turn["side"]})
        # Picks 6..11 (Phase 1): Blue picks c011(TOP), c025(MID), c037(ADC); Red picks c019(JUG), c026(MID), c038(ADC)
        phase1 = [
            (6, "blue", "c011"),
            (7, "red", "c019"),
            (8, "red", "c026"),
            (9, "blue", "c025"),
            (10, "blue", "c037"),
            (11, "red", "c038"),
        ]
        for _, side, cid in phase1:
            res = self.client.post(f"/api/draft/{pinch_draft_id}/pick", json={"champion_id": cid, "side": side})
            self.assertEqual(res.status_code, 200)
        # Turn 12 is Red Ban (Red lacks TOP, Blue already has TOP, c012 is last TOP -> Red self-choke guards c012!)
        red_ban = self.client.post(f"/api/draft/{pinch_draft_id}/recommend").json()
        self.assertNotEqual(red_ban["recommendations"][0]["champion_id"], "c012")
        self.client.post(f"/api/draft/{pinch_draft_id}/ban", json={"champion_id": red_ban["recommendations"][0]["champion_id"], "side": "red"})
        # Turn 13 is Blue Ban (Blue HAS TOP, Red LACKS TOP, only c012 left -> lethal pinch!)
        blue_pinch = self.client.post(f"/api/draft/{pinch_draft_id}/recommend").json()
        self.assertEqual(blue_pinch["pinch_target_roles"], ["TOP"])
        self.assertEqual(blue_pinch["recommendations"][0]["champion_id"], "c012")
        self.assertTrue(blue_pinch["recommendations"][0]["pinch_target"])
        self.assertTrue(any("绝杀封锁" in rs for rs in blue_pinch["recommendations"][0]["reasons"]))

    # -------------------------------------------------------------
    # 5. Static Assets & Runtime Contract
    # -------------------------------------------------------------
    def test_static_assets(self):
        resp_index = self.client.get("/")
        self.assertEqual(resp_index.status_code, 200)
        self.assertIn("DraftLens", resp_index.text)
        for element_id in (
            "header-series-type",
            "header-game-indicator",
            "mobile-nav-toggle",
            "team-radar-canvas",
            "modal-recent-matches-tbody",
            "draft-series-history-strip",
            "scout-comp-pref",
            "recommend-mode-title",
            "recommend-target-roles",
            "recommend-scarcity-badge",
            "draft-undo-btn",
            "draft-analysis-strip",
            "recommend-profile-select",
            "fearless-pool-health",
            "scout-timeline-badge",
            "scout-tab-matchup",
            "matchup-ban-blueprint",
            "matchup-roles-tbody",
            "recommend-guard-badge",
        ):
            self.assertIn(element_id, resp_index.text)

        resp_css = self.client.get("/static/css/style.css")
        self.assertEqual(resp_css.status_code, 200)
        self.assertIn(".mobile-nav-toggle", resp_css.text)
        self.assertIn("@media (max-width: 768px)", resp_css.text)

        resp_js = self.client.get("/static/js/app.js")
        self.assertEqual(resp_js.status_code, 200)
        for fn_name in (
            "renderTeamStyleRadar",
            "renderDraftSeriesHistoryStrip",
            "toggleMobileNav",
            "exportScoutReport",
            "undoLastDraftTurn",
            "renderDraftAnalysis",
            "renderScoreBreakdown",
            "switchScoutMode",
            "fetchMatchupScout",
            "renderMatchupScout",
            "launchDraftFromMatchup",
        ):
            self.assertIn(fn_name, resp_js.text)

    def test_no_emoji_in_ui_assets(self):
        import re
        from pathlib import Path

        emoji_re = re.compile("[\U0001F300-\U0001FAFF\u2600-\u27BF\u2300-\u23FF\u2B50\u2139\u2705\u274C\u2713\u2794\u2630]")
        root = Path(__file__).resolve().parent.parent
        for rel in ("static/index.html", "static/js/api.js", "static/js/app.js"):
            txt = (root / rel).read_text(encoding="utf-8")
            hits = emoji_re.findall(txt)
            self.assertEqual(hits, [], f"Emoji found in {rel}: {set(hits)}")

    def test_run_json_contract(self):
        import json
        from pathlib import Path
        run_path = Path(__file__).resolve().parent.parent / "run.json"
        self.assertTrue(run_path.exists(), "run.json must exist at repo root")
        data = json.loads(run_path.read_text(encoding="utf-8"))
        self.assertEqual(data["runtime"], "python")
        self.assertEqual(data["requirements"], "requirements.txt")
        self.assertEqual(data["prepare"], [])
        self.assertEqual(data["health_url"], "/api/health")
        self.assertIn("{python}", data["start"])
        self.assertIn("{host}", data["start"])
        self.assertIn("{port}", data["start"])


if __name__ == "__main__":
    unittest.main()
