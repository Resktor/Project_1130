from __future__ import annotations

import copy
import time
from typing import Any

from . import db, kb_service, llm_service
from .schemas import (
    KnowledgeProgressItem,
    NextStepRequest,
    NextStepResponse,
    QuizGradeRequest,
    QuizGradeResponse,
    RobotActionDirective,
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
    already_passed = req.questionId in passed_questions
    if is_correct and not already_passed:
        passed_questions.append(req.questionId)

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
) -> tuple[str, dict[str, Any]]:
    kp = kp_map[kp_id]
    quiz_ids = kp.get("relatedQuizIds", [])
    next_quiz_id = next((qid for qid in quiz_ids if qid not in passed_questions), None)
    if kp_id == "kp_time_place":
        return _build_listening_widget(kp, next_quiz_id or quiz_ids[0], scaffold_level)
    if kp_id == "kp_club_vocab":
        return _build_vocab_widget(kp, next_quiz_id or quiz_ids[0], limit=3)
    if kp_id == "kp_chunks_invite":
        return _build_shadowing_widget(
            kp,
            "chk-3",
            recommended_rate=0.75 if scaffold_level == "high" else 1.0,
        )
    if kp_id == "kp_content_stress":
        return _build_stress_quiz_widget(kp, next_quiz_id or quiz_ids[0])
    if kp_id == "kp_listening_detail":
        return _build_listening_widget(kp, next_quiz_id or quiz_ids[0], scaffold_level)
    return _build_roleplay_widget(kp, kp_mastery, scaffold_level)


def _build_listening_widget(kp: dict[str, Any], quiz_id: str, scaffold: str) -> tuple[str, dict[str, Any]]:
    kb = kb_service.load_kb()
    sentences = kb_service.find_sentences_by_ids(kp.get("relatedSentenceIds", []))
    quiz_raw = next((q for q in kb["quizBank"] if q["id"] == quiz_id), kb["quizBank"][0])
    lesson = kb["lessons"][0]
    return "listening_card", {
        "titleZh": f"{kp['titleZh']} · 原声精听诊断",
        "subtitleZh": kp["summaryZh"],
        "lessonId": lesson["id"],
        "audioUrl": lesson["audioUrl"],
        "sentences": sentences,
        "recommendedRate": 0.75 if scaffold == "high" else 1.0,
        "question": kb_service.strip_answer_key(quiz_raw),
    }


def _build_vocab_widget(kp: dict[str, Any], quiz_id: str | None, limit: int = 3) -> tuple[str, dict[str, Any]]:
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
    chunk_id: str,
    *,
    recommended_rate: float = 1.0,
    step_down_tip: str | None = None,
) -> tuple[str, dict[str, Any]]:
    kb = kb_service.load_kb()
    chunk = next((c for c in kb["chunks"] if c["id"] == chunk_id), kb["chunks"][0])
    return "shadowing_card", {
        "titleZh": f"{kp['titleZh']} · 500ms 影子跟读",
        "subtitleZh": "听示范原声 → 停顿 500ms → 大声跟读 3 遍",
        "chunk": chunk,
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

    # Update mastery for non-quiz completion triggers
    passed_questions: list[str] = indiv.get("passedQuestions", [])
    if req.trigger == "shadowing_complete" and req.lastOutcome and req.lastOutcome.score is not None:
        score = float(req.lastOutcome.score)
        entry = kp_mastery["kp_chunks_invite"]
        entry["attempts"] = int(entry.get("attempts", 0)) + 1
        old_m = float(entry.get("mastery", 0.0))
        if score >= 75:
            entry["mastery"] = round(min(1.0, max(0.8, old_m + 0.5)), 2)
            indiv["lastUpdateSummary"] = f"完成 500ms × 3 影子跟读训练（{int(score)}分）"
        else:
            entry["mastery"] = round(min(0.6, old_m + 0.15), 2)
            indiv["lastUpdateSummary"] = f"跟读尚需巩固（{int(score)}分）"
        entry["status"] = _status_from_mastery(entry["mastery"], entry["attempts"], entry["missCount"])
        db.save_student_memory(req.studentId, mem["sharedContext"], indiv, kp_mastery)
    elif req.trigger == "roleplay_complete":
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

    # Branch 2: Shadowing low score -> step-down shadowing card at 0.5x
    elif req.trigger == "shadowing_low_score":
        kp = kp_map["kp_chunks_invite"]
        widget_type, widget_props = _build_shadowing_widget(
            kp,
            "chk-1",
            recommended_rate=0.5,
            step_down_tip="先按 0.5x 慢速逐个点练黄色重读词，再拼回整句跟读 3 遍",
        )
        scaffold_level = "high"
        target_kps = ["kp_chunks_invite"]
        rationale_zh = "检测到词块跟读连续低分，Agent 自动下调语速脚手架至 0.5x 并激活重读词逐词拆分模式。"
        robot_action = RobotActionDirective(
            expression="encouraging",
            action="tilt_head",
            actionLabel="降速拆词陪练",
            bubbleText="跟读慢一点没关系！我帮你切到 0.5x 并亮出重读词，先单点黄色词试试。",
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
                    next_kp_id, kp_map, kp_mastery, scaffold_level, passed_questions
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
        metrics=StepMetrics(
            decisionMs=decision_ms,
            llmMs=llm_ms,
            source=source,  # type: ignore[arg-type]
        ),
        knowledgeProgress=build_knowledge_progress(kp_mastery),
    )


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
        from .writing_dialogue import check_reading
        if not req.writingAi:
            raise HTTPException(409, "请先启用模型陪写。")
        reading_feedback, reading_evidence, llm_ms = await check_reading(kb["parts"], draft.reading, req.llmOverride)
        source = "llm"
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
