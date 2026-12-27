"""Automated end-to-end tests for ClassRescue backend, NLP, conflict detection, and multi-disruption handling."""

import unittest

from app import app
from database import DB_PATH, init_db


class ClassRescueTestCase(unittest.TestCase):
    def setUp(self):
        init_db(DB_PATH, force_reset=True)
        self.client = app.test_client()

    def test_login_and_dashboard_auth(self):
        # Unauthenticated GET / redirects to /login
        res = self.client.get("/")
        self.assertEqual(res.status_code, 302)
        self.assertIn("/login", res.headers["Location"])

        # Login page renders
        login_page = self.client.get("/login")
        self.assertEqual(login_page.status_code, 200)
        self.assertIn(b"ClassRescue", login_page.data)

        # POST valid demo credentials redirects to dashboard
        auth_res = self.client.post(
            "/login",
            data={"email": "coordinator@college.edu", "password": "admin123"},
            follow_redirects=True,
        )
        self.assertEqual(auth_res.status_code, 200)
        self.assertIn(b"ClassRescue AI", auth_res.data)

        # Logout redirects back to /login
        out_res = self.client.get("/logout")
        self.assertEqual(out_res.status_code, 302)
        self.assertIn("/login", out_res.headers["Location"])

    def test_initial_state(self):
        res = self.client.get("/api/state")
        self.assertEqual(res.status_code, 200)
        data = res.get_json()
        self.assertEqual(data["kpis"]["total_classes"], 2)
        self.assertEqual(data["kpis"]["total_teachers"], 4)
        self.assertEqual(len(data["timetable"]), 4)

    def test_unclear_message_asks_clarification(self):
        res = self.client.post("/api/disruption/analyze", json={"message": "Someone is on leave."})
        data = res.get_json()
        self.assertEqual(data["status"], "clarification_needed")
        self.assertIn("clarification_question", data["parsed"])

    def test_patil_leave_after_11(self):
        res = self.client.post(
            "/api/disruption/analyze",
            json={"message": "Patil sir is on leave after 11."},
        )
        data = res.get_json()
        self.assertEqual(data["status"], "analyzed")
        analysis = data["analysis"]
        self.assertFalse(analysis["no_solution"])
        self.assertEqual(analysis["impact"]["affected_lectures"], 1)
        best = analysis["solutions"][0]["selected"]
        self.assertEqual(best["new_faculty"], "Deshmukh")
        self.assertEqual(best["new_time"], "11–12")
        self.assertEqual(best["new_room"], "302")

    def test_room_302_unavailable_today(self):
        res = self.client.post(
            "/api/disruption/analyze",
            json={"message": "Room 302 is unavailable today."},
        )
        data = res.get_json()
        analysis = data["analysis"]
        self.assertEqual(analysis["impact"]["affected_lectures"], 2)
        self.assertFalse(analysis["no_solution"])
        for sol in analysis["solutions"]:
            self.assertEqual(sol["selected"]["new_room"], "303")

    def test_lab2_failure_never_uses_classroom_and_reschedules_to_lab1(self):
        res = self.client.post(
            "/api/disruption/analyze",
            json={"message": "Lab 2 computers are not working."},
        )
        data = res.get_json()
        analysis = data["analysis"]
        self.assertFalse(analysis["no_solution"])
        best = analysis["solutions"][0]["selected"]
        self.assertEqual(best["new_room"], "Lab 1")
        self.assertEqual(best["new_time"], "12–1")
        self.assertEqual(best["new_faculty"], "Kulkarni")
        # Ensure no candidate ever proposes Room 303 for DBMS Lab
        for cand in analysis["solutions"][0]["candidates"]:
            self.assertNotEqual(cand["new_room"], "303")

    def test_multiple_disruptions_and_undo(self):
        # 1. Patil leave after 11 -> Deshmukh takes 11-12 SY-B DSA
        r1 = self.client.post(
            "/api/disruption/analyze",
            json={"message": "Patil sir is on leave after 11."},
        ).get_json()
        apply1 = self.client.post(
            "/api/disruption/apply",
            json={
                "raw_message": r1["raw_message"],
                "parsed": r1["parsed"],
                "changes": [r1["analysis"]["solutions"][0]["selected"]],
            },
        )
        self.assertEqual(apply1.status_code, 200)

        # 2. Kulkarni unavailable between 11 and 1 -> Deshmukh is busy at 11-12, so Joshi must be picked!
        r2 = self.client.post(
            "/api/disruption/analyze",
            json={"message": "Kulkarni sir is unavailable between 11 and 1."},
        ).get_json()
        best2 = r2["analysis"]["solutions"][0]["selected"]
        self.assertIsNotNone(best2)
        self.assertNotEqual(
            (best2["new_time"], best2["new_faculty"]),
            ("11–12", "Deshmukh"),
        )

        # 3. Undo restores Patil back to 11-12
        undo_res = self.client.post("/api/undo")
        self.assertEqual(undo_res.status_code, 200)
        tt = undo_res.get_json()["state"]["timetable"]
        syb_dsa = next(x for x in tt if x["class_name"] == "SY-B" and x["subject"] == "DSA")
        self.assertEqual(syb_dsa["faculty"], "Patil")

    def test_backend_conflict_rejection(self):
        # Attempt to assign Joshi to SY-B DSA at 12-1 (when Joshi already teaches SY-B Maths at 12-1 in 302)
        res = self.client.post(
            "/api/disruption/apply",
            json={
                "raw_message": "Manual conflict test",
                "parsed": {
                    "resource_type": "teacher",
                    "resource_name": "Patil",
                    "reason": "Test",
                    "start_hour": 11,
                    "end_hour": 12,
                },
                "changes": [
                    {
                        "entry_id": 3,
                        "class_name": "SY-B",
                        "subject": "DSA",
                        "original_time": "11–12",
                        "original_faculty": "Patil",
                        "original_room": "302",
                        "new_start_hour": 12,
                        "new_end_hour": 13,
                        "new_time": "12–1",
                        "new_faculty": "Joshi",
                        "new_room": "302",
                    }
                ],
            },
        )
        self.assertEqual(res.status_code, 409)

    def test_no_solution_scenario(self):
        # First block Lab 1 today, then break Lab 2 -> DBMS Lab has no lab available anywhere
        self.client.post(
            "/api/disruption/reject",
            json={
                "raw_message": "Lab 1 is unavailable today.",
                "parsed": {
                    "resource_type": "lab",
                    "resource_name": "Lab 1",
                    "reason": "Lab unavailable",
                    "start_hour": 10,
                    "end_hour": 13,
                },
                "no_solution": False,
                "affected_count": 0,
            },
        )
        # Wait: rejected doesn't block Lab 1; let's mark Lab 1 as active/resolved or test via direct DB
        from database import get_connection, now_iso
        conn = get_connection()
        conn.execute(
            "INSERT INTO disruptions (raw_message, resource_type, resource_name, reason, start_hour, end_hour, status, affected_count, created_at) VALUES (?, 'lab', 'Lab 1', 'Maintenance', 10, 13, 'Active', 0, ?)",
            ("Lab 1 is under maintenance today.", now_iso()),
        )
        conn.commit()
        conn.close()

        res = self.client.post(
            "/api/disruption/analyze",
            json={"message": "Lab 2 computers are not working."},
        ).get_json()
        self.assertTrue(res["analysis"]["no_solution"])
        self.assertIn("Ordinary classrooms cannot be assigned to lab sessions", res["analysis"]["no_solution_reason"])


if __name__ == "__main__":
    unittest.main(verbosity=2)
