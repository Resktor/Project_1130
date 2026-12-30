"""Private P0 host integration. No registration on the general-purpose web server."""
import asyncio
import http.client
import ipaddress
import time
import wave
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

from fastapi import APIRouter, HTTPException, Request, Response
from pydantic import Field

from .... import audio_output, classroom_auth, wifi_robot, wukong_transport
from ....social import EXPRESSIONS
from ....classroom_auth import ClassroomRoute, Owner
from ...protocol import Id, Strict
from . import device_receipts, voice_bank
from .api import lookup

ORIGIN = "http://127.0.0.1:5173"
router = APIRouter(prefix="/api/classroom/output", route_class=ClassroomRoute)


def paired_endpoint():
    """Only use an existing private LAN pairing. The caller never supplies a host."""
    try:
        host, _, _ = wifi_robot.pairing()
        address = ipaddress.IPv4Address(host)
        if any(address in ipaddress.ip_network(prefix) for prefix in (
            "10.0.0.0/8", "172.16.0.0/12", "192.168.0.0/16"
        )):
            return host, 8766
    except (OSError, KeyError, ValueError, IndexError):
        pass
    return None


BRIDGE_ERRORS = (HTTPException, OSError, http.client.HTTPException, ValueError, KeyError, IndexError)


def _bridge_state():
    health = wifi_robot.exchange("/health")
    if health.get("ok") is not True or health.get("service") != "wukong-agent":
        return "unknown"
    status = wifi_robot.exchange("/status")
    if status.get("ok") is not True:
        return "unknown"
    if status.get("actionPlaying") is not False or status.get("audioPlaying") is not False:
        return "busy"
    return "ready"


def probe():
    """Read only. Never play an expression or audio to test connectivity."""
    if paired_endpoint() is None:
        return {"state": "unpaired"}
    if not wukong_transport.device_lock.acquire(blocking=False):
        return {"state": "busy"}
    try:
        state = _bridge_state()
        if state != "ready":
            return {"state": state}
        info = {"state": "ready"}
        try:
            level = wifi_robot.exchange("/battery").get("percent")
            if type(level) is int and 0 <= level <= 100:
                info["battery"] = level
        except (HTTPException, OSError, http.client.HTTPException, ValueError, KeyError):
            pass  # Older bridges may omit battery reporting.
        return info
    except HTTPException as exc:
        return {"state": "certificate" if "证书" in str(exc.detail) else "rejected"}
    except (OSError, http.client.HTTPException, ValueError, KeyError, IndexError):
        return {"state": "offline"}
    finally:
        wukong_transport.device_lock.release()


class Output:
    def __init__(self, folder):
        self.folder = Path(folder)
        self.active = None
        self.last = {}
        self.generation = 0
        self.link = None

    def state(self, token):
        if token and token == self.active:
            return self.last
        return {"state": "idle" if paired_endpoint() else "unpaired"}

    def reset(self):
        if self.link:
            self.link.current = None
            self.link.preferences.clear()
        self.generation += 1
        self.active = None
        self.last = {}

    def clip(self, voice, snapshot=None, *, robot=False):
        try:
            return voice_bank.read(self.folder, voice, snapshot, robot=robot)
        except (OSError, ValueError, EOFError, wave.Error):
            raise HTTPException(404, "这段内容没有匹配的本机录音，可继续文字学习。") from None


def install(app, folder):
    app.state.tablet_output = Output(folder)
    app.include_router(router)


def host(request):
    if str(request.base_url).rstrip("/") != ORIGIN or (
        request.method == "POST" and request.headers.get("origin") != ORIGIN
    ):
        raise HTTPException(403, "请在本机课堂操作")
    return request.app.state.tablet_output


@router.get("/status")
async def status(request: Request, owner: Owner):
    return host(request).state(classroom_auth.token(request))


@router.get("/capabilities")
async def capabilities(request: Request, owner: Owner):
    """Only return the subset used by the course, over the actual paired link."""
    speaker = connected(request)
    if not speaker.link:
        raise HTTPException(404)
    try:
        return await asyncio.to_thread(speaker.link.check)
    except BRIDGE_ERRORS:
        raise HTTPException(503, "无法确认当前连接的课堂能力") from None


