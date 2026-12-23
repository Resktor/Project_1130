from __future__ import annotations

import json
import math
import os
import sqlite3
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

BACKEND_ROOT = Path(__file__).resolve().parent.parent
DEFAULT_DB_PATH = BACKEND_ROOT / os.getenv("DB_PATH", "data/wukong_agent.db")


def _utc_iso() -> str:
    return datetime.now(timezone.utc).isoformat()


def get_connection() -> sqlite3.Connection:
    DEFAULT_DB_PATH.parent.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(str(DEFAULT_DB_PATH), check_same_thread=False)
    conn.row_factory = sqlite3.Row
    return conn


def init_db() -> None:
    conn = get_connection()
    try:
        conn.executescript(
            """
            CREATE TABLE IF NOT EXISTS speaking_sessions (
                id TEXT PRIMARY KEY, student TEXT NOT NULL, unit TEXT NOT NULL,
                source TEXT NOT NULL CHECK (source IN ('real','simulated')),
                version INTEGER NOT NULL, state TEXT NOT NULL, completed_at TEXT
            );
            CREATE INDEX IF NOT EXISTS speaking_history
                ON speaking_sessions(student, unit, source, completed_at);

            CREATE TABLE IF NOT EXISTS student_memory (
                student_id TEXT PRIMARY KEY,
                shared_context_json TEXT NOT NULL,
                individual_notes_json TEXT NOT NULL,
                kp_mastery_json TEXT NOT NULL,
                updated_at TEXT NOT NULL
            );

            CREATE TABLE IF NOT EXISTS dynamic_questions (
                question_id TEXT PRIMARY KEY,
                student_id TEXT NOT NULL,
                knowledge_ids_json TEXT NOT NULL,
                question_type TEXT NOT NULL,
                answer_key_json TEXT NOT NULL,
                explanation_zh TEXT NOT NULL,
                error_diagnosis_zh TEXT NOT NULL,
                forbidden_tokens_json TEXT NOT NULL,
                created_at TEXT NOT NULL,
                question_context_json TEXT NOT NULL DEFAULT '{}'
            );

            CREATE TABLE IF NOT EXISTS events (
                event_id TEXT PRIMARY KEY,
                session_id TEXT NOT NULL,
                student_id TEXT NOT NULL,
                source TEXT NOT NULL,
                event_type TEXT NOT NULL,
                payload_json TEXT NOT NULL,
                client_latency_ms REAL,
                created_at TEXT NOT NULL
            );

            CREATE TABLE IF NOT EXISTS latency_metrics (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                session_id TEXT NOT NULL,
                student_id TEXT NOT NULL DEFAULT '',
                metric_type TEXT NOT NULL,
                value_ms REAL NOT NULL,
                source TEXT NOT NULL,
                created_at TEXT NOT NULL
            );

            CREATE TABLE IF NOT EXISTS step_history (
                step_id TEXT PRIMARY KEY,
                session_id TEXT NOT NULL,
                student_id TEXT NOT NULL,
                widget_type TEXT NOT NULL,
                target_knowledge_ids_json TEXT NOT NULL,
                rationale_zh TEXT NOT NULL,
                trigger TEXT NOT NULL,
                decision_ms REAL NOT NULL,
                llm_ms REAL NOT NULL,
                created_at TEXT NOT NULL
            );

            CREATE TABLE IF NOT EXISTS speech_attempts (
                attempt_id TEXT PRIMARY KEY,
                attempt_nonce TEXT UNIQUE NOT NULL,
                student_id TEXT NOT NULL,
                session_id TEXT NOT NULL,
                task_id TEXT NOT NULL,
                chunk_id TEXT NOT NULL,
                round INTEGER NOT NULL,
                source TEXT NOT NULL,
                audio_quality TEXT NOT NULL,
                total_score REAL,
                decision TEXT NOT NULL,
                update_mastery INTEGER NOT NULL DEFAULT 0,
                response_json TEXT NOT NULL,
                created_at TEXT NOT NULL
            );
            """
        )
        conn.execute("BEGIN IMMEDIATE")
        from . import speaking_focus
        speaking_focus.initialize(conn)
        columns = conn.execute("PRAGMA table_info(dynamic_questions)").fetchall()
        if all(column["name"] != "question_context_json" for column in columns):
            conn.execute(
                "ALTER TABLE dynamic_questions ADD COLUMN question_context_json TEXT NOT NULL DEFAULT '{}'"
            )
        lat_columns = conn.execute("PRAGMA table_info(latency_metrics)").fetchall()
        if all(column["name"] != "student_id" for column in lat_columns):
            conn.execute(
                "ALTER TABLE latency_metrics ADD COLUMN student_id TEXT NOT NULL DEFAULT ''"
            )
        conn.commit()
    finally:
        conn.close()


