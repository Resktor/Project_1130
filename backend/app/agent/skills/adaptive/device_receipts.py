"""Read back persisted receipts. Each explicit media replay consumes the previous sequence."""
import json

from fastapi import HTTPException


def _turn_start(conn, sid, version):
    """Only a committed teaching turn starts a new device interaction.

    Runtime writes a versioned state event in the same transaction as each
    teaching event. Pause, resume and the memory upgrade bump the snapshot
    version without issuing a new teaching turn. Never rewrite the audit log.
    """
    row = conn.execute(
        """SELECT json_extract(detail, '$.version') FROM agent_trace
           WHERE sid=? AND kind='agent.state.changed'
           AND json_type(detail, '$.version')='integer' ORDER BY seq DESC LIMIT 1""",
        (sid,),
    ).fetchone()
    return row[0] if row and 0 < row[0] <= version else version


def last_event(conn, sid, version, kind):
    row = conn.execute(
        """SELECT seq,detail FROM agent_trace WHERE sid=? AND kind=?
           AND json_extract(detail, '$.version')=? ORDER BY seq DESC LIMIT 1""",
        (sid, kind, version),
    ).fetchone()
    return (row[0], json.loads(row[1])) if row else (0, {})


def read(conn, sid, version):
    row = conn.execute(
        """SELECT status,version FROM course_dispatch
           WHERE sid=? AND version BETWEEN ? AND ? ORDER BY version DESC LIMIT 1""",
        (sid, _turn_start(conn, sid, version), version),
    ).fetchone()
    if not row:
        return {"status": "idle", "seq": 0}
    if row[0] == "claimed":
        return {"status": "claimed", "seq": 0}
    seq, detail = last_event(conn, sid, row[1], "robot.receipt")
    # A restart may have interrupted a second request before its final receipt.
    started, _ = last_event(conn, sid, row[1], "robot.media.request")
    if started > seq:
        seq, detail = started, {}
    result = {"status": row[0], "seq": seq or -1}
    if isinstance(detail.get("course"), dict):
        result["course"] = detail["course"]
    if detail.get("channel") in ("voice", "face"):
        result["channel"] = detail["channel"]
    for key in ("voice", "face"):
        if detail.get(key) in ("completed", "not_sent", "silent", "unconfirmed"):
            result[key] = detail[key]
    return result


def _replace_previous(conn, sid, version, previous):
    # Executed in the same immediate transaction as the new claim.
    row = read(conn, sid, version)
    if row["status"] == "idle" and not previous:
        return
    if row["seq"] != previous or row["status"] not in ("completed", "unconfirmed"):
        raise HTTPException(409, "本轮回执已更新，请先查看结果。")
    conn.execute("DELETE FROM course_dispatch WHERE sid=? AND version=?", (sid, version))


def claim(runtime, sid, version, previous, *, closing=False):
    """Consume an optional prior media receipt and reserve this request atomically."""
    with runtime.store.transaction() as conn:
        conn.execute("BEGIN IMMEDIATE")
        _replace_previous(conn, sid, version, previous)
        inserted = conn.execute(
            """INSERT OR IGNORE INTO course_dispatch
               SELECT id, version, 'claimed' FROM agent_session
               WHERE id=? AND version=? AND status=?
               AND NOT EXISTS(SELECT 1 FROM course_capture WHERE sid=? AND active=1)""",
            (sid, version, "completed" if closing else "running", sid),
        )
        if not inserted.rowcount:
            raise HTTPException(409, "话轮已经变化或设备正忙，请重新查询。")
        runtime.trace(sid, "robot.media.request", {"version": version}, conn=conn)


def finish(runtime, sid, version, speak, channels, *, closing=False):
    """Store only channel status. A late result must never recreate an erased record."""
    with runtime.store.transaction() as conn:
        conn.execute("BEGIN IMMEDIATE")
        current = conn.execute(
            "SELECT 1 FROM agent_session WHERE id=? AND version=? AND status=?",
            (sid, version, "completed" if closing else "running"),
        ).fetchone()
        complete = (current and channels.get("face") == "completed"
                    and (not speak or channels.get("voice") == "completed"))
        if channels.get("course"):
            complete = (complete and not channels.get("reason") and
                        channels.get("planned") == channels.get("motions"))
        status = "completed" if complete else "unconfirmed"
        updated = conn.execute(
            "UPDATE course_dispatch SET status=? WHERE sid=? AND version=? AND status='claimed'",
            (status, sid, version),
        )
        if not updated.rowcount:
            return {"status": "unconfirmed", "seq": 0}
        detail = {
            "status": status, "version": version, "mode": "physical",
            "channel": "voice" if speak else "face", "late": not bool(current),
        }
        if channels.get("course"):
            detail["course"] = {k: channels[k] for k in
                ("expression", "planned", "motions", "timing", "returned", "reason", "presets", "unsupported") if k in channels}
        for key in ("voice", "face"):
            if channels.get(key) in ("completed", "not_sent", "silent", "unconfirmed"):
                detail[key] = channels[key]
        runtime.trace(sid, "robot.receipt", detail, conn=conn)
        return read(conn, sid, version)
