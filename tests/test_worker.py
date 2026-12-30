"""servant-worker with a tmux server, a zsh and a fake claude of its own. No model runs."""
import contextlib
import fcntl
import json
import os
import re
import shutil
import sqlite3
import subprocess
import sys
import tempfile
import time
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
WORKER = ROOT / "claude/plugin/bin/servant-worker"
# A prompt that no pattern would find: two lines, a right prompt, no "$" or "%".
ZSHRC = f"""
PATH={ROOT}/tests/fake:$HOME/bin:$PATH
PROMPT=$'%F{{blue}}%1~%f on main\\n> '
RPROMPT='12:00'
source {ROOT}/servant.plugin.zsh
"""


class Worker(unittest.TestCase):
    def setUp(self):
        self.dir = Path(tempfile.mkdtemp(prefix="servant-", dir="/tmp")).resolve()  # short: it holds a socket
        self.addCleanup(self.clean)
        self.state = self.dir / "state"
        (self.dir / "work").mkdir()
        (self.dir / "bin").mkdir()
        # Not the shim of a version manager, which needs the real HOME.
        (self.dir / "bin/python3").symlink_to(sys.executable)
        (self.dir / ".zshrc").write_text(ZSHRC)
        # Else /etc/zsh/zshrc of Ubuntu runs compinit, which waits for a key when a directory is writable for others.
        (self.dir / ".zshenv").write_text("skip_global_compinit=1\n")
        keep = {k: v for k, v in os.environ.items() if k in ("LANG", "LC_ALL", "LC_CTYPE", "TERM")}
        self.env = {"LANG": "en_US.UTF-8", "TERM": "xterm-256color", **keep, "HOME": str(self.dir), "ZDOTDIR": str(self.dir),
                    "PATH": f"{self.dir}/bin:{os.environ['PATH']}", "SHELL": shutil.which("zsh"), "SERVANT_STATE_DIR": str(self.state), "CLAUDE_CONFIG_DIR": str(self.dir / "claude")}
        self.tmux("-f", "/dev/null", "new-session", "-d", "-s", "my work", "-x", "120", "-y", "40", "-n", "home", "-c", str(self.dir))
        self.addCleanup(self.tmux, "kill-server")
        pid, pane = self.tmux("display-message", "-p", "#{pid} #{pane_id}").split()
        self.env.update(TMUX=f"{self.dir}/s,{pid},0", TMUX_PANE=pane)

    def clean(self):
        """After the end of tmux: a zsh writes its history, and `deliver` looks once more."""
        time.sleep(0.5)
        if (lock := self.state / "deliver.lock").exists():
            with open(lock) as f:
                fcntl.flock(f, fcntl.LOCK_SH)
        shutil.rmtree(self.dir)

    def tmux(self, *args):
        p = subprocess.run(["tmux", "-S", f"{self.dir}/s", *args], env=self.env, capture_output=True, text=True, timeout=10)
        self.assertEqual(p.returncode, 0, p.stderr)
        return p.stdout.strip()

    def w(self, *args, text="", code=0):
        p = subprocess.run([str(WORKER), *args], input=text, env=self.env, capture_output=True, text=True, timeout=60)
        self.assertEqual(p.returncode, code, f"{args}: {p.stdout}{p.stderr}")
        return p.stdout + p.stderr

    def worker(self, name):
        return next(x for x in json.loads(self.w("list", "--json", "--all")) if x["name"] == name)

    def until(self, check, seconds=40):
        end = time.monotonic() + seconds
        while not (ok := check()):
            self.assertLess(time.monotonic(), end, "timed out; the log of deliver: "
                            + ((self.state / "deliver.log").read_text() if (self.state / "deliver.log").exists() else "none"))
            time.sleep(0.2)
        return ok

    def new(self, name="a", *more, text=""):
        return self.w("new", name, "--dir", str(self.dir / "work"), "--purpose", "test", *more, text=text)

    def test_servant_starts_once(self):
        type_in = lambda pane, text: self.tmux("send-keys", "-t", pane, text, "Enter")
        home, sessions = self.env["TMUX_PANE"], self.dir / "claude/sessions"
        time.sleep(1)
        # The servant of another tmux server has a pane with the same ID.
        sessions.mkdir(parents=True)
        (sessions / f"{os.getpid()}.json").write_text(json.dumps({"kind": "interactive", "name": "servant", "tmux": f"0:@0.{home}"}))
        self.assertEqual(self.w("session"), "")
        type_in(home, "servant --model some")
        self.until(lambda: self.w("session") == f"{home}\n")
        started = next(s for f in sessions.iterdir() if "argv" in (s := json.loads(f.read_text())))
        self.assertEqual(started["argv"], ["--model", "some", "--name", "servant", "--settings", f"{ROOT}/claude/settings.json",
                                           "--plugin-dir", f"{ROOT}/claude/plugin", "/servant:start"])
        self.assertEqual(started["cwd"], str(self.state))
        self.assertIn("SERVANT", self.tmux("list-windows", "-F", "#W"))
        other = self.tmux("new-window", "-d", "-P", "-F", "#{pane_id}")
        time.sleep(1)
        type_in(other, "servant --model some")
        self.until(lambda: "--model not applied" in self.tmux("capture-pane", "-p", "-t", other))

    def test_the_standalone_command_starts_the_servant(self):
        (self.dir / ".zshrc").write_text(f"PATH={ROOT}/tests/fake:$PATH\n")
        (self.dir / ".zshenv").write_text("skip_global_compinit=1\nservant() { print another }\n")
        (self.dir / "bin/servant").symlink_to(ROOT / "bin/servant")
        home, sessions = self.env["TMUX_PANE"], self.dir / "claude/sessions"
        self.tmux("respawn-pane", "-k", "-t", home)
        time.sleep(1)
        self.tmux("send-keys", "-t", home, "command servant --model some", "Enter")
        self.until(lambda: self.w("session") == f"{home}\n")
        started = json.loads(next(sessions.iterdir()).read_text())
        self.assertEqual(started["argv"], ["--model", "some", "--name", "servant", "--settings", f"{ROOT}/claude/settings.json",
                                           "--plugin-dir", f"{ROOT}/claude/plugin", "/servant:start"])
        self.assertEqual(started["standalone"], "1")
        p = subprocess.run([ROOT / "bin/servant", "bogus"], env=self.env, capture_output=True, text=True, timeout=10)
        self.assertEqual((p.returncode, p.stderr[:14]), (2, "usage: servant"))

    def same_start(self, zshrc="", zshenv="", home=None):
        """A window of the standalone servant runs the user's startup files as any other window
        does, with the same environment afterwards, and has the hooks on top."""
        time.sleep(1)  # the zsh of an earlier window reads the same files
        home = home or self.dir
        home.mkdir(exist_ok=True)
        trace = 'print -r -- "%s ${ZDOTDIR-unset} ${(t)ZDOTDIR-} $options[login]" >> $HOME/trace\n'
        (self.dir / ".zshenv").write_text(trace % "zshenv" + "skip_global_compinit=1\n" + zshenv)
        for name in ("zprofile", "zshrc", "zlogin"):
            (home / f".{name}").write_text(trace % name + (zshrc if name == "zshrc" else ""))
        with open(home / ".zlogin", "a") as f:
            f.write("env | grep -v '^TMUX_PANE=' | sort >> $HOME/trace; print -r -- ${HISTFILE-} >> $HOME/trace; : > $HOME/started\n")

        def traced(start):
            for name in ("trace", "started"):
                (self.dir / name).unlink(missing_ok=True)
            start()
            self.until((self.dir / "started").exists, 10)
            return (self.dir / "trace").read_text()

        plain = traced(lambda: self.tmux("new-window", "-d", "-c", str(self.dir / "work"), "-n", "plain"))
        self.env["SERVANT_STANDALONE"] = "1"
        name = f"w-{len(self.names())}"
        self.assertEqual(traced(lambda: self.new(name)), plain)
        self.assertIn("zlogin", plain)
        self.assertNotIn("SERVANT_", plain.replace("SERVANT_STATE_DIR", ""))
        self.w("send", name, "--to", "zsh", text="echo $((40 + 2)) ${(t)_servant_zdotdir-}.; (exit 3)")
        pane = self.worker(name)["pane"]
        self.until(lambda: self.tmux("show-options", "-pqv", "-t", pane, "@servant-last").endswith(" 3"), 10)
        self.assertIn("\n42 .", self.w("read", name))
        return pane

    def test_a_standalone_window_starts_like_any_other(self):
        self.same_start()  # tmux has a ZDOTDIR
        self.tmux("set-environment", "-t", "my work", "-r", "ZDOTDIR")  # removed for the session only
        self.same_start()
        self.tmux("set-environment", "-t", "my work", "-u", "ZDOTDIR")
        self.tmux("set-environment", "-g", "-u", "ZDOTDIR")
        self.same_start()

    def test_a_standalone_window_starts_with_a_default_command(self):
        self.tmux("set-option", "-g", "default-command", "${SHELL} -l")  # by way of a zsh that is not interactive
        self.same_start()
        self.tmux("set-environment", "-g", "-u", "ZDOTDIR")
        self.same_start()
        self.same_start(zshenv="ZDOTDIR=$HOME/z\n", home=self.dir / "z")

    def test_a_standalone_window_follows_zshenv_to_another_directory(self):
        self.tmux("set-environment", "-g", "-u", "ZDOTDIR")
        self.same_start(zshenv="ZDOTDIR=$HOME/z\n", home=self.dir / "z")
        self.same_start(zshenv="export ZDOTDIR=$HOME/z\n", zshrc="setopt nounset ksharrays\n", home=self.dir / "z")

    def test_a_standalone_window_goes_with_what_zshrc_does(self):
        # Widgets of the user's own, set without add-zle-hook-widget, go on working.
        self.same_start(zshrc="zle-line-init() { : > $HOME/mine }; zle -N zle-line-init\nprecmd() { true }\n")
        self.assertTrue((self.dir / "mine").exists())
        # A .zshrc that loads the plugin: it is loaded once.
        pane = self.same_start(zshrc=f"source {ROOT}/servant.plugin.zsh\n")
        self.tmux("send-keys", "-t", pane, "print -r -- n=${#${(M)precmd_functions:#_servant*}}", "Enter")
        self.until(lambda: "\nn=1" in self.w("read", self.names()[-1]))

    def test_the_message_tells_how_to_load_the_plugin(self):
        self.tmux("new-window", "-d", "-n", "bare", "zsh -f")
        time.sleep(1)
        out = self.w("send", ":1", "--to", "zsh", "--adopt", "p", text="ls", code=5)
        self.tmux("send-keys", "-t", ":1", re.search("`(source .*?)`", out)[1], "Enter")
        time.sleep(1)
        self.w("send", ":1", "--to", "zsh", "--adopt", "p", text="ls")

    def test_zsh_takes_a_command_and_reports_its_status(self):
        self.assertIn("1:a (w1) created", self.new())
        self.w("send", "a", "--to", "zsh", text="echo 'x  y' $((40 + 2)); (exit 3)")
        last = self.until(lambda: self.tmux("show-options", "-pqv", "-t", self.worker("a")["pane"], "@servant-last"))
        self.assertTrue(last.endswith("(exit3) 3"), last)
        self.assertIn("x  y 42", self.w("read", "a"))

    def test_long_and_multi_line_text_reaches_zsh(self):
        self.new()
        self.w("send", "a", "--to", "zsh", text=f"echo {'y' * 300} | wc -c")
        self.until(lambda: "301" in self.w("read", "a"))
        self.w("send", "a", "--to", "zsh", text="echo 日本語\necho second")
        self.until(lambda: "\nsecond" in self.w("read", "a"))

    def test_unsent_text_and_running_commands_are_left_alone(self):
        self.new()
        pane = self.worker("a")["pane"]
        self.tmux("send-keys", "-t", pane, "-l", "rm -i draft")
        time.sleep(0.5)
        self.assertIn("unsent text in the input line: 11 characters", self.w("send", "a", "--to", "zsh", text="ls", code=5))
        self.tmux("send-keys", "-t", pane, "C-u")
        time.sleep(0.5)
        self.w("send", "a", "--to", "zsh", text="sleep 30")
        time.sleep(0.5)
        self.assertIn("sleep is running there", self.w("send", "a", "--to", "zsh", text="ls", code=5))

    def test_zsh_without_the_plugin_is_refused(self):
        self.tmux("new-window", "-d", "-n", "bare", "zsh -f")
        time.sleep(1)
        out = self.w("send", ":1", "--to", "zsh", "--adopt", "p", text="ls", code=5)
        self.assertIn("has not loaded servant.plugin.zsh", out)
        self.assertEqual(self.w("list"), "no workers\n")

    def test_names(self):
        refused = lambda why, *args: self.assertIn(why, self.w(*args, code=2))
        new = lambda name: ("new", name, "--dir", str(self.dir), "--purpose", "p")
        self.assertIn("1:web/sixteen-wide (w1) created", self.new("web/sixteen-wide"))
        self.assertIn("(w2) created", self.new("web/1773"))
        self.assertIn("(w3) created", self.new("web/全角なら六字"))
        refused("17 columns wide, the limit is 16", *new("web/seventeen-wid"))
        refused("18 columns wide, the limit is 16", *new("web/全角だと七文字"))
        for name in ("web/mac sleep", " web/a", "web/a ", " ", "web/mac\u3000sleep", "web/a\tb"):
            refused("name has a space, join its words with '-'", *new(name))
        refused("name has a space", "restore", "1", "web/mac sleep")
        refused("name has a space", "set", "web/1773", "--name", "web/mac sleep")
        refused("name is empty", *new(""))
        self.assertEqual(self.names(), ["home", "web/sixteen-wide", "web/1773", "web/全角なら六字"])
        self.w("set", ":2:web/1773", "--name", "web/mac-sleep")
        self.assertIn("web/mac-sleep", self.names())

    def test_a_name_of_the_user_with_a_space_stays(self):
        self.tmux("new-window", "-d", "-n", "mac sleep of the user")
        time.sleep(1)
        self.assertIn("1:mac sleep of the user (w1) adopted", self.w("adopt", "mac sleep of the user", "--purpose", "p"))
        self.assertIn("1:mac sleep of the user (w1): zsh", self.w("read", ":1:mac sleep of the user"))
        self.w("set", "mac sleep of the user", "--purpose", "q")
        said = self.w("next", text=json.dumps({"command_args": "%1:mac sleep of the user do this"}))
        self.assertIn("window 1 is mac sleep of the user, not mac", said)  # the name ends at the space: nothing is registered
        self.assertEqual(self.worker("mac sleep of the user")["orders"], [])
        self.new("web/a")
        self.tmux("rename-window", "-t", self.worker("web/a")["pane"], "my own name")
        self.assertEqual(self.worker("my own name")["id"], "w2")
        self.w("send", "my own name", "--to", "zsh", text="echo $((40 + 2))")
        self.until(lambda: "\n42" in self.w("read", "my own name"))
        self.assertIn("order 1 is registered for 2:my own name (w2)", self.w("next", text=json.dumps({"command_args": "%2 do this"})))
        self.until(lambda: not self.worker("my own name")["orders"] and self.worker("my own name")["state"] == "claude idle")

    def test_what_the_user_typed_holds_a_send_back(self):
        self.new()
        self.tmux("send-keys", "-t", self.worker("a")["pane"], "true", "Enter")
        time.sleep(1.5)
        self.assertIn("the user has typed here", self.w("send", "a", "--to", "zsh", text="ls", code=6))
        self.w("send", "a", "--to", "zsh", "--after-user-input", text="ls")

    def test_window_numbers_mean_the_session_of_the_servant(self):
        self.tmux("new-session", "-d", "-s", "0", "-n", "other")
        self.tmux("new-window", "-d", "-t", "my work:", "-n", "mine")
        time.sleep(1.5)
        self.assertIn("1:mine, a window of the user: zsh", self.w("read", ":1"))
        self.tmux("rename-session", "-t", "my work", "renamed")
        self.assertIn("1:mine, a window of the user: zsh", self.w("read", ":1"))
        self.assertIn("the servant's own window", self.w("read", ":0", code=2))

    def test_closing_the_window_ends_the_record(self):
        self.new()
        self.w("queue", "a", "--to", "zsh", text="ls")
        self.tmux("kill-window", "-t", self.worker("a")["pane"])
        self.assertEqual(self.w("list"), "no workers\n")
        self.assertIn("never sent, dropped: order 1 for zsh: ls", self.w("watch", "--interval", "0.2"))

    def test_claude_answers_and_clear_keeps_the_answer(self):
        self.new("a", "--claude", text="first\nsecond line")
        self.until(lambda: self.worker("a")["state"] == "claude idle")
        self.assertIn("answer to: first\nsecond line", self.w("answer", "a"))
        self.w("queue", "a", "--to", "claude", "--clear", text="next work")
        self.w("send", "a", "--queued")
        self.until(lambda: "answer to: next work" in self.w("answer", "a"))
        self.assertIn("answer to: first", self.w("answer", "--stored", "1"))

    def test_next_goes_out_by_itself(self):
        """Also to a claude that nothing was said to, without any record of its context."""
        self.new()
        self.w("send", "a", "--to", "claude", "--start")
        said = json.loads(self.w("next", text=json.dumps({"command_args": "%1 do 'this' $HOME"})))
        self.assertIn("order 1 is registered for 1:a (w1)", said["hookSpecificOutput"]["additionalContext"])
        self.until(lambda: not self.worker("a")["orders"] and self.worker("a")["state"] == "claude idle")
        self.assertTrue(self.w("answer", "a").rstrip().endswith("answer to: do 'this' $HOME"))  # nothing was said to the servant

    def said_to_the_servant(self, *talk):
        """A conversation of the servant: (type, text) of each record. Return what the hook gets of it."""
        path = self.dir / "claude/projects/s/the-servant.jsonl"
        path.parent.mkdir(parents=True)
        path.write_text("".join(json.dumps(
            {"type": "user", "origin": {"kind": "human"}, "message": {"content": text}} if who == "user" else
            {"type": "assistant", "message": {"id": str(n), "stop_reason": "end_turn", "content": [{"type": "text", "text": text}]}})
            + "\n" for n, (who, text) in enumerate(talk)))
        return {"session_id": "the-servant"}

    def test_next_brings_what_was_said_to_the_servant(self):
        given_by = self.said_to_the_servant(
            ("user", "an old matter"), ("servant", "an old answer"), ("user", "look at it"), ("servant", "1. Fix it? 2. Test it?"),
            ("user", "/servant:next %9 1. ok"), ("servant", "registered"), ("user", "/servant:next %1 2. no"))
        self.new("a", "--claude", text="first")
        self.until(lambda: self.worker("a")["state"] == "claude idle")
        self.assertIn("A copy of what was said here", self.w("next", text=json.dumps({"command_args": "%1 2. no", **given_by})))
        self.until(lambda: not self.worker("a")["orders"] and self.worker("a")["state"] == "claude idle")
        [copy] = (self.state / "requests").glob("*-next-1.md")
        self.assertIn(f"answer to: 2. no\n\n[Added by the servant. The user's words end above this line.] What was said to the servant "
                      f"before this request is in {copy}.", self.w("answer", "a"))
        text = copy.read_text()
        self.assertIn("<user>\nlook at it\n</user>\n\n<servant>\n1. Fix it? 2. Test it?\n</servant>", text)
        self.assertIn("<user>\n/servant:next %9 1. ok\n</user>\n\n<servant>\nregistered\n</servant>\n\nWhat was said before", text)
        self.assertNotIn("old", text)
        self.assertEqual(copy.stat().st_mode & 0o777, 0o600)

    def test_next_sends_a_command_as_it_is(self):
        given_by = self.said_to_the_servant(("user", "the word is blue"), ("servant", "blue" * 6000))
        self.new()
        self.w("next", text=json.dumps({"command_args": "%1 /greet that word", **given_by}))
        self.until(lambda: not self.worker("a")["orders"] and self.worker("a")["state"] == "claude idle")
        self.assertTrue(self.w("answer", "a").rstrip().endswith("answer to: /greet that word"))
        [copy] = (self.state / "requests").glob("*.md")
        self.assertIn("characters before this are left out", copy.read_text())
        self.assertLess(len(copy.read_text()), 21500)

    def fill(self, percent, tokens=110000):
        """What the status line of the claude in worker a does when its context is that full."""
        status = json.dumps({"session_id": self.worker("a")["claude_session"],
                             "context_window": {"used_percentage": percent, "total_input_tokens": tokens}})
        p = subprocess.run([ROOT / "bin/servant-context"], input=status, env=self.env, capture_output=True, text=True, timeout=10)
        self.assertEqual((p.stdout, p.stderr), (status, ""))

    def test_a_full_context_is_handed_off(self):
        self.new("a", "--claude", text="long work")
        self.until(lambda: self.worker("a")["state"] == "claude idle")
        self.fill(55)
        self.assertIn("the context is 55% full", self.w("send", "a", "--to", "claude", text="go on"))
        self.until(lambda: not self.worker("a")["orders"], 60)
        self.until(lambda: "answer to: go on" in self.w("answer", "a"))
        self.assertEqual(len(list((self.state / "handoffs").glob("*.md"))), 1)
        self.assertIn("answer to: long work", self.w("answer", "--stored", "1"))

    def test_the_mark_comes_back_with_a_new_tmux_server(self):
        self.new()
        saved = self.dir / "saved"
        saved.write_text("window\tx\n")
        run = lambda *a: subprocess.run([ROOT / "bin/servant-resurrect", *a, saved], env=self.env, check=True, timeout=10)
        run("save")
        self.tmux("kill-server")
        time.sleep(0.5)
        self.tmux("-f", "/dev/null", "new-session", "-d", "-s", "my work", "-n", "home", "-c", str(self.dir))
        self.tmux("new-window", "-d", "-n", "zsh", "-c", str(self.dir / "work"))
        time.sleep(1)
        self.assertEqual(self.worker("a")["state"], "no window")
        run("restore")
        self.assertEqual(self.worker("a")["state"], "zsh")
        self.assertEqual(self.shown(self.worker("a")["pane"]), "1:+a")

    def shown(self, window, current=False):
        """The window as the status line shows it."""
        return self.tmux("display-message", "-p", "-t", window, "#{T:window-status-%sformat}" % ("current-" if current else ""))

    def test_the_mark_in_the_status_line_needs_no_tmux_conf(self):
        self.new()
        pane, home = self.worker("a")["pane"], self.env["TMUX_PANE"]
        self.assertEqual((self.shown(pane), self.shown(pane, True)), ("1:+a", "1:+a"))
        self.assertEqual(self.shown(home), "0:home*")
        self.assertIn("a", self.names())
        for text in ("-", "● ", "%H", "#W", "a,b}", ";", "#[fg=red]w#[default]"):
            self.env["SERVANT_WINDOW_MARK"] = text
            self.w("list")
            self.assertEqual(self.shown(pane), f"1:{text}a")
        self.env["SERVANT_WINDOW_MARK"] = ""
        self.w("list")
        self.assertEqual(self.shown(pane), "1:a")
        self.w("new", "b", "--dir", str(self.dir / "work"), "--purpose", "test")
        self.assertEqual(self.shown(self.worker("b")["pane"]), "2:b")
        del self.env["SERVANT_WINDOW_MARK"]
        self.w("list")
        self.assertEqual(self.shown(pane), "1:+a")
        self.w("release", "a")
        self.assertEqual(self.tmux("show-options", "-w", "-t", pane), "@manual-rename 1\nautomatic-rename off")

    def test_the_mark_follows_the_format_of_the_user(self):
        self.new()
        pane, mark, context = self.worker("a")["pane"], "#{@servant-mark}", "#{@servant-context}"
        for theme, expected in (
                ("#I:#W#F;", f"#I:{mark}#W{context}#F;"),
                ("#I ##W #{=5:window_name}", f"#I ##W {mark}#{{=5:window_name}}{context}"),
                ("#I:#{?#{m:#W,zsh},#(basename (x) #{pane_current_path}),#W}#F", f"#I:{mark}#{{?#{{m:#W,zsh}},#(basename (x) #{{pane_current_path}}),#W}}{context}#F"),
                ("#[fg=#{?#{m:s*,#W},red,blue}]#I #(echo (#I) #W)", f"#[fg=#{{?#{{m:s*,#W}},red,blue}}]#I {mark}#(echo (#I) #W){context}"),
                ("#I window_name", f"{mark}#I window_name{context}"),
                ("", mark + context)):
            self.tmux("set-option", "-gw", "window-status-format", re.sub(";$", r"\;", theme))
            self.w("list")
            self.assertEqual(self.tmux("show-options", "-wv", "-t", pane, "window-status-format"), expected)
            self.assertEqual(self.tmux("show-options", "-gwv", "window-status-format"), theme)
        # A format that has a mark of servant already is shown as it is.
        for theme, expected in (("#I:#{?@servant-window,!,}#W", "1:!a"), (f"{mark}#I:#W", "+1:a")):
            self.tmux("set-option", "-gw", "window-status-format", theme)
            self.w("list")
            self.assertEqual(self.tmux("show-options", "-wqv", "-t", pane, "window-status-format"), "")
            self.assertEqual(self.shown(pane), expected)
        self.tmux("set-option", "-w", "-t", pane, "window-status-format", "mine")
        self.w("release", "a")
        self.assertEqual(self.shown(pane), "mine")

    def test_the_status_line_shows_how_full_the_context_is(self):
        self.new("a", "--claude", text="first")
        pane = self.worker("a")["pane"]
        self.assertEqual(self.shown(pane), "1:+a")
        self.fill(0, 0)  # nothing was said yet
        self.w("list")
        self.assertEqual(self.shown(pane), "1:+a")
        self.fill(17.6)
        self.assertIn("1:a (w1): claude idle", self.w("watch", "--interval", "0.2"))
        self.assertEqual((self.shown(pane), self.shown(pane, True)), ("1:+a(18%)", "1:+a(18%)"))
        self.assertIn("a", self.names())
        self.assertIn("1:a (w1): claude idle", self.w("read", ":1:+a(18%)"))
        self.env["SERVANT_WINDOW_MARK"] = ""
        self.w("list")
        self.assertEqual(self.shown(pane), "1:a(18%)")
        self.w("queue", "a", "--to", "claude", "--clear", text="next work")
        self.w("send", "a", "--queued")
        self.w("list")
        self.assertEqual(self.shown(pane), "1:a")  # another conversation
        self.fill(3)
        self.w("list")
        self.assertEqual(self.shown(pane), "1:a(3%)")
        self.until(lambda: self.worker("a")["state"] == "claude idle")
        self.w("send", "a", "--to", "claude", text="/exit")
        self.w("list")
        self.assertEqual(self.shown(pane), "1:a")

    def test_the_window_shows_the_fuller_of_two_workers_and_release_takes_it_away(self):
        self.new("a", "--claude", text="first")
        self.fill(30)
        pane = self.worker("a")["pane"]
        mine = self.tmux("split-window", "-P", "-F", "#{pane_id}", "-t", pane)  # the active pane now
        self.w("list")
        self.assertEqual(self.shown(mine), "1:+a(30%)")
        self.w("adopt", mine, "--purpose", "p")
        self.w("list")
        self.assertEqual(self.shown(mine), "1:+a(30%)")
        self.w("release", "w1")
        self.w("list")
        self.assertEqual(self.shown(mine), "1:+a")  # only zsh runs in the other one
        self.w("release", "w2")
        self.assertEqual(self.tmux("show-options", "-w", "-t", pane), "@manual-rename 1\nautomatic-rename off")

    def test_a_window_closed_after_the_last_save_comes_back_as_a_worker(self):
        self.new()
        saved = self.dir / "saved"
        saved.write_text("window\tx\n")
        run = lambda *a: subprocess.run([ROOT / "bin/servant-resurrect", *a, saved], env=self.env, check=True, timeout=10)
        run("save")
        self.w("close", "a")
        self.assertEqual(self.worker("a")["state"], "finished")
        self.tmux("kill-server")
        time.sleep(0.5)
        self.tmux("-f", "/dev/null", "new-session", "-d", "-s", "my work", "-n", "home", "-c", str(self.dir))
        self.tmux("new-window", "-d", "-n", "zsh", "-c", str(self.dir / "work"))
        time.sleep(1)
        run("restore")
        self.assertEqual(self.worker("a")["state"], "zsh")
        self.w("close", "a")

    def names(self):
        return self.tmux("list-windows", "-a", "-F", "#W").splitlines()

    def refused(self, why, name="a", code=5):
        """`close` prints the reason, and window, record and queue stay as they were."""
        before = self.worker(name)
        self.assertIn(why, self.w("close", name, code=code))
        after = self.worker(name)
        for key in ("pane", "finished_at", "orders"):
            self.assertEqual(before[key], after[key])
        self.assertIsNotNone(after["pane"])
        self.assertIsNone(after["finished_at"])

    def with_claude(self, text="first"):
        """A worker whose claude has answered; return its session file."""
        self.new("a", "--claude", text=text)
        self.until(lambda: self.worker("a")["state"] == "claude idle")
        [file] = (self.dir / "claude/sessions").iterdir()
        return file

    def test_close_ends_a_window_with_only_zsh(self):
        self.new()
        self.new("b")
        self.assertIn("1:a (w1) closed, only zsh ran there, its screen is not stored", self.w("close", ":1:a"))
        self.assertEqual(self.names(), ["home", "b"])
        self.assertEqual(self.worker("a")["state"], "finished")
        self.assertIn("  closed", self.w("show", "a"))
        self.assertIn("w1 is finished", self.w("close", "a", code=1))
        self.assertIn("write the name too", self.w("close", ":1", code=2))  # b has this number now
        self.assertEqual(self.names(), ["home", "b"])

    def test_close_stores_the_conversation_for_restore(self):
        file = self.with_claude()
        session = json.loads(file.read_text())["sessionId"]
        self.assertIn("closed, its conversation is stored 1\n", self.w("close", "a"))
        self.assertEqual(self.names(), ["home"])
        self.assertNotEqual(subprocess.run(["ps", "-p", file.stem], capture_output=True).returncode, 0)
        self.assertIn("answer to: first", self.w("answer", "--stored", "1"))
        self.assertIn("stored 1", self.w("answer", "a", "--list"))
        self.assertIn("1:back (w2) restored", self.w("restore", "1", "back"))
        started = [json.loads(f.read_text())["argv"] for f in file.parent.iterdir()]
        self.assertIn(["--resume", session], started)

    def test_close_of_a_claude_that_was_told_nothing(self):
        self.new()
        self.w("send", "a", "--to", "claude", "--start")
        self.assertIn("nothing was said to its claude", self.w("close", "a"))
        self.assertEqual(self.names(), ["home"])

    def test_close_refuses_while_an_order_waits(self):
        self.new()
        self.w("queue", "a", "--to", "zsh", text="ls")
        self.refused("order 1 for zsh: ls")

    def test_close_refuses_a_claude_that_is_not_done(self):
        file = self.with_claude()
        idle = json.loads(file.read_text())
        for status, why in (("busy", "claude busy"), ("waiting", "claude waiting: permission"), ("shell", "a background command of claude")):
            file.write_text(json.dumps({**idle, "status": status, "waitingFor": "permission" if status == "waiting" else None}))
            self.refused(why)
        file.write_text(json.dumps(idle))
        self.tmux("send-keys", "-t", self.worker("a")["pane"], "-l", "a draft")
        time.sleep(0.5)
        self.refused("unsent text in the input line: adraft")
        self.assertIn("nothing is stored", self.w("answer", "a", "--list"))

    def test_close_refuses_a_claude_that_is_starting(self):
        self.new()
        self.w("send", "a", "--to", "zsh", text="(exec -a claude sleep 30)")
        time.sleep(0.5)
        self.refused("claude without a session is running there")

    def test_close_refuses_when_the_conversation_cannot_be_stored(self):
        self.with_claude()
        [path] = (self.dir / "claude/projects/p").iterdir()
        path.write_text(path.read_text().replace('"assistant"', '"a new format"'))
        self.refused("the last answer cannot be read")

    def test_close_refuses_commands_in_zsh(self):
        self.new()
        pane = self.worker("a")["pane"]
        self.w("send", "a", "--to", "zsh", text="sleep 31")
        time.sleep(0.5)
        self.refused("sleep is running there")
        self.tmux("send-keys", "-t", pane, "C-z")
        time.sleep(1)
        self.refused("in the background of zsh there is still: sleep")
        self.tmux("send-keys", "-t", pane, "kill %1; fg; read line", "Enter")  # a builtin that waits, inside zsh
        time.sleep(1)
        self.refused("zsh reports no input line")

    def test_close_refuses_unsent_text_and_copy_mode(self):
        self.new()
        pane = self.worker("a")["pane"]
        self.tmux("send-keys", "-t", pane, "-l", "draft")
        time.sleep(0.5)
        self.refused("unsent text in the input line: 5 characters")
        self.tmux("send-keys", "-t", pane, "C-u")
        self.tmux("copy-mode", "-t", pane)
        time.sleep(0.5)
        self.refused("copy mode")
        self.tmux("send-keys", "-t", pane, "-X", "cancel")
        self.tmux("send-keys", "-t", pane, "true", "Enter")  # what the user ran since the last send is no obstacle
        time.sleep(1)
        self.w("close", "a")

    def test_close_refuses_a_zsh_that_cannot_tell_its_input(self):
        self.tmux("new-window", "-d", "-n", "bare", "zsh -f")
        time.sleep(1)
        self.w("adopt", "bare", "--purpose", "p")
        self.refused("it has not loaded servant.plugin.zsh", "bare")
        self.tmux("send-keys", "-t", self.worker("bare")["pane"], "exec zsh", "Enter")
        time.sleep(2)
        self.w("close", "bare")

    def test_close_refuses_windows_that_are_not_its_own_to_end(self):
        self.tmux("new-window", "-d", "-n", "mine")
        self.assertIn("the user's window, not a worker", self.w("close", ":1:mine", code=3))
        self.tmux("new-session", "-d", "-s", "other", "-n", "only")
        time.sleep(1)
        self.w("adopt", "only", "--purpose", "p")
        self.refused("the last window of the tmux session other", "only")
        home, self.env["TMUX_PANE"] = self.env["TMUX_PANE"], self.tmux("display-message", "-p", "-t", "my work:1", "#{pane_id}")
        self.w("adopt", "home", "--purpose", "p")
        self.env["TMUX_PANE"] = home
        self.refused("the servant's own window", "home", code=2)
        self.assertEqual(sorted(self.names()), ["home", "mine", "only"])

    def test_close_leaves_the_panes_of_the_user(self):
        self.new()
        pane = self.worker("a")["pane"]
        mine = self.tmux("split-window", "-d", "-P", "-F", "#{pane_id}", "-t", pane)
        self.assertIn("the window stays open with its other panes", self.w("close", "a"))
        self.assertEqual(self.tmux("list-panes", "-t", mine, "-F", "#{pane_id}"), mine)
        self.assertEqual(self.tmux("show-options", "-w", "-t", mine), "@manual-rename 1\nautomatic-rename off")
        self.assertEqual(self.w("list"), "no workers\n")

    def test_close_looks_again_right_before_the_end(self):
        """The user starts to type after the first look."""
        self.with_claude()
        code = f"""
import subprocess, sys, time
from importlib.machinery import SourceFileLoader
from importlib.util import module_from_spec, spec_from_loader
sys.dont_write_bytecode = True
loader = SourceFileLoader("worker", {str(WORKER)!r})
worker = module_from_spec(spec_from_loader("worker", loader))
loader.exec_module(worker)
look = worker.closable
def once(con, key):
    worker.closable, found = look, look(con, key)
    subprocess.run(["tmux", "send-keys", "-t", found[1]["pane_id"], "-l", "wait"], check=True)
    time.sleep(0.5)
    return found
worker.closable = once
sys.argv = ["servant-worker", "close", "a"]
worker.main()
"""
        p = subprocess.run([sys.executable, "-c", code], env=self.env, capture_output=True, text=True, timeout=60)
        self.assertEqual(p.returncode, 5, p.stderr)
        self.assertIn("unsent text in the input line: wait", p.stderr)
        self.assertEqual(self.worker("a")["state"], "claude idle")

    def test_watch_removes_only_its_own_old_files(self):
        self.new()
        dead, own, other = self.state / "zle/999999", self.state / "context/old", self.dir / "other/old"
        for path in (dead, own, other):
            path.parent.mkdir(exist_ok=True)
            path.write_text("3\n")
            os.utime(path, (0, 0))

        def watch(done):
            p = subprocess.Popen([str(WORKER), "watch", "--interval", "0.2"], env=self.env, stdout=subprocess.DEVNULL)
            self.addCleanup(p.wait)
            self.addCleanup(p.kill)
            self.until(lambda: not done.exists())
            time.sleep(0.5)
            p.kill()
            p.wait()
        self.env["SERVANT_CONTEXT_DIR"] = str(other.parent)
        watch(dead)
        self.assertTrue(other.exists() and own.exists())
        del self.env["SERVANT_CONTEXT_DIR"]
        watch(own)
        self.assertTrue(list((self.state / "zle").iterdir()))


