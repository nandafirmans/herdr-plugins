"""Popup showing each coordinator, its workers and every other agent by workspace."""

import curses
import json
import os
import subprocess
import sys
from itertools import groupby

WAITING = ("blocked", "done")  # also the display order
MARKS = {"blocked": "●", "done": "✓", "working": "…"}
COLORS = {"blocked": curses.COLOR_RED, "done": curses.COLOR_GREEN, "working": curses.COLOR_YELLOW}
HEAVY = str.maketrans("┌┐└┘─│┬", "┏┓┗┛━┃┳")
BOX, GAP, GUTTER = 30, 2, 2
UP, DOWN, LEFT, RIGHT = 1, 2, 4, 8
LINES = dict(zip(range(1, 16), "╵╷│╴┘┐┤╶└┌├─┴┬┼"))


def herdr(*args):
    command = [os.environ.get("HERDR_BIN_PATH", "herdr"), *args]
    result = subprocess.run(command, check=True, capture_output=True, text=True, timeout=10)
    return json.loads(result.stdout)["result"] if result.stdout.strip() else {}


def groups(agents, workspaces):
    """Return ((coordinator, its workers) pairs, other agents by workspace, waiting ones first)."""
    labels = {space["workspace_id"]: space["label"] for space in workspaces}
    nodes = [
        {
            "pane": agent["pane_id"],
            "status": agent["agent_status"],
            "workspace": agent["workspace_id"],
            "space": labels.get(agent["workspace_id"], "?"),
            "title": agent.get("terminal_title_stripped") or agent.get("name") or agent["agent"],
            "link": agent.get("tokens", {}).get("link", ""),
            "boss": agent.get("tokens", {}).get("boss", ""),
        }
        for agent in agents
    ]
    teams = [(node, []) for node in nodes if node["link"].endswith("coordinator")]
    others = []
    for node in nodes:
        if node["link"].endswith("coordinator"):
            continue
        # A worker names its coordinator's pane; without a live one, it goes to the only coordinator or its workspace's.
        owner = next((team for team in teams if team[0]["pane"] == node["boss"]), None)
        near = [team for team in teams if team[0]["workspace"] == node["workspace"]] if len(teams) > 1 else teams
        owner = owner or (near[0] if near else None)
        (owner[1] if node["link"] and owner else others).append(node)
    others.sort(key=lambda node: (node["space"], WAITING.index(node["status"]) if node["status"] in WAITING else len(WAITING)))
    return teams, others


def tree(teams, others):
    """Return (node or None, text) rows for the list view."""

    def row(prefix, node):
        return node, f"{prefix}{node['space']:<12} {node['status']:<8} {node['link']:<16} {node['title']}"

    rows = []
    for boss, workers in teams:
        rows.append(row("★ ", boss))
        rows += [row("  └ " if node is workers[-1] else "  ├ ", node) for node in workers]
    for space, nodes in groupby(others, key=lambda node: node["space"]):
        rows.append((None, space))
        rows += [row("  ", node) for node in nodes]
    return rows


