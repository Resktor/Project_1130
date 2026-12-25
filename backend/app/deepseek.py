"""Shared operator credentials and allowed endpoints for the DeepSeek provider."""

import asyncio
import os
import re
import subprocess
from pathlib import Path

from fastapi import HTTPException

from .schemas import LlmOverride

BASE = "https://api.deepseek.com/v1"
MODELS = ("deepseek-flash", "deepseek-v4-flash", "deepseek-chat")
AUTH = "DeepSeek 认证失败，请检查 API Key。"


def keychain():
    if os.getenv("WUKONG_SPEAKING_KEYCHAIN") != "1":
        return ""
    try:
        helper = Path(__file__).resolve().parents[2] / "configure-deepseek"
        if not helper.is_file():
            helper = (
                Path(__file__).resolve().parents[1] / ".venv/bin/configure-deepseek"
            )
        result = subprocess.run(
            [str(helper), "--read"], capture_output=True, timeout=8, check=False
        )
        return result.stdout.decode().strip() if result.returncode == 0 else ""
    except (OSError, subprocess.TimeoutExpired, UnicodeError):
        return ""


async def credentials(override):
    # Neither a browser override nor a general provider setting can redirect this key.
    if override and (override.apiBaseUrl or BASE).rstrip("/") not in (
        BASE,
        "https://api.deepseek.com",
    ):
        raise HTTPException(400, "完整课只支持 DeepSeek 官方接口。")
    key = (override.apiKey or "").strip() if override else ""
    if not key:
        key = await asyncio.to_thread(keychain)
    if not key and os.getenv("DEEPSEEK_BASE_URL", BASE).rstrip("/") in (
        BASE,
        "https://api.deepseek.com",
    ):
        key = os.getenv("DEEPSEEK_API_KEY", "").strip()
    if not key or not re.fullmatch(r"[!-~]{8,256}", key):
        raise HTTPException(401, AUTH)
    model = override.model if override and override.model in MODELS else MODELS[0]
    return LlmOverride(apiBaseUrl=BASE, apiKey=key, model=model)
