import curses
import unittest

from tasks import diagram, groups, move, summary, tree


def agent(pane, status, link="", space="w1", boss=""):
    return {"pane_id": pane, "agent_status": status, "workspace_id": space, "agent": "claude", "tokens": {"link": link, "boss": boss}}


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
        [(boss, workers)], others = groups(AGENTS, SPACES)
        self.assertEqual(boss["pane"], "boss")
        self.assertEqual([node["pane"] for node in workers], ["w0", "w1", "w2", "w3"])
        self.assertEqual([node["pane"] for node in others], ["p3", "p1", "p2"])

    def test_workers_without_a_coordinator_are_listed_by_workspace(self):
        teams, others = groups([agent("w", "done", "developer")], SPACES)
        self.assertEqual((teams, [node["pane"] for node in others]), ([], ["w"]))

    def test_each_coordinator_gets_its_own_workers(self):
        agents = [
            agent("a", "idle", "coordinator"),
            agent("b", "idle", "coordinator", "w2"),
            agent("a1", "idle", "dev-1"),  # no owner named: its workspace decides
            agent("b1", "idle", "dev-2", "w2"),
            agent("a2", "idle", "rev-1", "w2", boss="a"),  # the named owner wins over the workspace
            agent("b2", "idle", "rev-2", "w2", boss="closed"),
            agent("lost", "idle", "dev-3", "w3"),
        ]
        teams, others = groups(agents, SPACES)
        self.assertEqual({boss["pane"]: [node["pane"] for node in workers] for boss, workers in teams}, {"a": ["a1", "a2"], "b": ["b1", "b2"]})
        self.assertEqual([node["pane"] for node in others], ["lost"])
        texts, boxes = diagram(teams, others, width=100)
        self.assertEqual(len(boxes), 7)
        self.assertEqual(len({y for node, y, _ in boxes if node["pane"] in "ab"}), 2)  # one below the other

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