def diagram(teams, others, width):
    """Return (texts as (y, x, text), boxes as (node, y, x)) for the box view."""
    columns = max((width - GUTTER + GAP) // (BOX + GAP), 1)
    texts, boxes, cells = [], [], {}

    def connect(y, x, bit):
        cells[y, x] = cells.get((y, x), 0) | bit

    def across(y, first, last):
        for x in range(first, last):
            connect(y, x, RIGHT)
            connect(y, x + 1, LEFT)

    def down(x, first, last):
        for y in range(first, last):
            connect(y, x, DOWN)
            connect(y + 1, x, UP)

    def box(node, y, x):
        boxes.append((node, y, x))
        role = f" {node['link'][:BOX - 6]} " if node["link"] else ""
        status = f"{MARKS.get(node['status'], '○')} {node['status']}"
        inner = BOX - 4
        texts.append((y, x, f"┌─{role:─<{BOX - 3}}┐"))
        texts.append((y + 1, x, f"│ {node['title'][:inner]:<{inner}} │"))
        texts.append((y + 2, x, f"│ {f'{status} · ' + node['space']:<{inner}.{inner}} │"))
        texts.append((y + 3, x, f"└{'─' * (BOX - 2)}┘"))

    def grid(nodes, y, height):
        return [(node, y + i // columns * height, GUTTER + i % columns * (BOX + GAP)) for i, node in enumerate(nodes)]

    bottom = 0
    stems = set()  # where the line out of a coordinator's box starts, on its bottom border
    for boss, workers in teams:
        start = bottom + 1 if bottom else 0
        used = min(len(workers), columns) or 1
        boss_x = GUTTER + (used * (BOX + GAP) - GAP - BOX) // 2
        box(boss, start, boss_x)
        bottom = start + 4
        middle = boss_x + BOX // 2
        placed = grid(workers, start + 6, 6)  # two connector lines above each row of workers
        rows = sorted({y for _, y, _ in placed})
        for y in rows:
            bar = y - 2
            drops = [x + BOX // 2 for _, row, x in placed if row == y]
            ends = drops + ([middle] if y == rows[0] else [0]) + ([0] if len(rows) > 1 else [])
            across(bar, min(ends), max(ends))
            for x in drops:
                down(x, bar, y - 1)
                connect(y - 1, x, DOWN)  # reach the box below
        if rows:
            stems.add((start + 3, middle))
            down(middle, start + 3, rows[0] - 2)
            down(0, rows[0] - 2, rows[-1] - 2)
            for node, y, x in placed:
                box(node, y, x)
            bottom = rows[-1] + 4
    for space, nodes in groupby(others, key=lambda node: node["space"]):
        bottom += 1 if bottom else 0
        texts.append((bottom, GUTTER, space))
        for node, y, x in grid(list(nodes), bottom + 1, 4):
            box(node, y, x)
            bottom = y + 4
    texts += [(y, x, "┬" if (y, x) in stems else LINES[bits]) for (y, x), bits in cells.items()]
    return texts, boxes


def move(boxes, index, key):
    """Return the index of the box an arrow key moves to."""
    if key in (ord("h"), curses.KEY_LEFT):
        return max(index - 1, 0)
    if key in (ord("l"), curses.KEY_RIGHT):
        return min(index + 1, len(boxes) - 1)
    step = 1 if key in (ord("j"), curses.KEY_DOWN) else -1
    _, y, x = boxes[index]
    rows = sorted({row for _, row, _ in boxes})
    target = rows.index(y) + step
    if not 0 <= target < len(rows):
        return index
    candidates = [i for i, (_, row, _) in enumerate(boxes) if row == rows[target]]
    return min(candidates, key=lambda i: abs(boxes[i][2] - x))


def summary(agents):
    """Return the tab bar text, or "" so Herdr hides the widget."""
    statuses = [agent["agent_status"] for agent in agents]
    return " · ".join(f"{statuses.count(status)} {status}" for status in WAITING if status in statuses)


def main(screen):
    curses.curs_set(0)
    curses.use_default_colors()
    curses.set_escdelay(25)
    colors = {}
    for pair, (status, color) in enumerate(COLORS.items(), 1):
        curses.init_pair(pair, color, -1)
        colors[status] = curses.color_pair(pair)
    screen.timeout(2000)  # reload every 2s while no key is pressed
    selected, as_diagram = None, True
    while True:
        height, width = screen.getmaxyx()
        try:
            agents = herdr("agent", "list")["agents"]
            found = groups(agents, herdr("workspace", "list")["workspaces"])
            footer = f"tab: {'tree' if as_diagram else 'diagram'} · arrows: move · enter: jump · q: close"
        except (OSError, subprocess.SubprocessError, ValueError, KeyError) as error:
            found, footer = ([], []), f"herdr failed: {error}"

        if as_diagram:
            texts, boxes = diagram(*found, width - 1)
        else:
            rows = tree(*found)
            texts = [(y, 0, line) for y, (_, line) in enumerate(rows)]
            boxes = [(node, y, 0) for y, (node, _) in enumerate(rows) if node]
        panes = [node["pane"] for node, _, _ in boxes]
        index = panes.index(selected) if selected in panes else 0

        visible = max(height - 1, 1)
        span = 4 if as_diagram else 1  # lines per entry
        top = max(boxes[index][1] + span - visible, 0) if boxes else 0
        # Center the content; once it is taller than the popup, scroll instead.
        wide = max((x + len(text) for _, x, text in texts), default=0)
        tall = max((y + 1 for y, _, _ in texts), default=0)
        left, above = max((width - wide) // 2, 0), max((visible - tall) // 2, 0)

        screen.erase()
        for y, x, text in texts:
            if not (top <= y < top + visible and x + left < width - 1):
                continue
            attr = 0
            for number, (node, by, bx) in enumerate(boxes):
                inside = by <= y < by + span and (not as_diagram or bx <= x < bx + BOX)
                if inside:
                    attr = colors.get(node["status"], 0)
                    if number == index:
                        text = text.translate(HEAVY)
                        attr |= curses.A_BOLD if as_diagram else curses.A_REVERSE
            screen.addnstr(y - top + above, x + left, text, width - 1 - x - left, attr)
        if not boxes:
            screen.addnstr(0, 0, "Nothing waiting on you", width - 1)
        screen.addnstr(height - 1, 0, footer, width - 1, curses.A_DIM)

        key = screen.getch()
        if key in (ord("q"), 27):
            return
        if key in (ord("\t"), ord("v")):
            as_diagram = not as_diagram
        if not panes:
            continue
        if key in (ord("h"), ord("j"), ord("k"), ord("l"), curses.KEY_LEFT, curses.KEY_DOWN, curses.KEY_UP, curses.KEY_RIGHT):
            index = move(boxes, index, key)
        selected = panes[index]
        if key in (ord("\n"), curses.KEY_ENTER):
            try:
                herdr("agent", "focus", selected)
                return
            except (OSError, subprocess.SubprocessError, ValueError, KeyError):
                selected = None  # the agent is gone; the next reload drops it


if __name__ == "__main__":
    if sys.argv[1:] == ["--summary"]:
        print(summary(herdr("agent", "list")["agents"]))
    else:
        curses.wrapper(main)
