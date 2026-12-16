"""Build offline classroom WAVs from public lesson prompts only."""
import argparse
import asyncio
import json
from pathlib import Path
import subprocess
import tempfile
import wave

import edge_tts

base = Path(__file__).resolve().parent
output = base.parent / "frontend/public/social"


async def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--replace", action="store_true")
    parser.add_argument("names", nargs="*")
    args = parser.parse_args()
    lines = json.loads((base / "kb/social.json").read_text())["lines"]
    names = args.names or list(lines)
    # The opening is one playback request so the wave runs only once.
    if "start" in names or "read_task" in names:
        names = list(dict.fromkeys([*names, "start", "read_task"]))
    if set(names) - lines.keys():
        parser.error("Unknown clip")
    output.mkdir(parents=True, exist_ok=True)
    limit = asyncio.Semaphore(4)
    with tempfile.TemporaryDirectory(dir=output.parent) as temp:
        folder = Path(temp)

        async def build(name):
            if (output / f"{name}.wav").exists() and not args.replace:
                return
            mp3 = folder / f"{name}.mp3"
            wav = folder / f"{name}.wav"
            async with limit:
                for attempt in range(4):
                    try:
                        voice = edge_tts.Communicate(
                            lines[name], "zh-CN-XiaoyiNeural", rate="+12%" if name in {"start","read_task"} else "+0%", pitch="-1Hz"
                        )
                        await asyncio.wait_for(voice.save(str(mp3)), 35)
                        subprocess.run([
                            "ffmpeg", "-v", "error", "-y", "-i", mp3,
                            "-af", "loudnorm=I=-20:TP=-3:LRA=9", "-ar", "16000",
                            "-ac", "1", "-c:a", "pcm_s16le", wav,
                        ], check=True)
                        with wave.open(str(wav)) as f:
                            if f.getnframes() < 16000:
                                raise ValueError("Short voice clip")
                        print(name, flush=True)
                        return
                    except Exception:
                        if attempt == 3:
                            raise
                        await asyncio.sleep(2 ** attempt)

        await asyncio.gather(*(build(name) for name in names))
        if "start" in names and (folder / "start.wav").exists():
            task = folder / "read_task.wav"
            if not task.exists():
                task = output / task.name
            with wave.open(str(folder / "start.wav")) as intro, wave.open(str(task)) as guide:
                intro_frames = intro.readframes(intro.getnframes())
                guide_frames = guide.readframes(guide.getnframes())
                params = intro.getparams()
                if params[:3] != guide.getparams()[:3]:
                    raise ValueError("Incompatible lesson audio")
            with wave.open(str(folder / "start.wav"), "wb") as opening:
                opening.setparams(params)
                opening.writeframes(intro_frames + bytes(8000) + guide_frames)
        for wav in folder.glob("*.wav"):
            wav.replace(output / wav.name)


if __name__ == "__main__":
    asyncio.run(main())
