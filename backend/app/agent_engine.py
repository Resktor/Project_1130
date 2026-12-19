from __future__ import annotations

import copy
import hashlib
import time
import uuid
from typing import Any

from . import db, kb_service, llm_service, robot_gateway, speech_evaluator
from .robot_gateway import build_robot_plan, op
from .schemas import (
    KnowledgeProgressItem,
    NextStepRequest,
    NextStepResponse,
    QuizGradeRequest,
    QuizGradeResponse,
    QuizRevealRequest,
    QuizRevealResponse,
    RobotActionDirective,
    RobotPlan,
    RobotPlanStep,
    SpeechAttemptRequest,
    SpeechAttemptResponse,
    StepMetrics,
)


def _status_from_mastery(mastery: float, attempts: int, miss_count: int) -> str:
    if mastery >= 0.75:
        return "mastered"
    if miss_count > 0 and mastery < 0.6:
        return "needs_work"
    if attempts > 0 or mastery > 0:
        return "improving"
    return "unseen"


def build_knowledge_progress(kp_mastery: dict[str, dict[str, Any]], unit_id: str = "unit-1") -> list[KnowledgeProgressItem]:
    kb = kb_service.load_kb(unit_id)
    items: list[KnowledgeProgressItem] = []
    for kp in kb.get("knowledgeGraph", []):
        kp_id = kp["id"]
        entry = kp_mastery.get(kp_id, {})
        mastery = float(entry.get("mastery", 0.0))
        attempts = int(entry.get("attempts", 0))
        miss_count = int(entry.get("missCount", 0))
        status = _status_from_mastery(mastery, attempts, miss_count)
        items.append(
            KnowledgeProgressItem(
                kpId=kp_id,
                titleZh=kp["titleZh"],
                category=kp["category"],
                mastery=round(mastery, 2),
                status=status,  # type: ignore[arg-type]
                attempts=attempts,
                missCount=miss_count,
                prerequisites=list(kp.get("prerequisites", [])),
            )
        )
    return items


def _evaluate_answer(q_type: str, expected: Any, response: Any) -> bool:
    if q_type == "fill_blank":
        return str(response).strip().lower() == str(expected).strip().lower()
    if q_type == "sequence_order":
        if not isinstance(response, list) or not isinstance(expected, list):
            return False
        return [str(x) for x in response] == [str(x) for x in expected]
    if q_type == "stress_mark":
        if not isinstance(response, list) or not isinstance(expected, list):
            return False
        return {str(x) for x in response} == {str(x) for x in expected} and len(response) == len(expected)
    return str(response).strip() == str(expected).strip()


def _diagnose_wrong_answer(question: dict[str, Any], response: str | list[str]) -> str:
    expected = question["answerKey"]
    question_type = question["type"]
    labels = {option["id"]: option["label"] for option in question.get("options", [])}

    if question_type == "fill_blank" and isinstance(response, str):
        return f"你填的是「{response.strip()[:80]}」，本题空格处应填「{expected}」。"
    if question_type == "stress_mark" and isinstance(response, list):
        extra = list(dict.fromkeys(word for word in response if word not in expected))
        missing = [word for word in expected if word not in response]
        details = []
        if extra:
            details.append(f"多选了「{'、'.join(extra)}」")
        if missing:
            details.append(f"漏选了「{'、'.join(missing)}」")
        return f"这题的重音标选{'，'.join(details) if details else '有重复项'}。"
    if question_type == "sequence_order" and isinstance(response, list):
        your_order = " → ".join(labels.get(value, value) for value in response)
        expected_order = " → ".join(labels.get(value, value) for value in expected)
        return f"你的顺序是「{your_order}」，教材顺序是「{expected_order}」。"
    if isinstance(response, str) and isinstance(expected, str):
        choice = response.strip()
        diagnosis = question.get("diagnosesByOption", {}).get(choice)
        if diagnosis:
            return diagnosis
        if choice in labels and expected in labels:
            return f"你选了「{labels[choice]}」，教材对应的是「{labels[expected]}」。"

    return "本次作答与教材答案不一致，可以结合题目解析核对具体差异。"


def reveal_quiz_answer(req: QuizRevealRequest) -> QuizRevealResponse:
    if req.runtimeMode == "exam_locked":
        raise PermissionError("模考锁状态下禁止查看标准答案")

    q_def = kb_service.get_quiz_definition(req.questionId)
    if q_def is None:
        raise KeyError(f"Unknown questionId: {req.questionId}")

    mem = db.get_or_init_student_memory(
        req.studentId, kb_service.get_shared_concepts(), kb_service.get_kp_ids()
    )
    indiv = mem["individualNotes"]
    credit_key = q_def.get("drillSignature") or req.questionId
    attempted = set(indiv.get("attemptedQuestions", []))
    passed = set(indiv.get("passedQuestions", []))
    if req.questionId not in attempted and req.questionId not in passed and credit_key not in passed:
        raise PermissionError("请先提交作答后再查看标准答案")

    expected = q_def["answerKey"]
    question_type = q_def["type"]
    labels = {option["id"]: option["label"] for option in q_def.get("options", [])}

    if question_type == "fill_blank":
        answer_display = str(expected).strip()
    elif question_type == "stress_mark" and isinstance(expected, list):
        answer_display = "、".join(str(word) for word in expected)
    elif question_type == "sequence_order" and isinstance(expected, list):
        answer_display = " → ".join(labels.get(str(item), str(item)) for item in expected)
    elif isinstance(expected, str) and expected in labels:
        answer_display = f"{expected} · {labels[expected]}"
    else:
        answer_display = str(expected)

    return QuizRevealResponse(
        questionId=req.questionId,
        answerDisplayZh=answer_display,
        explanationZh=q_def["explanationZh"],
    )


