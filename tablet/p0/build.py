"""Build P0 from this checkout. Requires the frontend dependencies and Python 3.12."""
from pathlib import Path
import argparse
import hashlib
import json
import os
import shutil
import subprocess
import sys
import zipfile

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
WHEEL = "pydantic_core-2.33.2-4-cp312-cp312-android_24_arm64_v8a.whl"


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--voices", type=Path, required=True, help="local generated voice bank")
    parser.add_argument("--models", type=Path, help="regenerate the voice bank from these Kokoro models")
    parser.add_argument("--core-wheel", type=Path, help="use an already downloaded Android core wheel")
    parser.add_argument("--gradle", default="gradle", help="Gradle 8.7 executable")
    parser.add_argument("--offline", action="store_true", help="use local Gradle artifacts")
    args = parser.parse_args()
    if sys.version_info[:2] != (3, 12):
        parser.error("P0 requires a Python 3.12 build interpreter")
    npm = shutil.which("npm.cmd" if os.name == "nt" else "npm")
    gradle = shutil.which(args.gradle)
    if not npm or not gradle:
        parser.error("Check npm and Gradle paths")
    flags = ["--no-daemon", "--no-configuration-cache", "--console=plain",
             "-Pp0Python=" + sys.executable, "-Pp0Voices=" + str(args.voices.resolve())]
    if args.offline:
        flags.append("--offline")
    if args.core_wheel:
        if args.core_wheel.name != WHEEL or not args.core_wheel.is_file():
            parser.error("Expected " + WHEEL)
        flags.append("-Pp0CoreWheel=" + str(args.core_wheel.resolve()))
    if os.getenv("P0_KEYSTORE") and not all(os.getenv(k) for k in ("P0_STORE_PASSWORD", "P0_KEY_ALIAS")):
        parser.error("P0_KEYSTORE needs P0_STORE_PASSWORD and P0_KEY_ALIAS")

    env = dict(os.environ, PYTHONUTF8="1", PYTHON_DOTENV_DISABLED="1")
    # Only Gradle needs access to signing credentials.
    public = {k: v for k, v in env.items() if not k.startswith("P0_")}
    subprocess.run([npm, "run", "build"], cwd=ROOT / "frontend", check=True, env=public)
    if args.models:
        subprocess.run([sys.executable, "-B", HERE / "voice_lines.py", args.models.resolve(),
                        args.voices.resolve()], check=True, env=public)
    subprocess.run([gradle, *flags, "assembleDebug"], cwd=HERE, check=True, env=env)
    output = HERE / "build/outputs/apk/debug"
    meta = json.loads((output / "output-metadata.json").read_text(encoding="utf8"))
    if meta["applicationId"] != "com.wukong.classroom.p0main" or len(meta["elements"]) != 1:
        raise RuntimeError("Unexpected APK target")
    apk = output / meta["elements"][0]["outputFile"]
    with zipfile.ZipFile(apk) as bundle:
        for file in ("assets/course.zip", "assets/chaquopy/app.imy", "assets/chaquopy/build.json"):
            bundle.getinfo(file)
        if bundle.testzip():
            raise RuntimeError("Damaged APK")
    print(apk, hashlib.sha256(apk.read_bytes()).hexdigest())


if __name__ == "__main__":
    main()
