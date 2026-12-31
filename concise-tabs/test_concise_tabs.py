import unittest

from concise_tabs import AGENTS, MAX_LENGTH, NVIM, SHELL, concise, plan, track


def pane(title, agent="claude", tab="t1"):
    return {"tab_id": tab, "agent": agent, "terminal_title_stripped": title, "cwd": "/x/my-app"}


def tab(label):
    return [{"tab_id": "t1", "label": label}]


CLAUDE = AGENTS["claude"]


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
        self.assertEqual(plan(tab("3"), panes, {}, {}), {"t1": CLAUDE + "Fix login"})
        self.assertEqual(plan(tab("Old"), panes, {"t1": "Old"}, {}), {"t1": CLAUDE + "Fix login"})
        self.assertEqual(plan(tab("mine"), panes, {}, {}), {"t1": CLAUDE + "mine"})
        self.assertEqual(plan(tab("mine"), panes, {"t1": "Old"}, {}), {"t1": CLAUDE + "mine"})
        written = {"t1": "Fix login"}
        self.assertEqual(plan(tab("Fix login"), panes, written, {}), {"t1": CLAUDE + "Fix login"})
        self.assertEqual(plan(tab(CLAUDE + "Fix login"), panes, written, {}), {})
        self.assertEqual(plan(tab(CLAUDE + "Fix login"), [], written, {}), {"t1": SHELL + "Fix login"})
        self.assertEqual(plan(tab(CLAUDE + "mine"), panes, written, {}), {})

    def test_names_opencode_tabs(self):
        icon = AGENTS["opencode"]
        self.assertEqual(plan(tab("9"), [pane("OC | Fix button text", "opencode")], {}, {}), {"t1": icon + "Fix button text"})
        self.assertEqual(plan(tab("mine"), [pane("OC | Fix button text", "opencode")], {}, {}), {"t1": icon + "mine"})
        for title in ("OpenCode", "opencode --continue", "OC | "):
            self.assertEqual(plan(tab("9"), [pane(title, "opencode")], {}, {}), {}, title)

    def test_skips_placeholders_other_agents_and_shared_tabs(self):
        for title in ("Claude Code", "claude --resume", "me@host:~/x", "π: my-app", "my-app", ""):
            self.assertEqual(plan(tab("1"), [pane(title)], {}, {}), {}, title)
        self.assertEqual(plan(tab("1"), [pane("Fix login", "codex")], {}, {}), {})
        self.assertEqual(plan(tab("1"), [pane("One"), pane("Two")], {}, {}), {})

    def test_marks_neovim_tabs_and_restores_them(self):
        editor = [{"tab_id": "t1", "terminal_title_stripped": "nvim"}]
        shell = [{"tab_id": "t1", "terminal_title_stripped": "me@host:~/x"}]
        unnamed = {}
        self.assertEqual(plan(tab("api"), editor, {}, unnamed), {"t1": NVIM + "api"})
        self.assertEqual(plan(tab(NVIM + "api"), editor, {}, unnamed), {})
        self.assertEqual(plan(tab(NVIM + "api"), shell, {}, unnamed), {"t1": SHELL + "api"})
        self.assertEqual(plan(tab("2"), editor, {}, unnamed), {"t1": NVIM + "nvim"})
        self.assertEqual(plan(tab(NVIM + "nvim"), editor, {}, unnamed), {})
        self.assertEqual(plan(tab(NVIM + "nvim"), shell, {}, unnamed), {"t1": "2"})

    def test_keeps_the_tab_of_the_neovim_plugin(self):
        panes = [{"tab_id": "t1", "label": "nvim"}]
        self.assertEqual(plan(tab(NVIM + "nvim"), panes, {}, {}), {})

    def test_names_session_beside_neovim(self):
        panes = [pane("Fix login"), {"tab_id": "t1", "terminal_title_stripped": "nvim"}]
        written = {}
        self.assertEqual(plan(tab("3"), panes, written, {}), {"t1": NVIM + "Fix login"})
        self.assertEqual(plan(tab(NVIM + "Fix login"), panes, written, {}), {})

    def test_gives_named_tabs_an_icon_for_what_runs_in_them(self):
        shell = [{"tab_id": "t1"}]
        self.assertEqual(plan(tab("home"), shell, {}, {}), {"t1": SHELL + "home"})
        self.assertEqual(plan(tab(SHELL + "home"), shell, {}, {}), {})
        self.assertEqual(plan(tab(SHELL + "home"), [pane("x", "omp")], {}, {}), {"t1": AGENTS["omp"] + "home"})
        self.assertEqual(plan(tab("home"), [pane("x"), pane("y", "omp")], {}, {}), {"t1": SHELL + "home"})
        for label in ("2", "\uf121  dev-1", "\U000f05d2 other"):  # unnamed, or with an icon of its own
            self.assertEqual(plan(tab(label), shell, {}, {}), {}, label)

    def test_tracks_neovim_start_and_exit(self):
        def updated(title):
            return {"type": "pane_updated", "pane": {"pane_id": "p1", "terminal_title_stripped": title}}

        editing = set()
        self.assertFalse(track(updated("zsh"), editing))
        self.assertTrue(track(updated("nvim"), editing))
        self.assertFalse(track(updated("nvim"), editing))
        self.assertTrue(track(updated("zsh"), editing))
        track(updated("nvim"), editing)
        self.assertTrue(track({"type": "pane_closed", "pane_id": "p1"}, editing))
        self.assertFalse(track({}, editing))
        self.assertTrue(track({"type": "tab_renamed", "tab_id": "t1"}, editing))


if __name__ == "__main__":
    unittest.main()
