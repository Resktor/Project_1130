"""Versioned book snapshots and per-student course records. No provider I/O."""

import hashlib
import json
import time

from .... import kb_service
from ...protocol import Id, Strict
from ...store import dump, transaction
from .curriculum import TARGETS
from .planner import learn
from .syllabus import pin

TRACKS = {
    "listening_speaking": "listening",
    "speaking_dialogue": "speaking",
    "writing": "writing",
}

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


def import_books(c):
    """Import the local book index and pin content and attribution together."""
    kb_service.load_kb.cache_clear()
    library = Library.model_validate_json(
        (kb_service.KB_DIR / "library.json").read_bytes()
    )
    units = {row["unitId"]: row for row in kb_service.list_units()}
    seen_units, seen_books = set(), set()
    c.execute("UPDATE course_book SET current=0 WHERE current=1")
    for volume_index, volume in enumerate(library.books):
        if volume.id in seen_books or not volume.chapters:
            raise ValueError("duplicate or empty textbook")
        seen_books.add(volume.id)
        for chapter_index, chapter in enumerate(volume.chapters):
            unit = chapter.unit
            if unit in seen_units or unit not in units:
                raise ValueError("duplicate or missing textbook chapter")
            seen_units.add(unit)
            meta = units[unit]
            item = {
                **chapter.model_dump(),
                "book": volume.model_dump(exclude={"chapters"}),
                "position": [volume_index, chapter_index],
            }
            content = json.dumps(
                pin(
                    {**kb_service.load_kb(unit), "catalog": item},
                    TRACKS[meta["moduleType"]],
                ),
                ensure_ascii=False,
                sort_keys=True,
                allow_nan=False,
            )
            version = hashlib.sha256(content.encode()).hexdigest()
            c.execute(
                """INSERT INTO course_book VALUES(?,?,?,?,?,?,?,1)
                    ON CONFLICT(unit,revision) DO UPDATE SET current=1""",
                (
                    unit,
                    version,
                    meta["code"],
                    TRACKS[meta["moduleType"]],
                    chapter.title,
                    chapter.description,
                    content,
                ),
            )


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
    return (
        (row[0], json.loads(row[1]), json.loads(row[2]))
        if row
        else (0, {}, {"targets": {}})
    )


def summary(progress):
    records = progress.get("targets", {})
    return {
        "priorities": [
            TARGETS[key].label
            for key, r in records.items()
            if r["priority"] and key in TARGETS
        ],
        "mastered": [
            TARGETS[key].label
            for key, r in records.items()
            if r["mastered"] and key in TARGETS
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
            AND status IN ('running','paused') ORDER BY rowid""",
        (owner, student),
    )
    return {row["unit"]: dict(row) for row in rows}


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


def directory(owner, student):
    with transaction() as c:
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
            _, preferences, progress = learner(c, (owner, student, unit))
            data = dict(row)
            volume = json.loads(data.pop("metadata"))
            current = books.setdefault(volume["id"], {**volume, "chapters": []})
            current["chapters"].append(
                {
                    **data,
                    "book": volume["id"],
                    "preferences": preferences,
                    "memory": summary(progress),
                    "session": live.get(unit),
                    "review_id": reviewed.get(unit),
                }
            )
        return list(books.values())


def scope_for(ctx):
    return ctx.state["owner"], ctx.state["student"], ctx.config["course"]["unit"]


class TextbookMemory:
    def initialize(self, c):
        c.executescript(SCHEMA)
        # A process crash cannot tell whether a claimed action reached the robot.
        # Keep the unique claim and never replay it on restore.
        c.execute(
            "UPDATE course_dispatch SET status='unconfirmed' WHERE status='claimed'"
        )
        import_books(c)
        # A crash before the first exercise committed leaves no resumable work.
        c.execute("""UPDATE agent_session SET status='stopped',version=version+1
                     WHERE json_extract(config,'$.skill')='textbook'
                     AND status='paused' AND snapshot='{}'""")
        c.execute(
            "DELETE FROM course_evidence WHERE created<?",
            (int(time.time()) - 90 * 86400,),
        )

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
            learn(progress, evidence, ctx.state["id"])
            ctx.committed_events.append(
                (
                    "learning.updated",
                    {"target": evidence["target"], "outcome": evidence["outcome"]},
                )
            )
        if snap.get("exercise"):
            recent = progress.setdefault("recent", [])
            item = snap["exercise"]["item"]
            if not recent or recent[-1] != item:
                progress["recent"] = [*recent, item][-16:]
        options = ctx.config["course"]
        preferences = {
            "interest": options["interest"],
            "proactive": options.get("proactive", False),
            "quiet": snap.get("quiet", False),
        }
        if snap.get("completed") and snap.get("scenario"):
            progress["last_scenario"] = snap["scenario"]
        snap["learning"] = summary(progress)
        c.execute(
            """INSERT INTO course_student VALUES(?,?,?,1,?,?,?)
                  ON CONFLICT(owner,student,unit) DO UPDATE SET revision=revision+1,
                  preferences=excluded.preferences,progress=excluded.progress,updated=excluded.updated""",
            (*scope, dump(preferences), dump(progress), now),
        )

    def forget(self, c, owner, student):
        count = 0
        for name in ("course_student", "course_evidence"):
            count += c.execute(
                f"DELETE FROM {name} WHERE owner=? AND student=?", (owner, student)
            ).rowcount
        # An old in-progress lesson must never resurrect a deleted learner profile.
        c.execute(
            """UPDATE agent_session SET snapshot='{}',status='stopped',version=version+1
                  WHERE owner=? AND student=? AND json_extract(config,'$.skill')='textbook'
                  AND status='paused'""",
            (owner, student),
        )
        return count
