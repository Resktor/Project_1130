"""Versioned book snapshots and per-student course records. No provider I/O."""

import hashlib
import json
import time

from .... import kb_service
from ...protocol import Id, Strict
from ...store import Store, dump
from . import history, recovery, voice
from .curriculum import TARGETS
from .planner import due, learn
from .tracks import Courses

# These tables are additive and independent of v1's checksummed learning migrations.
SCHEMA = """
CREATE TABLE IF NOT EXISTS course_book(
  unit TEXT NOT NULL, revision TEXT NOT NULL, code TEXT NOT NULL, track TEXT NOT NULL,
  title TEXT NOT NULL, description TEXT NOT NULL, content TEXT NOT NULL,
  current INTEGER NOT NULL CHECK(current IN (0,1)), PRIMARY KEY(unit,revision)
);
CREATE UNIQUE INDEX IF NOT EXISTS current_course_book ON course_book(unit) WHERE current=1;
CREATE TABLE IF NOT EXISTS course_student(
  owner TEXT NOT NULL, student TEXT NOT NULL, unit TEXT NOT NULL,
  revision INTEGER NOT NULL, preferences TEXT NOT NULL, progress TEXT NOT NULL,
  updated INTEGER NOT NULL, PRIMARY KEY(owner,student,unit)
);
CREATE TABLE IF NOT EXISTS course_generation(
  owner TEXT NOT NULL, student TEXT NOT NULL, unit TEXT NOT NULL, revision INTEGER NOT NULL,
  PRIMARY KEY(owner,student,unit)
);
CREATE TABLE IF NOT EXISTS course_evidence(
  owner TEXT NOT NULL, student TEXT NOT NULL, unit TEXT NOT NULL, revision TEXT NOT NULL,
  sid TEXT NOT NULL, event_id TEXT NOT NULL, instance TEXT NOT NULL,
  target TEXT NOT NULL, variant TEXT NOT NULL, outcome TEXT NOT NULL,
  issue TEXT NOT NULL, created INTEGER NOT NULL,
  PRIMARY KEY(owner,student,sid,event_id)
);
CREATE INDEX IF NOT EXISTS course_history ON course_evidence(owner,student,unit,created);
CREATE UNIQUE INDEX IF NOT EXISTS course_grade ON course_evidence(owner,student,sid,instance)
WHERE outcome IN ('independent','assisted','revised','failed');
CREATE TABLE IF NOT EXISTS course_dispatch(
  sid TEXT NOT NULL, version INTEGER NOT NULL, status TEXT NOT NULL, PRIMARY KEY(sid,version)
);
"""


class Chapter(Strict):
    unit: Id
    title: str
    description: str


class Volume(Strict):
    id: Id
    title: str
    edition: str
    subtitle: str
    chapters: list[Chapter]


class Library(Strict):
    books: list[Volume]


