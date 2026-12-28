"""Popup listing the Herdr agents that are waiting on you."""

import curses
import json
import os
import subprocess
import sys

WAITING = ("blocked", "done")  # also the display order


def herdr(*args):
    command = [os.environ.get("HERDR_BIN_PATH", "herdr"), *args]
    result = subprocess.run(command, check=True, capture_output=True, text=True, timeout=10)
    return json.loads(result.stdout)["result"] if result.stdout.strip() else {}


def tasks(agents, workspaces):
    """Return (pane_id, line) for each waiting agent, blocked ones first."""
    labels = {space["workspace_id"]: space["label"] for space in workspaces}
    waiting = [agent for agent in agents if agent["agent_status"] in WAITING]
    waiting.sort(key=lambda agent: WAITING.index(agent["agent_status"]))
    return [
        (
            agent["pane_id"],
            f"{agent['agent_status']:<8} {labels.get(agent['workspace_id'], '?'):<12} "
            f"{agent.get('terminal_title_stripped') or agent.get('name') or agent['agent']}",
        )
        for agent in waiting
    ]


def summary(agents):
    """Return the tab bar text, or "" so Herdr hides the widget."""
    statuses = [agent["agent_status"] for agent in agents]
    return " · ".join(f"{statuses.count(status)} {status}" for status in WAITING if status in statuses)


def main(screen):
    curses.curs_set(0)
    curses.use_default_colors()
    curses.set_escdelay(25)
    screen.timeout(2000)  # reload every 2s while no key is pressed
    selected = None
    while True:
        try:
            agents = herdr("agent", "list")["agents"]
            rows = tasks(agents, herdr("workspace", "list")["workspaces"])
            working = sum(agent["agent_status"] == "working" for agent in agents)
            footer = f"{working} working · enter: jump · q: close"
        except (OSError, subprocess.SubprocessError, ValueError, KeyError) as error:
            rows, footer = [], f"herdr failed: {error}"

        panes = [pane for pane, _ in rows]
        index = panes.index(selected) if selected in panes else 0
        height, width = screen.getmaxyx()
        visible = max(height - 2, 1)
        top = max(index - visible + 1, 0)

        screen.erase()
        for y, (_, line) in enumerate(rows[top : top + visible]):
            screen.addnstr(y, 0, line, width - 1, curses.A_REVERSE if top + y == index else 0)
        if not rows:
            screen.addnstr(0, 0, "Nothing waiting on you", width - 1)
        screen.addnstr(height - 1, 0, footer, width - 1, curses.A_DIM)

        key = screen.getch()
        if key in (ord("q"), 27):
            return
        if not panes:
            continue
        if key in (ord("j"), curses.KEY_DOWN):
            index = min(index + 1, len(panes) - 1)
        elif key in (ord("k"), curses.KEY_UP):
            index = max(index - 1, 0)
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
