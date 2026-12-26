"""Adapt the original twelve writing tasks to the shared classroom loop."""

import re

from .... import workshop, writing_dialogue
from ....schemas import ReadingAnswers
from .curriculum import TARGETS, Exercise, Grade

PARAGRAPH = (
    "Social media can also make friends feel lonely. "
    "For example, my classmates often check their phones during lunch instead of talking to one another. "
    "This means that even close friends can miss important changes in each other's lives."
)
SAMPLE = {
    "start": "social media\ncollege students\nsocial life\n100-150 words",
    "story": "We invited our classmates to lunch in the group chat.\nOur new friends found it easier to talk to us.",
    "draft": "both\nI think social media can help college students make friends but can also interrupt real conversations.",
    "outline": "Many college students use social media to plan events and share their daily experiences.",
    "model": "3",
    "point": "Group chats make it easier for new students to meet friends.",
    "example": "For example, our class invited everyone to a weekend basketball game through a group chat.",
    "explain": "The invitation helped shy classmates start a conversation because they could talk about their favorite sport.",
    "solo": PARAGRAPH,
    "ending": "Overall, students should use group chats to arrange meetings and put their phones away when they are together.",
}
FIELDS = {
    "start": ["主题", "对象", "讨论范围", "篇幅要求"],
    "story": ["发生了什么？", "交流有何变化？"],
    "draft": ["立场", "英文中心句"],
}
NOTES = {
    "start": "根据英语原题填写四项，可以使用中文或英文。",
    "story": "填写两项，可以用中文或英文，也可以编一个故事。",
    "draft": "选择立场，再写一句完整的英语中心句。",
    "model": "选择解释原因的一句。",
    "identify": "为每一句选一个标签。标签可以重复。",
    "revise": "写四段英语，共 100–150 词，段间空一行。只检查字数和段数。",
}
CONTEXT = {
    "outline": ("draft",),
    "point": ("draft",),
    "example": ("point",),
    "explain": ("point", "example"),
    "solo": ("point", "example", "explain"),
    "ending": ("draft",),
}


def paragraph(portfolio, *parts):
    """Only the thesis field prefixes its text with a structured stance."""
    lines = []
    for key in parts:
        text = portfolio.get(key, "").splitlines()
        if (
            key == "draft"
            and len(text) > 1
            and text[0].strip() in {"positive", "negative", "both"}
        ):
            text = text[1:]
        lines.extend(line.strip() for line in text if line.strip())
    return " ".join(lines)


def compose(draft):
    return "\n\n".join(
        [
            paragraph(draft, "outline", "draft"),
            paragraph(draft, "point", "example", "explain"),
            paragraph(draft, "solo"),
            paragraph(draft, "ending"),
        ]
    ).strip()


def preview(step, portfolio):
    if step == "revise":
        # Keep unfinished text out of subsequent grading and model examples.
        draft = {k.removeprefix("unfinished_"): v for k, v in portfolio.items()}
        return compose(draft)
    if step in CONTEXT:
        return paragraph(portfolio, *CONTEXT[step])
    return None


def assignment(book, step, portfolio):
    row = next(r for r in book["steps"] if r["id"] == step)
    target = row["target"]
    original = "".join(book["parts"])
    facts = {
        "kind": "writing",
        "step": step,
        "original": original,
        "parts": book["parts"],
    }
    facts["corrections"] = {
        key: book["lines"][key]
        for key in (
            "vague",
            "relation",
            "short_text",
            "advice",
            "repeat_example",
            "revise_length",
            "detail_again",
            "off_topic",
            "reason",
            "more_detail",
            "tag_again",
            "background_fact",
            "retry_model",
            "same",
            "conflict",
        )
        if key in book["lines"]
    }
    passage = original
    response = "text"
    fields = FIELDS.get(step, [])
    choices = []
    example = SAMPLE.get(step, "")
    if step in FIELDS:
        response = "fields"
        if step == "draft":
            choices = [
                {"id": "positive", "label": "积极影响"},
                {"id": "negative", "label": "消极影响"},
                {"id": "both", "label": "两面都有"},
            ]
    if step == "start":
        facts.pop("original")
    if step == "model":
        choices = [
            {"id": str(i), "label": s} for i, s in enumerate(book["modelParagraph"], 1)
        ]
        response = "select"
    if step == "identify":
        response = "roles"
        original_solo = portfolio.get("solo") or PARAGRAPH
        fields = workshop.paragraph_rows([original_solo])
        facts["paragraph"] = original_solo
        choices = [{"id": k, "label": v} for k, v in workshop.ROLE_NAMES.items()]
        example = "P,Ev,Ex"
        if original_solo != PARAGRAPH:
            # A student's paragraph may admit more than one analysis.
            example = "先找观点，再标出讲具体事件的例句和解释原因的句子。"
    if step == "revise":
        response = "essay"
        example = compose(SAMPLE)
    if (draft := preview(step, portfolio)) is not None:
        facts["draft"] = draft
    if step == "explain":
        facts["previous"] = [portfolio.get(k, "") for k in ("point", "example")]
    instruction = NOTES.get(step, "请用完整的英文句子作答。按表达要求做本地检查。")
    if step == "identify" and "unfinished_solo" in portfolio:
        instruction = "本题用示范段落练习标注。你的原文会保留到全文修订。" + instruction
    if step == "revise" and any(k.startswith("unfinished_") for k in portfolio):
        instruction = "草稿中保留了前面未达标的句子，请一并修改。" + instruction
    return Exercise(
        item="writing_" + step,
        target=target,
        source=book["code"] + " · " + row["title"],
        response=response,
        choices=choices,
        fields=fields,
        question=row["question"],
        passage=passage,
        instruction=instruction,
        example=example,
        hint=TARGETS[target].clue,
        facts=facts,
    )