class Places(unittest.TestCase):
    """`locate` and `clone`. The server of the repositories is a directory that git takes for https://example.org."""
    def setUp(self):
        self.dir = Path(tempfile.mkdtemp(prefix="servant-")).resolve()
        self.addCleanup(shutil.rmtree, self.dir)
        self.space = self.dir / "workspace"
        self.env = {"PATH": os.environ["PATH"], "HOME": str(self.dir), "SERVANT_STATE_DIR": str(self.dir / "state"), "SERVANT_WORKSPACE_DIR": "",
                    "GIT_CONFIG_NOSYSTEM": "1", "PYTHONDONTWRITEBYTECODE": "1"}
        (self.dir / ".gitconfig").write_text(
            f'[url "file://{self.dir}/server/"]\n\tinsteadOf = https://example.org/\n[user]\n\tname = t\n\temail = t@example.org\n'
            "[init]\n\tdefaultBranch = main\n[uploadpack]\n\tallowFilter = true\n")

    def git(self, *args):
        return subprocess.run(["git", *map(str, args)], env=self.env, check=True, capture_output=True, text=True, timeout=20).stdout.strip()

    def repo(self, path, origin=None):
        self.git("init", "-q", path)
        self.git("-C", path, "commit", "-q", "--allow-empty", "-m", "first")
        if origin:
            self.git("-C", path, "remote", "add", "origin", origin)
        return path

    def w(self, *args, code=0):
        # From the python of the tests: the shim of a version manager needs the real HOME.
        p = subprocess.run([sys.executable, str(WORKER), *args], env=self.env, capture_output=True, text=True, timeout=30)
        self.assertEqual(p.returncode, code, f"{args}: {p.stdout}{p.stderr}")
        return p.stdout + p.stderr

    def found(self, place):
        return Path(self.w("locate", place).partition("\t")[0])

    def had_a_worker(self, path):
        self.w("locate", "/")
        self.w("locate", "nothing", code=3)  # makes the ledger
        with contextlib.closing(sqlite3.connect(self.dir / "state/servant.db")) as con, con:
            con.execute("INSERT INTO workers (name, dir, origin, purpose, created_at) VALUES ('a', ?, 'servant', 'p', '')", (str(path),))

    def test_a_repository_by_every_way_to_name_it(self):
        app = self.repo(self.space / "team/app", "git@github.com:Owner/App.git")
        for place in ("app", "team/app", "owner/app", "https://github.com/owner/app/pull/5#discussion", "github.com/owner/app",
                      "https://user:secret@github.com/owner/app.git", "ssh://git@github.com/owner/app", str(app), f"{app}/", "~/workspace/team/app"):
            self.assertEqual(self.found(place), app, place)
        self.assertIn("\tclone, on branch main\n", self.w("locate", "app"))
        for place in ("other/app", "https://gitlab.com/owner/app"):
            self.w("locate", place, code=3)
        self.assertIn("its owner or URL is needed", self.w("locate", "nowhere", code=3))
        for place in ("/weekly", "~/nowhere", "two words", ""):
            self.w("locate", place, code=2)

    def test_the_groups_of_gitlab(self):
        lib = self.repo(self.space / "lib", "https://gitlab.example.org/a/b/lib.git")
        self.assertEqual(self.found("https://gitlab.example.org/a/b/lib/-/merge_requests/3"), lib)
        self.w("locate", "https://gitlab.example.org/a/b", code=3)

    def test_the_directory_under_another_name_and_a_fork(self):
        mine = self.repo(self.space / "mine", "https://github.com/me/tool")
        self.git("-C", mine, "remote", "add", "upstream", "https://github.com/them/tool")
        for place in ("tool", "me/tool", "them/tool"):
            self.assertEqual(self.found(place), mine)
        theirs = self.repo(self.space / "theirs", "https://github.com/them/tool")
        self.assertEqual(self.found("them/tool"), theirs)

    def test_two_of_one_name_are_left_to_the_user(self):
        for owner in ("one", "two"):
            self.repo(self.space / owner / "tap", f"https://github.com/{owner}/tap")
        out = self.w("locate", "tap", code=4)
        self.assertIn(f"{self.space}/one/tap\tclone", out)
        self.assertIn(f"{self.space}/two/tap\tclone", out)
        self.assertEqual(self.found("two/tap"), self.space / "two/tap")

    def test_the_clone_goes_before_its_worktrees(self):
        app = self.repo(self.space / "app", "https://github.com/owner/app")
        fix = self.space / "app-fix"
        self.git("-C", app, "worktree", "add", "-q", fix)
        self.had_a_worker(fix)
        self.assertEqual(self.found("owner/app"), app)
        self.assertEqual(self.found("app"), app)
        self.assertIn(f"{fix}\tgit worktree, had a worker, on branch app-fix", self.w("locate", "app-fix"))

    def test_a_bare_repository_only_without_a_clone(self):
        source = self.repo(self.dir / "source")
        bare = self.space / "app.git"
        self.git("clone", "-q", "--bare", source, bare)
        self.git("-C", bare, "remote", "set-url", "origin", "https://github.com/owner/app")
        self.git("-C", bare, "worktree", "add", "-q", bare / "fix")
        for place in ("app", "owner/app"):
            self.assertIn(f"{bare}\tbare repository", self.w("locate", place))
        clone = self.repo(self.space / "app", "https://github.com/owner/app")
        self.assertEqual(self.found("owner/app"), clone)

    def test_directories_of_earlier_workers_outside_the_workspace(self):
        repo = self.repo(self.dir / "notes", "https://github.com/me/notes")
        part = repo / "deep/er/trading"
        part.mkdir(parents=True)
        self.w("locate", "trading", code=3)
        self.had_a_worker(part)
        self.assertIn(f"{part}\tdirectory, had a worker", self.w("locate", "trading"))
        self.assertEqual(self.found("me/notes"), repo)
        shutil.rmtree(part)
        self.w("locate", "trading", code=3)

    def test_clone(self):
        source = self.repo(self.dir / "server/owner/app")
        (source / "file").write_text("old\n")
        self.git("-C", source, "add", "file")
        self.git("-C", source, "commit", "-q", "-m", "second")
        self.env["SERVANT_WORKSPACE_DIR"] = "~/else where"
        app = self.dir / "else where/app"
        self.assertEqual(self.w("clone", "https://user:secret@example.org/owner/app/pull/5"), f"{app}\tcloned now, on branch main\n")
        self.assertEqual((app / "file").read_text(), "old\n")
        self.assertEqual(self.git("-C", app, "rev-list", "--count", "HEAD"), "2")
        self.assertEqual(self.git("-C", app, "config", "remote.origin.url"), "https://example.org/owner/app")
        self.assertEqual(self.git("-C", app, "config", "remote.origin.partialclonefilter"), "blob:none")
        self.assertEqual(self.w("clone", "https://example.org/owner/app"), f"{app}\tclone, on branch main\n")  # not a second time
        self.assertEqual([p.name for p in app.parent.iterdir()], ["app"])

    def test_clone_leaves_what_is_there_alone(self):
        self.repo(self.dir / "server/owner/app")
        (self.space / "app").mkdir(parents=True)
        (self.space / "app/mine").write_text("x")
        self.assertIn("is there already", self.w("clone", "https://example.org/owner/app", code=1))
        self.assertIn("nothing cloned, git clone", self.w("clone", "https://example.org/owner/none", code=1))
        for place in ("app", "--upload-pack=x/y", "https://example.org/../..", "ext::sh -c x"):
            self.w("clone", *(["--"] if place[0] == "-" else []), place, code=2)
        self.assertEqual([str(p.relative_to(self.space)) for p in sorted(self.space.rglob("*"))], ["app", "app/mine"])


class Instructions(unittest.TestCase):
    def test_prints_the_file_of_the_user(self):
        with tempfile.TemporaryDirectory() as d:
            env = {**os.environ, "XDG_CONFIG_HOME": d}
            run = lambda: subprocess.run([str(WORKER), "instructions"], env=env, capture_output=True, text=True, timeout=10).stdout
            self.assertEqual(run(), "None.\n")
            (Path(d) / "servant").mkdir()
            (Path(d) / "servant/instructions.md").write_text("Report in French.\n")
            self.assertEqual(run(), "Report in French.\n")


if __name__ == "__main__":
    unittest.main()
