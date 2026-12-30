import unittest
from unittest import mock

from open_tab import open_tab

TABS = [
    {"tab_id": tab, "workspace_id": space} for tab, space in (("x", "w2"), ("a", "w1"), ("b", "w1"), ("new", "w1"))
]


class OpenTabTest(unittest.TestCase):
    def open(self, current, panes, folder=None):
        """Return (the commands run, the moves made)."""
        replies = {"plugin": {"plugin_pane": {"pane": {"tab_id": "new"}}}, "tab": {"tabs": TABS}, "pane": {"panes": panes}}
        with (
            mock.patch.dict("os.environ", {"HERDR_TAB_ID": current}),
            mock.patch("open_tab.herdr", side_effect=lambda *args: replies[args[0]]) as herdr,
            mock.patch("open_tab.move_tab") as move,
        ):
            open_tab("me.git", "git", "Git", "*", folder)
        return [call.args for call in herdr.call_args_list], [call.args for call in move.call_args_list]

    def test_opens_right_after_the_current_tab(self):
        commands, moves = self.open("a", [])
        self.assertIn(("tab", "rename", "new", "* Git"), commands)
        self.assertEqual(commands[-1], ("tab", "focus", "new"))
        self.assertEqual(moves, [("new", 1)])

    def test_reuses_an_open_tab(self):
        for current, moved in (("b", [("new", 2)]), ("new", []), ("x", [])):
            commands, moves = self.open(current, [{"tab_id": "new", "label": "Git"}])
            self.assertNotIn("plugin", [command[0] for command in commands])
            self.assertEqual(commands[-1], ("tab", "focus", "new"))
            self.assertEqual(moves, moved)

    def test_each_folder_has_its_own_tab(self):
        panes = [{"tab_id": "b", "label": "Git", "cwd": "/one"}]
        self.assertEqual(self.open("a", panes, "/one")[0][-1], ("tab", "focus", "b"))
        commands, _ = self.open("a", panes, "/two")
        self.assertEqual(commands[1][-2:], ("--cwd", "/two"))


if __name__ == "__main__":
    unittest.main()
