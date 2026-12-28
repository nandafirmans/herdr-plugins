import unittest

from concise_tabs import MAX_LENGTH, concise, plan


def pane(title, agent="claude", tab="t1"):
    return {"tab_id": tab, "agent": agent, "terminal_title_stripped": title, "cwd": "/x/my-app"}


def tab(label):
    return [{"tab_id": "t1", "label": label}]


class ConciseTabsTest(unittest.TestCase):
    def test_concise(self):
        cases = {
            "Herdr tab naming from Claude/OMP": "Herdr tab naming",
            "π: \U000f05d2 HOME: Diagnose empty home profile card": "HOME: empty home profile",
            "Sonarqube stuff in /fe-backlog": "Sonarqube /fe-backlog",
            "TICKET-0000-0000000 ticket": "TICKET-0000-0000000",
            "Review": "Review",
            "x" * 60: "x" * MAX_LENGTH,
            "": "",
        }
        for title, expected in cases.items():
            self.assertEqual(concise(title), expected)

    def test_names_unnamed_and_own_tabs_only(self):
        panes = [pane("Fix login")]
        self.assertEqual(plan(tab("3"), panes, {}), {"t1": "Fix login"})
        self.assertEqual(plan(tab("Old"), panes, {"t1": "Old"}), {"t1": "Fix login"})
        self.assertEqual(plan(tab("mine"), panes, {}), {})
        self.assertEqual(plan(tab("mine"), panes, {"t1": "Old"}), {})
        self.assertEqual(plan(tab("Fix login"), panes, {"t1": "Fix login"}), {})

    def test_skips_placeholders_other_agents_and_shared_tabs(self):
        for title in ("Claude Code", "claude --resume", "me@host:~/x", "π: my-app", "my-app", ""):
            self.assertEqual(plan(tab("1"), [pane(title)], {}), {}, title)
        self.assertEqual(plan(tab("1"), [pane("Fix login", "codex")], {}), {})
        self.assertEqual(plan(tab("1"), [pane("One"), pane("Two")], {}), {})


if __name__ == "__main__":
    unittest.main()
