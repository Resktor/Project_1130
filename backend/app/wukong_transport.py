"""Shared Wukong hardware transport layer for all course modules (writing, listening_speaking, reading, ...).

Shares the single global device_lock and USB/Wi-Fi transport (/play-audio, /command, /frame, /help-answer)
with the writing classroom module so every course module speaks through Wukong's speaker when connected.
"""
from __future__ import annotations

import http.client
import shutil
import subprocess
import sys
import tempfile
import threading
import wave
from io import BytesIO
from pathlib import Path
from typing import Any

from fastapi import HTTPException

from . import audio_output, usb_robot, wifi_robot

# Single shared hardware mutex across all modules (writing, listening_speaking, future reading/speaking).
device_lock = threading.Lock()

PUBLIC_DIR = Path(__file__).resolve().parents[2] / "frontend" / "public"

# Safe, allowlisted non-arm cues for shared cross-module command dispatch.
SHARED_HEAD_ACTIONS: dict[str, str] = {
    "nod": "011",
    "tilt_head": "038",
    "tilt": "038",
    "soft_nod": "speakingAct2",
    "listen_tilt": "speakingAct3",
}

SHARED_EXPRESSIONS: dict[str, str] = {
    "happy": "emo_007",
    "smile": "emo_007",
    "thinking": "thinking_2",
    "curious": "codemao13",
    "encouraging": "emo_029",
    "focus": "emo_032",
    "listen": "001blink",
    "blink": "codemao20",
}


def _exchange(path: str, body: Any = None) -> tuple[dict[str, Any], str]:
    port = usb_robot.selected()
    if port:
        return usb_robot.exchange(port, path, body), "USB"
    return wifi_robot.exchange(path, body), "Wi-Fi"


def probe_hardware() -> dict[str, Any]:
    """Non-intrusive check for whether a real Wukong robot is currently reachable via USB or Wi-Fi."""
    try:
        health, via = _exchange("/health")
        if health.get("ok") is True and health.get("service") == "wukong-agent":
            return {"connected": True, "transport": via}
        return {"connected": False, "transport": "virtual", "reason": "unrecognized_device"}
    except (FileNotFoundError, HTTPException, OSError, ValueError, KeyError, http.client.HTTPException):
        return {"connected": False, "transport": "virtual"}


def _mac_speech_pcm(file_path: Path) -> bytes:
    """Decode a speech clip whose tempo was already set by the voice service."""
    with tempfile.TemporaryDirectory() as folder:
        target = Path(folder) / "speech.wav"
        subprocess.run(
            [
                "/usr/bin/afconvert",
                "-f",
                "WAVE",
                "-d",
                "LEI16@16000",
                "-c",
                "1",
                str(file_path),
                str(target),
            ],
            capture_output=True,
            check=True,
            timeout=10,
        )
        with wave.open(str(target), "rb") as wav:
            if wav.getparams()[:3] != (1, 2, 16000):
                raise wave.Error("invalid speech format")
            return wav.readframes(wav.getnframes())


def _to_wav_16k_mono(file_path: Path, rate: float = 1.0) -> bytes:
    """Convert local textbook audio (.mp3/.wav) into 16kHz 16-bit mono WAV for Wukong /play-audio."""
    if file_path.suffix.lower() == ".wav" and abs(rate - 1.0) < 0.01:
        return file_path.read_bytes()

    clamped_rate = min(1.5, max(0.5, float(rate)))
    filters = [f"atempo={clamped_rate:.2f}"] if abs(clamped_rate - 1.0) >= 0.01 else []
    cmd = ["ffmpeg", "-v", "error", "-nostdin", "-i", str(file_path)]
    if filters:
        cmd.extend(["-af", ",".join(filters)])
    cmd.extend(["-ar", "16000", "-ac", "1", "-f", "s16le", "pipe:1"])

    native = (
        sys.platform == "darwin"
        and not filters
        and file_path.suffix.lower() == ".mp3"
        and not shutil.which("ffmpeg")
    )
    try:
        pcm = (
            _mac_speech_pcm(file_path)
            if native
            else subprocess.run(cmd, capture_output=True, check=True, timeout=10).stdout
        )
    except (OSError, subprocess.SubprocessError, EOFError, wave.Error) as exc:
        if file_path.suffix.lower() == ".wav":
            return file_path.read_bytes()
        if native:
            raise HTTPException(
                502, "系统音频转换失败，请检查录音或安装 ffmpeg"
            ) from None
        raise HTTPException(
            502, f"音频转码失败（需要 ffmpeg）：{type(exc).__name__}"
        ) from None

    buf = BytesIO()
    with wave.open(buf, "wb") as dest:
        dest.setparams((1, 2, 16000, 0, "NONE", "NONE"))
        dest.writeframes(pcm)
    return buf.getvalue()