def _revision_feedback(answer):
    counts = workshop.essay_format(answer)
    words, paragraphs = counts["words"], counts["paragraphs"]
    notes = [f"目前有 {words} 词、{paragraphs} 段。"]
    if words < 100:
        notes.append(f"至少再写 {100 - words} 词，可以补充例子或原因。")
    elif words > 150:
        notes.append(f"至少删减 {words - 150} 词，可以先找重复的内容。")
    if paragraphs != 4:
        notes.append("请整理成四段，段间空一行。")
    return "".join(notes)


def _repetition(step, answer):
    # Check observable repetition only. Final revision has a separate format rubric.
    if step not in {"point", "example", "explain", "solo"}:
        return None
    tokens = re.findall(r"[a-z]+", answer.lower())
    if len(tokens) >= 4 and len(set(tokens)) == 1:
        return "同一个词重复了多次。请写成一句完整的话，说清谁做了什么。"
    if step == "solo":
        rows = workshop.paragraph_rows([answer])
        distinct = {tuple(re.findall(r"[a-z0-9]+", row.lower())) for row in rows}
        distinct.discard(())
        if len(rows) >= 3 and len(distinct) < 3:
            return "有重复或空白的句子。先写观点，再用不同的句子举例、解释原因。"
    return None


def grade_writing(item, answer):
    facts = item.facts
    step = facts["step"]
    issue = None
    feedback = "符合本步的表达要求。仅检查可核对的语言特征。"
    if step == "start":
        fields = answer.splitlines()
        if len(fields) != 4 or not all(x.strip() for x in fields):
            return Grade(False, "fields", "请先完成四项审题。")
        result, _ = writing_dialogue.check_reading_local(
            facts["parts"],
            ReadingAnswers(
                **dict(zip(("topic", "people", "scope", "length"), fields, strict=True))
            ),
        )
        for name, note in result.items():
            if note:
                return Grade(False, name, note)
        feedback = "主题、对象、讨论范围和篇幅都找到了。"
    elif step == "story":
        event, _, effect = answer.partition("\n")
        issue = workshop.guidance(1, event, "", [], False) or workshop.guidance(
            1, effect, event, [], False
        )
    elif step == "draft":
        stance, _, sentence = answer.partition("\n")
        if stance not in {"positive", "negative", "both"} or not re.search(
            r"\b(?:college|university|undergraduates?)\b", sentence, re.IGNORECASE
        ):
            return Grade(False, "student", "把大学生这个讨论对象写进去。")
        issue = workshop.check(2, sentence, [])
        if not workshop.SOCIAL.search(sentence):
            issue = "relation"
    elif step == "identify":
        issue, problems = workshop.review_roles(
            answer, [facts["paragraph"]], rows=item.fields
        )
        if problems:
            return Grade(False, issue, problems[0]["why"])
    else:
        if note := _repetition(step, answer):
            return Grade(False, "repetition", note)
        index = workshop.CUES.index(step)
        issue = workshop.check(index, answer, facts.get("previous", []))
        if step == "revise":
            if issue:
                return Grade(False, issue, _revision_feedback(answer))
            feedback = (
                "全文符合四段、100–150 词的格式要求。内容和论证还需要自己复读核对。"
            )
        elif step == "model":
            feedback = "第三句解释了午餐邀请怎样帮助新同学开始交流。"
    if issue:
        return Grade(
            False,
            issue,
            facts.get("corrections", {}).get(issue) or TARGETS[item.target].clue,
        )
    return Grade(True, "format_checked", feedback)


def record_work(snapshot, text, grade):
    step = snapshot["required_id"]
    if step == "revise":
        # Preserve the student's own text even when the format rubric fails.
        snapshot.setdefault("portfolio", {})[step] = text
        snapshot["exercise"]["facts"]["draft"] = text
        snapshot["essay_is_draft"] = not grade.passed
    elif step in {
        "draft",
        "outline",
        "point",
        "example",
        "explain",
        "solo",
        "ending",
    }:
        if grade.passed:
            snapshot.setdefault("portfolio", {})[step] = text
        elif snapshot["attempts"] == 1:
            snapshot.setdefault("portfolio", {})["unfinished_" + step] = text
