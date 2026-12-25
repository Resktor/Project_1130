#!/bin/zsh
set -eu
cd "${0:A:h}"
export PATH="/opt/homebrew/bin:$HOME/.local/bin:$PATH"
url='http://127.0.0.1:5173/tablet.html?unit=unit-3'
if curl -fsS http://127.0.0.1:5173/api/social 2>/dev/null | grep -q 'college students'; then
  open "$url"
  exit 0
fi
if [[ ! -x backend/.venv/bin/python ]]; then
  uv venv --python 3.12 backend/.venv
  uv pip install --python backend/.venv/bin/python -r backend/requirements.txt
fi
if [[ ! -x backend/.venv/bin/wukong-audio || backend/mac/AgentAudio.swift -nt backend/.venv/bin/wukong-audio || backend/mac/AudioCLI.swift -nt backend/.venv/bin/wukong-audio ]]; then
  swiftc backend/mac/*.swift -o backend/.venv/bin/wukong-audio
fi
[[ -d frontend/node_modules ]] || (cd frontend && npm ci)
(cd backend && exec .venv/bin/python -m uvicorn app.main:app --host 127.0.0.1 --port 8000) &
api=$!
(cd frontend && exec node node_modules/vite/bin/vite.js --strictPort) &
web=$!
trap 'kill $web $api 2>/dev/null || true' EXIT
for attempt in {1..40}; do
  sleep 0.5
  kill -0 $api $web || exit 1
  if curl -fsS http://127.0.0.1:5173/api/social 2>/dev/null | grep -q 'college students'; then
    open "$url"
    echo '已开启平板模拟。保留此窗口，按 Control+C 退出。'
    wait
    exit 0
  fi
done
echo '服务启动超时，请检查端口。'
exit 1
