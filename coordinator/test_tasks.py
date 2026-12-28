import curses
import unittest

from tasks import diagram, groups, move, summary, tree


def agent(pane, status, link=""):
    return {"pane_id": pane, "agent_status": status, "workspace_id": "w1", "agent": "claude", "tokens": {"link": link}}


SPACES = [{"workspace_id": "w1", "label": "standard"}]
AGENTS = [
    agent("boss", "working", "★ coordinator"),
    *[agent(f"w{n}", "working", "developer") for n in range(4)],
    agent("p1", "done"),
    agent("p2", "idle"),
    agent("p3", "blocked"),
]


class TasksTest(unittest.TestCase):
    def test_groups_workers_under_coordinator_and_lists_waiting_first(self):
        boss, workers, others = groups(AGENTS, SPACES)
        self.assertEqual(boss["pane"], "boss")
        self.assertEqual([node["pane"] for node in workers], ["w0", "w1", "w2", "w3"])
        self.assertEqual([node["pane"] for node in others], ["p3", "p1", "p2"])

    def test_workers_without_a_coordinator_are_listed_by_workspace(self):
        boss, workers, others = groups([agent("w", "done", "developer")], SPACES)
        self.assertEqual((boss, workers, [node["pane"] for node in others]), (None, [], ["w"]))

    def test_tree_nests_workers(self):
        lines = [line for _, line in tree(*groups(AGENTS, SPACES))]
        self.assertTrue(lines[0].startswith("★ "))
        self.assertTrue(lines[4].startswith("  └ "))

    def test_diagram_wraps_without_overlap_and_arrows_follow_rows(self):
        texts, boxes = diagram(*groups(AGENTS, SPACES), width=64)  # two boxes per row
        self.assertEqual(len(boxes), 8)
        self.assertEqual(sum("developer" in text for _, _, text in texts), 4)  # one top border per worker
        taken = [(y, x + i) for y, x, text in texts for i in range(len(text))]
        self.assertTrue(all(x < 64 for _, x in taken))
        self.assertEqual(boxes[move(boxes, 0, curses.KEY_DOWN)][0]["pane"], "w0")
        self.assertEqual(boxes[move(boxes, 2, curses.KEY_DOWN)][0]["pane"], "w3")

    def test_summary_counts_waiting_and_is_empty_otherwise(self):
        agents = [{"agent_status": status} for status in ("done", "blocked", "done", "idle")]
        self.assertEqual(summary(agents), "1 blocked · 2 done")
        self.assertEqual(summary([{"agent_status": "working"}]), "")


if __name__ == "__main__":
    unittest.main()