def play_wav(wav_bytes: bytes, *, volume: int = 100) -> dict[str, Any]:
    """Play a WAV buffer on the connected Wukong speaker under the shared device_lock."""
    if volume <= 0:
        return {"ok": True, "state": "muted", "transport": "virtual"}
    if not device_lock.acquire(False):
        raise HTTPException(409, "设备正忙")
    try:
        status, via = _exchange("/status")
        if status.get("ok") is not True or status.get("actionPlaying") is not False or status.get("audioPlaying"):
            raise HTTPException(409, "设备正忙")
        scaled = audio_output.scale(wav_bytes, volume)
        result, via = _exchange("/play-audio", scaled)
        if result.get("ok") is not True or result.get("result") != "completed":
            raise HTTPException(502, "设备未确认音频播放完成")
        return {"ok": True, "state": "completed", "transport": via}
    except FileNotFoundError:
        raise HTTPException(503, "未找到悟空配对文件") from None
    except HTTPException:
        raise
    except (OSError, ValueError, KeyError, http.client.HTTPException):
        raise HTTPException(503, "请检查悟空连接状态") from None
    finally:
        device_lock.release()


def play_public_audio(audio_url: str, *, volume: int = 100, rate: float = 1.0) -> dict[str, Any]:
    """Play a local asset under frontend/public/audio/... via Wukong speaker."""
    clean_rel = audio_url.lstrip("/")
    target = (PUBLIC_DIR / clean_rel).resolve()
    try:
        target.relative_to(PUBLIC_DIR.resolve())
    except ValueError:
        raise HTTPException(400, "非法的音频路径") from None
    if not target.is_file():
        raise HTTPException(404, f"未找到音频资源：{audio_url}")
    wav_bytes = _to_wav_16k_mono(target, rate=rate)
    return play_wav(wav_bytes, volume=volume)


def speak_text(text: str, *, volume: int = 100) -> dict[str, Any]:
    """Synthesize short coaching text and play it via Wukong speaker."""
    wav_bytes = audio_output.teacher_voice(text)
    if not wav_bytes:
        raise HTTPException(503, "语音合成暂不可用")
    return play_wav(wav_bytes, volume=volume)


def send_safe_command(*, action: str | None = None, expression: str | None = None) -> dict[str, Any]:
    """Dispatch an allowlisted head action or expression to real Wukong via /command."""
    body: dict[str, Any] = {"action": "none", "expression": "none"}
    if action and action in SHARED_HEAD_ACTIONS:
        body["action"] = "play_action"
        body["actionId"] = SHARED_HEAD_ACTIONS[action]
    if expression and expression in SHARED_EXPRESSIONS:
        body["expression"] = "play_expression"
        body["expressionId"] = SHARED_EXPRESSIONS[expression]
        body["loopCount"] = 1
    if body["action"] == "none" and body["expression"] == "none":
        return {"ok": True, "state": "noop", "transport": "virtual"}

    if not device_lock.acquire(False):
        raise HTTPException(409, "设备正忙")
    try:
        result, via = _exchange("/command", body)
        if result.get("ok") is not True or result.get("result") != "completed":
            raise HTTPException(502, "设备未确认指令完成")
        return {"ok": True, "state": "completed", "transport": via}
    except FileNotFoundError:
        raise HTTPException(503, "未找到悟空配对文件") from None
    except HTTPException:
        raise
    except (OSError, ValueError, KeyError, http.client.HTTPException):
        raise HTTPException(503, "请检查悟空连接状态") from None
    finally:
        device_lock.release()


def capture_frame() -> bytes:
    """On-demand camera snapshot shared across modules (USB first, then Wi-Fi)."""
    try:
        return usb_robot.camera_frame()
    except usb_robot.CameraUSBMissing:
        return wifi_robot.exchange("/frame")


def ask_help_answer(intent: str = "help") -> dict[str, Any]:
    """Short yes/no voice confirmation via Wukong /help-answer."""
    if not device_lock.acquire(False):
        raise HTTPException(409, "悟空正在忙")
    try:
        data, via = _exchange("/help-answer", {"intent": intent})
        value = data.get("choice")
        return {"choice": value if value in ("yes", "no") else "unknown", "transport": via}
    except (OSError, ValueError, http.client.HTTPException):
        raise HTTPException(503, "悟空暂时听不清") from None
    finally:
        device_lock.release()


# ---------------------------------------------------------------------------
# Placeholder for future hardware long-audio recording (intentionally unimplemented).
# TODO(long-recording): 后续拿到真机/耳麦长录音协议后，在此扩展 start_long_recording / stop_long_recording，
# 与前端浏览器麦克风采集统一走同一套评测入参，当前阶段不实现。
# ---------------------------------------------------------------------------
