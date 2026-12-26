"""Welcome Desk output only. No capture, standing or reset. Optional guarded classroom gestures."""
import asyncio
import http.client
import os
import subprocess
import tempfile
import threading
import time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

from fastapi import HTTPException

from . import audio_output, social, usb_robot, wifi_robot
from . import wukong_transport as transport
from .social import EXPRESSIONS

ERRORS = (OSError, ValueError, KeyError, http.client.HTTPException, HTTPException, subprocess.SubprocessError)


def online_ava(text, rate):
    """Generate one fresh utterance. Only the English line goes to the voice service."""
    import edge_tts

    if not text or len(text) > 500:
        raise ValueError("Invalid lesson line")
    pitch = 4 if text.startswith(("Hi!", "Great,", "Sure.", "Every second")) else 2 if text.endswith("?") else 0
    speed = round((min(.90, max(.5, rate)) - 1) * 100)

    async def synthesize(path):
        options = {}
        if attempt and os.getenv("WUKONG_AVA_RETRY_PROXY"):
            options["proxy"] = os.environ["WUKONG_AVA_RETRY_PROXY"]
        voice = edge_tts.Communicate(text, "en-US-AvaNeural", rate=f"{speed:+d}%", pitch=f"{pitch:+d}Hz", **options)
        await asyncio.wait_for(voice.save(str(path)), timeout=6)

    with tempfile.TemporaryDirectory() as folder:
        path = Path(folder) / "reply.mp3"
        # A retry is safe only before any device command. Discard partial audio.
        for attempt in range(2):
            try:
                asyncio.run(synthesize(path))
                break
            except Exception as exc:
                if attempt:
                    raise ValueError("Online speech unavailable") from exc
                path.unlink(missing_ok=True)
                time.sleep(.2)
        # Ava already applied the requested tempo. Only convert the audio format.
        return transport._to_wav_16k_mono(path)


def synthesize(text, rate):
    started = time.monotonic()
    from . import speaking_cache

    if (text, rate) in speaking_cache.lesson_prompts():
        wav, cached = speaking_cache.lesson_audio((text, rate), online_ava)
        return wav, 0 if cached else max(1, round((time.monotonic() - started) * 1000))
    cached = speaking_cache.read(text, rate)
    if cached is not None:
        return cached, 0
    wav = online_ava(text, rate)
    if not 3200 <= len(wav) - 44 <= 1120000:
        raise ValueError("Unexpected audio duration")
    return wav, round((time.monotonic() - started) * 1000)


class NextVoice:
    """One outstanding online line for this robot. Called only under device_lock."""
    def __init__(self):
        self.pool = ThreadPoolExecutor(max_workers=1, thread_name_prefix="ava-next")
        self.pending = None

    def prepare(self, sid, text):
        key = (sid, text, .90)
        if self.pending:
            previous, expires, future = self.pending
            if not future.done() or (previous == key and time.monotonic() < expires and not future.exception()):
                return
        self.pending = (key, time.monotonic() + 90, self.pool.submit(synthesize, text, .90))

    def take(self, sid, text, rate):
        if not self.pending:
            return None
        key, expires, future = self.pending
        if key != (sid, text, rate):
            return None
        self.pending = None
        if time.monotonic() >= expires or not future.done() or future.exception():
            return None
        return future.result()


next_voice = NextVoice()


# A missing motor receipt locks further movement across sessions until the
# operator has checked the robot and restarted the service. Never auto-recover.
motion_fault = threading.Event()


def checked_pose(exchange):
    pose = exchange("/classroom-pose")
    if pose.get("blocked"):
        raise ValueError("Hardware lock")
    if (pose.get("ok") is not True or pose.get("posture") != "STAND"
            or pose.get("busy") is not False or pose.get("blocked") is not False
            or pose.get("cachedAngles") is not False or not pose.get("lessonHeadV1")
            or not pose.get("lessonArmsV2") or not social.supports_ok(pose)
            or social.arm_profile(pose)[0] != "shoulder"):
        raise ValueError("No verified standing home pose")
    return pose["angles"]