def _default_kp_mastery(kp_ids: list[str]) -> dict[str, dict[str, Any]]:
    return {
        kp_id: {
            "mastery": 0.0,
            "status": "unseen",
            "attempts": 0,
            "missCount": 0,
        }
        for kp_id in kp_ids
    }


def _default_individual_notes(student_id: str) -> dict[str, Any]:
    return {
        "studentId": student_id,
        "weakPoints": [],
        "hintHistory": [],
        "independentWins": [],
        "pacePreference": "1.0x 标准语速",
        "lastUpdateSummary": "后端记忆初始化完成",
        "updatedAtIso": _utc_iso(),
    }


def get_or_init_student_memory(
    student_id: str,
    default_shared_concepts: list[str],
    kp_ids: list[str],
) -> dict[str, Any]:
    conn = get_connection()
    try:
        row = conn.execute(
            "SELECT * FROM student_memory WHERE student_id = ?",
            (student_id,),
        ).fetchone()
        if row is not None:
            kp_mastery = json.loads(row["kp_mastery_json"])
            for kp_id in kp_ids:
                kp_mastery.setdefault(
                    kp_id,
                    {"mastery": 0.0, "status": "unseen", "attempts": 0, "missCount": 0},
                )
            return {
                "studentId": student_id,
                "sharedContext": json.loads(row["shared_context_json"]),
                "individualNotes": json.loads(row["individual_notes_json"]),
                "kpMastery": kp_mastery,
                "updatedAt": row["updated_at"],
            }

        shared_ctx = {
            "unitTitle": "Unit 1 · Campus Morning & Space Reading Club",
            "taughtConcepts": list(default_shared_concepts),
            "visitedSections": ["dynamic_stage"],
        }
        indiv_notes = _default_individual_notes(student_id)
        kp_mastery = _default_kp_mastery(kp_ids)
        now = _utc_iso()
        conn.execute(
            """
            INSERT INTO student_memory
                (student_id, shared_context_json, individual_notes_json, kp_mastery_json, updated_at)
            VALUES (?, ?, ?, ?, ?)
            """,
            (
                student_id,
                json.dumps(shared_ctx, ensure_ascii=False),
                json.dumps(indiv_notes, ensure_ascii=False),
                json.dumps(kp_mastery, ensure_ascii=False),
                now,
            ),
        )
        conn.commit()
        return {
            "studentId": student_id,
            "sharedContext": shared_ctx,
            "individualNotes": indiv_notes,
            "kpMastery": kp_mastery,
            "updatedAt": now,
        }
    finally:
        conn.close()


def save_student_memory(
    student_id: str,
    shared_context: dict[str, Any],
    individual_notes: dict[str, Any],
    kp_mastery: dict[str, dict[str, Any]],
) -> None:
    now = _utc_iso()
    conn = get_connection()
    try:
        conn.execute(
            """
            INSERT INTO student_memory
                (student_id, shared_context_json, individual_notes_json, kp_mastery_json, updated_at)
            VALUES (?, ?, ?, ?, ?)
            ON CONFLICT(student_id) DO UPDATE SET
                shared_context_json = excluded.shared_context_json,
                individual_notes_json = excluded.individual_notes_json,
                kp_mastery_json = excluded.kp_mastery_json,
                updated_at = excluded.updated_at
            """,
            (
                student_id,
                json.dumps(shared_context, ensure_ascii=False),
                json.dumps(individual_notes, ensure_ascii=False),
                json.dumps(kp_mastery, ensure_ascii=False),
                now,
            ),
        )
        conn.commit()
    finally:
        conn.close()


def reset_student_individual_memory(
    student_id: str,
    default_shared_concepts: list[str],
    kp_ids: list[str],
) -> dict[str, Any]:
    mem = get_or_init_student_memory(student_id, default_shared_concepts, kp_ids)
    fresh_notes = _default_individual_notes(student_id)
    fresh_notes["lastUpdateSummary"] = "已重置个体学习画像与知识点掌握度"
    fresh_mastery = _default_kp_mastery(kp_ids)
    save_student_memory(student_id, mem["sharedContext"], fresh_notes, fresh_mastery)
    return get_or_init_student_memory(student_id, default_shared_concepts, kp_ids)


