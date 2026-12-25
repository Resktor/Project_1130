from __future__ import annotations

import asyncio
import json
import time
import uuid
from collections import deque
from contextlib import asynccontextmanager
from typing import Any

from fastapi import FastAPI, HTTPException, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import StreamingResponse

from .social import router as social_router
from . import speaking_api, transfer
from . import agent_engine, db, kb_service, llm_service, robot_gateway, speech_evaluator, wukong_transport
from .schemas import (
    EventIngestRequest,
    HintProxyRequest,
    HintProxyResponse,
    LlmTestRequest,
    LlmTestResponse,
    MemorySyncRequest,
    NextStepRequest,
    NextStepResponse,
    PerceptionEventRequest,
    QuizGradeRequest,
    QuizGradeResponse,
    QuizRevealRequest,
    QuizRevealResponse,
    RoleplayProxyRequest,
    RoleplayProxyResponse,
    SpeechAttemptRequest,
    SpeechAttemptResponse,
    WukongCommandRequest,
    WukongPlayAudioRequest,
)

_finalized_speeches: deque[tuple[str, int]] = deque(maxlen=512)
_sse_subscribers: set[tuple[str, str | None, asyncio.Queue[dict[str, Any] | None]]] = set()


def _publish_perception_event(payload: dict[str, Any]) -> None:
    event_student_id = payload["studentId"]
    event_session_id = payload["sessionId"]
    for sub_student_id, sub_session_id, queue in list(_sse_subscribers):
        if sub_student_id != event_student_id:
            continue
        if event_session_id != "default" and sub_session_id is not None and sub_session_id != event_session_id:
            continue
        if queue.full():
            queue.get_nowait()
        queue.put_nowait(payload)


def _close_sse_subscribers() -> None:
    for _, _, queue in list(_sse_subscribers):
        if queue.full():
            queue.get_nowait()
        queue.put_nowait(None)


def _map_perception_signal(req: PerceptionEventRequest) -> str | None:
    behavior = req.data.get("behavior")
    if req.type == "map_point":
        return "map_point"
    if req.type == "behavior_start":
        if behavior in ("hand_raise", "hands_up"):
            return "hand_raise"
        if behavior == "look_away":
            return "distracted"
        if behavior == "face_robot":
            return "focus_restored"
        if behavior == "look_at_pad":
            return "look_at_pad"
        if behavior == "uncertain":
            return "visual_uncertain"
    if req.type == "behavior_end" and behavior == "look_away":
        return "distracted_end"
    if req.type == "gaze_change":
        gaze_to = req.data.get("to")
        return {
            "look_at_pad": "look_at_pad",
            "pad": "look_at_pad",
            "face_robot": "focus_restored",
            "robot": "focus_restored",
            "camera": "focus_restored",
            "look_away": "distracted",
            "away": "distracted",
            "uncertain": "visual_uncertain",
            "unknown": "visual_uncertain",
        }.get(str(gaze_to))
    return {
        "speech_start": "speech_busy",
        "speech_end": "speech_idle",
        "asr_final": "asr_final",
        "asr_partial": "asr_partial",
    }.get(req.type)


@asynccontextmanager
async def lifespan(_app: FastAPI):
    db.init_db()
    if not transfer.tablet:
        _app.state.runtime = create_runtime()
        classroom_auth.initialize(_app.state.runtime.store)
        _app.state.runtime.initialize()
    transfer.start()
    try:
        yield
    finally:
        if not transfer.tablet:
            await _app.state.runtime.shutdown()
        _close_sse_subscribers()
        transfer.stop()
        await llm_service.close_http_client()


app = FastAPI(
    title="Wukong Embodied Learning Agent API",
    version="0.2.0",
    lifespan=lifespan,
)

if not transfer.tablet:
    from . import classroom_auth
    from .agent import create_runtime
    from .agent.api import router as agent_router
    from .agent.skills.adaptive.api import router as classroom_router
    app.include_router(classroom_auth.router)
    app.include_router(classroom_router)
    app.include_router(agent_router)
    from .agent.api import legacy_profile
    app.add_api_route("/api/runtime/profile/{student_id}", legacy_profile, methods=["GET"])