def gesture_job(exchange, cue, result, ready):
    if motion_fault.is_set() or os.getenv("WUKONG_PAUSE_MOTION") == "1":
        result.update(motion="paused", motionIssue="关节保护中，请先检查机身")
        return
    sent = False
    try:
        def guarded(path, body=None):
            nonlocal sent
            if path == "/command":
                # social.execute has just checked service, capability and idle state.
                battery = exchange("/battery")
                if battery and battery.get("charging") is True:
                    raise ValueError("Charging")
                if (not battery or battery.get("charging") is not False
                        or type(battery.get("percent")) is not int or not 20 <= battery["percent"] <= 100):
                    raise ValueError("Power")
                first = checked_pose(exchange)
                time.sleep(0.35)
                second = checked_pose(exchange)
                if sent or any(abs(second[j] - first[j]) > 2 for j in social.JOINTS):
                    raise ValueError("Unstable")
                if cue == "left_invite" and any(
                    abs(second[j] - {"1":150, "3":90}.get(j,120)) > 3 for j in social.JOINTS
                ):
                    raise ValueError("Accent pose")
                home.update(second)
                # Launch all three channels together only after both stable samples.
                ready()
                sent = True
                response = exchange(path, body)
                if cue == "left_invite":
                    expected = {"3":40}
                    readings = {}
                    for j, offset in expected.items():
                        peak = response.get("peaks", {}).get(j)
                        returned = response.get("returned", {}).get(j)
                        if (type(peak) is not int or type(returned) is not int
                                or abs(peak - home[j] - offset) > 4 or abs(returned - home[j]) > 4):
                            raise ValueError("Missing or unexpected shoulder travel")
                        readings[j] = {"home": home[j], "peak": peak, "returned": returned}
                    result["shoulders"] = readings
                elif body.get("action") == "classroom_arm":
                    measurements = {key: response.get(key) for key in ("home", "peak", "returned")}
                    if not all(type(v) is int for v in measurements.values()):
                        raise ValueError("Missing arm readings")
                    result["shoulderDegrees"] = measurements
                    if (abs(measurements["home"] - home["1"]) > 4
                            or abs(measurements["returned"] - measurements["home"]) > 4
                            or abs(measurements["home"] - measurements["peak"] - {"arm_invite":36,"arm_praise":48,"arm_hello":64}[cue]) > 5):
                        raise ValueError("Unexpected arm travel")
                return response
            return exchange(path, body)

        home = {}
        receipt = social.execute(cue, guarded, profile="shoulder")
        if not sent or receipt.get("performed") != cue:
            raise ValueError("Unconfirmed")
        max_delta = 0
        for _ in range(2):
            time.sleep(0.25)
            after = checked_pose(exchange)
            max_delta = max(max_delta, max(abs(after[j] - home[j]) for j in social.JOINTS))
            if max_delta > 4:
                raise ValueError("Return mismatch")
        result.update(motion="completed", poseVerified=True, bodyMaxDelta=max_delta)
    except ERRORS + (TypeError, AttributeError) as exc:
        if sent:
            motion_fault.set()
            reason = "未确认动作或回位，已锁定关节。请现场检查，勿重复动作"
        else:
            reason = {
                "Charging": "正在充电，已暂停关节动作",
                "Power": "电量不足或供电状态未知，已暂停动作",
                "Hardware lock": "机身关节保护已锁定，请现场检查，勿重复起立或复位",
                "No verified standing home pose": "站姿、关节起始位置或动作能力未通过检查",
                "Accent pose": "左臂起始位置未通过检查，已暂停动作",
                "Unstable": "关节读数不稳定，已暂停动作",
            }.get(str(exc), "未通过动作检查，已暂停动作")
        result.update(motion="paused", motionIssue=reason)


