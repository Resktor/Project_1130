#!/bin/zsh
# Start the local student catalog. No camera, microphone or robot command is sent.
set -eu
cd "${0:A:h}"
export PATH="/opt/homebrew/bin:/usr/local/bin:$HOME/.local/bin:$PATH"
url=http://127.0.0.1:5173
classroom_ready() {
  curl -fsS --max-time 2 -H 'X-Classroom: learning' "$url/api/classroom/me" 2>/dev/null | grep -q '"alias"'
}
if classroom_ready; then
  open "$url/"
  exit 0
fi
if lsof -nP -iTCP:5173 -sTCP:LISTEN >/dev/null; then
  echo '5173 已由其他服务占用。请先保存并关闭原服务。'
  exit 1
fi
if [[ ! -x backend/.venv/bin/python ]]; then
  if command -v uv >/dev/null; then
    uv venv --python 3.12 backend/.venv
    uv pip install --python backend/.venv/bin/python -r backend/requirements.txt
  else
    python3 -c 'import sys; sys.exit(0 if sys.version_info >= (3, 11) else "需要 Python 3.11 或更高版本")'
    python3 -m venv backend/.venv
    backend/.venv/bin/python -m pip install -r backend/requirements.txt
  fi
fi
if [[ ! -f frontend/dist/index.html ]] ||
   [[ -n "$(find frontend/src frontend/public frontend/index.html frontend/package*.json frontend/vite.config.ts -type f -newer frontend/dist/index.html -print -quit)" ]]; then
  if ! command -v npm >/dev/null && [[ -x output/node/bin/npm ]]; then
    export PATH="$PWD/output/node/bin:$PATH"
  fi
  command -v npm >/dev/null || { echo '请先安装含 npm 的 Node.js 22。'; exit 1; }
  [[ -d frontend/node_modules ]] || (cd frontend && npm ci)
  (cd frontend && npm run build)
fi
(cd backend && exec .venv/bin/python -m uvicorn classroom:app --host 127.0.0.1 --port 5173 --no-access-log) &
api=$!
stop_classroom() {
  if kill -0 "$api" 2>/dev/null; then
    kill -TERM "$api" 2>/dev/null || true
    wait "$api" 2>/dev/null || true
  fi
}
trap stop_classroom EXIT
trap 'exit 130' INT TERM HUP
for attempt in {1..50}; do
  sleep 0.4
  kill -0 "$api" || exit 1
  if classroom_ready; then
    open "$url/"
    echo '已打开悟空伴学。首次使用请创建学习账号。保留此窗口，按 Control+C 退出。'
    wait "$api"
    exit 0
  fi
done
echo '服务启动超时，请检查终端输出。'
exit 1
