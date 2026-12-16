"""Per-utterance output. Local Bluetooth never falls back to another device."""
from array import array
from io import BytesIO
import json
from pathlib import Path
import subprocess
import wave
from fastapi import HTTPException

import os

_env_helper = os.getenv("WUKONG_AUDIO_HELPER", "").strip()
helper = (
    Path(_env_helper)
    if _env_helper
    else Path(__file__).resolve().parents[1] / ".venv/bin/wukong-audio"
)


def output():
    try:
        return json.loads(subprocess.check_output([helper], timeout=3))
    except (OSError, ValueError, subprocess.SubprocessError):
        return None


def bluetooth(data, volume, uid):
    if not uid:
        raise HTTPException(409, "蓝牙未连接，已停播")
    try:
        subprocess.run([helper, str(volume), uid], input=data, capture_output=True, timeout=50, check=True)
    except (OSError,subprocess.SubprocessError):
        raise HTTPException(409,"蓝牙输出不可用，已停播")


def scale(data, volume):
    if volume == 100:
        return data
    buf = BytesIO()
    with wave.open(BytesIO(data)) as src, wave.open(buf,"wb") as dest:
        if src.getsampwidth()!=2:
            raise ValueError()
        dest.setparams(src.getparams())
        frames = array("h", src.readframes(src.getnframes()))
        dest.writeframes(array("h",(int(v*volume/100) for v in frames)).tobytes())
    return buf.getvalue()


def teacher_voice(text, *, timeout=7):
    """Online only after explicit opt-in. Never use the macOS system voice."""
    import asyncio
    import tempfile

    async def synthesize(path):
        import edge_tts
        voice = edge_tts.Communicate(text, "zh-CN-XiaoyiNeural", rate="+0%", pitch="-1Hz")
        await asyncio.wait_for(voice.save(str(path)), timeout=timeout)

    try:
        with tempfile.TemporaryDirectory() as work:
            mp3 = Path(work) / "prompt.mp3"
            asyncio.run(synthesize(mp3))
            pcm = subprocess.run([
                "ffmpeg", "-v", "error", "-nostdin", "-i", str(mp3),
                "-af", "loudnorm=I=-20:TP=-3:LRA=9", "-ar", "16000",
                "-ac", "1", "-f", "s16le", "pipe:1",
            ], capture_output=True, check=True, timeout=4).stdout
            if not 8000 <= len(pcm) <= 32000 * 35:
                return None
            buf = BytesIO()
            with wave.open(buf, "wb") as dest:
                dest.setparams((1, 2, 16000, 0, "NONE", "NONE"))
                dest.writeframes(pcm)
            return buf.getvalue()
    except Exception:
        # A network, codec or voice service failure must not interrupt the lesson.
        return None
