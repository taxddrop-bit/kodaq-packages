PS1='\[\e[32m\]\w\[\e[0m\] \$ '
HISTFILE="$HOME/.bash_history"
HISTSIZE=2000
shopt -s checkwinsize histappend
alias ll='ls -la'
export LANG="${LANG:-en_US.UTF-8}"
# Scripts com "#!/usr/bin/env ..." (npm, node) precisam do termux-exec.
[ -f "$PREFIX/lib/libtermux-exec.so" ] && export LD_PRELOAD="$PREFIX/lib/libtermux-exec.so"
# pip compilando do código-fonte usa o clang do Kodaq.
if [ -x "$PREFIX/bin/clang" ]; then
  export CC=clang CXX=clang++ LDSHARED="clang -shared" LDCXXSHARED="clang++ -shared"
fi