def grade_quiz(req: QuizGradeRequest) -> QuizGradeResponse:
    started = time.perf_counter()
    q_def = kb_service.get_quiz_definition(req.questionId)
    if q_def is None:
        raise KeyError(f"Unknown questionId: {req.questionId}")

    is_correct = _evaluate_answer(q_def["type"], q_def["answerKey"], req.studentResponse)
    diagnosis_zh = None if is_correct else _diagnose_wrong_answer(q_def, req.studentResponse)
    target_kps: list[str] = list(q_def.get("knowledgeIds", [])) or ["kp_time_place"]

    mem = db.get_or_init_student_memory(
        req.studentId, kb_service.get_shared_concepts(), kb_service.get_kp_ids()
    )
    kp_mastery = mem["kpMastery"]
    indiv = mem["individualNotes"]
    kp_map = kb_service.get_kp_map()

    passed_questions: list[str] = indiv.setdefault("passedQuestions", [])
    attempted_questions: list[str] = indiv.setdefault("attemptedQuestions", [])
    if req.questionId not in attempted_questions:
        attempted_questions.append(req.questionId)
    credit_key = q_def.get("drillSignature") or req.questionId
    already_passed = credit_key in passed_questions
    if is_correct and not already_passed:
        passed_questions.append(credit_key)

    mastery_delta = 0.0
    for idx, kp_id in enumerate(target_kps):
        entry = kp_mastery.setdefault(
            kp_id, {"mastery": 0.0, "status": "unseen", "attempts": 0, "missCount": 0}
        )
        old_mastery = float(entry.get("mastery", 0.0))
        entry["attempts"] = int(entry.get("attempts", 0)) + 1
        if is_correct:
            if already_passed:
                new_mastery = old_mastery
            else:
                related_quizzes = kp_map.get(kp_id, {}).get("relatedQuizIds", [])
                is_single_base_quiz = (
                    len(related_quizzes) == 1 and not req.questionId.startswith("dyn_rem_")
                )
                step_gain = 0.75 if is_single_base_quiz else 0.38
                new_mastery = round(min(1.0, old_mastery + step_gain), 2)
                if related_quizzes and all(qid in passed_questions for qid in related_quizzes):
                    new_mastery = max(new_mastery, 0.75)
        else:
            new_mastery = round(max(0.0, old_mastery - 0.2), 2)
            entry["missCount"] = int(entry.get("missCount", 0)) + 1

        entry["mastery"] = new_mastery
        if idx == 0:
            mastery_delta = round(new_mastery - old_mastery, 2)
        entry["status"] = _status_from_mastery(
            entry["mastery"], entry["attempts"], entry["missCount"]
        )

    anchor_label = kp_map.get(target_kps[0], {}).get("titleZh", req.questionId)
    primary_mastery = float(kp_mastery[target_kps[0]]["mastery"])
    if is_correct:
        wins: list[str] = indiv.setdefault("independentWins", [])
        if anchor_label not in wins:
            wins.insert(0, anchor_label)
            del wins[10:]
        for wp in indiv.get("weakPoints", []):
            if wp.get("anchor") == req.questionId or wp.get("anchor") in target_kps:
                wp["status"] = "mastered" if primary_mastery >= 0.75 else "improving"
        indiv["lastUpdateSummary"] = f"服务端判分通过：{anchor_label}"
    else:
        diag = diagnosis_zh
        weak_points: list[dict[str, Any]] = indiv.setdefault("weakPoints", [])
        existing = next((w for w in weak_points if w.get("anchor") == target_kps[0]), None)
        if existing:
            existing["missCount"] = int(existing.get("missCount", 0)) + 1
            existing["reason"] = diag
            existing["status"] = "needs_work"
        else:
            weak_points.insert(
                0,
                {
                    "id": f"wp_{int(time.time() * 1000)}",
                    "label": anchor_label,
                    "anchor": target_kps[0],
                    "sectionId": q_def.get("sectionId", "listening"),
                    "reason": diag,
                    "missCount": 1,
                    "status": "needs_work",
                    "updatedAtIso": mem["updatedAt"],
                },
            )
        indiv["lastUpdateSummary"] = f"薄弱点更新：{anchor_label}（{diag}）"

    db.save_student_memory(req.studentId, mem["sharedContext"], indiv, kp_mastery)
    decision_ms = round((time.perf_counter() - started) * 1000.0, 2)
    db.record_latency(req.sessionId, "agent_decision", decision_ms, "grade_quiz", student_id=req.studentId)

    return QuizGradeResponse(
        questionId=req.questionId,
        isCorrect=is_correct,
        explanationZh=q_def["explanationZh"],
        errorDiagnosisZh=diagnosis_zh,
        targetKnowledgeIds=target_kps,
        masteryDelta=mastery_delta,
        decisionMs=decision_ms,
        knowledgeProgress=build_knowledge_progress(kp_mastery),
    )


def _pick_next_kp(
    kp_mastery: dict[str, dict[str, Any]],
    *,
    exclude_kp: str | None = None,
) -> str | None:
    kb = kb_service.load_kb()
    graph = kb.get("knowledgeGraph", [])
    mastered = {
        kp_id
        for kp_id, st in kp_mastery.items()
        if float(st.get("mastery", 0.0)) >= 0.75
    }

    # Prefer unmastered KPs whose prerequisites are satisfied
    for kp in graph:
        kp_id = kp["id"]
        if kp_id == exclude_kp:
            continue
        if kp_id in mastered:
            continue
        prereqs = set(kp.get("prerequisites", []))
        if prereqs.issubset(mastered):
            return kp_id

    for kp in graph:
        kp_id = kp["id"]
        if kp_id != exclude_kp and kp_id not in mastered:
            return kp_id

    return None


def _build_widget_for_kp(
    kp_id: str,
    kp_map: dict[str, dict[str, Any]],
    kp_mastery: dict[str, dict[str, Any]],
    scaffold_level: str,
    passed_questions: list[str],
    *,
    focus_chunk_id: str | None = None,
    focus_lesson_id: str | None = None,
    focus_quiz_id: str | None = None,
    focus_widget_type: str | None = None,
) -> tuple[str, dict[str, Any]]:
    kp = kp_map[kp_id]
    quiz_ids = kp.get("relatedQuizIds", [])
    next_quiz_id = focus_quiz_id or next((qid for qid in quiz_ids if qid not in passed_questions), None)

    if focus_widget_type == "recording_card":
        return _build_recording_widget(kp, scaffold_level)
    if focus_widget_type == "roleplay_card":
        return _build_roleplay_widget(kp, kp_mastery, scaffold_level)
    if focus_widget_type == "shadowing_card" or focus_chunk_id:
        return _build_shadowing_widget(
            kp_map.get("kp_chunks_invite", kp),
            focus_chunk_id or "chk-3",
            recommended_rate=0.75 if scaffold_level == "high" else 1.0,
        )
    if focus_widget_type == "listening_card" or focus_lesson_id:
        fallback_quiz = "voc-q1" if focus_lesson_id == "u1-l2" else (quiz_ids[0] if quiz_ids else "lis-q1")
        return _build_listening_widget(
            kp,
            next_quiz_id or fallback_quiz,
            scaffold_level,
            lesson_id=focus_lesson_id,
        )
    if focus_widget_type == "vocab_card":
        return _build_vocab_widget(kp, next_quiz_id or (quiz_ids[0] if quiz_ids else "voc-q1"), limit=6)
    if focus_widget_type == "quiz_card":
        return _build_stress_quiz_widget(kp, next_quiz_id or (quiz_ids[0] if quiz_ids else "pro-q1"))

    if kp_id == "kp_time_place":
        return _build_listening_widget(kp, next_quiz_id or quiz_ids[0], scaffold_level)
    if kp_id == "kp_club_vocab":
        return _build_vocab_widget(kp, next_quiz_id or quiz_ids[0], limit=6)
    if kp_id == "kp_chunks_invite":
        return _build_shadowing_widget(
            kp,
            focus_chunk_id or "chk-3",
            recommended_rate=0.75 if scaffold_level == "high" else 1.0,
        )
    if kp_id == "kp_content_stress":
        return _build_stress_quiz_widget(kp, next_quiz_id or quiz_ids[0])
    if kp_id == "kp_listening_detail":
        return _build_listening_widget(kp, next_quiz_id or quiz_ids[0], scaffold_level)
    return _build_roleplay_widget(kp, kp_mastery, scaffold_level)


def _resolve_lesson(
    kb: dict[str, Any],
    *,
    lesson_id: str | None = None,
    sentence_id: str | None = None,
) -> dict[str, Any]:
    lessons = kb.get("lessons", [])
    if lesson_id:
        matched = next((item for item in lessons if item["id"] == lesson_id), None)
        if matched is not None:
            return matched
    if sentence_id:
        for item in lessons:
            if any(s["id"] == sentence_id for s in item.get("sentences", [])):
                return item
    return lessons[0]


