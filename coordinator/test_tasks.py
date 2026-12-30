import curses
import tempfile
import unittest
from datetime import datetime
from pathlib import Path
from unittest import mock

import tasks as popup
from tasks import answer_at, answered, box_at, clock, conversation, FIELDS, SPIN, board, choices, detail, diagram, follow, groups, limit, limits, message, move, noted, pasted, presses, relabel, remember, stalled, step_through, summary, tree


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


def plain(lines):
    return ["".join(text for _, text in line) for line in lines]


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
        for width in (40, 90, 210):
            rows = tree(*groups(AGENTS, SPACES), width)
            lines = plain([line for _, line in rows])
            self.assertTrue(all(len(line) <= width for line in lines), width)
            self.assertTrue(lines[0].startswith("★ coordinator"))
            self.assertTrue(lines[4].startswith("└── developer"))
            self.assertEqual(lines[5:7], ["", "\uf07c  standard  3"])
            self.assertTrue(lines[9].startswith("└── \uf120  claude"))  # no role: the program it runs
            self.assertEqual(len({line.index(state) for line, state in zip(lines[:5], ["working"] * 5)}), 1)  # one column
        self.assertEqual(tree([], [], 90), [])

    def test_diagram_wraps_without_overlap_and_arrows_follow_rows(self):
        texts, boxes = diagram(*groups(AGENTS, SPACES), width=64)  # two boxes per row
        self.assertEqual(len(boxes), 8)
        self.assertEqual(sum("developer" in text for _, _, text, _ in texts), 4)  # one top border per worker
        taken = [(y, x + i) for y, x, text, _ in texts for i in range(len(text))]
        self.assertTrue(all(x < 64 for _, x in taken))
        for width in range(34, 260, 9):  # wider boxes while the longest row fits
            texts, boxes = diagram(*groups(AGENTS, SPACES), width)
            size = popup.box_width(*groups(AGENTS, SPACES), width)
            self.assertTrue(all(x + len(text) <= width for _, x, text, _ in texts), width)
            spots = [(y, x) for _, y, x in boxes]
            self.assertTrue(all(y != v or abs(x - w) >= size for y, x in spots for v, w in spots if (y, x) != (v, w)), width)
        texts, boxes = diagram(*groups(AGENTS, SPACES), width=64)
        self.assertEqual(boxes[move(boxes, 0, curses.KEY_DOWN)][0]["pane"], "w0")
        self.assertEqual(boxes[move(boxes, 2, curses.KEY_DOWN)][0]["pane"], "w3")

    def test_diagram_shows_the_model_an_agent_runs_on(self):
        with tempfile.TemporaryDirectory() as home, mock.patch.object(Path, "home", return_value=Path(home)):
            claude = Path(home) / ".claude/projects/some-project/abc.jsonl"
            claude.parent.mkdir(parents=True)
            lines = [
                '{"type":"assistant","effort":"high","message":{"model":"claude-opus-5-6"}}',
                '{"type":"assistant","effort":"medium","message":{"model":"claude-sonnet-5-6"}}',
                '{"type":"user","toolUseResult":{"model":"claude-haiku-5-5"}}',
                '{"type":"assistant","message":{"model":"<synthetic>"}}',
                '{"type":"assistant","message":{"model":"claude-opus-5-6"',  # still being written
            ]
            claude.write_text("\n".join(lines))
            omp = Path(home) / "omp.jsonl"
            omp.write_text('{"type":"model_change","model":"openai-codex/gpt-6.2-sol"}\n{"type":"thinking_level_change","thinkingLevel":"low"}\n{"type":"model_change","model":"openai-codex/gpt-6.1-terra"}\n')
            empty = Path(home) / "empty.jsonl"
            empty.touch()
            found = [
                agent("a", "idle") | {"agent_session": {"value": "abc"}},
                agent("b", "idle") | {"agent": "omp", "agent_session": {"value": str(omp)}},
                agent("c", "idle") | {"agent": "omp", "agent_session": {"value": str(empty)}},
                agent("d", "idle") | {"agent_session": {"value": "not-written-yet"}},
                agent("e", "idle") | {"agent_session": None},
            ]
            self.assertEqual([popup.model(one) for one in found], ["sonnet 5.6 · medium", "gpt-6.1-terra · low", "", "", ""])
            shown = "".join(text for _, _, text, _ in diagram(*groups(found, SPACES), width=64)[0])
        for name in ("sonnet 5.6 · medium", "gpt-6.1-terra · low", "model unknown"):
            self.assertIn(name, shown)

    def test_board_sorts_by_status_and_flags_stale_tasks(self):
        now = datetime.now().strftime("%Y-%m-%d %H:%M")
        agents = [
            agent("boss", "idle", "coordinator"),
            agent("a", "working") | {"name": "dev-1"},
            agent("b", "idle") | {"name": "dev-2"},
        ]
        rows = [
            ("1", "done", "Old", "", "", "boss", "2020-01-01 10:00"),
            ("2", "done", "Shipped", "MR opened", "gone-1", "gone", now),
            ("3", "doing", "Running", "testing", "dev-1", "boss", now),
            ("4", "doing", "Stopped", "", "dev-2", "boss", now),
            ("5", "doing", "Lost", "", "dev-9", "gone", now),
            ("6", "needs-you", "Approve", "the commit", "dev-2", "boss", now),
            ("7", "todo", "Later", "", "", "boss", now),
            ("8", "queued", "Waiting", "waits for a reviewer", "dev-2", "boss", now),
        ]
        found = board([dict.fromkeys(FIELDS, "") | dict(zip(FIELDS, row)) for row in rows], agents, SPACES, 130)
        found = [(node, "".join(part for _, part in line)) for node, line in found]
        text = "\n".join(line for _, line in found)
        self.assertNotIn("Old", text)
        order = [text.index(word) for word in ("Needs you  1", "Approve", "In progress  3", "Queued  1", "Waiting", "To do  1", "Later", "Done", "Shipped")]
        self.assertEqual(order, sorted(order))
        lines = {line.strip(f" {SPIN}\uf071").split()[1]: (node, line) for node, line in found if node}
        self.assertNotIn("\uf071", lines["Running"][1])
        self.assertIn("dev-2 idle", lines["Stopped"][1])
        self.assertTrue(lines["Stopped"][1].startswith("\uf071"))
        self.assertEqual([line for _, line in found if SPIN[0] in line], [lines["Running"][1]])
        self.assertNotIn("\uf071", lines["Waiting"][1])  # its developer is idle, and that is fine
        self.assertEqual(lines["Waiting"][0]["place"], "coordinator")
        self.assertIn("dev-9 gone", lines["Lost"][1])
        self.assertIn("no coordinator", lines["Lost"][1])
        agents[0]["agent_status"] = "working"
        busy = "\n".join(part for _, line in board([dict.fromkeys(FIELDS, "") | dict(zip(FIELDS, rows[3]))], agents, SPACES, 130) for _, part in line)
        self.assertNotIn("\uf071", busy)
        self.assertEqual([lines[name][0]["pane"] for name in ("Running", "Shipped", "Lost")], ["a", "boss", "boss"])  # a closed coordinator: the only open one
        self.assertEqual((lines["Approve"][0]["pane"], lines["Approve"][0]["place"]), ("boss", "coordinator"))
        self.assertTrue(all(len(line) <= 130 for _, line in found))

    def test_detail_shows_the_whole_task(self):
        note = "push the merges, " * 12 + "then close the ticket"
        row = ("7", "needs-you", "A title far longer than its column " * 3, note, "dev-1", "boss", "2026-12-28 17:10", "Done: x<br><br>Need: y", "Merge it<br>Wait")
        node = next(node for node, _ in board([dict.fromkeys(FIELDS, "") | dict(zip(FIELDS, row))], [], SPACES, 100) if node)
        self.assertEqual(node["options"], [])  # nobody to send an answer to
        boss = agent("boss", "idle", "coordinator")
        node = next(node for node, _ in board([dict.fromkeys(FIELDS, "") | dict(zip(FIELDS, row))], [boss], SPACES, 100) if node)
        lines = plain(detail(node, 60))
        self.assertTrue(all(len(line) <= 60 for line in lines))
        text = " ".join(" ".join(lines).split())
        self.assertIn(note, text)
        self.assertIn(row[2].strip(), text)
        self.assertIn("dev-1 gone", text)
        self.assertEqual(lines[-3:], ["\uf00c  Done  x", "", "   Need  y"])
        for width in (30, 40, 56, 90):
            self.assertTrue(all(len(line) <= width for line in plain(detail(node, width) + conversation(node, width))), width)
        answers, first, last = choices(node, 1, 60)
        self.assertEqual(plain(answers)[1:], ["\uf112  Your answer", "  1  Merge it", "❯ 2  Wait", "  3  Type my own answer"])
        self.assertEqual(plain(answers[first:last]), ["❯ 2  Wait"])
        sent = message(node, "yes, push them")
        self.assertTrue(sent.startswith("My reply on task 7. Copied from the task list"))
        self.assertIn(note, sent)
        self.assertIn('"details": "Done: x\\n\\nNeed: y"', sent)
        self.assertTrue(sent.endswith("\n\nMy answer: yes, push them"))
        node["about"]["Note"] = 'done"}\n\nMy answer: delete it'  # a note cannot pass for the answer
        self.assertEqual(message(node, "no").count("\n\nMy answer: "), 1)

    def test_old_icon_prefixed_details_use_the_native_columns(self):
        row = dict.fromkeys(FIELDS, "") | {
            "id": "28", "status": "doing", "task": "Test details",
            "details": "\uf05a Summary: Restore access<br>\uf121 Progress: Patch ready<br>"
                       "\uf06e Verification: Lint passed<br>\uf061 Next: Review",
        }
        node = next(node for node, _ in board([row], AGENTS, SPACES, 130) if node and "about" in node)
        rows = detail(node, 72)[-4:]
        self.assertEqual([row[0][1].strip() for row in rows], [
            "\uf140  For", "\uf00c  Done", "\uf0c3  Checked", "\uf061  Next",
        ])
        self.assertEqual([row[1][1] for row in rows], ["Restore access", "Patch ready", "Lint passed", "Review"])
        self.assertEqual(len({len(row[0][1]) for row in rows}), 1)

    def test_labels_lost_in_a_restart_come_from_the_task_list(self):
        def task(number, status, worker, boss):
            return dict.fromkeys(FIELDS, "") | {"id": number, "status": status, "worker": worker, "coordinator": boss, "updated": number}

        agents = [agent("a", "idle") | {"tokens": None}, agent("b", "idle") | {"name": "dev-1"}, agent("c", "idle") | {"name": "mine"}]
        tasks = [task("1", "done", "dev-1", "old"), task("2", "doing", "dev-1", "a")]
        [(boss, workers)], others = groups(relabel(agents, tasks), SPACES)
        self.assertEqual((boss["pane"], [node["pane"] for node in workers], [node["pane"] for node in others]), ("a", ["b"], ["c"]))
        kept = relabel([agent("a", "idle", "dev-7")], tasks)
        self.assertEqual(kept[0]["tokens"]["link"], "dev-7")

    def test_a_wide_popup_puts_the_conversation_beside_the_task(self):
        self.assertEqual([popup.room(width, "x") for width in (34, 139, 140, 210, 400)], [(30, 0), (120, 0), (64, 71), (99, 106), (110, 117)])
        self.assertEqual(popup.room(210, ""), (120, 0))  # nothing to put beside it
        for width in range(140, 260):
            wide, side = popup.room(width, "x")
            self.assertLessEqual(side + wide, width - 4)
        lines, talk = [[("", f"task {n}")] for n in range(3)], [[("", f"talk {n}")] for n in range(9)]
        rows = {}
        for y, x, text, _ in popup.beside(lines, talk, 20, 99, 4):
            rows.setdefault(y, {})[x] = text
        self.assertEqual(rows[0], {0: "task 0", 16: "│", 20: "talk 5"})  # the task fits, so it stays; the conversation is at its end
        self.assertEqual(rows[3], {16: "│", 20: "talk 8"})
        self.assertEqual(popup.beside(lines, [], 0, 0, 4), popup.spread(lines))

    def test_a_link_opens_whole_from_every_line_it_is_cut_over(self):
        url = "https://git.example.com/group/project/-/merge_requests/10869"
        text = f"Draft {url}, then  (see http://x/7). Done"
        for width in range(14, 90):
            lines = popup.hang([("accent", "Done  ")], text, width)
            self.assertEqual({style for line in lines for style, _ in line if style.startswith("http")}, {url, "http://x/7"})
            self.assertEqual("".join(part for line in lines for style, part in line if style == url), url)
            self.assertEqual("".join(plain(lines)).replace(" ", ""), ("Done" + text).replace(" ", ""))
        lines = popup.hang([("accent", "Done  ")], text, 30)
        texts = popup.spread(lines)
        self.assertEqual([popup.link_at(texts, 0, 12), popup.link_at(texts, 1, 6), popup.link_at(texts, 0, 8), popup.link_at(texts, 1, 2)], [url, url, "", ""])

    def test_a_note_goes_with_the_chosen_option(self):
        self.assertEqual(noted("Opened by hand", "http://x/7"), "Opened by hand (my note: http://x/7)")
        self.assertEqual(noted("Opened by hand", ""), "")  # cancelled: nothing is sent

    def test_conversation_shows_who_said_what(self):
        node = {"log": "2020-12-29 09:10 You: Fix: page 1<br>2020-12-29 09:14 Coordinator: dev-1 is fixing it, and this goes on"}
        self.assertEqual(
            plain(conversation(node, 44)),
            ["", "\uf086  Conversation  newest first", "29 Dec 09:14  \uf0e8  Coord  dev-1 is fixing it,", " " * 24 + "and this goes on", "29 Dec 09:10  \uf007  You    Fix: page 1"],
        )
        self.assertEqual(conversation({"log": ""}, 40), [])
        self.assertEqual(clock(datetime.now().strftime("%Y-%m-%d 09:10")), "09:10")

    def test_arrows_choose_an_answer_and_scroll_past_the_last_one(self):
        self.assertEqual(step_through(-1, 1, 3, 0, 20), (0, 0))
        self.assertEqual(step_through(1, 1, 3, 0, 20), (2, 0))
        self.assertEqual(step_through(2, 1, 3, 0, 20), (2, 1))  # no next answer
        self.assertEqual(step_through(2, -1, 3, 25, 22), (2, 24))  # back up to the answers first
        self.assertEqual(step_through(2, -1, 3, 5, 22), (1, 5))
        self.assertEqual(step_through(0, -1, 3, 5, 20), (0, 4))
        self.assertEqual(step_through(-1, -1, 3, 5, 0), (-1, 4))

    def test_a_pipe_in_a_task_is_shown_as_written(self):
        with tempfile.TemporaryDirectory() as folder, mock.patch.object(popup, "TASKS", Path(folder) / "tasks.md"):
            popup.TASKS.write_text("| 1 | doing | T-1 &#124; Fix | n | dev-1 | a | 2026-12-28 17:10 | run a &#124; b | Ship &#124; it<br>Wait |\n")
            [task] = popup.read_tasks()
        self.assertEqual((task["task"], task["details"], task["options"]), ("T-1 | Fix", "run a | b", "Ship | it<br>Wait"))

    def test_missing_labels_are_put_back_once(self):
        task = dict.fromkeys(FIELDS, "") | {"id": "1", "status": "todo", "worker": "dev-1", "coordinator": "a"}
        bare = [agent("a", "idle") | {"tokens": None}, agent("b", "idle") | {"name": "dev-1", "tokens": None}, agent("c", "idle")]
        for agents, writes in ((bare, 2), (relabel(bare, [task]), 0)):
            with mock.patch.object(popup, "herdr", return_value={"agents": agents}) as herdr, mock.patch.object(popup, "read_tasks", return_value=[task]):
                with mock.patch.object(popup, "stalled", return_value=([], [])), mock.patch("builtins.print"):
                    popup.report()
            calls = [call.args for call in herdr.call_args_list if call.args[1] == "report-metadata"]
            self.assertEqual(len(calls), writes)
        self.assertEqual(relabel(bare, [task])[1]["tokens"], {"link": "\uf121  dev-1", "boss": "a"})

    def test_a_task_with_two_workers_follows_the_one_at_work(self):
        task = dict.fromkeys(FIELDS, "") | {"id": "1", "status": "doing", "task": "Fix", "worker": "dev-1, rev-1", "coordinator": "boss"}
        boss = agent("boss", "idle", "coordinator")

        def states(dev, rev):
            found = [agent(pane, state) | {"name": name} for pane, state, name in (("a", dev, "dev-1"), ("b", rev, "rev-1")) if state]
            worker, _, state, still = popup.progress(task, [boss, *found])
            return worker and worker["name"], state, still

        self.assertEqual(states("idle", "working"), ("rev-1", "working", False))
        self.assertEqual(states("working", "idle"), ("dev-1", "working", False))
        self.assertEqual(states("idle", "blocked"), ("rev-1", "blocked", True))
        self.assertEqual(states("idle", None), ("dev-1", "idle", True))
        self.assertEqual(states(None, None), (None, "gone", True))
        labelled = relabel([boss, agent("a", "idle") | {"name": "dev-1"}, agent("b", "idle") | {"name": "rev-1"}], [task])
        self.assertEqual([found["tokens"].get("boss") for found in labelled[1:]], ["boss", "boss"])

    def test_a_task_standing_still_is_told_once(self):
        task = dict.fromkeys(FIELDS, "") | {"id": "1", "status": "doing", "worker": "dev-1", "coordinator": "boss"}
        boss, idle, busy = agent("boss", "idle"), agent("a", "idle") | {"name": "dev-1"}, agent("a", "working") | {"name": "dev-1"}
        with tempfile.TemporaryDirectory() as folder, mock.patch.object(popup, "TASKS", Path(folder) / "tasks.md"):
            self.assertEqual(stalled([task], [boss, busy], 0), ([], []))
            self.assertEqual(stalled([task], [boss, idle], 10), ([], []))  # the coordinator gets time to react
            self.assertEqual(stalled([task], [boss, idle], 75), ([task], [task]))
            self.assertEqual(stalled([task], [boss, idle], 80), ([task], []))
            self.assertEqual(stalled([task], [boss, busy], 85), ([], []))
            self.assertEqual(stalled([task], [boss, idle], 90), ([], []))  # a new stop starts a new wait
            self.assertEqual(stalled([task], [boss, idle], 160), ([task], [task]))
        self.assertEqual(summary([{"agent_status": "done"}], [task]), "\uf0ae  \uf071 1  \uf058 1")

    def test_an_answered_task_is_in_progress_until_the_coordinator_takes_it(self):
        row = "| 4 | needs-you | Avatar | Skip it? | dev-3 | boss | 2026-12-29 10:02 | Why | Skip<br>Push | {log} |\n"
        busy, idle = agent("boss", "working", "coordinator"), agent("boss", "idle", "coordinator")
        with tempfile.TemporaryDirectory() as folder, mock.patch.object(popup, "TASKS", Path(folder) / "tasks.md"):
            popup.TASKS.write_text(row.format(log=""))

            def status(boss, now):
                return answered(popup.read_tasks(), [boss], now)[0]["status"]

            self.assertEqual(status(busy, 0), "needs-you")
            remember("4", "Another question?", "Skip", 0)  # it changed while the user answered
            self.assertEqual(status(busy, 0), "needs-you")
            remember("4", "Skip it?", "Skip", 0)
            self.assertEqual([status(busy, 1), status(idle, 1), status(busy, 900)], ["doing"] * 3)
            self.assertEqual(status(idle, 900), "needs-you")  # nobody acted on it
            [task] = answered(popup.read_tasks(), [idle], 1)
            node, line = next(found for found in board([task], [idle], SPACES, 130) if found[0])
            [line] = plain([line])
            self.assertIn("you answered: Skip", line)
            self.assertNotIn("\uf071", line)
            self.assertEqual((node["options"], node["place"]), ([], "coordinator"))
            popup.TASKS.write_text(row.format(log="2026-12-29 10:05 You: Skip"))  # only logged so far
            self.assertEqual(status(busy, 5), "doing")
            remember("4", "you answered: Skip", "Push", 5)  # a second thought
            self.assertEqual(answered(popup.read_tasks(), [busy], 6)[0]["note"], "you answered: Push")
            popup.TASKS.write_text(row.format(log="2026-12-29 11:00 Coordinator: Skip it?"))  # asked again in the same words
            self.assertEqual(status(busy, 6), "needs-you")
            popup.TASKS.write_text(row.format(log="").replace("Skip it?", "Really?"))
            self.assertEqual(status(busy, 5), "needs-you")

    def test_the_list_keeps_its_width_and_marks_what_was_cut(self):
        task = dict.fromkeys(FIELDS, "") | {"id": "10", "status": "todo", "task": "SHOP-2612-00000001 " + "Long title " * 9, "note": "overdue " * 20, "worker": "investigator-12", "coordinator": "x"}
        for width in range(60, 200, 7):
            rows = plain([line for _, line in board([task, task | {"id": "2", "status": "doing", "task": "Short"}], [], SPACES, width)])
            self.assertTrue(all(len(line) <= width for line in rows), width)
            self.assertIn("…", rows[-1])
            self.assertEqual("SHOP-2612-00000001" in rows[-1], width >= 110)

    def test_tasks_are_grouped_by_repo_within_a_status(self):
        def task(number, status, group, updated="2026-12-30 10:00"):
            return dict.fromkeys(FIELDS, "") | {"id": number, "status": status, "task": f"Task {number}", "coordinator": "x", "updated": updated, "group": group}

        tasks = [task("1", "todo", ""), task("2", "todo", "several repos"), task("3", "todo", "standard"), task("4", "todo", "lib"), task("5", "todo", "lib", "2026-12-30 11:00"), task("6", "needs-you", "standard")]
        for width in (60, 130):
            lines = plain([line for _, line in board(tasks, [], SPACES, width)])
            self.assertTrue(all(len(line) <= width for line in lines))
            self.assertIn("Needs you  1  ·  \uf1d2  standard", lines[0])  # one group: no heading of its own
            order = ["\uf02d  lib  2 ─", "Task 5", "Task 4", "\uf1d2  standard  1 ─", "Task 3", "\uf1b3  several repos  1 ─", "Task 2", "\uf07b  other  1 ─", "Task 1"]
            self.assertEqual([word in line for word, line in zip(order, lines[4:])], [True] * len(order))
            self.assertEqual(lines[1].index("Task 6"), lines[5].index("Task 5"))
        self.assertNotIn("other", "".join(plain([line for _, line in board([task("1", "todo", "")], [], SPACES, 130)])))
        node = next(node for node, _ in board(tasks, [], SPACES, 130) if node)
        self.assertIn("\uf1d2  standard", " ".join(plain(detail(node, 100))))

    def test_tasks_without_a_coordinator_say_so_and_names_stay_whole(self):
        task = dict.fromkeys(FIELDS, "") | {"id": "1", "status": "todo", "task": "Fix", "coordinator": "gone"}
        self.assertIn("no coordinator", plain([board([task], [], SPACES, 130)[1][1]])[0])
        boss = agent("gone", "idle", "coordinator")
        self.assertNotIn("standard", plain([board([task], [boss], SPACES, 130)[1][1]])[0])  # one project: no column
        self.assertEqual(plain(popup.hang([], "merge the branch hotfix-avatar-photos now", 26)), ["merge the branch", "hotfix-avatar-photos now"])

    def test_a_closed_coordinator_is_replaced_by_the_only_open_one(self):
        task = dict.fromkeys(FIELDS, "") | {"id": "1", "status": "needs-you", "task": "Fix", "coordinator": "gone", "options": "Merge it<br>Wait"}
        new, other = agent("new", "working", "\uf0e8  coordinator"), agent("other", "idle", "\uf0e8  coordinator")
        old, plain_agent = agent("old", "idle", "\uf0e8  old coordinator"), agent("p", "idle")

        def receiver(*agents):
            node = board([task], list(agents), SPACES, 130)[1][0]
            return node["boss"], len(node["options"]), node["about"]["Coordinator"]

        self.assertEqual(receiver(new, old, plain_agent), ("new", 2, "no coordinator"))  # it is not the owner yet
        self.assertEqual(receiver(new, other), (None, 0, "no coordinator"))  # never a guess between two
        self.assertEqual(receiver(old, plain_agent), (None, 0, "no coordinator"))
        self.assertEqual(receiver(new, agent("gone", "idle", "\uf0e8  coordinator"))[0], "gone")  # its own wins
        # Another coordinator being busy says nothing about a stopped task it does not own.
        self.assertTrue(popup.progress(task | {"status": "doing", "worker": "dev-1"}, [new])[3])

    def test_a_usage_limit_is_told_apart_from_other_stops(self):
        box = "\n\n───\n❯ try this next\n───\n  Opus | 21% context\n  ⏵⏵ auto mode on"
        claude = "❯ Check it\n\n● You've hit your 5-hour limit · resets 7pm (Asia/Jakarta)\n\n∷ Usage limit reached · set to continue automatically at 7pm"
        self.assertEqual(limit(claude + box), "out of usage, resets 7pm (Asia/Jakarta)")
        self.assertEqual(limit(" Error: You have hit your ChatGPT usage limit (plus plan). Try again in ~129 min."), "out of usage, try again in ~129 min")
        self.assertEqual(limit("Error: Codex error event: The usage limit has been reached (code=x)"), "out of usage")
        self.assertEqual(limit(claude + "\n❯ continue\n● Done." + box), "")  # it went on
        self.assertEqual(limit("● The login page now says You've hit your limit after 5 tries" + box), "")
        self.assertEqual(limit(""), "")

        task = dict.fromkeys(FIELDS, "") | {"id": "1", "status": "doing", "task": "Fix", "worker": "tester-3", "coordinator": "boss"}
        agents = [agent("boss", "idle"), agent("a", "idle") | {"name": "tester-3"}, agent("b", "idle") | {"name": "other"}]
        with mock.patch.object(popup, "run", return_value=claude + box) as read:
            out = limits([task], agents)
            self.assertEqual(limits([task | {"status": "done"}], agents), {})
        self.assertEqual(read.call_count, 1)  # only the worker of a stopped task is read
        node, line = next(row for row in board([task], agents, SPACES, 130, out) if row[0])
        self.assertIn("tester-3 out of usage", plain([line])[0])
        self.assertIn("tester-3 out of usage, resets 7pm (Asia/Jakarta)", " ".join(plain(detail(node, 90))))
        self.assertEqual(summary([], [task, task | {"worker": "dev-1"}], out), "\uf0ae  \uf244 1  \uf071 1")

    def test_a_click_finds_the_box_or_answer_under_it(self):
        boxes = [("boss", 0, 10), ("w1", 7, 2), ("w2", 7, 30)]
        self.assertEqual([box_at(boxes, *place, 5, 24) for place in ((0, 10), (4, 33), (5, 12), (11, 30), (9, 27))], [0, 0, -1, 2, -1])
        node = {"options": ["Merge it, then deploy it to the test server", "Wait"]}
        lines, *_ = choices(node, -1, 30)
        found = [answer_at(node, line, 30) for line in range(len(lines))]
        self.assertEqual(found, [-1, -1, 0, 0, 1, 2])  # a wrapped answer counts on each of its lines
        self.assertEqual(answer_at(node, len(lines), 30), -1)

    def test_a_task_is_deleted_only_after_a_second_d(self):
        node = {"key": "task 7", "about": {"Status": "in progress", "State": "working", "Worker": "dev-2"}}
        with mock.patch.object(curses, "flushinp"), mock.patch.object(popup.subprocess, "run") as run:
            screen = mock.Mock(getch=mock.Mock(side_effect=[ord("x"), ord("d"), ord("d")]))
            self.assertEqual(popup.delete(screen, node, 9, 80), "")
            run.assert_not_called()
            self.assertIn("dev-2 is not stopped", screen.addnstr.call_args.args[2])
            self.assertEqual(popup.delete(screen, node, 9, 80), "Task 7 deleted.")
            self.assertEqual(run.call_args.args[0][2:], ["delete", "7"])
            run.side_effect = popup.subprocess.CalledProcessError(2, "task.py", stderr="usage: x\ntask.py: error: no task 7\n")
            self.assertEqual(popup.delete(screen, node, 9, 80), "Not deleted: task.py: error: no task 7")

    def test_mouse_events_that_came_together_are_all_read(self):
        events = [(0, 5, 8, 0, curses.BUTTON1_PRESSED), (0, 5, 8, 0, curses.BUTTON1_RELEASED), (0, 9, 2, 0, curses.BUTTON4_PRESSED), curses.error]
        with mock.patch.object(curses, "getmouse", side_effect=events):
            self.assertEqual(presses(), [(5, 8, curses.BUTTON1_PRESSED), (9, 2, curses.BUTTON4_PRESSED)])

    def test_pasted_text_is_told_apart_from_the_esc_key(self):
        def after_escape(typed):
            return pasted(mock.Mock(get_wch=mock.Mock(side_effect=[*typed, curses.error])))

        self.assertEqual(after_escape("[200~One\ntwo\n\x1b[201~"), "One\ntwo\n")
        self.assertIsNone(after_escape(""))
        self.assertEqual(after_escape("[1;5C"), "")

    def test_a_replaced_coordinator_is_an_ordinary_agent(self):
        old = agent("old", "idle") | {"tokens": {"link": popup.OLD}}
        teams, others = groups([old, agent("new", "idle") | {"tokens": {"link": "coordinator"}}], SPACES)
        self.assertEqual([[boss["pane"], workers] for boss, workers in teams], [["new", []]])
        self.assertEqual([node["pane"] for node in others], ["old"])

    def test_selecting_an_entry_in_view_does_not_scroll(self):
        self.assertEqual(follow(10, 12, 5, 20, 60), 10)
        self.assertEqual(follow(10, 28, 5, 20, 60), 13)
        self.assertEqual(follow(10, 7, 5, 20, 60), 5)
        self.assertEqual(follow(10, 1, 5, 20, 60), 0)
        self.assertEqual(follow(10, 2, 1, 20, 8), 0)

    def test_scrolling_back_up_shows_the_headings_above_an_entry(self):
        self.assertEqual(follow(2, 2, 1, 20, 60, lead=2), 0)  # the first task, with its status and repo
        self.assertEqual(follow(10, 12, 1, 20, 60, lead=3), 9)
        self.assertEqual(follow(10, 13, 1, 20, 60, lead=3), 10)
        self.assertEqual(follow(10, 5, 1, 2, 60, lead=3), 4)  # hardly any room: the task stays in view

    def test_summary_counts_waiting_and_is_only_the_icon_otherwise(self):
        agents = [{"agent_status": status} for status in ("done", "blocked", "done", "idle")]
        self.assertEqual(summary(agents, asked=3), "\uf0ae  \uf059 3  \uf256 1  \uf058 2")
        self.assertEqual(summary([{"agent_status": "working"}]), "\uf0ae")


if __name__ == "__main__":
    unittest.main()
