"""Offline, fixed textbook prompts only. Never synthesize a learner's text."""

from hashlib import sha256
import io
from pathlib import Path
from typing import Literal, get_args
import wave

from ....speaking_cache import validate
from .reading_prompts import reading

VoiceId = Literal["heart", "emma", "xiaoyu"]
LANGUAGE = {k: ("zh" if k == "xiaoyu" else "en") for k in get_args(VoiceId)}
DEMO = {"en": "Hi there! Ready to explore the campus together?", "zh": "你好，我是悟空。咱们一起来练英语吧！"}


def clip_path(voice: VoiceId, text: str) -> Path:
    if voice not in LANGUAGE:
        raise ValueError("Unknown voice")
    return Path(voice) / (sha256(text.encode("utf-8")).hexdigest() + ".wav")


def line_for(snap: dict, voice: VoiceId) -> str | None:
    # Zero is the first supplemental task, not a missing task ID.
    extra = snap.get("extra_index")
    if not snap.get("required_id") and not (type(extra) is int and extra >= 0):
        return None
    if snap["track"] not in ("speaking", "writing", "listening"):
        return None
    exercise = snap["exercise"]
    return reading(snap["track"], exercise["question"], exercise.get("passage", ""), LANGUAGE[voice])


def available(root: Path, snap: dict) -> list[str]:
    """Only advertise recordings installed in both formats for this exact prompt."""
    result = []
    for voice in LANGUAGE:
        text = line_for(snap, voice)
        if text and all((root / dest / clip_path(voice, text)).is_file() for dest in ("tablet", "robot")):
            result.append(voice)
    return result


def validate_tablet(data: bytes) -> bytes:
    with wave.open(io.BytesIO(data)) as track:
        n = track.getnframes()
        if (track.getparams()[:3] != (1, 2, 24000) or not 2400 <= n <= 840000
                or len(track.readframes(n)) != 2 * n):
            raise ValueError("Invalid tablet recording")
    return data


def read(root: Path, voice: VoiceId, snap: dict | None = None, *, robot=False) -> bytes:
    text = line_for(snap, voice) if snap is not None else DEMO[LANGUAGE[voice]]
    if not text:
        raise ValueError("Not a textbook line")
    path = root / ("robot" if robot else "tablet") / clip_path(voice, text)
    with path.open("rb") as audio:
        if robot:
            return validate(audio.read(1124096))
        return validate_tablet(audio.read(1684096))
