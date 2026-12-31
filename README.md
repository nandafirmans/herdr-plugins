# herdr-plugins

My [herdr](https://herdr.dev) plugins.

| Plugin | What it does |
|---|---|
| [coordinator](coordinator) | Tab drawing each coordinator and its workers, plus every other agent by workspace, with a tab bar count of those waiting. |
| [concise-tabs](concise-tabs) | Names unnamed tabs after their Claude Code, OMP or OpenCode session title and gives named tabs an icon for what runs in them. |
| [lazygit](lazygit) | Opens [lazygit](https://github.com/jesseduffield/lazygit) in a tab, for the repo of the pane you are in. |
| [neovim](neovim) | Opens Neovim in a tab, for the folder of the pane you are in. |

## Requirements

- herdr 0.9.0 or newer
- Python 3
- Linux or macOS
- lazygit, for the lazygit plugin
- Neovim, for the neovim plugin

## Setup

1. Clone and link the plugins. Linking uses the folder in place, so keep the clone.

   ```bash
   git clone https://github.com/nandafirmans/herdr-plugins.git ~/Development/herdr-plugins
   herdr plugin link ~/Development/herdr-plugins/coordinator
   herdr plugin link ~/Development/herdr-plugins/concise-tabs
   herdr plugin link ~/Development/herdr-plugins/lazygit
   herdr plugin link ~/Development/herdr-plugins/neovim
   ```

2. Add the keys to `~/.config/herdr/config.toml` (or to the file your config is generated from):

   ```toml
   [[keys.command]]
   key = "prefix+t"
   type = "plugin_action"
   command = "nanda.coordinator.open"
   description = "open tasks tab"

   # Herdr uses prefix+g for "go to" and prefix+n for the next tab, so move those first,
   # such as goto = "prefix+a" and next_tab = "alt+l" under [keys]
   [[keys.command]]
   key = "prefix+g"
   type = "plugin_action"
   command = "nanda.lazygit.open"
   description = "open lazygit tab"

   [[keys.command]]
   key = "prefix+n"
   type = "plugin_action"
   command = "nanda.neovim.open"
   description = "open neovim tab"
   ```

3. Optional: show the count in the tab bar. Add this entry to `tab_bar_right` under `[ui]`, and change the path if you cloned elsewhere:

   ```toml
   [ui]
   tab_bar_right = [
     { type = "command", command = 'python3 "$HOME/Development/herdr-plugins/coordinator/tasks.py" --summary 2>/dev/null || true', interval_seconds = 5, timeout_seconds = 2 },
   ]
   ```

4. Reload:

   ```bash
   herdr server reload-config
   ```

## Use

**coordinator:** press the prefix, then `t`, to open the Tasks tab right after the current one, or bring it there if it is open. It opens on the task list the coordinator keeps in `~/.local/state/coordinator/tasks.md`, grouped by status and then by repo, or on the diagram while that list is empty; Enter shows a task in full, with what you and the coordinator said about it. Pick one of its answers with the arrows or a number, or type or paste your own; line breaks in pasted text stay, and only Enter sends it. `Tab` adds a note to the picked one, such as a link. Scroll with the mouse wheel, `space` and `b`, or with the down arrow past the last answer. It is sent to the coordinator with the question it answers. If that coordinator is closed, it goes to the only other one open; with none or several open, the tab says what to do instead. The task then shows as in progress at once; it goes back to needing you if the coordinator stops without acting on it. Click a link to open it in the browser, or press `o`; with several links, each press opens the next one. `g` goes to the coordinator, or to the worker while the task is in progress. A spinner marks a task being worked on, a warning sign one in progress whose worker has stopped, an hourglass the queued ones, which wait for a free worker or another task. The icons need a Nerd Font. When it stopped on a usage limit of Claude Code, Codex or OMP, it says "out of usage", and the opened task shows when it resets. After a minute, the tab bar counts it as stalled and Herdr sends one notification. `Tab` goes to the next view (list, diagram, tree) and `Shift+Tab` to the one before. Move with the arrows or `h`/`j`/`k`/`l`, jump to an agent with Enter, close with `q` or Esc. A click selects a box, a row or an answer; a click on the selected box or row opens it, while an answer is only sent with Enter. The tab bar shows a list icon, then a number beside an icon for each thing to look at:  tasks that need you,  workers out of usage,  stalled tasks,  agents waiting for an answer,  agents that are done.

The coordinator and workers are told apart by a `link` pane label (`coordinator` for the lead, any other value for a worker), which the [coordinator skill](https://github.com/nandafirmans/skills) sets. With several coordinators, a worker's `boss` label holds its coordinator's pane ID; a worker without one goes to the coordinator in its workspace. Herdr forgets these labels when it restarts; the tab bar count then puts them back from the task list.

**lazygit:** press the prefix, then `g`, to open lazygit right after the current tab, or bring it there if it is open for the same folder. Quit it to go back.

**neovim:** press the prefix, then `n`; it works like lazygit.

**concise-tabs:** runs on its own when an agent's status changes. Tabs you named yourself keep their name. Every named tab gets a Nerd Font icon for what runs in it: Neovim, Claude Code, OMP, OpenCode or else a terminal; one that has an icon of its own keeps that. An unnamed tab reads `nvim` until Neovim exits. For that it keeps one small background process per Herdr server, started by the first agent status change or server start.

## Tests

```bash
python3 test_open_tab.py
(cd coordinator && python3 test_tasks.py)
(cd concise-tabs && python3 test_concise_tabs.py)
```
