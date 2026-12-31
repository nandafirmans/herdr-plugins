"""Name unnamed Herdr tabs after their agent session, and mark named tabs with an icon for what runs in them."""

import fcntl
import json
import os
import re
import socket
import subprocess
import sys
from pathlib import Path

MAX_LENGTH = 24
# Nerd Font icons put before a tab's name.
AGENTS = {"claude": "\uf069 ", "omp": "\U000f03ff ", "opencode": "\U000f0169 "}  # asterisk, pi, braces
NVIM = "\uf36f "
SHELL = "\uf120 "
EVENTS = ("pane.updated", "pane.closed", "pane.agent_detected", "tab.created", "tab.renamed")
RELEVANT = {"tab_created", "tab_renamed", "pane_agent_detected"}  # events that may change an icon
FILLER = set(
    "a an the in on of for from to with and or via by into stuff "
    "add check create diagnose implement investigate review update".split()
)


def concise(title):
    # Drops OMP's "π:" marker and its icon, but keeps a leading path or ticket ID.
    title = re.sub(r"^(?:π\s*:)?[^\w/]*", "", title)
    words = title.split()
    words = [word for word in words if word.lower() not in FILLER] or words
    label = ""
    for word in words:
        candidate = f"{label} {word}".strip()
        if len(candidate) > MAX_LENGTH:
            break
        label = candidate
    return (label or title[:MAX_LENGTH]).rstrip(" :,-–—")


def session_title(pane):
    """Return the pane's session title, or "" while it only shows a placeholder."""
    title = pane.get("terminal_title_stripped", "")
    bare = re.sub(r"^(?:π\s*:?|OC \|)\s*", "", title)  # the markers of OMP and OpenCode
    folders = {Path(pane.get(key) or "").name for key in ("cwd", "foreground_cwd")}
    is_shell_title = re.match(r"\S+@\S+:", bare)
    is_command = bare.split(" ")[0] in AGENTS
    if is_shell_title or is_command or bare in folders | {"Claude Code", "OpenCode"}:
        return ""
    return bare


def runs_nvim(pane):
    # The shell titles the pane after the command it runs; the neovim plugin has no shell, but a label.
    return pane.get("label") == "nvim" or pane.get("terminal_title_stripped", "").split(" ")[0] == "nvim"


def track(event, editing):
    """Update the panes running Neovim; return True if a tab icon may need to change."""
    if event.get("type") in RELEVANT:
        return True
    pane = event.get("pane", {})
    pane_id = pane.get("pane_id") or event.get("pane_id")
    running = event.get("type") == "pane_updated" and runs_nvim(pane)
    if running == (pane_id in editing):
        return False
    editing.symmetric_difference_update({pane_id})
    return True


def plan(tabs, panes, written, unnamed):
    """Return {tab_id: label} for tabs whose label should change.

    written holds our session names; unnamed holds the numbers of tabs shown as "nvim".
    Both are updated in place.
    """
    agents, editing = {}, set()
    for pane in panes:
        if pane.get("agent"):
            agents.setdefault(pane["tab_id"], []).append(pane)
        if runs_nvim(pane):
            editing.add(pane["tab_id"])

    renames = {}
    for tab in tabs:
        tab_id, current = tab["tab_id"], tab["label"]
        icon = next((icon for icon in (NVIM, SHELL, *AGENTS.values()) if current.startswith(icon)), "")
        name = current.removeprefix(icon)
        if "\ue000" <= name[:1] <= "\uf8ff" or name[:1] >= "\U000f0000":
            continue  # it has an icon of its own, as the tabs of a coordinator do
        original = unnamed.pop(tab_id, None)
        if name != current and original:
            name = original
        in_tab = agents.get(tab_id, [])
        agent = in_tab[0]["agent"] if len(in_tab) == 1 else None
        if agent in AGENTS:
            if name.isdigit() or written.get(tab_id) == name:
                session = concise(session_title(in_tab[0]))
                if session:
                    name = written[tab_id] = session
        kinds = {pane["agent"] for pane in in_tab}
        label = name
        if tab_id in editing:
            if name.isdigit():
                unnamed[tab_id] = name
                label = "nvim"
            label = NVIM + label
        elif not name.isdigit():  # a number is the tab's position, which a label would freeze
            label = (AGENTS.get(kinds.pop(), SHELL) if len(kinds) == 1 else SHELL) + label
        if label != current:
            renames[tab_id] = label
    return renames


def herdr(*args):
    command = [os.environ.get("HERDR_BIN_PATH", "herdr"), *args]
    result = subprocess.run(command, check=True, capture_output=True, text=True, timeout=10)
    return json.loads(result.stdout)["result"] if result.stdout.strip() else {}


def sync(state_dir, server):
    with open(state_dir / "lock", "w") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX)
        state_file = state_dir / f"{server}.json"
        state = json.loads(state_file.read_text()) if state_file.exists() else {}
        unnamed = state.pop("unnamed", {})

        tabs = herdr("tab", "list")["tabs"]
        renames = plan(tabs, herdr("pane", "list")["panes"], state, unnamed)

        open_tabs = {tab["tab_id"] for tab in tabs}
        kept = {key: value for key, value in state.items() if key in open_tabs}
        kept["unnamed"] = {key: value for key, value in unnamed.items() if key in open_tabs}
        # Saved before renaming, so a failed rename cannot lose a tab's number.
        temporary = state_file.with_suffix(".tmp")
        temporary.write_text(json.dumps(kept))
        temporary.replace(state_file)

        for tab_id, label in renames.items():
            herdr("tab", "rename", tab_id, label)


def watch(state_dir, server):
    """Sync when Neovim starts or exits, among others; Herdr runs no plugin hook for that."""
    with open(state_dir / f"{server}.watch.lock", "w") as lock:
        try:
            fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError:
            return  # already watching this server
        with socket.socket(socket.AF_UNIX) as connection:
            connection.connect(os.environ["HERDR_SOCKET_PATH"])
            request = {
                "id": "watch",
                "method": "events.subscribe",
                "params": {"subscriptions": [{"type": name} for name in EVENTS]},
            }
            connection.sendall((json.dumps(request) + "\n").encode())
            editing = set()
            # Ends when the server closes the socket.
            for line in connection.makefile():
                if track(json.loads(line).get("data", {}), editing):
                    try:
                        sync(state_dir, server)
                    except subprocess.SubprocessError as error:
                        print(error, file=sys.stderr)


def main():
    state_dir = Path(os.environ["HERDR_PLUGIN_STATE_DIR"])
    # Tab IDs are only unique within one Herdr server.
    server = re.sub(r"\W+", "_", os.environ["HERDR_SOCKET_PATH"])
    if "--watch" in sys.argv:
        watch(state_dir, server)
        return
    # Detached, so this hook can exit; a second watcher exits at once.
    subprocess.Popen(
        [sys.executable, __file__, "--watch"],
        stdin=subprocess.DEVNULL,
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
        start_new_session=True,
    )
    sync(state_dir, server)


if __name__ == "__main__":
    main()
