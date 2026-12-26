"""Audit the local catalog and its assets without opening a student's database."""

from __future__ import annotations

import argparse
import json
import sqlite3
import wave
from contextlib import closing
from pathlib import Path

from app import kb_service, speaking_workshop, workshop
from app.agent.skills.adaptive import catalog, curriculum, mandatory, syllabus

PUBLIC = Path(__file__).resolve().parents[1] / "frontend/public"


def require(condition, detail):
    if not condition:
        raise ValueError(detail)


def audio(url, root=PUBLIC):
    """Check locally shipped files only. WAV timing comparisons use rounded ms."""
    path = (root / url.removeprefix("/")).resolve()
    require(
        url.startswith(("/audio/", "/social/")) and path.is_relative_to(root.resolve()),
        f"Non-local audio {url}",
    )
    require(path.is_file(), f"Missing audio {url}")
    if path.suffix == ".wav":
        with wave.open(str(path), "rb") as stream:
            frames = stream.getnframes()
            require(frames and stream.getframerate(), f"Empty WAV {url}")
            require(
                len(stream.readframes(frames))
                == frames * stream.getnchannels() * stream.getsampwidth(),
                f"Truncated WAV {url}",
            )
            return round(1000 * frames / stream.getframerate())
    with path.open("rb") as f:
        head = f.read(3)
    require(
        path.suffix == ".mp3"
        and path.stat().st_size > 128
        and (head == b"ID3" or head[:1] == b"\xff" and head[1] & 0xE0 == 0xE0),
        f"Invalid MP3 header {url}",
    )
    return None


def listening(book):
    clips = {}
    for lesson in book["lessons"]:
        length = audio(lesson["audioUrl"])
        for row in lesson["sentences"]:
            sid = row["id"]
            require(
                sid not in clips and 0 <= row["startMs"] < row["endMs"] <= length,
                f"Invalid clip {sid}",
            )
            clips[sid] = row
    for url in book["audioIndex"].values():
        audio(url)
    targets = {k["id"] for k in book["knowledgeGraph"]}
    for k in book["knowledgeGraph"]:
        require(
            set(k.get("relatedSentenceIds", [])) <= clips.keys(),
            f"Broken sentence link {k['id']}",
        )
    fallback = []
    for q in book["quizBank"]:
        key = q["id"]
        require(set(q["knowledgeIds"]) <= targets, f"Unknown target {key}")
        if q.get("relatedSentenceId"):
            require(q["relatedSentenceId"] in clips, f"Missing clip for {key}")
        if q.get("audioText"):
            require(q["audioText"] in book["audioIndex"], f"Missing audio for {key}")
        item = mandatory.quiz(book, key)
        require(item.audio and item.audio["url"], f"Unplayable task {key}")
        if q.get("sectionId") == "opening_video":
            require(
                q.get("relatedSentenceId") in clips
                and "视频暂未收录" in item.instruction,
                f"Opening needs an explicit audio alternative for {key}",
            )
            fallback.append(key)
    return {
        "dialogues": len(book["lessons"]),
        "timed_sentences": len(clips),
        "audio_index": len(book["audioIndex"]),
        "video_replaced_by_audio": fallback,
    }


def speaking(book):
    for key, route in book["routes"].items():
        path = route["path"]
        require(
            key in path
            and set(path) <= book["nodes"].keys()
            and path[-1] == book["destination"]
            and route["meters"] > 0
            and route["seconds"] > 0,
            f"Invalid map route {key}",
        )
    return {"routes": len(book["routes"]), "scenarios": list(book["scenarios"])}


def writing(book):
    for key in book["lines"]:
        audio(f"/social/{key}.wav")
    require(
        "".join(book["parts"]).strip() and book["modelParagraph"],
        "Missing writing assignment",
    )
    return {"writing_audio": len(book["lines"]), "review_step": workshop.CUES[-1]}


def validate_task(item):
    ids = [option["id"] for option in item.choices]
    require(len(ids) == len(set(ids)), f"Duplicate option {item.item}")
    if item.response == "select":
        require(item.example in ids, f"Missing correct option {item.item}")
    if item.response in ("stress", "sequence", "roles"):
        answers = item.example.split(",")
        require(set(answers) <= set(ids), f"Missing answer option {item.item}")
        if item.response == "sequence":
            require(
                sorted(answers) == sorted(ids), f"Missing sequence step {item.item}"
            )
    require(
        item.passage.strip() and item.question.strip() and item.example.strip(),
        f"Incomplete task {item.item}",
    )
    require(
        curriculum.assess(item, "normal", item.example, item.facts.get("point")).passed,
        f"Reference response failed {item.item}",
    )


def chapter(book, track):
    source = kb_service.load_kb(book["unitId"])
    assets = {"listening": listening, "speaking": speaking, "writing": writing}[track](
        book
    )
    ids = []
    for scenario in book.get("scenarios") or [None]:
        if track == "speaking":
            original = [c.key for c in speaking_workshop.cards(scenario)]
        elif track == "listening":
            original = [q["id"] for q in source["quizBank"]]
        else:
            original = list(workshop.CUES[:-1])
        steps = syllabus.required(book, track, scenario)
        ids = [row["id"] for row in steps]
        require(
            ids == original and len(ids) == len(set(ids)) == book["required_count"],
            f"Task order or count changed in {book['unitId']} {scenario or ''}",
        )
        for key in ids:
            item = mandatory.textbook_task(
                track, book, key, {"interest": "campus"}, {"scenario": scenario}
            )
            validate_task(item)
    return {"required_ids": ids, "required_count": len(ids), **assets}


def audit():
    report = {
        "books": [],
        "chapters": [],
        "required_count": 0,
        "full_book_verified": False,
    }
    with closing(sqlite3.connect(":memory:")) as db:
        db.executescript(catalog.SCHEMA)
        catalog.import_books(db)
        units = [
            r[0]
            for r in db.execute("""SELECT unit FROM course_book WHERE current=1
            ORDER BY json_extract(content,'$.catalog.position[0]'),json_extract(content,'$.catalog.position[1]')""")
        ]
        require(
            units and set(units) == {u["unitId"] for u in kb_service.list_units()},
            "Catalog and source units differ",
        )
        for unit in units:
            track, revision, book = catalog.book(db, unit)
            volume = book["catalog"]["book"]
            if volume not in report["books"]:
                report["books"].append(volume)
            result = chapter(book, track)
            report["chapters"].append(
                {
                    "unit": unit,
                    "title": book["catalog"]["title"],
                    "book": volume["id"],
                    "revision": revision,
                    **result,
                }
            )
            report["required_count"] += result["required_count"]
    return report


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--json",
        action="store_true",
        help="Include the pinned revision and ordered task IDs",
    )
    args = parser.parse_args()
    report = audit()
    if args.json:
        print(json.dumps(report, ensure_ascii=False, indent=2))
        return
    for row in report["chapters"]:
        print(
            row["unit"],
            row["title"],
            row["required_count"],
            "项必做",
            row["revision"][:12],
        )
        if row.get("video_replaced_by_audio"):
            print(
                "  缺开场视频，使用对应教材音频",
                ", ".join(row["video_replaced_by_audio"]),
            )
    print(
        f"本地教材检查通过，共 {report['required_count']} 项必做。未与整本原书逐页核对。"
    )


if __name__ == "__main__":
    main()
