#!/bin/zsh
set -eu
cd "${0:A:h}"
export PATH="/opt/homebrew/bin:$HOME/.local/bin:$PATH"
url='http://127.0.0.1:5173/tablet.html?unit=unit-speaking-welcome&output=robot'
ready() {
  curl -fsS --max-time 2 http://127.0.0.1:5173/api/speaking/output 2>/dev/null | grep -q 'english-bridge'
}
if ready; then
  open -a "Google Chrome" "$url"
  exit 0
fi
if lsof -nP -iTCP:5173 -sTCP:LISTEN >/dev/null; then
  echo '5173 已由另一课堂或服务占用。请先保存并关闭该服务。'
  exit 1
fi
command -v ffmpeg >/dev/null || { echo '悟空口语课需要 ffmpeg'; exit 1; }
if [[ ! -x backend/.venv/bin/python ]]; then
  uv venv --python 3.12 backend/.venv
  uv pip install --python backend/.venv/bin/python -r backend/requirements.txt
fi
[[ -x backend/.venv/bin/wukong-audio ]] || swiftc backend/mac/*.swift -o backend/.venv/bin/wukong-audio
if [[ ! -x backend/.venv/bin/configure-deepseek || backend/tablet/ConfigureDeepSeek.swift -nt backend/.venv/bin/configure-deepseek ]]; then
  swiftc backend/tablet/ConfigureDeepSeek.swift -o backend/.venv/bin/configure-deepseek
fi
export WUKONG_SPEAKING_KEYCHAIN=1
[[ -d frontend/node_modules ]] || (cd frontend && npm ci)
(cd frontend && npm run build)
(cd backend && exec .venv/bin/python -m uvicorn classroom:app --host 127.0.0.1 --port 5173 --no-access-log) &
api=$!
trap 'kill $api 2>/dev/null || true' EXIT
for attempt in {1..40}; do
  sleep 0.5
  kill -0 $api || exit 1
  if ready; then
    open -a "Google Chrome" "$url"
    echo '已打开悟空口语课。点击开始练习后由悟空外放。保留此窗口，按 Control+C 退出。'
    wait
    exit 0
  fi
done
echo '服务启动超时。'
exit 1
