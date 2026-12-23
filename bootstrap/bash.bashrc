PS1='\[\e[32m\]\w\[\e[0m\] \$ '
HISTFILE="$HOME/.bash_history"
HISTSIZE=2000
shopt -s checkwinsize histappend
alias ll='ls -la'
export LANG="${LANG:-en_US.UTF-8}"
# Scripts com "#!/usr/bin/env ..." (npm, node) precisam do kodaq-exec.
_exec="$PREFIX/lib/libkodaq-exec.so"
if [ -f "$_exec" ] && [ "${LD_PRELOAD-}" != "$_exec" ] && LD_PRELOAD="$_exec" "$PREFIX/bin/bash" --norc -c : 2>/dev/null; then
  export LD_PRELOAD="$_exec"
  # o shell interativo reinicia para já nascer com o carregador
  case $- in *i*) exec "$PREFIX/bin/bash" ;; esac
fi
unset _exec
# pip compilando do código-fonte usa o clang do Kodaq.
if [ -x "$PREFIX/bin/clang" ]; then
  export CC=clang CXX=clang++ LDSHARED="clang -shared" LDCXXSHARED="clang++ -shared"
fi
