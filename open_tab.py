"""Open a plugin's pane in a named tab right after the current one, or bring it there when it is open already.

Closing a tab goes to the one before it, so this also returns the user to where they were.
"""

import argparse
import json
import os
import socket
import subprocess


def herdr(*args):
    command = [os.environ.get("HERDR_BIN_PATH", "herdr"), *args]
    output = subprocess.run(command, check=True, capture_output=True, text=True, timeout=10).stdout
    return json.loads(output)["result"] if output.strip() else {}


def move_tab(tab, index):
    """Move a tab over the socket, as the herdr command cannot."""
    with socket.socket(socket.AF_UNIX) as connection:
        connection.settimeout(10)
        connection.connect(os.environ["HERDR_SOCKET_PATH"])
        request = {"id": "move", "method": "tab.move", "params": {"tab_id": tab, "insert_index": index}}
        connection.sendall((json.dumps(request) + "\n").encode())
        connection.makefile().readline()  # wait until it is done


def open_tab(plugin, entrypoint, title, icon, folder=None):
    """Show the pane; title is its title in the manifest. With a folder, each folder has its own tab."""
    tab = next(
        (
            pane["tab_id"]
            for pane in herdr("pane", "list")["panes"]
            if pane.get("label") == title and folder in (None, pane.get("cwd"))
        ),
        None,
    )
    if not tab:
        where = ("--cwd", folder) if folder else ()
        opened = herdr("plugin", "pane", "open", "--plugin", plugin, "--entrypoint", entrypoint, "--focus", *where)
        tab = opened["plugin_pane"]["pane"]["tab_id"]
        herdr("tab", "rename", tab, f"{icon} {title}")

    current = os.environ.get("HERDR_TAB_ID")
    spaces = {}
    for one in herdr("tab", "list")["tabs"]:
        spaces.setdefault(one["workspace_id"], []).append(one["tab_id"])
    row = next((row for row in spaces.values() if tab in row), [])
    if current in row and current != tab:
        move_tab(tab, row.index(current) + 1)
    herdr("tab", "focus", tab)  # opening alone does not move the user's view there


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    for name in ("plugin", "entrypoint", "title", "icon"):
        parser.add_argument(name)
    parser.add_argument("--here", action="store_true", help="open it in the folder of the current pane")
    options = parser.parse_args()
    context = json.loads(os.environ.get("HERDR_PLUGIN_CONTEXT_JSON") or "{}")
    folder = context.get("focused_pane_cwd") if options.here else None
    open_tab(options.plugin, options.entrypoint, options.title, options.icon, folder)
