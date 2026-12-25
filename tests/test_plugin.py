"""How servant.plugin.zsh loads and unloads, in a clean zsh."""
import subprocess
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
PLUGIN = ROOT / "servant.plugin.zsh"


def zsh(code, *options):
    return subprocess.run(["zsh", "-f", *options, "-c", code, "zsh", str(PLUGIN)], capture_output=True, text=True,
                          timeout=20, env={"PATH": "/usr/bin:/bin:/usr/local/bin:/opt/homebrew/bin", "HOME": "/nonexistent",
                                           "TMUX": "/nonexistent,1,0", "TMUX_PANE": "%0"})


class Loading(unittest.TestCase):
    def quiet(self, code, *options):
        p = zsh(code, *options)
        self.assertEqual((p.returncode, p.stdout, p.stderr), (0, "", ""))

    def test_loads_silently_under_any_options(self):
        for options in ("", "setopt ksharrays shwordsplit globsubst;", "setopt nofunctionargzero posixargzero;",
                        "setopt nounset warncreateglobal;"):
            for mode in ((), ("-i",)):
                with self.subTest(options=options, mode=mode):
                    self.quiet(f'{options} source "$1"; source "$1"; [[ "$functions[servant]" != "" ]]', *mode)

    def test_hooks_only_in_an_interactive_zsh_in_tmux(self):
        self.quiet('source "$1"; (( ! $+functions[_servant_precmd] ))')
        self.quiet('unset TMUX; source "$1"; (( ! $+functions[_servant_precmd] ))', "-i")
        self.quiet('source "$1"; (( $+functions[_servant_precmd] ))', "-i")

    def test_unload_leaves_nothing(self):
        self.quiet('source "$1"; servant_plugin_unload; source "$1"; servant_plugin_unload; '
                   '[[ -z ${(M)${(k)functions}:#*servant*} && -z ${(M)${(k)parameters}:#*servant*} '
                   '&& -z ${(M)${(k)widgets}:#*servant*} && -z ${(M)preexec_functions:#*servant*} '
                   '&& -z ${(M)precmd_functions:#*servant*} && -z ${(M)zshexit_functions:#*servant*} ]]', "-i")

    def test_replaces_a_servant_function_from_elsewhere(self):
        p = zsh('servant() { print old }; source "$1"; servant help')
        self.assertTrue(p.stdout.startswith("usage: servant"), p)

    def test_usage_errors(self):
        for args in ("bogus", "--model", "start more"):
            self.assertEqual(zsh(f'source "$1"; servant {args}').returncode, 2, args)

    def test_needs_tmux(self):
        p = zsh('source "$1"; unset TMUX; commands[claude]=/bin/true; servant')
        self.assertEqual((p.returncode, p.stderr), (1, "servant: run it inside tmux\n"))


if __name__ == "__main__":
    unittest.main()
