"""Forward a Mac-local port only for the previously selected Wukong USB serial."""
import http.client
import json
import os
from pathlib import Path
import re
import shutil
import subprocess
import sys

_env_adb = os.getenv("WUKONG_ADB_PATH", "").strip()
_which_adb = shutil.which("adb")
adb = (
    Path(_env_adb)
    if _env_adb
    else (
        Path(_which_adb)
        if sys.platform != "darwin" and _which_adb
        else Path.home() / "Library/Android/sdk/platform-tools/adb"
    )
)
forward = None


def run(*args):
    return subprocess.run(args, capture_output=True, text=True, timeout=5, check=True).stdout.strip()


def paired_serial():
    if os.getenv("WUKONG_HOST") or not adb.is_file():
        return None
    env_serial = os.getenv("WUKONG_USB_SERIAL", "").strip()
    if env_serial:
        if not re.fullmatch("[A-Za-z0-9_-]+", env_serial):
            return None
        try:
            devices = run(adb, "devices").splitlines()
            return env_serial if f"{env_serial}\tdevice" in devices else None
        except (subprocess.SubprocessError, OSError, ValueError):
            return None
    if sys.platform != "darwin":
        return None
    try:
        serial = run("defaults", "read", "com.miaoqian.wukongagent.desktop", "robotAddress")
        if not re.fullmatch("[A-Za-z0-9_-]+", serial):
            return None
        devices = run(adb, "devices").splitlines()
        return serial if f"{serial}\tdevice" in devices else None
    except (subprocess.SubprocessError, OSError, ValueError):
        return None


def battery():
    """Read only the configured robot, without opening the camera or robot bridge."""
    serial = paired_serial()
    if not serial:
        return None
    try:
        raw = run(adb, "-s", serial, "shell", "dumpsys", "battery")
        fields = dict(re.findall(r"^\s*(level|scale|status|present):\s*(\S+)", raw, re.M))
        level, scale = int(fields["level"]), int(fields["scale"])
        if fields.get("present") == "false" or not 0 <= level <= scale or scale <= 0:
            return None
        return {"percent": round(level * 100 / scale), "charging": fields.get("status") == "2"}
    except (subprocess.SubprocessError, OSError, ValueError, KeyError):
        return None


def selected():
    global forward
    serial = paired_serial()
    if not serial:
        forward = None
        return None
    try:
        if forward and forward[0] == serial and f"{serial} tcp:{forward[1]} tcp:8765" in run(adb, "forward", "--list").splitlines():
            return forward[1]
        port = int(run(adb, "-s", serial, "forward", "tcp:0", "tcp:8765"))
        forward = (serial, port)
        return port
    except (subprocess.SubprocessError, OSError, ValueError):
        return None


def exchange(port, path, body):
    conn = http.client.HTTPConnection("127.0.0.1", port, timeout=45 if body else 4)
    headers = {}
    if isinstance(body, dict):
        body = json.dumps(body).encode()
        headers["Content-Type"] = "application/json"
    elif body:
        headers["Content-Type"] = "audio/wav"
    try:
        conn.request("POST" if body else "GET", path, body, headers)
        response = conn.getresponse()
        if response.status != 200:
            raise ValueError()
        result = json.loads(response.read(1024 * 1024))
        if not isinstance(result, dict):
            raise ValueError()
        return result
    finally:
        conn.close()


class CameraUSBMissing(ConnectionError):
    pass


def camera_frame():
    """Read a single JPEG from the selected robot's ADB loopback bridge only."""
    port = selected()
    if not port:
        raise CameraUSBMissing("USB")
    conn = http.client.HTTPConnection("127.0.0.1", port, timeout=5)
    try:
        conn.request("GET", "/frame")
        response = conn.getresponse()
        if response.status != 200 or response.getheader("Content-Type") != "image/jpeg":
            raise ValueError("camera")
        image = response.read(1024 * 1024)
        if not image.startswith(b"\xff\xd8") or not image.endswith(b"\xff\xd9"):
            raise ValueError("jpeg")
        return image
    finally:
        conn.close()