app.include_router(social_router)
app.include_router(transfer.router)
app.include_router(speaking_api.router)
app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)


@app.get("/api/health")
def health():
    try:
        kb = kb_service.load_kb()
        if not isinstance(kb, dict) or not isinstance(kb.get("knowledgeGraph"), list):
            raise ValueError("chapter unavailable")
    except (OSError, ValueError):
        kb = {}
    evaluator = speech_evaluator.get_speech_evaluator()
    gateway = robot_gateway.get_robot_gateway()
    return {
        "ok": True,
        "unitId": kb.get("unitId"),
        "knowledgeNodeCount": len(kb.get("knowledgeGraph", [])),
        "llmConfigured": llm_service.is_server_llm_configured(),
        "speechEvaluator": {
            "engine": evaluator.engine_name,
            "modeLabel": evaluator.mode_label,
            "isMock": evaluator.is_mock,
        },
        "robotGateway": {
            "adapter": gateway.adapter_name,
            "isVirtual": gateway.is_virtual,
        },
        "latencySummary": db.get_latency_summary(),
    }


@app.get("/api/units")
def list_units():
    return {
        "units": kb_service.list_units(),
        "defaultUnitId": kb_service.DEFAULT_UNIT_ID,
    }


@app.get("/api/wukong/status")
def wukong_hardware_status():
    return wukong_transport.probe_hardware()


@app.post("/api/wukong/play-audio")
def wukong_play_audio(req: WukongPlayAudioRequest):
    if req.audioUrl:
        return wukong_transport.play_public_audio(
            req.audioUrl, volume=req.volume, rate=req.rate
        )
    if req.text and req.text.strip():
        return wukong_transport.speak_text(req.text.strip(), volume=req.volume)
    raise HTTPException(422, "需要提供 audioUrl 或 text")


@app.post("/api/wukong/command")
def wukong_send_command(req: WukongCommandRequest):
    return wukong_transport.send_safe_command(
        action=req.action, expression=req.expression
    )


@app.get("/api/kb/unit1")
def get_unit1_kb():
    return kb_service.get_safe_kb()


@app.post("/api/agent/next-step", response_model=NextStepResponse)
async def next_step(req: NextStepRequest, request: Request):
    if req.unitId == "unit-3" and not transfer.tablet:
        return await request.app.state.runtime.classroom.dispatch("lesson.writing_step", req)
    return await agent_engine.plan_next_step(req)


@app.post("/api/speech/attempts", response_model=SpeechAttemptResponse)
async def create_speech_attempt(req: SpeechAttemptRequest):
    try:
        return await agent_engine.evaluate_speech_attempt(req)
    except KeyError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc


@app.post("/api/quiz/grade", response_model=QuizGradeResponse)
def quiz_grade(req: QuizGradeRequest):
    try:
        return agent_engine.grade_quiz(req)
    except KeyError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc


@app.post("/api/quiz/reveal", response_model=QuizRevealResponse)
def quiz_reveal(req: QuizRevealRequest):
    try:
        return agent_engine.reveal_quiz_answer(req)
    except KeyError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    except PermissionError as exc:
        raise HTTPException(status_code=403, detail=str(exc)) from exc


