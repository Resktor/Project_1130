"""Browser verification of the compiled student portal, without a live classroom."""

import argparse
import json
import os
import socket
import subprocess
import sys
import tempfile
import time
from pathlib import Path
from urllib.request import urlopen

ROOT = Path(__file__).resolve().parents[1]
BACKEND = ROOT / "backend"


def run(*, extension=False, races=False, voice=False, transfer=False, listen=False, keyboard=False, output=False):
    if not (ROOT / "frontend/dist/index.html").is_file():
        raise RuntimeError("Build the frontend first.")
    with tempfile.TemporaryDirectory() as folder:
        tmp = Path(folder)
        for name in list(os.environ):
            if name.startswith(("WUKONG_", "WK_TABLET_", "DEEPSEEK_")):
                del os.environ[name]
        os.environ.update(
            DB_PATH=str(tmp / "classroom.db"),
            WUKONG_DATA_DIR=str(tmp / "data"),
            WUKONG_TRANSFER_DIR=str(tmp / "transfer"),
            WUKONG_PAIR_FILE=str(tmp / "unpaired"),
            WUKONG_ADB_PATH=str(tmp / "no-adb"),
            WUKONG_AVA_CACHE=str(tmp / "ava"),
            WUKONG_PAUSE_MOTION="1",
            WUKONG_SPEAKING_KEYCHAIN="0",
            DEEPSEEK_API_KEY="",
            PROACTIVE_ENABLED="1",
            NO_PROXY="127.0.0.1,localhost",
        )
        sys.path.insert(0, str(BACKEND))
        from app import speaking_workshop
        from app.agent.skills.adaptive.writing import SAMPLE, compose

        # Only the Playwright test driver reads the fixtures. No test APIs are installed.
        fixture = tmp / "examples.json"
        fixture.write_text(
            json.dumps(
                {
                    "speaking": [c.example for c in speaking_workshop.cards("A")],
                    "writing": {
                        **SAMPLE,
                        "identify": "P,Ev,Ex",
                        "revise": compose(SAMPLE),
                    },
                }
            ),
            encoding="utf-8",
        )
        with socket.socket() as sock:
            sock.bind(("127.0.0.1", 0))
            port = sock.getsockname()[1]
        url = f"http://127.0.0.1:{port}"
        host = ["classroom:app"]
        if extension:
            host = ["tests.test_classroom_extensions:extension_app", "--factory"]
        elif voice:
            host = ["tests.test_classroom_narration:narration_app", "--factory"]
        elif listen:
            host = ["tests.test_classroom_auto_voice:listening_app", "--factory"]
        server = subprocess.Popen(
            [
                sys.executable,
                "-m",
                "uvicorn",
                *host,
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
            for _ in range(150):
                if server.poll() is not None:
                    raise RuntimeError("server failed")
                try:
                    with urlopen(url + "/api/v1/health", timeout=1) as response:
                        if response.status == 200:
                            break
                except OSError:
                    time.sleep(0.1)
            else:
                raise RuntimeError("server timeout")
            driver = "classroomCatalog"
            if extension:
                driver = "classroomExtension"
            elif transfer:
                driver = "classroomTransfer"
            elif races:
                driver = "classroomRaces"
            elif voice:
                driver = "classroomVoice"
            elif listen:
                driver = "classroomListening"
            elif keyboard:
                driver = "classroomKeyboard"
            elif output:
                driver = "classroomOutput"
            subprocess.run(
                ["node", f"tests/{driver}.cjs"],
                cwd=ROOT,
                env=dict(os.environ, LESSON_URL=url, CLASSROOM_EXAMPLES=str(fixture)),
                check=True,
                timeout=210,
            )
        finally:
            server.terminate()
            try:
                server.wait(5)
            except subprocess.TimeoutExpired:
                server.kill()
                server.wait()


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    scenario = parser.add_mutually_exclusive_group()
    scenario.add_argument(
        "--keyboard",
        action="store_true",
        help="Exercise a tablet keyboard resize during the speaking map-to-feedback transition.",
    )
    scenario.add_argument(
        "--extension",
        action="store_true",
        help="Exercise a registered test-only vocabulary chapter.",
    )
    scenario.add_argument(
        "--races",
        action="store_true",
        help="Test stale tabs and delayed classroom actions.",
    )
    scenario.add_argument(
        "--voice",
        action="store_true",
        help="Check consent and rolling preparation against a local WAV fixture.",
    )
    scenario.add_argument(
        "--transfer",
        action="store_true",
        help="Check word-level review across lessons and new route conditions.",
    )
    scenario.add_argument(
        "--listen",
        action="store_true",
        help="Check automatic Wukong turns using a silent test stream and simulated ASR.",
    )
    scenario.add_argument("--output", action="store_true", help="Check P0 receipts with a simulated bridge.")
    run(**vars(parser.parse_args()))
