#!/bin/zsh
set -eu
umask 077
cd "${0:A:h}/.."
export PATH="$HOME/.local/bin:/opt/homebrew/bin:/usr/local/bin:$PATH"
if ! command -v node >/dev/null; then
  nodes=("$HOME"/.nvm/versions/node/*/bin/node(Nom))
  if (( ${#nodes} )); then export PATH="${nodes[1]:h}:$PATH"; fi
fi
if [[ "$(uname -s)" != Darwin ]]; then
  echo 'Mac mini에서만 실행할 수 있습니다. 서버를 열지 않았습니다.'
  exit 1
fi
for tool in claude codex node; do
  if ! command -v "$tool" >/dev/null; then echo "$tool 설치 또는 PATH 확인이 필요합니다."; exit 1; fi
done
export PYTHONPATH="$PWD/src:$PWD"
if [[ -x .venv/bin/python ]] && .venv/bin/python -c 'import scripts.mini_live' 2>/dev/null; then
  exec .venv/bin/python -m scripts.mini_live "$@"
fi
if ! command -v uv >/dev/null; then
  echo 'uv 또는 프로젝트 Python 가상환경이 필요합니다.'
  exit 1
fi
exec uv run --no-project --python 3.12 --with 'fastapi==0.166.0' --with 'httpx==0.29.0' --with 'langgraph==1.3.0' --with 'uvicorn==0.56.0' python -m scripts.mini_live "$@"