@app.post("/api/events")
async def ingest_event(
    req: PerceptionEventRequest | EventIngestRequest,
    studentId: str = "stu_demo_01",
    sessionId: str = "default",
):
    event_id = f"bevt_{int(time.time() * 1000)}_{uuid.uuid4().hex[:6]}"
    if isinstance(req, PerceptionEventRequest):
        resolved_student_id = req.studentId or studentId
        resolved_session_id = req.sessionId or sessionId
        speech_id = req.data.get("speech_id")
        speech_key = (
            (resolved_session_id, speech_id)
            if isinstance(speech_id, int) and not isinstance(speech_id, bool)
            else None
        )
        if req.type == "asr_partial" and speech_key is not None and speech_key in _finalized_speeches:
            return {
                "ok": True,
                "ignored": True,
                "reason": "stale_asr_partial",
                "eventId": None,
                "receivedAtIso": None,
                "mappedSignal": None,
            }
        if req.type == "asr_final" and speech_key is not None:
            _finalized_speeches.append(speech_key)

        ref_t = req.end if req.end is not None else req.t
        detection_delay_ms = round(max(0.0, (req.detected_t - ref_t) * 1000.0), 2)
        mapped_signal = _map_perception_signal(req)

        asr_elapsed = req.data.get("asr_elapsed")
        if (
            req.type == "asr_final"
            and isinstance(asr_elapsed, (int, float))
            and not isinstance(asr_elapsed, bool)
        ):
            client_latency_ms = round(float(asr_elapsed) * 1000.0, 2)
            db.record_latency(
                resolved_session_id,
                "edge_rule",
                client_latency_ms,
                "perception_asr",
                student_id=resolved_student_id,
            )
        else:
            client_latency_ms = detection_delay_ms

        event_payload = {
            "t": req.t,
            "start": req.start,
            "end": req.end,
            "detected_t": req.detected_t,
            "confidence": req.confidence,
            "data": req.data,
            "detectionDelayMs": detection_delay_ms,
            "mappedSignal": mapped_signal,
        }
        created_at = db.record_event(
            event_id=event_id,
            session_id=resolved_session_id,
            student_id=resolved_student_id,
            source=req.source,
            event_type=req.type,
            payload=event_payload,
            client_latency_ms=client_latency_ms,
        )
        await speaking_api.perception(resolved_session_id, resolved_student_id, req, mapped_signal)
        _publish_perception_event(
            {
                "eventId": event_id,
                "studentId": resolved_student_id,
                "sessionId": resolved_session_id,
                "source": req.source,
                "type": req.type,
                "mappedSignal": mapped_signal,
                "detectionDelayMs": detection_delay_ms,
                "clientLatencyMs": client_latency_ms,
                "confidence": req.confidence,
                "data": req.data,
                "receivedAtIso": created_at,
            }
        )
        return {
            "ok": True,
            "eventId": event_id,
            "receivedAtIso": created_at,
            "mappedSignal": mapped_signal,
        }

    created_at = db.record_event(
        event_id=event_id,
        session_id=req.sessionId,
        student_id=req.studentId,
        source=req.source,
        event_type=req.eventType,
        payload=req.payload,
        client_latency_ms=req.clientLatencyMs,
    )
    if req.clientLatencyMs is not None:
        db.record_latency(
            req.sessionId,
            "edge_rule",
            req.clientLatencyMs,
            req.source,
            student_id=req.studentId,
        )
    return {
        "ok": True,
        "eventId": event_id,
        "receivedAtIso": created_at,
    }


@app.get("/api/events/stream")
async def stream_perception_events(
    request: Request,
    studentId: str = "stu_demo_01",
    sessionId: str | None = None,
):
    queue: asyncio.Queue[dict[str, Any] | None] = asyncio.Queue(maxsize=64)
    entry = (studentId, sessionId, queue)
    _sse_subscribers.add(entry)

    async def event_generator():
        try:
            init_payload = json.dumps(
                {"studentId": studentId, "sessionId": sessionId},
                ensure_ascii=False,
            )
            yield f"event: connected\ndata: {init_payload}\n\n"
            while True:
                try:
                    item = await asyncio.wait_for(queue.get(), timeout=20.0)
                except asyncio.TimeoutError:
                    if await request.is_disconnected():
                        break
                    yield ": keepalive\n\n"
                    continue
                if item is None:
                    break
                yield f"event: perception\ndata: {json.dumps(item, ensure_ascii=False)}\n\n"
        finally:
            _sse_subscribers.discard(entry)

    return StreamingResponse(
        event_generator(),
        media_type="text/event-stream",
        headers={
            "Cache-Control": "no-cache",
            "Connection": "keep-alive",
            "X-Accel-Buffering": "no",
        },
    )


