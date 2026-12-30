# servant

English | [日本語](README-ja.md)

servant is a zsh plugin that lets one Claude Code hand work to the Claude Code and zsh running in your other tmux windows. You talk only to the servant. It creates windows, sends them instructions, and reports the results when the work is done.

```mermaid
flowchart TB
  user["You"]
  servant["servant<br>the Claude Code you talk to"]
  a["window 1<br>Claude Code"]
  b["window 2<br>Claude Code"]
  c["window 3<br>zsh"]

  user -->|request| servant
  servant -->|instruction| a
  servant -->|instruction| b
  servant -->|command| c
  a -->|result| servant
  b -->|result| servant
  c -->|exit code| servant

  classDef person fill:#4a5568,stroke:#718096,color:#e2e8f0
  classDef core fill:#3d5a6c,stroke:#5f7f92,color:#e2e8f0
  classDef out fill:#3f3f46,stroke:#63636b,color:#d4d4d8
  class user person
  class servant core
  class a,b,c out
```

The servant only operates windows it created and windows you explicitly handed to it. It types nothing into a window that holds a half-written prompt or is busy.

## Requirements

- macOS or Linux
- zsh 5.9 or later
- tmux 3.2 or later
- Python 3.9 or later, with SQLite 3.35.0 or later. No Python packages are needed
- Claude Code. Tested with version 2.1.358.

servant reads the Claude Code screen, and the session and conversation records under `~/.claude`. A Claude Code update can change either format. When that happens, `servant-worker` stops sending and returns an error.

## Installation

There are two ways to install servant.

| | Without changing `.zshrc` | With a plugin manager |
|---|---|---|
| Windows the servant creates | Work | Work |
| zsh windows you opened yourself | Load the plugin in each window first | Work |

### Without changing `.zshrc`

Clone the repository and put `bin/servant` in a directory on your `PATH`.

```sh
git clone https://github.com/ktrysmt/servant ~/.local/share/servant
mkdir -p ~/.local/bin && ln -s ~/.local/share/servant/bin/servant ~/.local/bin/servant
```

In the windows it creates, the servant loads the plugin after your own zsh startup files have run. Those files need no change. The clone stays at the same version until you run `git pull` in it.

The servant types nothing into a zsh that has not loaded the plugin. To hand such a window to the servant, run this in it first. The same goes for windows that tmux-resurrect restored, and after `exec zsh`.

```sh
source ~/.local/share/servant/servant.plugin.zsh
```

### With a plugin manager

Pin the version to a commit, so that a later change to the repository does not reach you unnoticed. Get the latest commit first.

```sh
rev=$(git ls-remote https://github.com/ktrysmt/servant refs/heads/main | cut -f1)
```

Then run the line for your plugin manager in the same shell.

| Plugin manager | Command |
|---|---|
| sheldon | `sheldon add servant --github ktrysmt/servant --rev "$rev"` |
| zinit | `echo "zinit ice ver'$rev'; zinit light ktrysmt/servant" >> ~/.zshrc` |
| antidote | `echo "ktrysmt/servant pin:$rev" >> ~/.zsh_plugins.txt` |

To update, replace the commit in the file the command wrote to.

In any zsh that was already open before the installation, run `exec zsh` to load the plugin.

## Usage

Run `servant` inside tmux. The first time, Claude Code asks whether you trust the working directory.

| Command | What it does |
|---|---|
| `servant` | Starts the servant, or switches to its window if it is already running |
| `servant --model sonnet` | Starts the servant with the given model. Claude Code in other windows is not affected |
| `servant list` | Lists the windows the servant manages and their states |

When talking to the servant, you can use the following forms as well as ordinary sentences. `%2` is the window number shown in the tmux status line.

| Input | What it does |
|---|---|
| `How is %2 going?` | Reads the screen of window 2 and answers |
| `Have %2 fix the tests too` | Sends the instruction to window 2. The servant manages window 2 from then on |
| `Close %2` | Closes window 2, if the servant manages it |
| `/servant:new @~/src/app Fix the tests` | Starts Claude Code in a new window and sends the request verbatim |
| `/servant:new Fix the tests of owner/app` | Finds the directory first. A repository that is not on this machine is cloned |
| `/servant:next %2 Now fix the README` | Waits for window 2 to finish its work, runs `/clear`, then sends the request |

The servant saves the full text of the last answer before it runs `/clear` and before it closes a window running Claude Code. You can ask it to "write that last answer to a file" or "reopen the previous conversation".

The servant does not close a window that is busy, holds a half-written prompt, or has a request waiting to be sent. When it closes a window running only zsh, the screen contents are lost.

Without a directory, the servant takes the place of the work from your request: a URL, `owner/name`, or a name. It looks at the directories of earlier windows, then two levels deep in `SERVANT_WORKSPACE_DIR`. It asks you when several directories match, or when a repository is missing and you gave no owner. A clone has the whole history, but old file contents are fetched only when needed (`--filter=blob:none`).

## Permissions

