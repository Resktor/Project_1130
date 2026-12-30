"""Assemble P0-only assets. Keep the release and desktop bundles unchanged."""
from collections import Counter
from hashlib import sha256
from pathlib import Path
import sys
from zipfile import ZIP_DEFLATED, ZipFile

from voice_lines import prompts, voice_bank

SOURCE = Path(__file__).resolve().parents[2]


def build(voices: Path, destination: Path):
    files = {}
    for path in (SOURCE / "backend/app").rglob("*"):
        if path.is_file() and path.suffix in (".py", ".sql", ".js", ".html"):
            files[path.relative_to(SOURCE).as_posix()] = path
    for name in ("social.json", "library.json", "speaking_welcome.json", "unit1_kb.json"):
        files["backend/kb/" + name] = SOURCE / "backend/kb" / name
    web = SOURCE / "frontend/dist"
    for path in web.rglob("*"):
        if path.is_file() and path.suffix in {
            ".js", ".css", ".wasm", ".task", ".wav", ".mp3", ".svg", ".png", ".webp", ".jpg"
        }:
            files["web/" + path.relative_to(web).as_posix()] = path
    for prompt in (web / "social").glob("*.wav"):
        files["frontend/public/social/" + prompt.name] = prompt
    html = (web / "index.html").read_text(encoding="utf-8")
    if html.count("<head>") != 1 or "wk-tablet-output" in html:
        raise ValueError("Expected an unmodified frontend build")
    html = html.replace("<head>", '<head><meta name="wk-tablet-output" content="1">')
    counts = Counter()
    audio_hashes = set()
    for item in prompts():
        path = voices / "tablet" / item["path"]
        data = voice_bank.validate_tablet(path.read_bytes())
        digest = sha256(data).digest()
        if digest in audio_hashes:
            raise ValueError("Duplicate recording: " + item["path"])
        audio_hashes.add(digest)
        files["voices/tablet/" + item["path"]] = path
        if item["text"] != voice_bank.DEMO[voice_bank.LANGUAGE[item["voice"]]]:
            robot = voices / "robot" / item["path"]
            voice_bank.validate(robot.read_bytes())
            files["voices/robot/" + item["path"]] = robot
        counts[item["voice"]] += 1
    with ZipFile(destination, "w", ZIP_DEFLATED) as bundle:
        bundle.writestr("web/index.html", html.encode("utf-8"))
        for name, path in sorted(files.items()):
            bundle.write(path, name)
    with ZipFile(destination) as bundle:
        if bundle.testzip() or len(bundle.namelist()) != len(files) + 1:
            raise ValueError("Invalid course archive")
    print("P0 recordings", dict(counts))


if __name__ == "__main__":
    build(Path(sys.argv[1]), Path(sys.argv[2]))
