"""Render fixed public prompts at build time, with no online requests."""

import io
import re
import wave
from pathlib import Path
import subprocess
import sys
import tempfile
from readings import phonemes

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "backend"))
from app.agent.skills.adaptive import voice_bank
from app.agent.skills.adaptive.reading_prompts import reading
from bank_tasks import tasks


def prompts():
    lines = {lang: {sample} for lang, sample in voice_bank.DEMO.items()}
    for track, task in tasks():
        for language in lines:
            text = reading(track, task.question, task.passage, language)
            if not text:
                raise ValueError("Missing public recording for " + task.item)
            lines[language].add(text)
    # The original lessons own these fixed lines. Never synthesize student text.
    import json
    from app import speaking_workshop
    quiz = Path(__file__).resolve().parents[2] / "backend/kb/unit1_kb.json"
    lines["zh"].update(q["explanationZh"] for q in json.loads(quiz.read_text(encoding="utf-8"))["quizBank"] if q.get("explanationZh"))
    lines["en"].update(speaking_workshop.voice_lines())
    lines["en"].update(speaking_workshop.REVISED_LINES.values())
    return [
        {"voice": voice, "text": text, "path": voice_bank.clip_path(voice, text).as_posix()}
        for voice, lang in voice_bank.LANGUAGE.items()
        for text in sorted(lines[lang])
    ]


# sherpa-onnx speaker IDs are specific to each model version.
PROFILES = {
    "heart": ("v1_0", 3, 0.95, "us"),
    "emma": ("v1_0", 21, 0.97, "gb"),
    "xiaoyu": ("v1_1", 30, 1.07, "us"),
}


def spoken(text):
    for raw, reading in (
        ("4:30", "四点半"), ("第 10 句", "第十句"), (" 3 个", "三个"),
        ("Lesson 1", "Lesson One"), (" + ", "和"), ("「", ""), ("」", ""), ("·", "，"),
    ):
        text = text.replace(raw, reading)
    if not any(x in text for x in ("204", "adj.", "第 4 句", "第 6 句", "第 8 句", "第十句结尾", "原句为", "False）", "→")):
        return text
    # Spoken forms of the times, room number and abbreviations in the textbook.
    import re
    text = text.replace("4:15", "四点十五分").replace("204 教室", "二零四教室")
    text = text.replace("Room 204", "Room two oh four").replace("adj.", "形容词")
    for number, name in (("4", "四"), ("6", "六"), ("8", "八")):
        text = text.replace(f"第 {number} 句", f"第{name}句")
    return re.sub('[（）"→]', '，', text)


def engine(root, version, accent, temp):
    import sherpa_onnx as so

    folder = root / ("kokoro-multi-lang-" + version)
    en = folder / ("lexicon-" + accent + "-en.txt")
    words = dict(line.split(" ", 1) for line in en.read_text(encoding="utf8").splitlines() if " " in line)
    for word, base, ending in [
        ("directions", "direction", "z"), ("minutes", "minute", "s"),
        ("seconds", "second", "z"), ("friend's", "friend", "z"), ("that's", "that", "s"),
        ("platforms", "platform", "z"), ("brackets", "bracket", "s"),
        ("activities", "activity", "z"), ("students", "student", "s"),
        ("examples", "example", "z"), ("friendships", "friendship", "s"),
        ("reasons", "reason", "z"), ("describes", "describe", "z"),
        ("requirements", "requirement", "s"), ("sentences", "sentence", "ɪ z"),
        ("mentioned", "mention", "d"), ("explains", "explain", "z"),
        ("options", "option", "z"), ("happened", "happen", "d"),
    ]:
        if word not in words:
            words[word] = words[base] + " " + ending
    dictionary = temp / "english.txt"
    dictionary.write_text("".join(f"{w} {pron}\n" for w, pron in words.items()), encoding="utf8")
    config = so.OfflineTtsConfig(
        model=so.OfflineTtsModelConfig(
            kokoro=so.OfflineTtsKokoroModelConfig(
                model=str(folder / "model.onnx"), voices=str(folder / "voices.bin"),
                tokens=str(folder / "tokens.txt"),
                lexicon=",".join([str(folder / "lexicon-zh.txt"), str(dictionary)]),
            ),
            num_threads=4, provider="cpu",
        ),
        max_num_sentences=1, silence_scale=0.3,
    )
    if not config.validate():
        raise ValueError("Check local Kokoro models")
    zh = folder / "lexicon-zh.txt"
    lexicon = {w: "".join(key.split()) for w, key in words.items()}
    for entry in zh.read_text(encoding="utf8").splitlines():
        word, *codes = entry.split()
        lexicon[word] = "".join(codes)
    return so.OfflineTts(config), lexicon


def render(engine, text, speaker, speed, phones=None):
    import numpy as np
    import sherpa_onnx as so

    if phones:
        config = so.GenerationConfig()
        config.sid = speaker
        config.speed = speed
        config.phoneme_codepoints = [[ord(c) for c in phones]]
        result = engine.generate(text, config)
    else:
        result = engine.generate(text, sid=speaker, speed=speed)
    audio = np.asarray(result.samples, dtype=np.float32)
    if len(audio) == 0 or not np.isfinite(audio).all() or np.max(np.abs(audio)) < .01:
        raise ValueError("Empty or invalid recording")
    # Preserve dynamics. Keep a small silence margin at both ends for WebView.
    active = np.flatnonzero(np.abs(audio) > .003)
    samples = audio[max(0, active[0] - 1200):active[-1] + 3600]
    samples = np.pad(samples * (.86 / np.max(np.abs(samples))), (720, 1200))
    buffer = io.BytesIO()
    with wave.open(buffer, "wb") as wav:
        wav.setparams((1, 2, result.sample_rate, 0, "NONE", "NONE"))
        wav.writeframes((samples * 32767).astype("<i2").tobytes())
    return voice_bank.validate_tablet(buffer.getvalue())


def build(root, destination, selected):
    with tempfile.TemporaryDirectory() as temp:
        previous = None
        for item in prompts():
            name, text = item["voice"], item["text"]
            if selected and name not in selected:
                continue
            version, sid, speed, accent = PROFILES[name]
            if previous != (version, accent):
                model, words = engine(root, version, accent, Path(temp))
                previous = version, accent
            line = spoken(text)
            for word in re.findall("[a-z]+(?:'[a-z]+)?", line.lower()):
                if word not in words:
                    raise ValueError("Missing English pronunciation for " + word)
            path = destination / "tablet" / item["path"]
            path.parent.mkdir(parents=True, exist_ok=True)
            phones = phonemes(line, words) if voice_bank.LANGUAGE[name] == "zh" else None
            data = render(model, line, sid, speed, phones)
            path.write_bytes(data)
            print(name, path.stem[:9], round(len(data) / 48000, 2), flush=True)
            if text == voice_bank.DEMO[voice_bank.LANGUAGE[name]]:
                continue
            robot = destination / "robot" / item["path"]
            robot.parent.mkdir(parents=True, exist_ok=True)
            subprocess.run([
                "ffmpeg", "-nostdin", "-loglevel", "error", "-i", path, "-ar", "16000",
                "-ac", "1", "-c:a", "pcm_s16le", "-y", robot,
            ], check=True)
            voice_bank.validate(robot.read_bytes())


if __name__ == "__main__":
    build(Path(sys.argv[1]), Path(sys.argv[2]), set(sys.argv[3:]))
