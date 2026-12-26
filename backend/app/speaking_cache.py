"""Optional cache of online Ava audio for public lesson prompts only."""

import hashlib
import io
import os
import tempfile
import threading
import wave
from concurrent.futures import ThreadPoolExecutor
from functools import lru_cache
from pathlib import Path

LESSON_RATE = 0.85


@lru_cache(maxsize=1)
def lesson_prompts():
    """Only public, fixed dialogue from the speaking textbook, at playback speed."""
    from . import speaking_workshop

    return frozenset(
        (card.line, LESSON_RATE)
        for scenario in ("A", "B")
        for card in speaking_workshop.cards(scenario)
    )


_locks = {}
_registry = threading.Lock()


def directory():
    return Path(
        os.environ.get("WUKONG_AVA_CACHE", Path(__file__).parents[1] / "data" / "ava")
    )


@lru_cache(maxsize=1)
def prompts():
    from . import speaking_workshop as lesson
    from .speaking_agent import EXTRAS

    fixed = {(line, 0.90) for line in lesson.voice_lines()}
    fixed.update((c.line, 0.90) for c in EXTRAS.values())
    fixed.update(
        (c.line, 0.78) for scenario in ("A", "B") for c in lesson.cards(scenario)
    )
    fixed.update((line, 0.86) for line in lesson.HELP_LINES.values())
    return frozenset(fixed)


def filename(text, rate):
    key = f"Ava-v1-{rate:.2f}-{text}".encode()
    return directory() / (hashlib.sha256(key).hexdigest() + ".wav")


def validate(data):
    with wave.open(io.BytesIO(data)) as f:
        frames = f.getnframes()
        if (
            f.getparams()[:3] != (1, 2, 16000)
            or not 1600 <= frames <= 560000
            or len(f.readframes(frames)) != 2 * frames
        ):
            raise ValueError("Invalid classroom audio")
    return data


def read(text, rate):
    if (text, rate) not in lesson_prompts() and (text, rate) not in prompts():
        return None
    try:
        with filename(text, rate).open("rb") as file:
            return validate(file.read(1124096))
    except (OSError, EOFError, wave.Error, ValueError):
        return None


def _save(pair, data):
    folder = directory()
    folder.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(dir=folder) as tmp:
        path = Path(tmp) / "prompt.wav"
        path.write_bytes(data)
        path.replace(filename(*pair))


def lesson_audio(pair, synthesize, *, still_needed=None):
    """Share one synthesis between advance preparation and explicit playback."""
    if pair not in lesson_prompts():
        raise ValueError("Not a public lesson line")
    with _registry:
        lock = _locks.setdefault(pair, threading.Lock())
    with lock:
        if still_needed is not None and not still_needed():
            return None
        if data := read(*pair):
            return data, True
        try:
            data = validate(synthesize(*pair))
        except (EOFError, wave.Error) as exc:
            raise ValueError("Invalid classroom audio") from exc
        try:
            _save(pair, data)
        except OSError:
            # A full/read-only disk must not prevent an explicit live reading.
            if still_needed is not None:
                raise
        return data, False


def prepare(pair):
    from .speaking_robot import online_ava

    if pair not in prompts():
        raise ValueError("Only public lesson prompts may be cached")
    if read(*pair):
        return True
    try:
        data = validate(online_ava(*pair))
        _save(pair, data)
        return True
    except (OSError, EOFError, wave.Error, ValueError):
        return False


if __name__ == "__main__":
    directory().mkdir(parents=True, exist_ok=True)
    with ThreadPoolExecutor(max_workers=3) as pool:
        count = sum(pool.map(prepare, sorted(prompts())))
    print(f"Ava 课堂语音已就绪 {count}/{len(prompts())}")
    raise SystemExit(int(count != len(prompts())))