The servant runs a command named `servant-worker` without asking for permission. `servant-worker` can type into windows, so anything you have allowed the Claude Code in a window to do can also be triggered by the servant. The servant is instructed to ask you before it tells a window to push, apply, delete, or post to an external service. It is also instructed to ask you, window by window, before closing one. The model decides whether to ask, so none of this is enforced. Put any operation you want to block in `permissions.deny` in your Claude Code settings.

## Configuration

### Extra instructions for the servant

The servant reads `~/.config/servant/instructions.md` when it starts. Use it to set the short directory names used in window names, or how the servant reports.

```markdown
- Short names of directories: `web` = my-company-website, `api` = my-company-backend
- Report in Japanese.
```

### Handoff when the context fills up

When the Claude Code in a window has used 40% or more of its context, the servant has it write the key points of the conversation to a file, runs `/clear`, and then sends the next instruction. Claude Code passes the context usage only to its status line. To use the handoff, put `servant-context` in front of your own command in `statusLine` in `~/.claude/settings.json`. This example assumes an installation with sheldon.

```json
{
  "statusLine": {
    "type": "command",
    "command": "~/.local/share/sheldon/repos/github.com/ktrysmt/servant/bin/servant-context | ~/.claude/statusline.sh"
  }
}
```

`servant-context` passes its input through to the next command unchanged. Without `servant-context`, the servant skips the handoff and sends instructions to the current conversation, and the tmux status line does not show the context usage.

### tmux display

The status line shows a `+` before the name of each window the servant manages. `tmux.conf` needs no change. To change the mark, set the environment variable `SERVANT_WINDOW_MARK` in `.zshenv`.

```sh
export SERVANT_WINDOW_MARK='*'                          # another character
export SERVANT_WINDOW_MARK='#[fg=yellow]+#[default]'    # with a color
export SERVANT_WINDOW_MARK=                             # no mark
```

The change takes effect when you restart the servant in a newly opened zsh.

After the name, the status line shows how much of its context the Claude Code in the window has used, as in `2:+web/1773(18%)`. This needs `servant-context`, described under [Handoff when the context fills up](#handoff-when-the-context-fills-up). The number is updated every 5 seconds while the servant watches its windows. It is not shown before the first answer of a conversation.

To choose where the mark and the context usage go, write `#{@servant-mark}` and `#{@servant-context}` in `window-status-format` and `window-status-current-format` in `tmux.conf`. servant adds nothing to a format that contains either of them or `@servant-window`. To show the mark without the context usage, write only `#{@servant-mark}`. If you still have `#{?@servant-window,+,}` from an earlier README, `SERVANT_WINDOW_MARK` has no effect.

### tmux-resurrect

Add these two lines to `tmux.conf` to have the servant keep managing the restored windows after tmux restarts.

```tmux
set -g @resurrect-hook-post-save-layout '~/.local/share/sheldon/repos/github.com/ktrysmt/servant/bin/servant-resurrect save'
set -g @resurrect-hook-post-restore-all '~/.local/share/sheldon/repos/github.com/ktrysmt/servant/bin/servant-resurrect restore "$(last_resurrect_file)"'
```

### Environment variables

`export` these in `.zshenv`.

| Variable | Default | Meaning |
|---|---|---|
| `SERVANT_STATE_DIR` | `~/.local/state/servant` | Directory for the records. `XDG_STATE_HOME` is also respected |
| `SERVANT_WORKSPACE_DIR` | `~/workspace` | Where `/servant:new` looks for repositories and clones them. Empty means the default |
| `SERVANT_TMUX_SESSION` | The tmux session the servant runs in | The tmux session where new windows are created and where numbers such as `%2` are looked up |
| `SERVANT_WINDOW_MARK` | `+` | Mark before the name of each window the servant manages. Empty for no mark |
| `SERVANT_HANDOFF_PERCENT` | `40` | Context usage at which the handoff starts |
| `SERVANT_HANDOFF_PROMPT` | Built-in text | Prompt that asks for the handoff file. `{path}` is replaced with the path of the file |
| `SERVANT_HANDOFF_DIR` | `handoffs` in the records directory | Directory for the handoff files |
| `SERVANT_CONTEXT_DIR` | `context` in the records directory | Directory for the context usage records |

## What is recorded

servant keeps the instructions it sent, the answers it saved, and the purpose of the work in each window in `~/.local/state/servant/servant.db`. When you type `/servant:next`, it also saves a copy of your last exchange with the servant as a file in `~/.local/state/servant/requests`. These copies are not deleted automatically. For the zsh input line, only the number of characters is recorded, never the text you typed. In windows the servant manages, the first 500 characters of the last command run are kept in a tmux option.

## Development

```sh
python3 tests/run
ruff check .
```

The tests run on a dedicated tmux server. They use `tests/fake/claude` in place of Claude Code, so they do not consume your usage limits. The reasons behind the design are in [docs/DESIGN.md](docs/DESIGN.md) (in Japanese).

## License

MIT
