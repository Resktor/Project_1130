"""Read a consistent snapshot without initializing memories or merging sources."""

import json
import sqlite3
from contextlib import closing

from .. import db
from ..speaking_dialogue import UNIT


def _memory(conn, key):
    row = conn.execute(
        """SELECT individual_notes_json, kp_mastery_json, updated_at
           FROM student_memory WHERE student_id = ?""",
        (key,),
    ).fetchone()
    if row is None:
        return None
    notes = json.loads(row["individual_notes_json"])
    # This table has no provenance column. A mock and a real attempt can
    # update the very same row, so neither bucket can claim its mastery.
    return {
        "source": "unknown",
        "updatedAt": row["updated_at"],
        "kpMastery": json.loads(row["kp_mastery_json"]),
        "weakPoints": notes.get("weakPoints", []),
        "independentWins": notes.get("independentWins", []),
    }


def _latest_review(conn, student_id, source):
    row = conn.execute(
        """SELECT id, completed_at, json_extract(state, '$.reflection') AS review
           FROM speaking_sessions
           WHERE student = ? AND unit = ? AND source = ? AND completed_at IS NOT NULL
             AND json_extract(state, '$.preview') IS NOT 1
             AND json_extract(state, '$.completed') IS NOT 0
             AND coalesce(json_extract(state, '$.source'), source) = source
             AND json_type(state, '$.reflection') = 'object'
           ORDER BY completed_at DESC, rowid DESC LIMIT 1""",
        (student_id, UNIT, source),
    ).fetchone()
    if row is None:
        return None
    return {
        "source": source,
        "sessionId": row["id"],
        "completedAt": row["completed_at"],
        "reflection": json.loads(row["review"]),
    }


def build_student_profile(student_id: str) -> dict:
    """Only link exact student IDs. Unknown students get empty sections."""
    uri = db.DEFAULT_DB_PATH.resolve().as_uri() + "?mode=ro"
    with closing(sqlite3.connect(uri, uri=True)) as conn:
        conn.row_factory = sqlite3.Row
        conn.execute("BEGIN")
        return {
            "studentId": student_id,
            "units": {
                "unit-1": _memory(conn, student_id),
                UNIT: {
                    source: _latest_review(conn, student_id, source)
                    for source in ("real", "simulated")
                },
                "unit-3": _memory(conn, "unit-3:" + student_id),
            },
        }


def linked(owner, student):
    """Old tables have no tenant column. A legacy student can belong to one owner only."""
    import os

    try:
        links = json.loads(os.getenv("WUKONG_LEGACY_OWNERS", "{}"))
    except ValueError:
        return False
    return isinstance(links, dict) and links.get(student) == owner


def learning_context(owner, student):
    """Expose only bounded skill identifiers, never quotes, names or free-form notes."""
    from .. import kb_service, speaking_workshop

    if not linked(owner, student):
        return {}
    try:
        units = build_student_profile(student)["units"]
    except (sqlite3.Error, ValueError):
        return {}

    def keys(values, allowed):
        if not isinstance(values, list):
            return []
        found = []
        for value in values:
            if isinstance(value, dict):
                if value.get("status") == "mastered":
                    continue
                value = value.get("anchor")
            if isinstance(value, str) and value in allowed and value not in found:
                found.append(value)
        return found[:8]

    summary = {}
    for unit in ("unit-1", "unit-3"):
        if units[unit]:
            ids = {item["id"] for item in kb_service.load_kb(unit)["knowledgeGraph"]}
            summary[unit] = {
                "source": "unknown",
                "weaknesses": keys(units[unit]["weakPoints"], ids),
            }
    task_keys = {card.key for card in speaking_workshop.cards("A")}
    for source, record in units[UNIT].items():
        if record:
            summary[UNIT + "." + source] = keys(
                record["reflection"].get("weaknesses", []), task_keys
            )
    return summary
