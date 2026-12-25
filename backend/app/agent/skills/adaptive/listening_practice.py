"""Listening transfer uses only existing audio in the selected chapter."""

from .curriculum import Exercise, contains
from .materials import select

# The original subject occurs just once. Vary the amount of dialogue and
# remove the original sentence stem. Do not manufacture a second recording.
ITEMS = "Remember to bring your notebook, tablet, and headphones."
TOPIC = (
    "space travel",
    "Write the story topic in two words.",
    "听录音，用两个英文单词写出故事的主题。",
    "留意 story about 后面紧接的两个单词。",
    (
        "Our teacher prepared a fun story about space travel.",
        "A story about space travel sounds really exciting!",
    ),
)
EQUIPMENT = (
    "headphones",
    "Which item is mentioned last?",
    "写出录音中最后提到的一件物品，用英文复数形式。",
    "注意 bring 后的物品名，听清最后的复数词尾。",
    (ITEMS, "Please remember to bring your headphones to the reading club."),
)
PROMPTS = {
    "subject": (
        "math",
        "Which class ends before the students meet?",
        "听完对话，只写下 Liam 最后提到的学科英文名。",
        "听 Liam 说的最后一句，留意 class 前的词。",
        (("u1-l1-s9", "u1-l1-s10"), ("u1-l1-s8", "u1-l1-s10")),
    ),
    "story": TOPIC,
    "travel": TOPIC,
    "equipment": EQUIPMENT,
    "headphones": EQUIPMENT,
    "notebook": (
        "notebook",
        "What is the first item?",
        "听完录音，写出最先提到的物品的英文名称。",
        "留意 bring 后第一个物品名。",
        (ITEMS, ("u1-l1-s7", "u1-l1-s8")),
    ),
    "tablet": (
        "tablet",
        "What is the second item?",
        "听完录音，写出第二件物品的英文名称。",
        "按顺序数一数，留意第二个物品名。",
        (ITEMS, ("u1-l1-s7", "u1-l1-s8")),
    ),
}


def _clip(book, source, answer):
    if isinstance(source, str):
        url = book["audioIndex"].get(source)
        if url and contains(source, answer):
            return {"url": url, "start": 0, "end": None}
        return None
    first, last = source
    for lesson in book["lessons"]:
        segments = lesson["sentences"]
        ids = [s["id"] for s in segments]
        if first not in ids or last not in ids:
            continue
        span = segments[ids.index(first) : ids.index(last) + 1]
        if span and any(contains(s["textEn"], answer) for s in span):
            return {
                "url": lesson["audioUrl"],
                "start": span[0]["startMs"],
                "end": span[-1]["endMs"],
            }
    return None


def generate(book, plan, recent):
    answer, passage, question, hint, sources = PROMPTS[plan.point]
    candidates = {
        f"transfer:{plan.point}:audio{i}": clip
        for i, source in enumerate(sources)
        if (clip := _clip(book, source, answer))
    }
    item, audio = select(candidates, recent)
    return Exercise(
        item=item,
        target=plan.target,
        source=book["code"] + " · 原音复听",
        passage=passage,
        question=question,
        instruction="播放教材原音后，用英文作答。",
        example=answer,
        hint=hint,
        audio=audio,
        facts={"gap_fill": True, "transfer": True},
    )