@app.get("/api/memory/{student_id}")
def get_memory(student_id: str, unitId: str = "unit-1"):
    if unitId == speaking_api.policy.UNIT:
        return {"unitId": unitId, "studentId": student_id, "history": speaking_api.history(student_id,"real")}
    if unitId == "unit-3":
        mem = agent_engine.writing_memory(student_id)
        return {**mem, "knowledgeProgress": agent_engine.build_knowledge_progress(mem["kpMastery"], unitId)}
    mem = db.get_or_init_student_memory(
        student_id, kb_service.get_shared_concepts(), kb_service.get_kp_ids()
    )
    return {
        **mem,
        "knowledgeProgress": [
            item.model_dump()
            for item in agent_engine.build_knowledge_progress(mem["kpMastery"])
        ],
    }


@app.put("/api/memory/{student_id}")
def sync_memory(student_id: str, req: MemorySyncRequest, unitId: str = "unit-1"):
    if unitId == speaking_api.policy.UNIT or req.sharedContext.get("unitId") == speaking_api.policy.UNIT:
        raise HTTPException(422,"口语记忆由会话结算")
    mem = db.get_or_init_student_memory(
        student_id, kb_service.get_shared_concepts(), kb_service.get_kp_ids()
    )
    db.save_student_memory(
        student_id, req.sharedContext, req.individualNotes, mem["kpMastery"]
    )
    return {"ok": True}


@app.post("/api/memory/{student_id}/reset")
def reset_memory(student_id: str, unitId: str = "unit-1"):
    if unitId == speaking_api.policy.UNIT:
        raise HTTPException(422,"此接口只适用于教材")
    mem = db.reset_student_individual_memory(
        student_id, kb_service.get_shared_concepts(), kb_service.get_kp_ids()
    )
    return {
        **mem,
        "knowledgeProgress": [
            item.model_dump()
            for item in agent_engine.build_knowledge_progress(mem["kpMastery"])
        ],
    }


@app.post("/api/llm/hint", response_model=HintProxyResponse)
async def llm_hint(req: HintProxyRequest):
    res = await llm_service.proxy_hint(req)
    if res.llmMs > 0:
        db.record_latency(req.sessionId, "llm_generate", res.llmMs, "hint_proxy")
    return res


@app.post("/api/llm/roleplay", response_model=RoleplayProxyResponse)
async def llm_roleplay(req: RoleplayProxyRequest):
    res = await llm_service.proxy_roleplay(req)
    if res.llmMs > 0:
        db.record_latency(req.sessionId, "llm_generate", res.llmMs, "roleplay_proxy")
    return res


@app.post("/api/llm/test", response_model=LlmTestResponse)
async def llm_test(req: LlmTestRequest):
    return await llm_service.proxy_test(req.llmOverride)


@app.get("/api/telemetry/summary")
def telemetry_summary(studentId: str | None = None, sessionId: str | None = None):
    return {
        "latency": db.get_latency_summary(sessionId, student_id=studentId),
        "recentEventsCount": len(
            db.get_recent_events(200, student_id=studentId, session_id=sessionId)
        ),
    }


@app.get("/api/telemetry/export")
def telemetry_export(studentId: str = "stu_demo_01", sessionId: str | None = None, unitId: str = "unit-1"):
    if unitId == speaking_api.policy.UNIT or (sessionId and sessionId.startswith("spk_")):
        raise HTTPException(422,"请使用口语会话与历史接口")
    mem = db.get_or_init_student_memory(
        studentId, kb_service.get_shared_concepts(), kb_service.get_kp_ids()
    )
    return {
        "latency": db.get_latency_summary(sessionId, student_id=studentId),
        "memory": mem,
        "steps": db.get_recent_steps(studentId, session_id=sessionId),
        "events": db.get_recent_events(200, student_id=studentId, session_id=sessionId),
    }