def import_books(c, courses=None, *, strict=True):
    """Validate before switching revisions. The offline inventory always fails closed."""
    courses = courses or Courses()
    kb_service.load_kb.cache_clear()
    issues = []
    try:
        library = Library.model_validate_json(
            (kb_service.KB_DIR / "library.json").read_bytes()
        )
        books = [row.id for row in library.books]
        units = [
            chapter.unit for volume in library.books for chapter in volume.chapters
        ]
        if (
            not units
            or len(set(units)) != len(units)
            or len(set(books)) != len(books)
            or any(not row.chapters for row in library.books)
        ):
            raise ValueError("invalid book index")
        sources = {row["unitId"]: row for row in kb_service.list_units()}
    except (OSError, ValueError, TypeError, LookupError):
        if strict:
            raise
        return ["书目暂时无法更新，仅显示本机已验证的课程。请检查教材目录后重启服务。"]
    pending = []
    for volume_index, volume in enumerate(library.books):
        for chapter_index, chapter in enumerate(volume.chapters):
            unit = chapter.unit
            try:
                meta = sources[unit]
                definition = courses.by_type[meta["moduleType"]]
                item = {
                    **chapter.model_dump(),
                    "book": volume.model_dump(exclude={"chapters"}),
                    "position": [volume_index, chapter_index],
                }
                raw = kb_service.load_kb(unit)
                if raw["unitId"] != unit:
                    raise ValueError("unit mismatch")
                content = json.dumps(
                    definition.prepare({**raw, "catalog": item}),
                    ensure_ascii=False,
                    sort_keys=True,
                    allow_nan=False,
                )
                version = hashlib.sha256(content.encode()).hexdigest()
            except (
                OSError,
                ValueError,
                TypeError,
                LookupError,
                AttributeError,
                RuntimeError,
            ):
                if strict:
                    raise
                issues.append(
                    "《" + chapter.title + "》导入失败，如有已验证的旧版将继续使用。"
                )
                continue
            pending.append(
                (
                    unit,
                    version,
                    meta["code"],
                    definition.key,
                    chapter.title,
                    chapter.description,
                    content,
                )
            )
    # Keep an existing validated revision for a failed chapter. Retire explicitly
    # removed entries, but never erase a revision pinned to an active lesson.
    listed = set(units)
    for (unit,) in c.execute("SELECT unit FROM course_book WHERE current=1").fetchall():
        if unit not in listed:
            c.execute("UPDATE course_book SET current=0 WHERE unit=?", (unit,))
    for row in pending:
        c.execute(
            "UPDATE course_book SET current=0 WHERE unit=? AND current=1", (row[0],)
        )
        c.execute(
            """INSERT INTO course_book VALUES(?,?,?,?,?,?,?,1)
            ON CONFLICT(unit,revision) DO UPDATE SET current=1""",
            row,
        )
    return issues


def book(c, unit, revision=None):
    row = c.execute(
        """SELECT track,revision,content FROM course_book
        WHERE unit=? AND ((? IS NULL AND current=1) OR revision=?)""",
        (unit, revision, revision),
    ).fetchone()
    if row is None:
        raise LookupError("unknown textbook revision")
    return row[0], row[1], json.loads(row[2])


def learner(c, scope):
    row = c.execute(
        "SELECT revision,preferences,progress FROM course_student WHERE owner=? AND student=? AND unit=?",
        scope,
    ).fetchone()
    if row:
        return row[0], json.loads(row[1]), json.loads(row[2])
    # A deleted profile must never reuse a revision from a previous lesson.
    floor = c.execute(
        "SELECT revision FROM course_generation WHERE owner=? AND student=? AND unit=?",
        scope,
    ).fetchone()
    return (floor[0] if floor else 0), {}, {"targets": {}}


def retire_revision(c, scope, revision):
    """Keep only a concurrency token, never answers, preferences or progress."""
    c.execute(
        """INSERT INTO course_generation VALUES(?,?,?,?)
           ON CONFLICT(owner,student,unit) DO UPDATE
           SET revision=max(course_generation.revision+1,excluded.revision)""",
        (*scope, revision + 1),
    )


def summary(progress, targets=TARGETS):
    records = progress.get("targets", {})
    now = time.time()
    return {
        "due": [
            targets[k].label
            for k, row in records.items()
            if k in targets and due(row, now)
        ],
        "upcoming": [
            {"label": targets[k].label, "at": row["review_at"]}
            for k, row in records.items()
            if k in targets and row.get("review_at", 0) > now and not row["mastered"]
        ],
        "priorities": [
            targets[key].label
            for key, r in records.items()
            if r["priority"] and key in targets
        ],
        "mastered": [
            targets[key].label
            for key, r in records.items()
            if r["mastered"] and key in targets
        ],
        "independent": sum(v["independent"] for v in records.values()),
        "attempts": sum(v["attempts"] for v in records.values()),
    }


