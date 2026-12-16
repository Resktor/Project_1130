"""Authenticated classroom transport. Never retry a sent movement over another link."""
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
pair_file = Path.home() / "Library/Application Support/com.miaoqian.wukongwriting.mac/classroom-robot.pairing"

def camera_key_file(pin):
    return pair_file.with_name("writing-camera-" + pin + ".key")


def camera_key(pin):
    try:
        with os.fdopen(os.open(camera_key_file(pin), os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK)) as f:
            meta = os.fstat(f.fileno())
            if not stat.S_ISREG(meta.st_mode) or meta.st_uid != os.getuid() or meta.st_mode & 0o077:
                raise ValueError()
            key = f.read(65)
            if not re.fullmatch("[0-9a-f]{64}", key):
                raise ValueError()
            return key
    except (OSError, ValueError):
        raise HTTPException(403, "本机未获悟空无线摄像头授权") from None


def pairing():
    code = os.getenv("WUKONG_PAIRING")
    if not code:
        with os.fdopen(os.open(pair_file, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK)) as f:
            meta = os.fstat(f.fileno())
            if not stat.S_ISREG(meta.st_mode) or meta.st_uid != os.getuid() or meta.st_mode & 0o077:
                raise ValueError()
            code = f.read(1024)
    url = urlsplit(code.strip())
    fields = parse_qs(url.query)
    pin, token = fields["pin"][0], fields["token"][0]
    if url.scheme != "wukong" or url.port != 8766 or not re.fullmatch("[0-9a-fA-F]{128}", pin + token) or len(pin) != 64:
        raise ValueError()
    return str(ipaddress.IPv4Address(os.getenv("WUKONG_HOST") or url.hostname)), pin.lower(), token


def exchange(path, body=None):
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
        conn.sock.settimeout(45 if body else 4)
        headers = {"Authorization": "Bearer " + token}
        if path in {"/frame", "/operator-stand", "/operator-recover", "/help-answer"}:
            headers["X-Writing-Camera"] = camera_key(pin)
            if path == "/frame":
                conn.sock.settimeout(6)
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
    finally:
        conn.close()