def _build_listening_widget(
    kp: dict[str, Any],
    quiz_id: str,
    scaffold: str,
    *,
    lesson_id: str | None = None,
) -> tuple[str, dict[str, Any]]:
    kb = kb_service.load_kb()
    quiz_raw = next((q for q in kb["quizBank"] if q["id"] == quiz_id), kb["quizBank"][0])
    lesson = _resolve_lesson(
        kb,
        lesson_id=lesson_id,
        sentence_id=quiz_raw.get("relatedSentenceId"),
    )
    if lesson_id:
        sentences = copy.deepcopy(lesson.get("sentences", []))
    else:
        lesson_sentence_ids = {s["id"] for s in lesson.get("sentences", [])}
        wanted = [sid for sid in kp.get("relatedSentenceIds", []) if sid in lesson_sentence_ids]
        sentences = (
            kb_service.find_sentences_by_ids(wanted)
            if wanted
            else copy.deepcopy(lesson.get("sentences", [])[:4])
        )
    return "listening_card", {
        "titleZh": f"{lesson['title']} · 原声精听",
        "subtitleZh": lesson.get("subtitle") or kp["summaryZh"],
        "lessonId": lesson["id"],
        "audioUrl": lesson["audioUrl"],
        "sentences": sentences,
        "recommendedRate": 0.75 if scaffold == "high" else 1.0,
        "question": kb_service.strip_answer_key(quiz_raw),
    }


def _build_vocab_widget(kp: dict[str, Any], quiz_id: str | None, limit: int = 6) -> tuple[str, dict[str, Any]]:
    kb = kb_service.load_kb()
    vocab_ids = kp.get("relatedVocabIds", [])
    items = [v for v in kb["vocabulary"] if not vocab_ids or v["id"] in vocab_ids][:limit]
    quiz_raw = next((q for q in kb["quizBank"] if q["id"] == quiz_id), None) if quiz_id else None
    return "vocab_card", {
        "titleZh": f"{kp['titleZh']} · 核心词汇点读与辨析",
        "subtitleZh": kp["summaryZh"],
        "items": items,
        "checkQuestion": kb_service.strip_answer_key(quiz_raw) if quiz_raw else None,
    }


def _build_shadowing_widget(
    kp: dict[str, Any],
    chunk_id: str | None = None,
    *,
    recommended_rate: float = 1.0,
    step_down_tip: str | None = None,
) -> tuple[str, dict[str, Any]]:
    kb = kb_service.load_kb()
    chunks = kb.get("chunks", [])
    target_id = chunk_id or "chk-3"
    chunk = next((c for c in chunks if c["id"] == target_id), chunks[0])
    return "shadowing_card", {
        "titleZh": f"{kp['titleZh']} · 500ms 影子跟读闭环",
        "subtitleZh": "听教材示范 → 停顿 500ms → 自动收音评测三遍（漏词纠错 → 补读对比 → 独立验证）",
        "chunk": chunk,
        "availableChunks": chunks,
        "recommendedRate": recommended_rate,
        "stepDownTip": step_down_tip,
    }


def _build_stress_quiz_widget(kp: dict[str, Any], quiz_id: str) -> tuple[str, dict[str, Any]]:
    kb = kb_service.load_kb()
    rules = [r for r in kb["pronunciationRules"] if kp["id"] in r.get("knowledgeIds", [])]
    quiz_raw = next((q for q in kb["quizBank"] if q["id"] == quiz_id), kb["quizBank"][6])
    return "quiz_card", {
        "titleZh": f"{kp['titleZh']} · 重音规律点拨与标选",
        "subtitleZh": kp["summaryZh"],
        "rules": rules,
        "question": kb_service.strip_answer_key(quiz_raw),
    }


def _build_roleplay_widget(
    kp: dict[str, Any],
    kp_mastery: dict[str, dict[str, Any]],
    scaffold_level: str,
) -> tuple[str, dict[str, Any]]:
    kb = kb_service.load_kb()
    scenario = copy.deepcopy(kb["roleplayScenarios"]["defaultScenario"])
    weak_kps = [
        k for k, v in kp_mastery.items() if int(v.get("missCount", 0)) > 0
    ]
    focus_note = (
        "重点融入你刚才巩固过的时间地点与核心词块（4:15 vs 4:30 / Room 204 / headphones）。"
        if weak_kps
        else "已撤去高密度支架，尝试独立组织完整句回复！"
    )
    return "roleplay_card", {
        "titleZh": scenario["titleZh"],
        "scenarioDescZh": f"{scenario['descZh']} {focus_note}",
        "turns": scenario["turns"],
        "scenarioFocus": ", ".join(weak_kps) if weak_kps else kp["id"],
        "hideQuickRepliesByDefault": scaffold_level == "faded",
    }


def _build_recording_widget(kp: dict[str, Any], scaffold_level: str) -> tuple[str, dict[str, Any]]:
    return "recording_card", {
        "titleZh": "社团综合口语输出 · 个人作品录制",
        "taskPromptZh": "用 3–4 句英文向新同学介绍你的英语阅读社团（时间、地点、准备物品与收获）。",
        "checklistItems": [
            "说清碰面时间 (4:15) 或开课时间 (4:30) 与教室 (Room 204)",
            "使用核心词块 remember to bring ... 或核心词 confident / exciting",
        ],
        "starterPrompt": (
            None
            if scaffold_level == "faded"
            else "Our English reading club starts at four thirty in Room 204, and I feel confident speaking with my friends!"
        ),
    }