def sessions(c, owner, student):
    rows = c.execute(
        """SELECT id,status,json_extract(config,'$.course.unit') AS unit,
            json_extract(snapshot,'$.number') AS number,
            json_extract(snapshot,'$.mandatory_done') AS mandatory_done,
            json_extract(snapshot,'$.mandatory_total') AS mandatory_total,
            json_extract(snapshot,'$.extra_total') AS extra_total FROM agent_session
            WHERE owner=? AND student=? AND json_extract(config,'$.skill')='textbook'
            AND status IN ('running','paused') ORDER BY (status='running') DESC, rowid""",
        (owner, student),
    )
    by_unit = {}
    for row in rows:
        by_unit.setdefault(row["unit"], []).append(dict(row))
    return by_unit


def last_completed(c, owner, student):
    # Reopen the latest saved review without creating another lesson or grade.
    rows = c.execute(
        """SELECT json_extract(config,'$.course.unit'), id FROM agent_session
           WHERE owner=? AND student=? AND json_extract(config,'$.skill')='textbook'
           AND status='completed' AND json_extract(snapshot,'$.completed')=1
           ORDER BY rowid""",
        (owner, student),
    )
    return dict(rows)


def directory(owner, student, memory):
    courses = memory.courses
    with memory.store.transaction() as c:
        live = sessions(c, owner, student)
        reviewed = last_completed(c, owner, student)
        rows = c.execute("""SELECT unit,code,title,description,track,revision,
                         json_extract(content,'$.catalog.book') AS metadata, json_extract(content,'$.required_count') AS required_count
                      FROM course_book WHERE current=1
                      ORDER BY json_extract(content,'$.catalog.position[0]'),
                               json_extract(content,'$.catalog.position[1]')""")
        books = {}
        for row in rows:
            unit = row["unit"]
            definition = courses.by_key.get(row["track"])
            if definition is None:
                continue
            _, preferences, progress = learner(c, (owner, student, unit))
            data = dict(row)
            volume = json.loads(data.pop("metadata"))
            current = books.setdefault(volume["id"], {**volume, "chapters": []})
            lessons = live.get(unit, [])
            current["chapters"].append(
                {
                    **data,
                    "book": volume["id"],
                    "preferences": preferences,
                    "memory": summary(progress, definition.targets),
                    "track_label": definition.label,
                    "legacy_entry": definition.legacy_entry,
                    "session": lessons[0] if lessons else None,
                    "other_sessions": lessons[1:],
                    "review_id": reviewed.get(unit),
                }
            )
        return list(books.values())


def scope_for(ctx):
    return ctx.state["owner"], ctx.state["student"], ctx.config["course"]["unit"]


