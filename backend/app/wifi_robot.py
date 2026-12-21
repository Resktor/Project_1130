"""Authenticated classroom transport. Never retry a sent movement over another link."""
from contextlib import contextmanager
import http.client
import os
import re
from fastapi import HTTPException
import hashlib
import hmac
import ipaddress
import json
from pathlib import Path
import ssl
import stat
from urllib.parse import urlsplit, parse_qs

_env_pair_file = os.getenv("WUKONG_PAIR_FILE", "").strip()
_env_data_dir = os.getenv("WUKONG_DATA_DIR", "").strip()
pair_file = (
    Path(_env_pair_file)
    if _env_pair_file
    else (
        Path(_env_data_dir) / "classroom-robot.pairing"
        if _env_data_dir
        else Path.home() / "Library/Application Support/com.miaoqian.wukongwriting.mac/classroom-robot.pairing"
    )
)


def _read_private_file(path: Path, limit: int) -> str:
    if hasattr(os, "getuid") and hasattr(os, "O_NOFOLLOW"):
        flags = os.O_RDONLY | os.O_NOFOLLOW | getattr(os, "O_NONBLOCK", 0)
        with os.fdopen(os.open(path, flags)) as f:
            meta = os.fstat(f.fileno())
            if not stat.S_ISREG(meta.st_mode) or meta.st_uid != os.getuid() or meta.st_mode & 0o077:
                raise ValueError()
            return f.read(limit)
    if path.is_symlink() or not path.is_file():
        raise FileNotFoundError(str(path))
    with path.open("r", encoding="utf-8") as f:
        return f.read(limit)


def camera_key_file(pin):
    return pair_file.with_name("writing-camera-" + pin + ".key")


def camera_key(pin):
    try:
        key = _read_private_file(camera_key_file(pin), 65)
        if not re.fullmatch("[0-9a-f]{64}", key):
            raise ValueError()
        return key
    except (OSError, ValueError):
        raise HTTPException(403, "本机未获悟空无线摄像头授权") from None


def pairing():
    code = os.getenv("WUKONG_PAIRING")
    if not code:
        code = _read_private_file(pair_file, 1024)
    url = urlsplit(code.strip())
    fields = parse_qs(url.query)
    pin, token = fields["pin"][0], fields["token"][0]
    if url.scheme != "wukong" or url.port != 8766 or not re.fullmatch("[0-9a-fA-F]{128}", pin + token) or len(pin) != 64:
        raise ValueError()
    return str(ipaddress.IPv4Address(os.getenv("WUKONG_HOST") or url.hostname)), pin.lower(), token


@contextmanager
def paired_connection(path,timeout):
    host, pin, token = pairing()
    # The device uses a self-signed certificate. Check the exact paired DER
    # fingerprint on this socket before sending even the authorization header.
    context = ssl.SSLContext(ssl.PROTOCOL_TLS_CLIENT)
    context.check_hostname = False
    context.verify_mode = ssl.CERT_NONE
    conn = http.client.HTTPSConnection(host, 8766, timeout=3, context=context)
    conn.auto_open = False
    try:
        conn.connect()
        cert = conn.sock.getpeercert(binary_form=True)
        if not hmac.compare_digest(hashlib.sha256(cert).hexdigest(), pin):
            raise HTTPException(502, "证书与配对记录不符")
        conn.sock.settimeout(timeout)
        headers = {"Authorization": "Bearer " + token}
        if path in {"/frame", "/operator-stand", "/operator-recover", "/help-answer", "/lesson-mic"}:
            headers["X-Writing-Camera"] = camera_key(pin)
            if path == "/frame":
                conn.sock.settimeout(6)
        yield conn, headers
    finally:
        conn.close()


def exchange(path, body=None):
    with paired_connection(path,45 if body else 4) as (conn,headers):
        if isinstance(body, dict):
            body = json.dumps(body).encode()
            headers["Content-Type"] = "application/json"
        elif body:
            headers["Content-Type"] = "audio/wav"
        conn.request("POST" if body else "GET", path, body, headers)
        response = conn.getresponse()
        if path == "/frame":
            if response.status == 403:
                raise HTTPException(403, "悟空无线摄像头授权无效")
            if response.status != 200 or response.getheader("Content-Type") != "image/jpeg":
                raise ValueError("camera")
            frame = response.read(1024 * 1024 + 1)
            if len(frame) > 1024 * 1024 or not frame.startswith(b"\xff\xd8") or not frame.endswith(b"\xff\xd9"):
                raise ValueError("jpeg")
            return frame
        if response.status != 200:
            raise HTTPException(502, "设备拒绝请求")
        data = json.loads(response.read(1024 * 1024))
        if not isinstance(data, dict):
            raise ValueError()
        return data