def save_dynamic_question(
    *,
    question_id: str,
    student_id: str,
    knowledge_ids: list[str],
    question_type: str,
    answer_key: str | list[str],
    explanation_zh: str,
    error_diagnosis_zh: str,
    forbidden_tokens: list[str] | None = None,
    question_context: dict[str, Any],
) -> None:
    conn = get_connection()
    try:
        conn.execute(
            """
            INSERT OR REPLACE INTO dynamic_questions
                (question_id, student_id, knowledge_ids_json, question_type, answer_key_json,
                 explanation_zh, error_diagnosis_zh, forbidden_tokens_json, created_at, question_context_json)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                question_id,
                student_id,
                json.dumps(knowledge_ids, ensure_ascii=False),
                question_type,
                json.dumps(answer_key, ensure_ascii=False),
                explanation_zh,
                error_diagnosis_zh,
                json.dumps(forbidden_tokens or [], ensure_ascii=False),
                _utc_iso(),
                json.dumps(question_context, ensure_ascii=False),
            ),
        )
        conn.commit()
    finally:
        conn.close()


def get_dynamic_question(question_id: str) -> dict[str, Any] | None:
    conn = get_connection()
    try:
        row = conn.execute(
            "SELECT * FROM dynamic_questions WHERE question_id = ?",
            (question_id,),
        ).fetchone()
        if row is None:
            return None
        return {
            "id": row["question_id"],
            "knowledgeIds": json.loads(row["knowledge_ids_json"]),
            "type": row["question_type"],
            "answerKey": json.loads(row["answer_key_json"]),
            "explanationZh": row["explanation_zh"],
            "errorDiagnosisZh": row["error_diagnosis_zh"],
            "forbiddenTokens": json.loads(row["forbidden_tokens_json"]),
            **json.loads(row["question_context_json"]),
        }
    finally:
        conn.close()


def record_event(
    *,
    event_id: str,
    session_id: str,
    student_id: str,
    source: str,
    event_type: str,
    payload: dict[str, Any],
    client_latency_ms: float | None = None,
) -> str:
    now = _utc_iso()
    conn = get_connection()
    try:
        conn.execute(
            """
            INSERT INTO events
                (event_id, session_id, student_id, source, event_type, payload_json, client_latency_ms, created_at)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                event_id,
                session_id,
                student_id,
                source,
                event_type,
                json.dumps(payload, ensure_ascii=False),
                client_latency_ms,
                now,
            ),
        )
        conn.commit()
    finally:
        conn.close()
    return now


def record_latency(
    session_id: str,
    metric_type: str,
    value_ms: float,
    source: str = "backend",
    student_id: str = "",
) -> None:
    conn = get_connection()
    try:
        conn.execute(
            """
            INSERT INTO latency_metrics (session_id, student_id, metric_type, value_ms, source, created_at)
            VALUES (?, ?, ?, ?, ?, ?)
            """,
            (session_id, student_id, metric_type, round(float(value_ms), 2), source, _utc_iso()),
        )
        conn.commit()
    finally:
        conn.close()