def perform(d):
    """Pin one link per directive. Record separate bridge responses, never replay on timeout."""
    start = time.monotonic()
    result = {"directiveId": d["directiveId"], "motion": "disabled", "face": "not_sent",
              "voice": "not_sent" if d["allowSpeech"] else "silent"}
    # A spoken answer or idle offer may arrive while the last PCM packet drains.
    if not transport.device_lock.acquire(timeout=1.0):
        return {**result, "error": "悟空正在执行其他任务，请稍后重试。"}
    try:
        try:
            wav = None
            if d["allowSpeech"]:
                text, rate = d["utteranceEn"], d["speechRate"]
                ready = next_voice.take(d.get("sessionId"), text, rate)
                raw, result["synthesisMs"] = ready or synthesize(text, rate)
                result["preparedOnline"] = ready is not None or result["synthesisMs"] == 0
                result["synthesisWaitMs"] = round((time.monotonic() - start) * 1000)
                result["voiceSource"] = "Ava-online"
                wav = audio_output.scale(raw,18)
                result["audioMs"] = round((len(wav) - 44) / 32)
                if not 100 <= result["audioMs"] <= 35000:
                    raise ValueError("Unexpected audio duration")
        except ERRORS + (ImportError,):
            return {**result, "error": "Ava 在线合成失败，尚未播报。请检查网络和语音服务后重试。"}
        port = usb_robot.selected()
        result["transport"] = "USB" if port else "Wi-Fi"

        def exchange(path, body=None):
            if path == "/command" and body and body.get("action") != "none":
                result["motionStartMs"] = round((time.monotonic()-start)*1000)
            return usb_robot.exchange(port, path, body) if port else wifi_robot.exchange(path, body)

        name = d["expression"]
        face = EXPRESSIONS[name]
        result["expression"] = name
        result["expressionId"] = face

        def channel(key, path, body):
            result[key + "StartMs"] = round((time.monotonic() - start) * 1000)
            try:
                reply = exchange(path, body)
                ok = reply.get("ok") is True and reply.get("result") == "completed"
            except ERRORS:
                ok = False
            result[key + "EndMs"] = round((time.monotonic() - start) * 1000)
            result[key] = "completed" if ok else "unconfirmed"

        cue = d.get("gesture")
        result["gesture"] = cue
        # For moving turns, use the idle check inside social.execute as the
        # common gate. Keep variable preflight latency out of the media timeline.
        # A silent or vetoed motion still gets an independent media-only path.
        with ThreadPoolExecutor(max_workers=2) as pool:
            media = []

            def start_media():
                if media:
                    return
                media.append(pool.submit(channel, "face", "/command", {
                    "action": "none", "expression": "play_expression", "expressionId": face, "loopCount": 1,
                }))
                if wav:
                    media.append(pool.submit(channel, "voice", "/play-audio", wav))
                    if d.get("upcomingLine"):
                        next_voice.prepare(d["sessionId"], d["upcomingLine"])

            if d.get("motionConfirmed") is True and cue in {
                "nod", "tilt", "shake", "arm_hello", "arm_invite", "arm_praise", "left_invite"
            }:
                gesture_job(exchange, cue, result, start_media)
            if not media:
                health = exchange("/health")
                if health.get("service") != "wukong-agent" or health.get("ok") is not True:
                    raise ValueError("Missing agent")
                status = exchange("/status")
                if status.get("ok") is not True or status.get("actionPlaying") is not False or status.get("audioPlaying"):
                    return {**result, "error": "设备忙或状态未知，请稍后重试。"}
                start_media()
            for job in media:
                job.result()
        # A missed expression must not trigger a second playback of a confirmed sentence.
        if result["voice" if wav else "face"] != "completed":
            result["error"] = "机身未确认完成，请确认已停止后再重试。"
        return result
    except ERRORS:
        return {**result, "error": "无法确认悟空连接，请检查配对和机身桥接。"}
    finally:
        transport.device_lock.release()
