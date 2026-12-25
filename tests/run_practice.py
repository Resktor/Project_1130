"""Run the local practice UI against a disposable server and yesterday's lesson."""

import json
import os
import secrets
import socket
import subprocess
import sys
import tempfile
import time
from pathlib import Path
from urllib.request import urlopen

ROOT = Path(__file__).resolve().parents[1]
BACKEND = ROOT / "backend"


def seed():
    sys.path.insert(0, str(BACKEND))
    from app.agent import create_runtime
    from app.agent.personalization.repository import DAY, Assessment, Scope, record
    from app.agent.store import transaction

    create_runtime().initialize()
    with transaction() as c:
        record(
            c,
            Scope("local", "practice", "simulated"),
            "yesterday",
            "answer",
            "first",
            "destination.ask",
            Assessment(item_id="A_meet", result="assisted_correct", revised=False),
            int(time.time()) - DAY - 60,
        )


def run():
    with tempfile.TemporaryDirectory() as directory:
        token = secrets.token_hex(32)
        os.environ.update(
            DB_PATH=str(Path(directory) / "practice.db"),
            WUKONG_ACCOUNTS=json.dumps(
                [{"owner": "local", "role": "teacher", "token": token}]
            ),
            DEEPSEEK_API_KEY="",
            WUKONG_SPEAKING_KEYCHAIN="0",
            PERSONALIZATION_MODE="sandbox",
            PROACTIVE_ENABLED="1",
            REVIEW_ENABLED="1",
            WUKONG_REVIEW_TIMEZONE="",
            NO_PROXY="127.0.0.1,localhost",
        )
        seed()
        with socket.socket() as sock:
            sock.bind(("127.0.0.1", 0))
            port = sock.getsockname()[1]
        url = f"http://127.0.0.1:{port}"
        server = subprocess.Popen(
            [
                sys.executable,
                "-m",
                "uvicorn",
                "app.agent.server:app",
                "--host",
                "127.0.0.1",
                "--port",
                str(port),
                "--no-access-log",
                "--log-level",
                "error",
            ],
            cwd=BACKEND,
        )
        try:
            for _ in range(100):
                if server.poll() is not None:
                    raise RuntimeError("Isolated server exited")
                try:
                    with urlopen(url + "/api/v1/health", timeout=1) as response:
                        if json.load(response).get("practice"):
                            break
                except OSError:
                    time.sleep(0.1)
            else:
                raise TimeoutError("Practice server not available")
            subprocess.run(
                ["node", str(ROOT / "tests/runtimePractice.cjs")],
                cwd=ROOT,
                env={
                    **os.environ,
                    "PRACTICE_SEEDED": "1",
                    "LESSON_URL": url,
                    "DEMO_TOKEN": token,
                },
                check=True,
                timeout=90,
            )
        finally:
            server.terminate()
            try:
                server.wait(5)
            except subprocess.TimeoutExpired:
                server.kill()
                server.wait()


if __name__ == "__main__":
    run()