def record_step(
    *,
    step_id: str,
    session_id: str,
    student_id: str,
    widget_type: str,
    target_knowledge_ids: list[str],
    rationale_zh: str,
    trigger: str,
    decision_ms: float,
    llm_ms: float,
) -> None:
    conn = get_connection()
    try:
        conn.execute(
            """
            INSERT OR REPLACE INTO step_history
                (step_id, session_id, student_id, widget_type, target_knowledge_ids_json,
                 rationale_zh, trigger, decision_ms, llm_ms, created_at)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                step_id,
                session_id,
                student_id,
                widget_type,
                json.dumps(target_knowledge_ids, ensure_ascii=False),
                rationale_zh,
                trigger,
                round(decision_ms, 2),
                round(llm_ms, 2),
                _utc_iso(),
            ),
        )
        conn.commit()
    finally:
        conn.close()


def _percentile(sorted_vals: list[float], pct: float) -> float:
    if not sorted_vals:
        return 0.0
    if len(sorted_vals) == 1:
        return round(sorted_vals[0], 2)
    rank = (len(sorted_vals) - 1) * pct
    low = math.floor(rank)
    high = math.ceil(rank)
    if low == high:
        return round(sorted_vals[low], 2)
    frac = rank - low
    return round(sorted_vals[low] + (sorted_vals[high] - sorted_vals[low]) * frac, 2)


def get_latency_summary(
    session_id: str | None = None,
    student_id: str | None = None,
) -> dict[str, dict[str, Any]]:
    conn = get_connection()
    metric_types = ["edge_rule", "perception_asr", "speech_eval", "agent_decision", "llm_generate", "step_total"]
    summary: dict[str, dict[str, Any]] = {}
    try:
        for m_type in metric_types:
            clauses = ["metric_type = ?"]
            params: list[Any] = [m_type]
            if session_id:
                clauses.append("session_id = ?")
                params.append(session_id)
            if student_id:
                clauses.append("student_id = ?")
                params.append(student_id)
            rows = conn.execute(
                f"SELECT value_ms FROM latency_metrics WHERE {' AND '.join(clauses)} ORDER BY id ASC",
                tuple(params),
            ).fetchall()
            values = [float(r["value_ms"]) for r in rows]
            sorted_vals = sorted(values)
            count = len(values)
            summary[m_type] = {
                "count": count,
                "latest": round(values[-1], 2) if count else 0.0,
                "mean": round(sum(values) / count, 2) if count else 0.0,
                "p50": _percentile(sorted_vals, 0.50),
                "p95": _percentile(sorted_vals, 0.95),
            }
    finally:
        conn.close()
    return summary


def get_recent_events(
    limit: int = 200,
    student_id: str | None = None,
    session_id: str | None = None,
) -> list[dict[str, Any]]:
    conn = get_connection()
    try:
        clauses: list[str] = []
        params: list[Any] = []
        if student_id:
            clauses.append("student_id = ?")
            params.append(student_id)
        if session_id:
            clauses.append("session_id = ?")
            params.append(session_id)
        where_sql = f"WHERE {' AND '.join(clauses)}" if clauses else ""
        params.append(limit)
        rows = conn.execute(
            f"SELECT * FROM events {where_sql} ORDER BY created_at DESC LIMIT ?",
            tuple(params),
        ).fetchall()
        return [
            {
                "eventId": r["event_id"],
                "sessionId": r["session_id"],
                "studentId": r["student_id"],
                "source": r["source"],
                "eventType": r["event_type"],
                "payload": json.loads(r["payload_json"]),
                "clientLatencyMs": r["client_latency_ms"],
                "createdAt": r["created_at"],
            }
            for r in rows
        ]
    finally:
        conn.close()


def get_recent_steps(
    student_id: str,
    limit: int = 30,
    session_id: str | None = None,
) -> list[dict[str, Any]]:
    conn = get_connection()
    try:
        if session_id:
            rows = conn.execute(
                "SELECT * FROM step_history WHERE student_id = ? AND session_id = ? ORDER BY created_at DESC LIMIT ?",
                (student_id, session_id, limit),
            ).fetchall()
        else:
            rows = conn.execute(
                "SELECT * FROM step_history WHERE student_id = ? ORDER BY created_at DESC LIMIT ?",
                (student_id, limit),
            ).fetchall()
        return [
            {
                "stepId": r["step_id"],
                "sessionId": r["session_id"],
                "widgetType": r["widget_type"],
                "targetKnowledgeIds": json.loads(r["target_knowledge_ids_json"]),
                "rationaleZh": r["rationale_zh"],
                "trigger": r["trigger"],
                "decisionMs": r["decision_ms"],
                "llmMs": r["llm_ms"],
                "createdAt": r["created_at"],
            }
            for r in rows
        ]
    finally:
        conn.close()


def get_speech_attempt_by_nonce(attempt_nonce: str) -> dict[str, Any] | None:
    conn = get_connection()
    try:
        row = conn.execute(
            "SELECT response_json FROM speech_attempts WHERE attempt_nonce = ?",
            (attempt_nonce,),
        ).fetchone()
        if row is None:
            return None
        return json.loads(row["response_json"])
    finally:
        conn.close()


def save_speech_attempt(
    *,
    attempt_id: str,
    attempt_nonce: str,
    student_id: str,
    session_id: str,
    task_id: str,
    chunk_id: str,
    round_num: int,
    source: str,
    audio_quality: str,
    total_score: float | None,
    decision: str,
    update_mastery: bool,
    response_payload: dict[str, Any],
) -> None:
    conn = get_connection()
    try:
        conn.execute(
            """
            INSERT OR IGNORE INTO speech_attempts
                (attempt_id, attempt_nonce, student_id, session_id, task_id, chunk_id, round,
                 source, audio_quality, total_score, decision, update_mastery, response_json, created_at)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                attempt_id,
                attempt_nonce,
                student_id,
                session_id,
                task_id,
                chunk_id,
                round_num,
                source,
                audio_quality,
                total_score,
                decision,
                1 if update_mastery else 0,
                json.dumps(response_payload, ensure_ascii=False),
                _utc_iso(),
            ),
        )
        conn.commit()
    finally:
        conn.close()
