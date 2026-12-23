"""Crash recovery at a real process boundary, with synthetic data and a random port."""

import json
import os
import secrets
import socket
import subprocess
import sys
import tempfile
import time
import unittest
from contextlib import contextmanager
from pathlib import Path

import httpx


@contextmanager
def serve(env):
    with socket.socket() as sock:
        sock.bind(("127.0.0.1", 0))
        port = sock.getsockname()[1]
    with subprocess.Popen(
        [
            sys.executable,
            "-m",
            "uvicorn",
            "app.agent.server:app",
            "--host",
            "127.0.0.1",
            "--port",
            str(port),
            "--log-level",
            "error",
        ],
        env=env,
        cwd=Path(__file__).resolve().parent.parent,
    ) as process:
        try:
            with httpx.Client(
                base_url=f"http://127.0.0.1:{port}/api/v1/", trust_env=False
            ) as client:
                for _ in range(100):
                    if process.poll() is not None:
                        raise RuntimeError("server exited")
                    try:
                        if client.get("health").is_success:
                            break
                    except httpx.ConnectError:
                        time.sleep(0.05)
                else:
                    raise TimeoutError("startup")
                client.headers["authorization"] = (
                    "Bearer " + json.loads(env["WUKONG_ACCOUNTS"])[0]["token"]
                )
                yield client
        finally:
            process.kill()
            process.wait()


@unittest.skipUnless(os.name == "posix", "POSIX process lifecycle")
class Restart(unittest.TestCase):
    def test_crash_recovery_no_replay(self):
        folder = self.enterContext(tempfile.TemporaryDirectory())
        env = {
            **os.environ,
            "DB_PATH": str(Path(folder) / "test.db"),
            "WUKONG_ACCOUNTS": json.dumps(
                [
                    {
                        "owner": "sandbox",
                        "role": "teacher",
                        "token": secrets.token_hex(32),
                    }
                ]
            ),
        }
        with serve(env) as client:
            self.assertEqual(client.get("/api/wukong/status").status_code, 404)
            sid = client.post("sessions", json={"student": "x", "mode": "demo"}).json()[
                "id"
            ]
            jid = client.post(f"agents/{sid}/start").json()["id"]
            for _ in range(50):
                if client.get("executions/" + jid).json()["status"] == "completed":
                    break
                time.sleep(0.02)
            before = client.get("sessions/" + sid).json()["snapshot"]
            self.assertEqual(before["task"], "meet")
            logs = client.get("traces/" + sid).json()
        with serve(env) as client:
            current = client.get("sessions/" + sid).json()
            self.assertEqual(current["status"], "paused")
            self.assertEqual(current["snapshot"], before)
            self.assertEqual(client.get("traces/" + sid).json(), logs)