@router.post("/connect")
async def connect(request: Request, owner: Owner):
    speaker = host(request)
    speaker.reset()
    generation = speaker.generation
    try:
        result = await asyncio.wait_for(asyncio.to_thread(probe), 12)
    except asyncio.TimeoutError:
        result = {"state": "offline"}
    if generation != speaker.generation or not classroom_auth.current(request) or await request.is_disconnected():
        raise HTTPException(409, "连接已取消，请重新检测。")
    if result["state"] == "ready":
        speaker.active = classroom_auth.token(request)
        speaker.last = result
    return result


@router.post("/disconnect")
async def disconnect(request: Request, owner: Owner):
    speaker = host(request)
    speaker.reset()
    return speaker.state(classroom_auth.token(request))


def live_question(runtime, sid, version, owner):
    state = lookup(runtime, sid, owner)
    snap = state["snapshot"]
    if (
        not snap or state["status"] != "running" or version != state["version"]
        or snap["quiet"] or snap.get("speaking") or time.time() >= snap["deadline"]
    ):
        raise HTTPException(409, "题目已变化或当前不宜播放。")
    return snap


@router.get("/clip/{voice}")
async def clip(voice: voice_bank.VoiceId, owner: Owner, request: Request,
               sid: Id | None = None, version: int | None = None):
    speaker = host(request)
    snap = live_question(request.app.state.runtime, sid, version, owner) if sid is not None else None
    return Response(speaker.clip(voice, snap), media_type="audio/wav")


class Send(Strict):
    version: int = Field(ge=0)
    voice: voice_bank.VoiceId | None = None
    previous: int = Field(default=0, ge=-1, strict=True)


def connected(request):
    speaker = host(request)
    token = classroom_auth.token(request)
    if not token or speaker.active != token:
        raise HTTPException(409, "请先连接悟空。")
    return speaker


@router.get("/lessons/{sid}/receipt")
async def receipt(sid: Id, version: int, owner: Owner, request: Request):
    speaker = host(request)
    runtime = request.app.state.runtime
    state = lookup(runtime, sid, owner)
    if state["version"] != version:
        raise HTTPException(409, "题目已变化。")
    voices = voice_bank.available(speaker.folder, state["snapshot"]) if state["snapshot"] else []
    with runtime.store.transaction() as conn:
        result = device_receipts.read(conn, sid, version)
        result["voices"] = voices
        return result


def _play(face, wav):
    """One whitelisted expression with optional fixed audio, on the paired Wi-Fi bridge."""
    channels = {"face": "not_sent", "voice": "not_sent" if wav is not None else "silent"}
    if face not in ("smile", "grin", "thinking") or not wukong_transport.device_lock.acquire(blocking=False):
        return channels
    try:
        if _bridge_state() != "ready":
            return channels
        expression = {
            "action": "none", "expression": "play_expression",
            "expressionId": EXPRESSIONS[face], "loopCount": 1,
        }

        def transmit(path, payload):
            try:
                reply = wifi_robot.exchange(path, payload)
                if reply.get("ok") is True and reply.get("result") == "completed":
                    return "completed"
            except BRIDGE_ERRORS:
                pass
            return "unconfirmed"

        with ThreadPoolExecutor(max_workers=2) as pool:
            sends = {"face": pool.submit(transmit, "/command", expression)}
            if wav is not None:
                sends["voice"] = pool.submit(transmit, "/play-audio", wav)
            for name, job in sends.items():
                channels[name] = job.result()
    finally:
        wukong_transport.device_lock.release()
    return channels


@router.post("/lessons/{sid}/send")
async def send(sid: Id, body: Send, owner: Owner, request: Request):
    speaker = connected(request)
    runtime = request.app.state.runtime
    snap = live_question(runtime, sid, body.version, owner)
    face = snap["robot"]["expression"]
    if face not in ("smile", "grin", "thinking"):
        raise HTTPException(409, "未确认表情")
    wav = None
    if body.voice is not None:
        wav = audio_output.scale(speaker.clip(body.voice, snap, robot=True), 18)
    device_receipts.claim(runtime, sid, body.version, body.previous)
    channels = {}
    try:
        async with asyncio.timeout(60):
            if speaker.link:
                channels = await asyncio.to_thread(speaker.link.manual, request, owner,
                    sid, body.version, snap, body.voice, body.previous, wav)
            else:
                channels = await asyncio.to_thread(_play, face, wav)
    except BRIDGE_ERRORS + (RuntimeError,):
        # The first request may have reached the device. Never resend automatically.
        pass
    finally:
        result = device_receipts.finish(runtime, sid, body.version, wav is not None, channels)
    return {**result, "mode": "physical"}