async def plan_next_step(req: NextStepRequest) -> NextStepResponse:
    if req.unitId == "unit-3":
        return await plan_writing(req)
    if req.unitId != "unit-1":
        from fastapi import HTTPException
        raise HTTPException(422, "此课型需要独立的会话接口")
    if req.writing or req.trigger.startswith("writing_"):
        from fastapi import HTTPException
        raise HTTPException(422, "写作任务需要 Unit 3")
    t_start = time.perf_counter()
    kb = kb_service.load_kb()
    kp_map = kb_service.get_kp_map()
    kp_ids = kb_service.get_kp_ids()
    mem = db.get_or_init_student_memory(req.studentId, kb_service.get_shared_concepts(), kp_ids)
    kp_mastery = mem["kpMastery"]
    indiv = mem["individualNotes"]

    if req.memorySnapshot and isinstance(req.memorySnapshot.get("individualNotes"), dict):
        snap_notes = req.memorySnapshot["individualNotes"]
        if snap_notes.get("pacePreference"):
            indiv["pacePreference"] = snap_notes["pacePreference"]

    step_ts = int(time.time() * 1000)
    step_id = f"step_{step_ts}"
    llm_ms = 0.0
    source: str = "smart_mock"
    scaffold_level = "standard"

    # Update mastery for non-quiz completion triggers.
    # Shadowing mastery/attempts are updated exclusively in POST /api/speech/attempts.
    passed_questions: list[str] = indiv.get("passedQuestions", [])
    if req.trigger == "roleplay_complete":
        entry = kp_mastery["kp_speaking_transfer"]
        entry["attempts"] = int(entry.get("attempts", 0)) + 1
        entry["mastery"] = round(max(0.65, float(entry.get("mastery", 0.0))), 2)
        entry["status"] = _status_from_mastery(entry["mastery"], entry["attempts"], entry["missCount"])
        db.save_student_memory(req.studentId, mem["sharedContext"], indiv, kp_mastery)
    elif req.trigger == "recording_complete":
        entry = kp_mastery["kp_speaking_transfer"]
        entry["attempts"] = int(entry.get("attempts", 0)) + 1
        entry["mastery"] = 1.0
        entry["status"] = "mastered"
        indiv["lastUpdateSummary"] = "完成单元口语作品录制并达标"
        db.save_student_memory(req.studentId, mem["sharedContext"], indiv, kp_mastery)
    elif req.trigger == "shadowing_low_score":
        entry = kp_mastery["kp_chunks_invite"]
        entry["attempts"] = int(entry.get("attempts", 0)) + 1
        entry["missCount"] = int(entry.get("missCount", 0)) + 1
        entry["mastery"] = round(max(0.15, float(entry.get("mastery", 0.0))), 2)
        entry["status"] = "needs_work"
        db.save_student_memory(req.studentId, mem["sharedContext"], indiv, kp_mastery)

    # Build the support card from this attempt or this replay signal.
    if req.trigger in ("answer_wrong", "repeat_listen"):
        outcome = req.lastOutcome
        is_replay = req.trigger == "repeat_listen"
        question = (
            kb_service.get_quiz_definition(outcome.questionId)
            if not is_replay and outcome and outcome.questionId
            else None
        )
        sentence_id = question.get("relatedSentenceId") if question else None
        sentence_id = sentence_id or (outcome.sentenceId if outcome else None)
        knowledge_ids = (question or {}).get("knowledgeIds") or (
            outcome.targetKnowledgeIds if outcome else []
        )
        target_kp_id = (knowledge_ids[0] if knowledge_ids else None) or (
            kb_service.find_kp_for_sentence(sentence_id)
        )
        if target_kp_id not in kp_map:
            target_kp_id = "kp_time_place"

        kp = kp_map[target_kp_id]
        remedial_tpl = kp.get("remedialContrast") or kp_map["kp_time_place"]["remedialContrast"]
        related_sentences = kb_service.find_sentences_by_ids([sentence_id]) if sentence_id else []
        sentence = related_sentences[0] if related_sentences else None
        focus_zh = sentence.get("listenFocusZh") if sentence else None
        response = outcome.studentResponse if outcome else None
        if is_replay:
            title_zh = "精准复听与听辨自检"
            feedback_label = "本次复听建议"
            sentence_label = f"教材第 {sentence['index']} 句" if sentence else "当前语句"
            replay_count = outcome.repeatCount if outcome else None
            replay_signal = f"连续点听 {replay_count} 次" if replay_count else "收到重复点听信号"
            evidence_zh = f"{sentence_label} · {replay_signal}"
            focus_zh = focus_zh or "先用慢速听清这句话里的关键信息，再做一道自检。"
            diagnosis_zh = focus_zh
        else:
            title_zh = remedial_tpl["titleZh"]
            feedback_label = "本次作答分析"
            evidence_zh = "收到作答反馈，检查「" + kp["titleZh"] + "」。"
            if question and response is not None and not _evaluate_answer(
                question["type"], question["answerKey"], response
            ):
                evidence_zh = "刚才的作答与教材答案有一处或多处差异。"
                diagnosis_zh = _diagnose_wrong_answer(question, response)
            else:
                diagnosis_zh = "用下方练习确认这次需要巩固的内容。"
        if outcome and outcome.simulated:
            evidence_zh = f"演示信号 · {evidence_zh}"

        rationale_zh = f"{evidence_zh.rstrip('。')}。已从教材知识库匹配「{kp['titleZh']}」，安排本次练习。"

        kp_context = kb_service.build_kp_context_prompt([target_kp_id])
        if sentence:
            kp_context += f"\n本次关联原句：{sentence['textEn']}"
        llm_res = await llm_service.try_generate_remedial_drill_with_llm(
            kp_context=kp_context,
            evidence_zh=evidence_zh,
            feedback_zh=diagnosis_zh,
            student_response=response if not is_replay else None,
            override=req.llmOverride,
        )
        if llm_res is not None:
            drill_def, llm_ms = llm_res
            source = "llm"
        else:
            drills = remedial_tpl.get("microDrills") or kp_map["kp_time_place"]["remedialContrast"]["microDrills"]
            matching_drills = [drill for drill in drills if sentence_id and drill.get("relatedSentenceId") == sentence_id]
            drills = matching_drills or drills
            miss_idx = int(kp_mastery.get(target_kp_id, {}).get("missCount", 0))
            drill_def = copy.deepcopy(drills[miss_idx % len(drills)])

        dyn_q_id = f"dyn_rem_{target_kp_id}_{step_ts}"
        drill_def["id"] = dyn_q_id
        drill_def["sectionId"] = kp["category"]
        drill_def["targetAnchor"] = dyn_q_id
        drill_def["knowledgeIds"] = [target_kp_id]

        db.save_dynamic_question(
            question_id=dyn_q_id,
            student_id=req.studentId,
            knowledge_ids=[target_kp_id],
            question_type=drill_def["type"],
            answer_key=drill_def["answerKey"],
            explanation_zh=drill_def["explanationZh"],
            error_diagnosis_zh=drill_def.get("errorDiagnosisZh", ""),
            forbidden_tokens=[],
            question_context={
                "options": drill_def.get("options", []),
                "relatedSentenceId": drill_def.get("relatedSentenceId") or sentence_id,
            },
        )

        widget_type = "remedial_card"
        scaffold_level = "high"
        target_kps = [target_kp_id]
        widget_props = {
            "titleZh": title_zh,
            "diagnosisZh": diagnosis_zh,
            "feedbackLabelZh": feedback_label,
            "contrastItems": remedial_tpl["contrastItems"],
            "stepsZh": [] if is_replay else remedial_tpl["stepsZh"],
            "relatedSentences": related_sentences,
            "recommendedRate": 0.75,
            "microDrill": kb_service.strip_answer_key(drill_def),
        }
        robot_action = RobotActionDirective(
            expression="encouraging",
            action="wave",
            actionLabel="提示复听自检" if is_replay else "招手拆解错因",
            bubbleText=(
                "一起用 0.75x 再听这句，然后做一道小题确认关键信息。"
                if is_replay else f"一起核对「{kp['titleZh']}」里的差异，再做一道微练。"
            ),
            level="L2",
        )

    # Branch 2: Shadowing low score -> step-down shadowing card on the active chunk
    elif req.trigger == "shadowing_low_score":
        kp = kp_map["kp_chunks_invite"]
        active_chunk_id = (
            req.focusChunkId
            or (req.lastOutcome.chunkId if req.lastOutcome else None)
            or "chk-3"
        )
        widget_type, widget_props = _build_shadowing_widget(
            kp,
            active_chunk_id,
            recommended_rate=0.75,
            step_down_tip="先按 0.75x 慢速逐个点练重点重读词，再拼回整句开启自动收音跟读",
        )
        scaffold_level = "high"
        target_kps = ["kp_chunks_invite"]
        rationale_zh = "检测到词块跟读需要局部巩固，Agent 自动下调语速脚手架至 0.75x 并激活重读词逐词拆分模式。"
        robot_action = RobotActionDirective(
            expression="encouraging",
            action="tilt_head",
            actionLabel="降速拆词陪练",
            bubbleText="跟读慢一点没关系！我帮你切到 0.75x 并亮出重点词，先点读再跟读一遍。",
            level="L2",
        )

    # Branch 3: Distracted or posture alert -> short re-engagement card
    elif req.trigger in ("distracted", "posture_alert"):
        kp = kp_map["kp_club_vocab"]
        widget_type, widget_props = _build_vocab_widget(kp, None, limit=2)
        scaffold_level = "high"
        target_kps = ["kp_club_vocab"]
        is_posture = req.trigger == "posture_alert"
        rationale_zh = (
            "收到感知端坐姿偏近提醒，暂停高负荷测验并切换为轻量双词点读卡，提醒调整视距。"
            if is_posture
            else "检测到注意力偏移信号，切换为轻量趣味词卡拉回学习焦点。"
        )
        robot_action = RobotActionDirective(
            expression="curious",
            action="posture_remind" if is_posture else "gentle_glow",
            actionLabel="提醒视距坐姿" if is_posture else "呼吸灯轻唤醒",
            bubbleText=(
                "距离屏幕有点近啦！先坐直后靠一点，点听这两个轻快词汇活动一下～"
                if is_posture
                else "注意力稍微飘走啦？我们先轻松点听两个高频词，把状态找回来！"
            ),
            level="L1",
        )

    # Branch 4: Pause -> gentle scaffold matching target KP
    elif req.trigger == "pause":
        next_kp_id = _pick_next_kp(kp_mastery) or "kp_time_place"
        kp = kp_map[next_kp_id]
        widget_type, widget_props = _build_widget_for_kp(
            next_kp_id, kp_map, kp_mastery, "high", passed_questions
        )
        scaffold_level = "high"
        target_kps = [next_kp_id]
        rationale_zh = f"检测到思考停顿，为「{kp['titleZh']}」补充高支架线索辅助破冰。"
        robot_action = RobotActionDirective(
            expression="curious",
            action="tilt_head",
            actionLabel="轻提示破冰",
            bubbleText="先不着急选答案，可以先放慢语速再听一遍线索哦。",
            level="L1",
        )

    # Branch 5: Initial entry -> diagnostic listening card
    elif req.trigger == "initial":
        kp = kp_map["kp_time_place"]
        widget_type, widget_props = _build_listening_widget(kp, "lis-q1", "standard")
        scaffold_level = "standard"
        target_kps = ["kp_time_place"]
        rationale_zh = "首次进入单元动态舞台，先通过「时间与教室定位」原声精听诊断基础理解度，再决定后续分支路径。"
        robot_action = RobotActionDirective(
            expression="happy",
            action="wave",
            actionLabel="欢迎开启伴学",
            bubbleText="欢迎来到 Unit 1 动态学习舞台！我们先听一段社团对话，看看你的抓关键词实力～",
            level="L0",
        )

    # Branch 6: Progression (answer_correct, shadowing_complete, roleplay_complete, manual_next, jump_kp)
    else:
        mastered_count = sum(
            1 for v in kp_mastery.values() if float(v.get("mastery", 0.0)) >= 0.75
        )
        all_mastered = mastered_count >= len(kp_ids)
        if req.trigger == "roleplay_complete":
            next_kp_id = "kp_speaking_transfer"
            kp = kp_map[next_kp_id]
            scaffold_level = "faded" if mastered_count >= 2 else "standard"
            widget_type, widget_props = _build_recording_widget(kp, scaffold_level)
            rationale_zh = "对话陪练表现优秀！Agent 已撤去句式支架，引导你独立录制 3–4 句社团口语作品完成迁移。"
            robot_action = RobotActionDirective(
                expression="happy",
                action="cheer",
                actionLabel="点赞进阶输出",
                bubbleText="对话表达太棒了！现在试着不看提示，录一段属于你自己的社团介绍吧！",
                level="L0",
            )
            target_kps = [next_kp_id]
        elif req.trigger == "recording_complete" and all_mastered:
            kp = kp_map["kp_club_vocab"]
            scaffold_level = "faded"
            widget_type, widget_props = _build_vocab_widget(kp, None, limit=3)
            widget_props["titleZh"] = "Unit 1 学习闭环达成 · 核心词复习汇总"
            widget_props["subtitleZh"] = "你已完成全单元听辨、词汇、跟读、重音与口语迁移，可自由点击上方知识点复盘或重置画像。"
            rationale_zh = "恭喜！Unit 1 全部核心知识点均已达标并完成口语作品输出，进入单元巩固复习视图。"
            robot_action = RobotActionDirective(
                expression="happy",
                action="cheer",
                actionLabel="单元达成欢呼",
                bubbleText="太厉害了！你已经打通整个 Unit 1 的听说读写闭环啦！",
                level="L0",
            )
            target_kps = ["kp_speaking_transfer"]
        else:
            came_from_remedial = bool(
                req.lastOutcome and (req.lastOutcome.questionId or "").startswith("dyn_rem_")
            )
            if req.trigger == "jump_kp" and req.focusKpId in kp_map:
                next_kp_id = req.focusKpId
            elif req.trigger == "manual_next":
                current_kp_id = (
                    req.lastOutcome.targetKnowledgeIds[0]
                    if req.lastOutcome and req.lastOutcome.targetKnowledgeIds
                    else None
                )
                if not current_kp_id or current_kp_id not in kp_ids:
                    recent = db.get_recent_steps(req.studentId, limit=1, session_id=req.sessionId)
                    if recent and recent[0].get("targetKnowledgeIds"):
                        current_kp_id = recent[0]["targetKnowledgeIds"][0]
                if current_kp_id in kp_ids:
                    next_kp_id = kp_ids[(kp_ids.index(current_kp_id) + 1) % len(kp_ids)]
                else:
                    next_kp_id = kp_ids[1] if len(kp_ids) > 1 else kp_ids[0]
            else:
                exclude = (
                    req.lastOutcome.targetKnowledgeIds[0]
                    if came_from_remedial
                    and req.lastOutcome
                    and req.lastOutcome.targetKnowledgeIds
                    else None
                )
                next_kp_id = _pick_next_kp(kp_mastery, exclude_kp=exclude) or _pick_next_kp(kp_mastery)

            if next_kp_id is None:
                kp = kp_map["kp_club_vocab"]
                scaffold_level = "faded"
                widget_type, widget_props = _build_vocab_widget(kp, None, limit=3)
                widget_props["titleZh"] = "Unit 1 全知识点已掌握 · 自由复习卡"
                widget_props["subtitleZh"] = "全部 6 个知识点均已达到掌握标准，可点击上方任意节点巩固或重置画像。"
                target_kps = ["kp_speaking_transfer"]
                rationale_zh = "Unit 1 全部 6 个知识点均已达标！当前为你展示高频核心词自由复盘卡。"
                robot_action = RobotActionDirective(
                    expression="happy",
                    action="cheer",
                    actionLabel="全单元通关",
                    bubbleText="Unit 1 全部知识点都已经达标啦！随时可以点上面任意标签复习。",
                    level="L0",
                )
            else:
                kp = kp_map[next_kp_id]
                target_kps = [next_kp_id]
                scaffold_level = "faded" if (mastered_count >= 2 or came_from_remedial) else "standard"
                widget_type, widget_props = _build_widget_for_kp(
                    next_kp_id,
                    kp_map,
                    kp_mastery,
                    scaffold_level,
                    passed_questions,
                    focus_chunk_id=req.focusChunkId,
                    focus_lesson_id=req.focusLessonId,
                    focus_quiz_id=req.focusQuizId,
                    focus_widget_type=req.focusWidgetType,
                )

                if req.trigger == "recording_complete":
                    rationale_zh = f"口语作品已达标！目前全单元已掌握 {mastered_count}/{len(kp_ids)}，接下来补齐「{kp['titleZh']}」。"
                elif req.trigger == "jump_kp":
                    rationale_zh = f"已按你的选择切换至知识点「{kp['titleZh']}」，匹配对应交互组件卡。"
                elif req.trigger == "manual_next":
                    rationale_zh = f"已响应手动切换，为你推送下一核心知识节点「{kp['titleZh']}」的动态交互卡。"
                elif came_from_remedial:
                    rationale_zh = f"错因微练已攻克！Agent 自动撤除高脚手架，为你推进到下一核心节点「{kp['titleZh']}」。"
                elif scaffold_level == "faded":
                    rationale_zh = f"前置知识点已稳定掌握（已掌握 {mastered_count}/6），Agent 自动减少提示脚手架，推进至「{kp['titleZh']}」高阶迁移任务。"
                else:
                    rationale_zh = f"上一环节表现稳健，基于知识依赖图为你编排下一步：「{kp['titleZh']}」。"

                robot_action = RobotActionDirective(
                    expression="happy",
                    action="nod",
                    actionLabel="点头推进进阶",
                    bubbleText=(
                        "太稳了，这一关过关！我已收起多余提示，咱们直接挑战更自主的表达～"
                        if scaffold_level == "faded"
                        else f"做得好！接下来我们一起拿下「{kp['titleZh']}」～"
                    ),
                    level="L0",
                )

    robot_plan = _build_step_robot_plan(
        step_id=step_id,
        trigger=req.trigger,
        widget_type=widget_type,
        widget_props=widget_props,
        robot_action=robot_action,
    )
    await robot_gateway.get_robot_gateway().dispatch_plan(robot_plan)

    decision_ms = round(max(0.1, (time.perf_counter() - t_start) * 1000.0 - llm_ms), 2)
    total_ms = round((time.perf_counter() - t_start) * 1000.0, 2)

    db.record_latency(req.sessionId, "agent_decision", decision_ms, source, student_id=req.studentId)
    if llm_ms > 0:
        db.record_latency(req.sessionId, "llm_generate", llm_ms, source, student_id=req.studentId)
    db.record_latency(req.sessionId, "step_total", total_ms, source, student_id=req.studentId)
    db.record_step(
        step_id=step_id,
        session_id=req.sessionId,
        student_id=req.studentId,
        widget_type=widget_type,
        target_knowledge_ids=target_kps,
        rationale_zh=rationale_zh,
        trigger=req.trigger,
        decision_ms=decision_ms,
        llm_ms=llm_ms,
    )

    return NextStepResponse(
        stepId=step_id,
        rationaleZh=rationale_zh,
        targetKnowledgeIds=target_kps,
        widgetType=widget_type,  # type: ignore[arg-type]
        scaffoldLevel=scaffold_level,  # type: ignore[arg-type]
        widgetProps=widget_props,
        robotAction=robot_action,
        robotPlan=robot_plan,
        metrics=StepMetrics(
            decisionMs=decision_ms,
            llmMs=llm_ms,
            source=source,  # type: ignore[arg-type]
        ),
        knowledgeProgress=build_knowledge_progress(kp_mastery),
    )


