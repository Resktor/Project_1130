"""Start the simulator console locally with a fresh, in-memory operator credential."""

import json
import os
import secrets
import sys
from pathlib import Path

import uvicorn


def main():
    if not sys.stdout.isatty():
        raise SystemExit("请在交互终端启动，避免将临时令牌写入日志。")
    os.environ["DB_PATH"] = str(Path(__file__).resolve().parent / "data/agent_demo.db")
    os.environ.setdefault("PERSONALIZATION_MODE", "sandbox")
    token = secrets.token_urlsafe(32)
    os.environ["WUKONG_ACCOUNTS"] = json.dumps(
        [{"owner": "demo", "role": "teacher", "token": token}]
    )
    print("悟空模拟调试台 http://127.0.0.1:8134/api/v1/debug")
    print("本次启动的临时令牌", token)
    uvicorn.run("app.agent.server:app", host="127.0.0.1", port=8134, access_log=False)


if __name__ == "__main__":
    main()
