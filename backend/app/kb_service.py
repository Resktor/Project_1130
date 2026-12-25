from __future__ import annotations

import copy
import json
from functools import lru_cache
from pathlib import Path
from typing import Any

from . import db

KB_DIR = Path(__file__).resolve().parent.parent / "kb"
KB_PATH = KB_DIR / "unit1_kb.json"
DEFAULT_UNIT_ID = "unit-3"


def _scan_kb_files() -> dict[str, Path]:
    mapping: dict[str, Path] = {}
    for path in sorted(KB_DIR.glob("*.json")):
        try:
            with path.open("r", encoding="utf-8") as f:
                data = json.load(f)
        except (OSError, ValueError):
            # One malformed document must not disable unrelated lessons.
            continue
        if not isinstance(data, dict):
            continue
        uid = data.get("unitId")
        if isinstance(uid, str) and uid.strip():
            mapping[uid.strip()] = path
    return mapping


@lru_cache(maxsize=16)
def load_kb(unit_id: str = "unit-1") -> dict[str, Any]:
    if unit_id == "unit-3":
        path = KB_PATH.with_name("social.json")
    elif unit_id == "unit-1":
        path = KB_PATH
    else:
        path = _scan_kb_files().get(unit_id)
        if path is None:
            raise KeyError(f"Unknown unitId: {unit_id}")
    with path.open("r", encoding="utf-8") as f:
        return json.load(f)


def list_units() -> list[dict[str, Any]]:
    units: list[dict[str, Any]] = []
    for unit_id, path in _scan_kb_files().items():
        with path.open("r", encoding="utf-8") as f:
            data = json.load(f)
        module_type = str(
            data.get("moduleType")
            or ("writing" if unit_id == "unit-3" else "listening_speaking")
        )
        units.append(
            {
                "unitId": unit_id,
                "code": str(data.get("code") or unit_id),
                "title": str(data.get("title") or unit_id),
                "description": str(data.get("description") or ""),
                "moduleType": module_type,
                "kpCount": len(data["knowledgeGraph"]) if isinstance(data.get("knowledgeGraph"), list) else 0,
                "isDefault": unit_id == DEFAULT_UNIT_ID,
            }
        )
    units.sort(key=lambda item: (item["code"], item["unitId"]))
    return units


def strip_answer_key(question: dict[str, Any]) -> dict[str, Any]:
    cleaned = copy.deepcopy(question)
    for secret_key in (
        "answerKey",
        "diagnosesByOption",
        "forbiddenTokens",
        "explanationZh",
        "errorDiagnosisZh",
    ):
        cleaned.pop(secret_key, None)
    return cleaned


def get_safe_kb() -> dict[str, Any]:
    raw = load_kb()
    safe = copy.deepcopy(raw)
    safe["quizBank"] = [strip_answer_key(q) for q in safe.get("quizBank", [])]
    for kp in safe.get("knowledgeGraph", []):
        contrast = kp.get("remedialContrast")
        if contrast and "microDrills" in contrast:
            contrast["microDrills"] = [
                strip_answer_key(d) for d in contrast["microDrills"]
            ]
    return safe


def get_kp_ids() -> list[str]:
    return [kp["id"] for kp in load_kb().get("knowledgeGraph", [])]


def get_kp_map() -> dict[str, dict[str, Any]]:
    return {kp["id"]: kp for kp in load_kb().get("knowledgeGraph", [])}


def get_shared_concepts() -> list[str]:
    return list(load_kb().get("sharedConcepts", []))


def get_quiz_definition(question_id: str) -> dict[str, Any] | None:
    kb = load_kb()
    for q in kb.get("quizBank", []):
        if q["id"] == question_id:
            return copy.deepcopy(q)
    return db.get_dynamic_question(question_id)


def find_kp_for_sentence(sentence_id: str | None) -> str | None:
    if not sentence_id:
        return None
    kb = load_kb()
    for question in kb.get("quizBank", []):
        if question.get("relatedSentenceId") == sentence_id and question.get("knowledgeIds"):
            return question["knowledgeIds"][0]
    for kp in kb.get("knowledgeGraph", []):
        if sentence_id in kp.get("relatedSentenceIds", []):
            return kp["id"]
    return None


def find_sentences_by_ids(sentence_ids: list[str]) -> list[dict[str, Any]]:
    kb = load_kb()
    wanted = set(sentence_ids)
    results: list[dict[str, Any]] = []
    for lesson in kb.get("lessons", []):
        for s in lesson.get("sentences", []):
            if s["id"] in wanted:
                results.append(copy.deepcopy(s))
    return results


def build_kp_context_prompt(kp_ids: list[str]) -> str:
    kb = load_kb()
    kp_map = get_kp_map()
    vocab_map = {v["id"]: v for v in kb.get("vocabulary", [])}
    chunk_map = {c["id"]: c for c in kb.get("chunks", [])}
    sent_map = {
        s["id"]: s
        for lesson in kb.get("lessons", [])
        for s in lesson.get("sentences", [])
    }

    lines: list[str] = [f"Unit: {kb['code']} - {kb['title']}"]
    for kp_id in kp_ids:
        kp = kp_map.get(kp_id)
        if not kp:
            continue
        lines.append(f"- KP [{kp['id']}] {kp['titleZh']}: {kp['summaryZh']}")
        for pt in kp.get("keyPoints", []):
            lines.append(f"  * {pt}")
        for vid in kp.get("relatedVocabIds", [])[:3]:
            v = vocab_map.get(vid)
            if v:
                lines.append(f"  * Vocab {v['word']} ({v['partOfSpeech']}): {v['meaningZh']} | Ex: {v['exampleEn']}")
        for cid in kp.get("relatedChunkIds", [])[:2]:
            c = chunk_map.get(cid)
            if c:
                lines.append(f"  * Chunk {c['chunkEn']}: {c['exampleEn']}")
        for sid in kp.get("relatedSentenceIds", [])[:3]:
            s = sent_map.get(sid)
            if s:
                lines.append(f"  * Sentence {sid}: {s['textEn']} ({s['textZh']})")
    return "\n".join(lines)
