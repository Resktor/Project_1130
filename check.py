#!/usr/bin/env python3
"""Cross-platform regression check (no physical robot or microphone required).

Runs sequentially and stops on the first failure:
1. Backend full unit test suite (isolated temp SQLite DB)
2. Frontend TypeScript typecheck
3. Frontend Vite production build
"""

from __future__ import annotations

import os
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent
BACKEND_DIR = ROOT / "backend"
FRONTEND_DIR = ROOT / "frontend"


def find_backend_python() -> str:
    candidates = [
        BACKEND_DIR / ".venv" / "Scripts" / "python.exe",
        BACKEND_DIR / ".venv" / "bin" / "python",
    ]
    for candidate in candidates:
        if candidate.is_file():
            return str(candidate)
    return sys.executable


def find_npm() -> str:
    names = ["npm.cmd", "npm"] if os.name == "nt" else ["npm"]
    for name in names:
        resolved = shutil.which(name)
        if resolved:
            return resolved
    raise FileNotFoundError("npm not found in PATH")


def run_step(label: str, cmd: list[str], cwd: Path, env: dict[str, str] | None = None) -> None:
    print(f"\n==> {label}", flush=True)
    result = subprocess.run(cmd, cwd=str(cwd), env=env)
    if result.returncode != 0:
        print(f"\nFAILED: {label} (exit code {result.returncode})", file=sys.stderr, flush=True)
        sys.exit(result.returncode)


def main() -> None:
    backend_python = find_backend_python()
    npm = find_npm()

    with tempfile.TemporaryDirectory(prefix="wukong-check-") as tmpdir:
        backend_env = {**os.environ, "DB_PATH": str(Path(tmpdir) / "check.db")}
        run_step(
            "1/3 Backend unit tests",
            [backend_python, "-m", "unittest", "discover", "-s", "tests", "-p", "test_*.py"],
            cwd=BACKEND_DIR,
            env=backend_env,
        )

    run_step("2/3 Frontend TypeScript typecheck", [npm, "run", "typecheck"], cwd=FRONTEND_DIR)
    run_step("3/3 Frontend Vite production build", [npm, "run", "build"], cwd=FRONTEND_DIR)
    print("\nALL CHECKS PASSED.", flush=True)


if __name__ == "__main__":
    main()
