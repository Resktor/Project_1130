"""Unabridged bank questions and guided oral exchanges, with original answer keys."""

import re
import secrets

from .... import speaking_workshop
from .curriculum import TARGETS, Exercise, Grade, grade_destination, norm
from .materials import INTERESTS


def quiz(book, key):
    q = next(item for item in book["quizBank"] if item["id"] == key)
    clip = None
    if url := book["audioIndex"].get(q.get("audioText")):
        clip = {"url": url, "start": 0, "end": None}
    else:
        for lesson in book["lessons"]:
            for row in lesson["sentences"]:
                if row["id"] == q.get("relatedSentenceId"):
                    clip = {
                        "url": lesson["audioUrl"],
                        "start": row["startMs"],
                        "end": row["endMs"],
                    }
        if not clip:
            lesson = book["lessons"][0]
            clip = {
                "url": lesson["audioUrl"],
                "start": 0,
                "end": lesson["sentences"][-1]["endMs"],
            }
    return choice_task(
        key,
        q["knowledgeIds"][0],
        book["code"] + " · " + q["id"],
        q["promptEn"],
        q["promptZh"],
        q,
        clip,
    )


def choice_task(key, target, source, passage, question, q, clip=None):
    choices = [
        {k: r[k] for k in ("id", "label", "sublabel", "badge") if k in r}
        for r in q.get("options", [])
    ]
    response = {
        "stress_mark": "stress",
        "sequence_order": "sequence",
        "fill_blank": "text",
    }.get(q["type"], "select")
    answer = q["answerKey"]
    if response == "sequence":
        secrets.SystemRandom().shuffle(choices)
        if [r["id"] for r in choices] == answer:
            choices = choices[1:] + choices[:1]
    if response == "stress":
        choices = [{"id": word, "label": word} for word in q["words"]]
    example = ",".join(answer) if isinstance(answer, list) else answer
    instruction = {
        "select": "选择一个选项，再提交回答。",
        "sequence": "依次选择所有步骤，再点一次可以撤回。",
        "stress": f"选择 {len(answer)} 个重读词，顺序不限。",
        "text": "请填入空缺的英文单词。",
    }[response]
    if q.get("sectionId") == "opening_video":
        instruction = "原版视频暂未收录，可听教材对话作答。" + instruction
    return Exercise(
        item=key,
        target=target,
        source=source,
        passage=passage,
        question=question,
        response=response,
        choices=choices,
        instruction=instruction,
        example=example,
        hint=TARGETS[target].clue,
        audio=clip,
        facts={
            "kind": "quiz",
            "forbidden_tokens": q.get("forbiddenTokens", []),
            "explanation": q.get("explanationZh", ""),
            "select_count": len(answer) if isinstance(answer, list) else 1,
        },
    )


def route_rows(book):
    return [
        {
            "id": k,
            "name": book["nodes"][k],
            **{field: r[field] for field in ("meters", "seconds", "side", "stairs")},
        }
        for k, r in sorted(book["routes"].items(), key=lambda pair: pair[1]["meters"])
    ]


def exchange(book, card, scenario, options):
    key = card["key"]
    group = INTERESTS[options["interest"]][1]
    facts = {
        "kind": "exchange",
        "card": key,
        "scenario": scenario,
        "point": card["point"],
        "scene": "You are helping a new member of " + group + ".",
    }
    if key not in ("meet", "access", "priority", "recap"):
        facts["routes"] = route_rows(book)
    if card["point"]:
        facts["map"] = {"nodes": book["nodes"], "routes": book["routes"]}
        if key == "detour":
            facts["closed"] = "H" if scenario == "B" else "R"
    same_card = all(
        any(other == card for other in entries) for entries in book["cards"].values()
    )
    return Exercise(
        item=f"campus_{key}" if same_card else f"campus_{scenario}_{key}",
        target=card["target"],
        source=book["code"] + " · " + card["stage"],
        passage=card["line"],
        question=card["goal"],
        example=card["example"],
        instruction="先选对应路线，再用英文回答。"
        if card["point"]
        else "用英语回应新生或向导。",
        hint=TARGETS[card["target"]].clue,
        pointing=bool(card["point"]),
        facts=facts,
    )


def grade_task(item, answer, pointing):
    facts = item.facts
    if facts["kind"] == "quiz":
        actual = norm(answer)
        expected = norm(item.example)
        correct = actual == expected
        if item.response == "stress":
            correct = sorted(actual.split(",")) == sorted(expected.split(","))
        if correct:
            return Grade(True, "verified", facts["explanation"] or "选择符合教材。")
        return Grade(
            False, "detail", TARGETS[item.target].clue + " 再核对教材中的信息。"
        )
    key = facts["card"]
    state = {
        "scenarioId": facts["scenario"],
        "expressedFacts": [],
        "activePointing": pointing,
    }
    if item.pointing and pointing != facts["point"]:
        return Grade(False, "point", "先核对路线名称和通行条件，再选对应的路线。")
    if item.target == "units":
        seconds = key == "time" or (key == "impact" and facts["scenario"] == "B")
        if re.search(
            r"\b(?:10|ten)\s*(?:metres?|meters?|m)\b"
            if seconds
            else r"\b(?:40|forty)\s*(?:seconds?|secs?|s)\b",
            answer,
            re.IGNORECASE,
        ):
            return Grade(False, "wrong_unit", TARGETS[item.target].clue)
    if key == "meet":
        return grade_destination(answer)
    if (
        key == "access"
        and re.search(
            r"\b(?:would|could|can|do|are|will|is)\b.*\b(?:climb|manage|use|take|avoid|comfortable|okay|ok|able|fine|handle|need)\b.*\b(?:steps?|stairs?|staircase|elevator|lift)\b",
            answer,
            re.IGNORECASE,
        )
        and re.search(r"\b(?:you|your)\b", answer, re.IGNORECASE)
    ):
        return Grade(True, "access", "问到了对方是否方便走台阶或需要电梯。")
    if speaking_workshop.matches(state, key, answer):
        return Grade(True, "verified", speaking_workshop.praise(state, key))
    if key in {"access", "priority", "switch", "follow", "details", "verify"}:
        return Grade(
            None, "unresolved", "这句话的意思我还不确定，请换一种说法。这次不计入对错。"
        )
    return Grade(False, key, item.hint + " 再试一次。")


def textbook_task(track, book, step, options, snap):
    if track == "listening":
        return quiz(book, step)
    if track == "speaking":
        scenario = snap["scenario"]
        card = next(row for row in book["cards"][scenario] if row["key"] == step)
        return exchange(book, card, scenario, options)
    from .writing import assignment

    return assignment(book, step, snap.get("portfolio", {}))