def _build_step_robot_plan(
    *,
    step_id: str,
    trigger: str,
    widget_type: str,
    widget_props: dict[str, Any],
    robot_action: RobotActionDirective,
) -> RobotPlan:
    bubble = robot_action.bubbleText or robot_action.actionLabel

    if widget_type == "shadowing_card":
        chunk = widget_props.get("chunk", {})
        stressed = chunk.get("stressedWords") or []
        focus_word = stressed[-1] if stressed else None
        return build_robot_plan(
            step_id=step_id,
            intent="prepare_shadowing",
            intent_label_zh="词块跟读准备 · 多部件协同引导",
            steps=[
                RobotPlanStep(
                    stepIndex=1,
                    mode="parallel",
                    labelZh="转头看向 Pad + 指向当前词块句",
                    durationMs=850,
                    ops=[
                        op("head", "look_at_pad", "转头朝向 Pad"),
                        op("arm", "point_to_pad", "抬手引向词块卡"),
                        op("eye", "focus", "眼屏切换聚焦提示"),
                        *(
                            [op("pad", "highlight_word", f"标出重点词 {focus_word}", value=focus_word)]
                            if focus_word
                            else []
                        ),
                    ],
                ),
                RobotPlanStep(
                    stepIndex=2,
                    mode="sequential",
                    labelZh="音箱简短提示三遍跟读节奏",
                    durationMs=950,
                    ops=[op("speaker", "speak", "播报任务引导", value=bubble)],
                ),
                RobotPlanStep(
                    stepIndex=3,
                    mode="parallel",
                    labelZh="转向学生待命 · 准备示范交棒",
                    durationMs=700,
                    ops=[
                        op("head", "look_at_student", "转头面向学生"),
                        op("arm", "invite_speak", "抬手待命交棒"),
                        op("eye", "curious", "眼屏微笑待命"),
                    ],
                ),
            ],
        )

    if widget_type == "remedial_card":
        return build_robot_plan(
            step_id=step_id,
            intent="remedial_breakdown",
            intent_label_zh="错因拆解 · 屏机协同定位",
            steps=[
                RobotPlanStep(
                    stepIndex=1,
                    mode="parallel",
                    labelZh="转头看 Pad + 手指错因对比区",
                    durationMs=900,
                    ops=[
                        op("head", "look_at_pad", "转头朝向 Pad"),
                        op("arm", "point_to_pad", "手臂引向对比卡"),
                        op("eye", "focus", "眼屏切换定位图标"),
                    ],
                ),
                RobotPlanStep(
                    stepIndex=2,
                    mode="sequential",
                    labelZh="音箱播报针对性引导",
                    durationMs=1000,
                    ops=[op("speaker", "speak", "播报拆解建议", value=bubble)],
                ),
                RobotPlanStep(
                    stepIndex=3,
                    mode="parallel",
                    labelZh="面向学生鼓励微练",
                    durationMs=750,
                    ops=[
                        op("head", "look_at_student", "转头面向学生"),
                        op("eye", "encouraging", "眼屏切换鼓励表情"),
                    ],
                ),
            ],
        )

    if trigger in ("distracted", "posture_alert"):
        is_posture = trigger == "posture_alert"
        return build_robot_plan(
            step_id=step_id,
            intent=trigger,
            intent_label_zh="坐姿护眼提醒" if is_posture else "轻唤醒拉回专注",
            steps=[
                RobotPlanStep(
                    stepIndex=1,
                    mode="parallel",
                    labelZh="按需视觉确认 + 温和动作提醒",
                    durationMs=900,
                    ops=[
                        op(
                            "camera",
                            "on_demand_check",
                            "按需视觉确认：坐姿偏近" if is_posture else "按需视觉确认：视线偏离",
                        ),
                        op("head", "tilt_head", "轻歪头示意"),
                        op("arm", "posture_remind" if is_posture else "wave", "抬手温和提醒"),
                        op("eye", "curious", "眼屏柔和蓝光微闪"),
                    ],
                ),
                RobotPlanStep(
                    stepIndex=2,
                    mode="sequential",
                    labelZh="音箱轻量安抚并切入换脑卡",
                    durationMs=900,
                    ops=[op("speaker", "speak", "播报轻量提醒", value=bubble)],
                ),
            ],
        )

    return build_robot_plan(
        step_id=step_id,
        intent=f"stage_{widget_type}",
        intent_label_zh=robot_action.actionLabel,
        steps=[
            RobotPlanStep(
                stepIndex=1,
                mode="parallel",
                labelZh=f"悟空同步动作：{robot_action.actionLabel}",
                durationMs=850,
                ops=[
                    op("head", "nod" if robot_action.action in ("nod", "cheer") else "look_at_student", "面向学生轻点头"),
                    op("arm", robot_action.action, robot_action.actionLabel),
                    op("eye", robot_action.expression, f"眼屏表情：{robot_action.expression}"),
                ],
            ),
            RobotPlanStep(
                stepIndex=2,
                mode="sequential",
                labelZh="音箱同步伴学提示",
                durationMs=900,
                ops=[op("speaker", "speak", "播报伴学提示", value=bubble)],
            ),
        ],
    )


