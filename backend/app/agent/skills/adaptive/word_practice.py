"""Controlled transfer exercises for the club chapter. Never change original audio."""

from .curriculum import Exercise, contains
from .focus import AURAL, POINTS
from .materials import select

# The template index is the test identity. Changing the student's interest
# alone cannot create new proof of transfer.
CONTEXTS = {
    "campus": ("book club", "a reading list", "the library"),
    "sports": ("basketball team", "a training plan", "the gym"),
    "arts": ("photography club", "a photo exhibition", "the studio"),
    "technology": ("robotics club", "a robot demonstration", "the lab"),
}

# Only generate an English cloze if the pinned chapter actually contains the
# word or phrase. The Chinese prompt distinguishes the intended sense.
WORDS = {
    "past": (
        "prepared",
        "用括号中动词的恰当形式填空。",
        (
            "Yesterday, our {club} ______ (prepare) {project}.",
            "Mia ______ (prepare) the room for the {club} last Friday.",
            "We met at {place} last week and ______ (prepare) for the event.",
            "Last month, our teacher ______ (prepare) some notes for the {club}.",
        ),
    ),
    "confidence": (
        "confident",
        "用本章表示「自信的」的形容词填空。",
        (
            "After some practice, I felt ______ enough to lead the {club}.",
            "Mia was nervous at first, but she now sounds ______ when she speaks to the {club}.",
            "Our {club} gave Leo a chance to speak. He is more ______ now.",
        ),
    ),
    "gather": (
        "gather",
        "用本章表示「集合」的动词填空。",
        (
            "We will ______ at {place} before lunch.",
            "The coach asked us to ______ near the entrance.",
        ),
    ),
    "dialogue": (
        "dialogue",
        "用本章表示「对话」的名词填空。",
        (
            "We wrote a short ______ for two people to perform.",
            "Each pair will read a ______ aloud at {place}.",
        ),
    ),
    "exciting": (
        "exciting",
        "用本章表示「令人兴奋的」的形容词填空。",
        (
            "The final part of the event was so ______ that everyone cheered.",
            "What an ______ story! I cannot wait to hear the ending.",
        ),
    ),
}


def _word(book, key, interest, recent):
    answer, question, sentences = WORDS[key]
    rows = [s for lesson in book["lessons"] for s in lesson["sentences"]]
    if not any(contains(row["textEn"], answer) for row in rows):
        raise ValueError("term missing from pinned chapter")
    if key == "past" and not any(
        q["id"] == "voc-q2" and q["answerKey"] == answer for q in book["quizBank"]
    ):
        raise ValueError("past tense not verified")
    club, project, place = CONTEXTS[interest]
    choices = {
        f"transfer:{key}:{i}": line.format(club=club, project=project, place=place)
        for i, line in enumerate(sentences)
    }
    item, passage = select(choices, recent)
    hint = (
        "先找表示过去的时间。prepare 以不发音的 e 结尾，变成过去式时在末尾加 d。"
        if key == "past"
        else f"留意空格前后的词。要填的内容以 {answer[0].upper()} 开头，共 {len(answer.split())} 个词。"
    )
    return item, passage, question, answer, hint, []


def _schedule(key, interest, recent):
    club, _, _ = CONTEXTS[interest]
    choices = {}
    for i in range(4):
        room = 301 + i * 101
        hour = 2 + i
        meet = f"{hour}:15"
        start = f"{hour}:45"
        gate = ("east", "north", "west", "south")[i]
        floor = ("third", "fourth", "fifth", "sixth")[i]
        if key == "order":
            first, second = (meet, start) if i % 2 else (start, meet)
            activity = f"The {club} meets at {first}. A talk begins at {second}."
            question, answer, hint, other = (
                "哪项更早？填 club 或 talk。",
                "club" if first == meet else "talk",
                "按钟点排序，比较同一小时内的分钟数。",
                [],
            )
        elif key == "meeting":
            activity = f"The {club} starts at {start}. Let's meet at the {gate} gate at {meet}."
            question, answer, hint, other = (
                "写出大家碰面的时间，格式为小时和分钟。",
                meet,
                "找到 meet，区分集合和正式开始。",
                [],
            )
        else:
            activity = f"Meet at the {gate} gate. The {club} is in Room {room} on the {floor} floor."
            question, answer, hint, other = {
                "room": (
                    "写出本次社团活动的教室编号。",
                    str(room),
                    "找到 Room 后面的数字。",
                    [f"Room {room}"],
                ),
                "gate": (
                    "写出集合的大门方向，填一个英文单词。",
                    gate,
                    "找到 gate 前面的方位词。",
                    [],
                ),
                "floor": (
                    "教室在哪一层？填英文序数词。",
                    floor,
                    "找 floor 前的序数词。",
                    [],
                ),
            }[key]
        choices[f"transfer:{key}:{i}"] = activity, question, answer, hint, other
    item, row = select(choices, recent)
    return item, *row


def generate(book, plan, options, recent):
    key = plan.point
    if POINTS[key].group != plan.target or not any(
        row["id"] == plan.target for row in book["knowledgeGraph"]
    ):
        raise ValueError("unrelated objective")
    if key in AURAL:
        from .listening_practice import generate as listening

        return listening(book, plan, recent)
    if key in WORDS:
        row = _word(book, key, options["interest"], recent)
    else:
        row = _schedule(key, options["interest"], recent)
    item, passage, question, answer, hint, alternatives = row
    return Exercise(
        item=item,
        target=plan.target,
        source=book["code"] + " · 迁移练习（新情境）",
        passage=passage,
        question=question,
        instruction="只填写所需内容。",
        example=answer,
        hint=hint,
        facts={"gap_fill": True, "transfer": True, "alternatives": alternatives},
    )
