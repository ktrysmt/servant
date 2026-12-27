# Loads servant.plugin.zsh in a window that servant-worker creates for bin/servant, so that the
# user's .zshrc needs no line for it. servant-worker sets ZDOTDIR to this directory, and
# SERVANT_USER_ZDOTDIR to the value ZDOTDIR would have had, if any.
#
# Only this file is ever read from here: it puts ZDOTDIR back at once, so zsh takes every later
# startup file from the user's own place. The same way as
# https://github.com/kovidgoyal/kitty/blob/master/shell-integration/zsh/.zshenv
#
# No emulate, no options, and only quoted or builtin words: the user's .zshenv runs in between.

'builtin' 'typeset' -g _servant_zdotdir="${${(%):-%x}:A:h}"
if [[ -n "${SERVANT_USER_ZDOTDIR+set}" && "${SERVANT_USER_ZDOTDIR:A}" != "$_servant_zdotdir" ]]; then
  'builtin' 'export' ZDOTDIR="$SERVANT_USER_ZDOTDIR"
else
  'builtin' 'unset' ZDOTDIR
fi
'builtin' 'unset' SERVANT_USER_ZDOTDIR

{
  # Like zsh itself: a missing or unreadable file is no error, and an empty ZDOTDIR is "/".
  [[ ! -r "${ZDOTDIR-$HOME}/.zshenv" ]] || 'builtin' 'source' "${ZDOTDIR-$HOME}/.zshenv"
} always {
  if [[ -o interactive ]]; then
    # At the first prompt, after .zshrc: that may set ZLE widgets without regard to those of others.
    function _servant_load() {
      builtin emulate -L zsh
      local -r plugin=${_servant_zdotdir:h}/servant.plugin.zsh
      precmd_functions=(${precmd_functions:#_servant_load})
      unset _servant_zdotdir
      unfunction _servant_load
      (( $+functions[_servant_precmd] )) || builtin source $plugin
    }
    'builtin' 'typeset' -ga precmd_functions
    precmd_functions+=(_servant_load)
  else
    # tmux runs default-command with `$SHELL -c`: the interactive zsh is still to come.
    if [[ "${(t)ZDOTDIR-}" == *export* ]]; then
      'builtin' 'export' SERVANT_USER_ZDOTDIR="$ZDOTDIR"
    fi
    'builtin' 'export' ZDOTDIR="$_servant_zdotdir"
    'builtin' 'unset' _servant_zdotdir
  fi
}