async def evaluate_speech_attempt(req: SpeechAttemptRequest) -> SpeechAttemptResponse:
    cached = db.get_speech_attempt_by_nonce(req.attemptNonce)
    if cached is not None:
        return SpeechAttemptResponse(**cached)

    started = time.perf_counter()
    kb = kb_service.load_kb()
    chunk = next((c for c in kb.get("chunks", []) if c["id"] == req.chunkId), None)
    if chunk is None:
        raise KeyError(f"Unknown chunkId: {req.chunkId}")

    audio_bytes = speech_evaluator.decode_audio_base64(req.audioBase64)
    evaluator = speech_evaluator.get_speech_evaluator()
    eval_res = await evaluator.evaluate(req, chunk, audio_bytes)

    await robot_gateway.get_robot_gateway().dispatch_plan(eval_res.robot_plan)

    kp_ids = kb_service.get_kp_ids()
    mem = db.get_or_init_student_memory(
        req.studentId, kb_service.get_shared_concepts(), kp_ids
    )
    kp_mastery = mem["kpMastery"]
    indiv = mem["individualNotes"]
    entry = kp_mastery.setdefault(
        "kp_chunks_invite",
        {"mastery": 0.0, "status": "unseen", "attempts": 0, "missCount": 0},
    )

    target_word = eval_res.target_word or ""
    wp_anchor = f"{req.chunkId}:{target_word}" if target_word else req.chunkId
    weak_points: list[dict[str, Any]] = indiv.setdefault("weakPoints", [])

    if eval_res.audio_quality == "usable" and eval_res.score is not None:
        entry["attempts"] = int(entry.get("attempts", 0)) + 1
        old_m = float(entry.get("mastery", 0.0))

        if eval_res.decision == "practice_target" and target_word:
            entry["missCount"] = int(entry.get("missCount", 0)) + 1
            entry["mastery"] = round(max(old_m, 0.25), 2)
            existing = next((w for w in weak_points if w.get("anchor") == wp_anchor), None)
            reason = f"第 {req.round} 遍跟读检测到漏读目标词「{target_word}」（总分 {int(eval_res.score.total)}）"
            if existing:
                existing["missCount"] = int(existing.get("missCount", 0)) + 1
                existing["reason"] = reason
                existing["status"] = "needs_work"
            else:
                weak_points.insert(
                    0,
                    {
                        "id": f"wp_{int(time.time() * 1000)}",
                        "label": f"词块漏读 · {target_word}",
                        "anchor": wp_anchor,
                        "sectionId": "chunks",
                        "reason": reason,
                        "missCount": 1,
                        "status": "needs_work",
                        "updatedAtIso": mem["updatedAt"],
                    },
                )
            indiv["lastUpdateSummary"] = f"跟读评测发现漏读「{target_word}」，已触发 0.75x 局部带练"
        elif eval_res.decision == "verify_independent":
            entry["mastery"] = round(max(old_m, 0.58), 2)
            for wp in weak_points:
                if wp.get("anchor") == wp_anchor:
                    wp["status"] = "improving"
                    wp["reason"] = f"第 {req.round} 遍带提示补读成功（{int(eval_res.score.total)} 分），待独立验证"
            indiv["lastUpdateSummary"] = (
                f"第 {req.round} 遍带提示补读成功（{int(eval_res.score.total)} 分），进入撤提示独立验证"
            )
        elif eval_res.decision == "completed_independent" and eval_res.update_mastery:
            entry["mastery"] = round(min(1.0, max(0.85, old_m + 0.35)), 2)
            for wp in weak_points:
                if wp.get("anchor") == wp_anchor:
                    wp["status"] = "mastered"
                    wp["reason"] = f"独立跟读验证通过（{int(eval_res.score.total)} 分），无漏词"
            wins: list[str] = indiv.setdefault("independentWins", [])
            win_label = f"独立跟读 · {chunk['chunkEn']}"
            if win_label not in wins:
                wins.insert(0, win_label)
                del wins[10:]
            indiv["lastUpdateSummary"] = (
                f"独立跟读通过：{chunk['chunkEn']}（{int(eval_res.score.total)} 分，目标词完整）"
            )

        entry["status"] = _status_from_mastery(
            entry["mastery"], entry["attempts"], entry["missCount"]
        )
        db.save_student_memory(req.studentId, mem["sharedContext"], indiv, kp_mastery)

    eval_ms = round((time.perf_counter() - started) * 1000.0, 2)
    db.record_latency(
        req.sessionId,
        "speech_eval",
        eval_ms,
        eval_res.source,
        student_id=req.studentId,
    )

    attempt_id = f"att_{int(time.time() * 1000)}_{uuid.uuid4().hex[:6]}"
    score_delta = (
        round(eval_res.score.total - req.previousTotalScore, 1)
        if eval_res.score is not None and req.previousTotalScore is not None
        else None
    )

    response = SpeechAttemptResponse(
        attemptId=attempt_id,
        taskId=req.taskId,
        chunkId=req.chunkId,
        round=req.round,
        source=eval_res.source,  # type: ignore[arg-type]
        modeLabel=eval_res.mode_label,
        audioQuality=eval_res.audio_quality,  # type: ignore[arg-type]
        unusableReasonZh=eval_res.unusable_reason_zh,
        score=eval_res.score,
        previousScore=req.previousTotalScore,
        scoreDelta=score_delta,
        evidence=eval_res.evidence,
        decision=eval_res.decision,  # type: ignore[arg-type]
        targetWord=eval_res.target_word,
        padHighlightWord=eval_res.pad_highlight_word,
        nextRecommendedRate=eval_res.next_recommended_rate,
        nextScaffoldActive=eval_res.next_scaffold_active,
        independentVerified=eval_res.independent_verified,
        robotFeedbackZh=eval_res.robot_feedback_zh,
        robotPlan=eval_res.robot_plan,
        updateMastery=eval_res.update_mastery,
        evalLatencyMs=eval_ms,
        knowledgeProgress=build_knowledge_progress(kp_mastery),
    )

    db.save_speech_attempt(
        attempt_id=attempt_id,
        attempt_nonce=req.attemptNonce,
        student_id=req.studentId,
        session_id=req.sessionId,
        task_id=req.taskId,
        chunk_id=req.chunkId,
        round_num=req.round,
        source=eval_res.source,
        audio_quality=eval_res.audio_quality,
        total_score=eval_res.score.total if eval_res.score else None,
        decision=eval_res.decision,
        update_mastery=eval_res.update_mastery,
        response_payload=response.model_dump(),
    )
    return response