class TextbookMemory:
    def __init__(self, courses, *, store=None):
        self.store = Store() if store is None else store
        self.courses = courses
        self.notices = []

    def initialize(self, c):
        c.executescript(SCHEMA + history.SCHEMA + voice.SCHEMA)
        # A process crash cannot tell whether a claimed action reached the robot.
        # Keep the unique claim and never replay it on restore.
        c.execute(
            "UPDATE course_dispatch SET status='unconfirmed' WHERE status='claimed'"
        )
        self.notices = import_books(c, self.courses, strict=False)
        # A crash before the first exercise committed leaves no resumable work.
        c.execute("""UPDATE agent_session SET status='stopped',version=version+1
                     WHERE json_extract(config,'$.skill')='textbook'
                     AND status='paused' AND snapshot='{}'""")
        cutoff = int(time.time()) - 90 * 86400
        history.expire(c, cutoff)
        recovery.recover_materials(c)
        c.execute("DELETE FROM course_capture WHERE started<?", (cutoff,))

    def records(self, scope, before, limit):
        from .records import listing

        return listing(self, scope, before, limit)

    def exclude(self, scope, body, actor):
        from .records import exclude

        return exclude(self, scope, body, actor)

    def restore(self, c, ctx):
        revision, _, progress = learner(c, scope_for(ctx))
        ctx.local.update(progress=progress, revision=revision)
        return False

    def commit(self, c, ctx):
        snap = ctx.snapshot
        scope = scope_for(ctx)
        revision, _, progress = learner(c, scope)
        if revision != ctx.local["revision"] or revision != ctx.local.get(
            "planned_revision", revision
        ):
            # A concurrent writer changed the lesson plan during model I/O.
            raise ValueError("student record changed")
        now = int(time.time())
        if evidence := ctx.local.get("evidence"):
            prior = history.before_attempt(
                c,
                scope,
                ctx.state["id"],
                snap,
                evidence,
                progress["targets"].get(evidence["target"]),
            )
            c.execute(
                "INSERT INTO course_evidence VALUES(?,?,?,?,?,?,?,?,?,?,?,?)",
                (
                    *scope,
                    snap["book_revision"],
                    ctx.state["id"],
                    ctx.event.event_id,
                    evidence["instance"],
                    evidence["target"],
                    evidence["item"],
                    evidence["outcome"],
                    evidence["issue"],
                    now,
                ),
            )
            history.checkpoint(
                c,
                scope,
                ctx.state["id"],
                ctx.event.event_id,
                prior,
            )
            learn(progress, evidence, ctx.state["id"], now=now)
            ctx.committed_events.append(
                (
                    "learning.updated",
                    {"target": evidence["target"], "outcome": evidence["outcome"]},
                )
            )
        for kind, _ in ctx.committed_events:
            if kind in ("lesson.hint_offered", "lesson.hint_dismissed"):
                totals = progress.setdefault(
                    "invitations", {"offered": 0, "dismissed": 0}
                )
                totals["offered" if kind == "lesson.hint_offered" else "dismissed"] += 1
        if snap.get("exercise"):
            recent = progress.setdefault("recent", [])
            item = snap["exercise"]["item"]
            if not recent or recent[-1] != item:
                progress["recent"] = [*recent, item][-16:]
        options = ctx.config["course"]
        preferences = {
            "interest": options["interest"],
            "minutes": options.get("minutes", 45),
            "proactive": options.get("proactive", False),
            "quiet": snap.get("quiet", False),
        }
        if snap.get("completed") and snap.get("scenario"):
            progress["last_scenario"] = snap["scenario"]
        snap["repeat_errors"] = (
            progress["targets"].get(snap["exercise"]["target"], {}).get("errors", 0)
        )
        snap["learning"] = summary(progress, self.courses.by_key[snap["track"]].targets)
        c.execute(
            """INSERT INTO course_student VALUES(?,?,?,?,?,?,?)
                  ON CONFLICT(owner,student,unit) DO UPDATE SET revision=excluded.revision,
                  preferences=excluded.preferences,progress=excluded.progress,updated=excluded.updated""",
            (*scope, revision + 1, dump(preferences), dump(progress), now),
        )

    def forget(self, c, owner, student):
        count = 0
        for unit, revision in c.execute(
            "SELECT unit,revision FROM course_student WHERE owner=? AND student=?",
            (owner, student),
        ):
            retire_revision(c, (owner, student, unit), revision)
        for name in ("course_student", "course_evidence", "course_checkpoint"):
            count += c.execute(
                f"DELETE FROM {name} WHERE owner=? AND student=?", (owner, student)
            ).rowcount
        # An old in-progress lesson must never resurrect a deleted learner profile.
        c.execute(
            """UPDATE agent_session SET snapshot=json_remove(snapshot,'$.retry_prior')
               WHERE owner=? AND student=? AND json_extract(config,'$.skill')='textbook'
               AND json_type(snapshot,'$.retry_prior') IS NOT NULL""",
            (owner, student),
        )
        c.execute(
            """UPDATE agent_session SET snapshot='{}',status='stopped',version=version+1
                  WHERE owner=? AND student=? AND json_extract(config,'$.skill')='textbook'
                  AND status='paused'""",
            (owner, student),
        )
        return count
