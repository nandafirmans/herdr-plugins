"""Name unnamed Herdr tabs after their Claude Code or OMP session title."""

import fcntl
import json
import os
import re
import subprocess
from pathlib import Path

MAX_LENGTH = 24
AGENTS = {"claude", "omp"}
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
    bare = re.sub(r"^π\s*:?\s*", "", title)
    folders = {Path(pane.get(key) or "").name for key in ("cwd", "foreground_cwd")}
    is_shell_title = re.match(r"\S+@\S+:", bare)
    is_command = bare.split(" ")[0] in AGENTS
    if is_shell_title or is_command or bare in folders | {"Claude Code"}:
        return ""
    return bare


def plan(tabs, panes, written):
    """Return {tab_id: label} for tabs that are unnamed or still carry our label."""
    agents = {}
    for pane in panes:
        if pane.get("agent"):
            agents.setdefault(pane["tab_id"], []).append(pane)

    renames = {}
    for tab in tabs:
        tab_id, current = tab["tab_id"], tab["label"]
        in_tab = agents.get(tab_id, [])
        if len(in_tab) != 1 or in_tab[0]["agent"] not in AGENTS:
            continue
        if not current.isdigit() and written.get(tab_id) != current:
            continue
        label = concise(session_title(in_tab[0]))
        if label and label != current:
            renames[tab_id] = label
    return renames


def herdr(*args):
    command = [os.environ.get("HERDR_BIN_PATH", "herdr"), *args]
    result = subprocess.run(command, check=True, capture_output=True, text=True, timeout=10)
    return json.loads(result.stdout)["result"] if result.stdout.strip() else {}


def main():
    state_dir = Path(os.environ["HERDR_PLUGIN_STATE_DIR"])
    with open(state_dir / "lock", "w") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX)
        # Tab IDs are only unique within one Herdr server.
        server = re.sub(r"\W+", "_", os.environ["HERDR_SOCKET_PATH"])
        state_file = state_dir / f"{server}.json"
        written = json.loads(state_file.read_text()) if state_file.exists() else {}

        tabs = herdr("tab", "list")["tabs"]
        renames = plan(tabs, herdr("pane", "list")["panes"], written)
        for tab_id, label in renames.items():
            herdr("tab", "rename", tab_id, label)
            written[tab_id] = label

            open_tabs = {tab["tab_id"] for tab in tabs}
            kept = {key: value for key, value in written.items() if key in open_tabs}
            temporary = state_file.with_suffix(".tmp")
            temporary.write_text(json.dumps(kept))
            temporary.replace(state_file)


if __name__ == "__main__":
    main()
