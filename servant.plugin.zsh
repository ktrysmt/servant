# servant: one Claude Code session that runs the others in your tmux windows.
# https://github.com/ktrysmt/servant
#
# Loading defines the `servant` command and, in an interactive zsh inside tmux, hooks that
# tell servant-worker two things tmux cannot:
#   - the last command of a worker pane, in its pane option @servant-last:
#     "<start time> <command without whitespace> <exit status>"
#   - how many characters are in the input line, in <state dir>/zle/<pid of this zsh>.
#     Only the number is written, never the text. "-" means that no line is being edited.

() {
  builtin emulate -L zsh
  local -r plugin_dir=${1:a:h}

  (( $+functions[servant_plugin_unload] )) && servant_plugin_unload
  typeset -g _servant_root=$plugin_dir
  (( $+functions[servant] )) && unfunction servant
  autoload -Uz $plugin_dir/functions/servant

  function servant_plugin_unload() {
    builtin emulate -L zsh
    if (( $+functions[_servant_precmd] )); then
      autoload -Uz add-zsh-hook add-zle-hook-widget
      add-zsh-hook -d preexec _servant_preexec
      add-zsh-hook -d precmd _servant_precmd
      add-zsh-hook -d zshexit _servant_zshexit
      add-zle-hook-widget -d line-init _servant_line_init
      add-zle-hook-widget -d line-pre-redraw _servant_line_changed
      add-zle-hook-widget -d line-finish _servant_line_finish
      zle -D _servant_line_init _servant_line_changed _servant_line_finish 2>/dev/null
      _servant_zshexit
      unfunction _servant_preexec _servant_precmd _servant_zshexit \
        _servant_line_init _servant_line_changed _servant_line_finish _servant_line_write
    fi
    unset _servant_root _servant_command _servant_line _servant_line_file
    unfunction servant servant_plugin_unload 2>/dev/null
  }

  [[ -o interactive && -n $TMUX && -n $TMUX_PANE ]] || return 0
  zmodload zsh/zle zsh/datetime && zmodload -F zsh/files b:zf_mkdir b:zf_rm || return 1

  typeset -g _servant_command=
  typeset -g _servant_line=
  typeset -g _servant_line_file=${SERVANT_STATE_DIR:-${XDG_STATE_HOME:-$HOME/.local/state}/servant}/zle/$$

  function _servant_preexec() {
    builtin emulate -L zsh
    # servant-worker compares the same number of characters: COMMAND_LIMIT
    _servant_command="$EPOCHSECONDS ${${1//[[:space:]]/}[1,500]}"
  }

  # Costs one tmux call per command in a pane that is not a worker.
  function _servant_precmd() {
    local ret=$?
    builtin emulate -L zsh
    local command=$_servant_command
    _servant_command=
    [[ -n $command ]] || return 0
    [[ -n "$(command tmux show-options -pqv -t $TMUX_PANE @servant-id 2>/dev/null)" ]] || return 0
    command tmux set-option -p -t $TMUX_PANE @servant-last "$command $ret" 2>/dev/null
    return 0
  }

  function _servant_line_write() {
    [[ $1 == $_servant_line ]] && return 0
    [[ -d ${_servant_line_file:h} ]] || zf_mkdir -p -m 700 ${_servant_line_file:h} 2>/dev/null
    { print -r -- $1 >| $_servant_line_file } 2>/dev/null && _servant_line=$1
    return 0
  }
  function _servant_line_changed() {
    builtin emulate -L zsh
    _servant_line_write $(( $#PREBUFFER + $#BUFFER ))
  }
  function _servant_line_init() {
    builtin emulate -L zsh
    _servant_line=  # write it again even when the number is the same: the file may be gone
    _servant_line_changed
  }
  function _servant_line_finish() {
    builtin emulate -L zsh
    _servant_line_write -
  }
  function _servant_zshexit() {
    builtin emulate -L zsh
    zf_rm -f $_servant_line_file 2>/dev/null
    return 0
  }

  autoload -Uz add-zsh-hook add-zle-hook-widget
  add-zsh-hook preexec _servant_preexec
  add-zsh-hook precmd _servant_precmd
  add-zsh-hook zshexit _servant_zshexit
  zle -N _servant_line_init
  zle -N _servant_line_changed
  zle -N _servant_line_finish
  add-zle-hook-widget line-init _servant_line_init
  add-zle-hook-widget line-pre-redraw _servant_line_changed
  add-zle-hook-widget line-finish _servant_line_finish
  # Loaded while a line is already being edited, as zsh-defer does.
  if zle; then zle _servant_line_init; fi
  return 0
} "${ZERO:-${${0:#$ZSH_ARGZERO}:-${(%):-%N}}}"
