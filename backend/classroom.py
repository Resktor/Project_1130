"""Serve the compiled classroom and API at the same origin as existing browser drafts."""
import os
from pathlib import Path

from fastapi.staticfiles import StaticFiles
from app.main import app

dist = Path(__file__).resolve().parents[1] / "frontend" / "dist"


@app.get("/api/speaking/output")
def speaker():
    return {"pid": os.getpid(), "mode": "english-bridge", "motionDefault": False, "motionOptIn": True, "microphone": False, "voiceInput": "wukong-opt-in", "localMicFallback": False}


app.mount("/", StaticFiles(directory=dist, html=True), name="classroom")