def writing_memory(student_id: str):
    kb = kb_service.load_kb("unit-3")
    memory = db.get_or_init_student_memory(
        "unit-3:" + student_id, kb["sharedConcepts"], [k["id"] for k in kb["knowledgeGraph"]]
    )
    memory["sharedContext"].update(unitTitle=kb["title"], visitedSections=["writing"])
    return memory


async def plan_writing(req: NextStepRequest) -> NextStepResponse:
    import uuid
    from fastapi import HTTPException
    from .social import GESTURES, suggestion

    started = time.perf_counter()
    kb = kb_service.load_kb("unit-3")
    draft = req.writing
    if not draft or req.trigger not in ("initial", "jump_kp", "writing_review", "writing_confirm","writing_guide"):
        raise HTTPException(422, "写作任务缺少当前稿件或事件不匹配")
    from .workshop import CUES, check
    extended = draft.phase == "workshop"
    phase = draft.section if extended else ["read","story","draft"].index(draft.phase)
    guide = req.trigger == "writing_guide"
    if guide and phase != 0:
        raise HTTPException(422, "仅审题环节可请求带读")
    review = req.trigger == "writing_review"
    confirm = req.trigger == "writing_confirm"
    if confirm and (phase != 2 or not draft.sentence.strip() or not draft.stance or
                    not draft.story.strip() or not draft.effect.strip() or draft.marks != {1,3,7,9}):
        raise HTTPException(422, "请先完成审题、素材和中心句")
    role_issues = []
    llm_ms, source = 0.0, "smart_mock"
    if extended:
        if review and phase == 12:
            raise HTTPException(422, "请返回修订稿再检查")
        if review and phase == 9:
            from .workshop import review_roles, paragraph_rows
            analysis = None
            if req.writingAi:
                from .writing_dialogue import classify_roles
                analysis, llm_ms = await classify_roles(paragraph_rows(draft.previous), req.llmOverride)
                source = "llm"
            problem, role_issues = review_roles(draft.text, draft.previous, analysis)
        else:
            problem = check(phase,draft.text,draft.previous,draft.guidedEffect) if review else None
        cue = problem or CUES[phase + int(review)]
    else:
        cue = suggestion(draft) if review else ("outline" if confirm else CUES[phase])
    reading_evidence = {}
    reading_feedback = None
    if review and phase == 0 and draft.reading is not None:
        from .writing_dialogue import check_reading, check_reading_local
        if req.writingAi:
            reading_feedback, reading_evidence, llm_ms = await check_reading(kb["parts"], draft.reading, req.llmOverride)
            source = "llm"
        else:
            reading_feedback, reading_evidence = check_reading_local(kb["parts"], draft.reading)
            source = "smart_mock"
        cue = next((key for key, hint in reading_feedback.items() if hint), "story")
    if review and phase == 2 and req.writingAi and draft.stance and cue not in ("english","story","draft"):
        cue, llm_ms, source = await llm_service.writing_feedback(draft, cue, req.llmOverride)

    from .writing_dialogue import SUBMISSION_GOALS, assess_submission
    submission = None
    if review and req.writingAi and phase in SUBMISSION_GOALS:
        submission, llm_ms = await assess_submission(phase, draft, "".join(kb["parts"]), req.llmOverride)
        source = "llm"
        # Exact format constraints remain deterministic. Semantic checks allow paraphrases.
        required = problem if extended and problem in {
            "short_text", "revise_length", "more_detail", "repeat_example"
        } else None
        if submission["kind"] != "pass":
            cue = "review_" + submission["kind"]
        elif required:
            cue = required
            if phase == 11:
                submission.update(kind="task", quote="", bridge="", feedback=kb["lines"][cue],
                                  question="对照下方的段数和词数，先调整不符合要求的一项。")
            else:
                submission = None
        else:
            cue = CUES[phase+1]
        if extended:
            problem = None if cue == CUES[phase+1] else cue

    mem = writing_memory(req.studentId)
    notes = mem["individualNotes"]
    graph = kb["knowledgeGraph"]
    current = graph[min(phase,len(graph)-1)]["id"]
    entry = mem["kpMastery"][current]
    passed = (not problem) if extended else cue == ["story","draft","ready"][phase]
    next_phase = 3 if confirm else phase + int(review and passed and phase != 2)
    if guide:
        cue, next_phase = "story", 1
        notes["lastUpdateSummary"] = "悟空带读后进入素材整理"
        notes["lastWritingHint"] = None
        if entry["mastery"] < 0.75:
            entry.update(mastery=0.6,status="improving")
    target = graph[min(next_phase, len(graph)-1)]["id"]
    support = ""
    if review:
        entry["attempts"] += 1
        if passed:
            entry["mastery"] = 1.0
        else:
            entry["missCount"] += 1
            entry["mastery"] = 0.0
            if not extended and not submission and notes.get("lastWritingHint") == cue:
                # Re-read the same blank. A generic reading hint points to people
                # even when the learner is trying to correct the word limit.
                support = {"scope":"scope_help", "people":"clue_people",
                           "topic":"clue_topic", "length":"clue_length"}.get(
                               cue, draft.phase + "_help") if phase == 0 else draft.phase + "_help"
        entry["status"] = _status_from_mastery(entry["mastery"], entry["attempts"], entry["missCount"])
        notes["lastWritingHint"] = cue
        notes["lastUpdateSummary"] = graph[phase]["titleZh"] + ("已通过检查" if passed else "待修改")
    if confirm:
        notes["lastUpdateSummary"] = "学生确认中心句"
    if review or confirm or guide:
        db.save_student_memory(mem["studentId"], mem["sharedContext"], notes, mem["kpMastery"])
    speech = support or cue
    gesture = GESTURES.get(speech)
    action, label = {
        "greet": ("idle", "开课问候"), "ok_sign": ("idle", "独立段自检完成"),
        "smile": ("idle", "定稿微笑"),
    }.get(gesture, ("idle", "语音提示"))
    elapsed = round((time.perf_counter()-started)*1000, 2)
    step = NextStepResponse(
        stepId=uuid.uuid4().hex, widgetType="writing_card", targetKnowledgeIds=[target],
        rationaleZh=kb["lines"][speech],
        scaffoldLevel="high" if support else "faded" if next_phase >= 8 or passed or confirm else "standard",
        widgetProps=dict(phase=next_phase, cue=speech, roleIssues=role_issues,
            # A navigation event or a user override is not a correct answer.
            passCue=("finish" if cue=="finish" else "pass_"+cue) if review and passed else None,
            submission=submission, readingFeedback=reading_feedback, readingEvidence=reading_evidence,
            guidedMarks=[1,3,7,9] if guide or (reading_feedback and passed) else None,
            corrections=[i for i in (1,3,5,7,9) if (i in draft.marks) != (i != 5)] if phase==0 and review and not reading_feedback else [],
            parts=kb["parts"], lines=kb["lines"]),
        robotAction=RobotActionDirective(action=action, actionLabel=label,
            expression="happy" if passed or confirm else "thinking",
            deviceCue=speech, level="L2" if support else "L1", bubbleText=kb["lines"][speech]),
        knowledgeProgress=build_knowledge_progress(mem["kpMastery"], req.unitId),
        metrics=StepMetrics(decisionMs=elapsed, llmMs=llm_ms, source=source))
    if review or confirm or guide:
        db.record_step(step_id=step.stepId, session_id=req.sessionId, student_id=mem["studentId"],
            widget_type=step.widgetType, target_knowledge_ids=[current], rationale_zh=step.rationaleZh,
            trigger=req.trigger, decision_ms=elapsed, llm_ms=llm_ms)
    return step
