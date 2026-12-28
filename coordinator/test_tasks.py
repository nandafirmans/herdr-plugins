import unittest

from tasks import summary, tasks


class TasksTest(unittest.TestCase):
    def test_blocked_first_and_busy_agents_hidden(self):
        agents = [
            {"pane_id": pane, "agent_status": status, "workspace_id": "w1", "agent": "claude"}
            for pane, status in [("p1", "done"), ("p2", "working"), ("p3", "blocked"), ("p4", "idle")]
        ]
        rows = tasks(agents, [{"workspace_id": "w1", "label": "standard"}])
        self.assertEqual([pane for pane, _ in rows], ["p3", "p1"])
        self.assertIn("standard", rows[0][1])

    def test_summary_counts_waiting_and_is_empty_otherwise(self):
        agents = [{"agent_status": status} for status in ("done", "blocked", "done", "idle")]
        self.assertEqual(summary(agents), "1 blocked · 2 done")
        self.assertEqual(summary([{"agent_status": "working"}]), "")


if __name__ == "__main__":
    unittest.main()
