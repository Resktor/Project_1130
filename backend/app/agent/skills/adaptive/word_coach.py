"""Small, verifiable explanations drawn from the pinned club lesson."""

import re

from . import focus
from .curriculum import Grade, contains, norm

PAST_HINT = "题目要求过去式。先找表示过去的线索，再看动词末尾的 e 要怎样处理。"
PAST_EXAMPLE = "对照 move → moved。动词末尾已有不发音的 e，变过去式时只加 d。试着把这个规律用到 prepare 上。"
PAST_REASON = (
    "prepare 的意思是「准备」，是动词原形。这里说的是已经做过的准备，题目要求一般过去时，"
    "所以用过去式 prepared。prepare 末尾已有不发音的 e，只加 d。"
    "对比 I prepare every day 和 I prepared yesterday。"
)

# Concrete hints are only delivered on help. Declining an offer never opens one.
HINTS = {
    "story": "听 Liam 回答 Emma 的那一句。story about 后面说的是故事主题。",
    "equipment": "注意 besides 后面已经提过的物品，再听 bring 后补充的那一件。",
    "confidence": "要找的词描述人的感受。想一想，原本害羞的同学现在能有把握地开口了。",
    "past": PAST_HINT,
    "order": "先标出数学课结束、碰面和活动开始三个事件，再按时间排先后。",
    "room": "注意 in Room 后面的教室编号，再核对楼层。不要把教室编号和时间混在一起。",
    "meeting": "meet 对应两人的约定，start 对应社团开课。再听这两处各自的时间。",
    "subject": "回听对话最后一句，找 after 和 class 中间的学科名称。",
}


def hint_for(group, item, fallback):
    return HINTS.get(focus.identify(group, item), fallback)


def correction(item, answer):
    """Describe the observed form. Never infer a stable weakness from one miss."""
    point = focus.identify(item.target, item.item)
    value = norm(answer)
    if point == "past" and norm(item.example) == "prepared":
        if value in {"prepare", "prepares"}:
            kind = "动词原形" if value == "prepare" else "一般现在时的第三人称单数"
            return Grade(
                False,
                "past_tense",
                f"你用的是{kind}。这里讲的是过去做的事，请换成一般过去时。",
            )
        if value == "preparing":
            return Grade(
                False,
                "past_progressive",
                "你写的是 -ing 形式。这里没有 was 或 were，试试用一个动词表示已完成的过去动作。",
            )
        if value in {"prepareed", "prepaired", "prepard", "prepered", "preparred"}:
            return Grade(
                False,
                "past_spelling",
                "再检查过去式的拼写。保留原来动词的字母，留意词尾已经有一个 e。",
            )
        return Grade(
            False,
            "past_form",
            "想想「准备」这个动作。这里要写一个动词，说明过去发生了什么。",
        )
    if point == "confidence":
        option = next(
            (row["label"] for row in item.choices if norm(row["id"]) == value), ""
        )
        if option in ("prepare", "gather"):
            return Grade(
                False,
                "word_class",
                "你选的是表示动作的动词。题目问的是人的感受，找一个形容词。",
            )
        if option == "headphones":
            return Grade(
                False,
                "word_class",
                "你选的是物品名称。这里要找一个能描述人内心感受的词。",
            )
        if value.endswith("ly"):
            return Grade(
                False,
                "word_class",
                "你写的形式常用来修饰动作。这里要用形容词描述人的感受。",
            )
        return Grade(
            False,
            "word_meaning",
            "想想 feeling sure about yourself 描述的感受。找一个能描述人的形容词。",
        )
    if point in {"equipment", "headphones"} and value == "headphone":
        return Grade(False, "plural", "耳机通常成对使用。检查这个名词的复数词尾。")
    if point and item.facts.get("transfer"):
        return Grade(
            False,
            "transfer_detail",
            "核对这道变式给出的条件。"
            + {
                "meeting": "题目问的是见面的时间，别和开始时间混淆。",
                "order": "先把两项活动的时间从早到晚排列。",
                "room": "区分楼层和房间编号。",
            }.get(point, "再看题目需要的词义和形式。"),
        )
    if point in HINTS:
        return Grade(False, "detail", HINTS[point])
    return None


def gives_clue(item, question, reply):
    """Check the content actually shown, including examples and distractors."""
    if item["response"] == "stress":
        # Function words in an unrelated example cannot explain stress.
        # A named content word or a quote covering the tested phrase can.
        words = item["example"].split(",")
        return any(
            contains(question, word) and contains(reply, word) for word in words
        ) or all(contains(reply, word) for word in words)
    if item["choices"]:
        # Compare the words, never the letter or index of an option.
        terms = [row["label"] for row in item["choices"]]
    else:
        terms = [item["example"], *item["facts"].get("alternatives", [])]
    if focus.identify(item["target"], item["item"]) == "past":
        terms.append("prepare")
    return any(term and contains(reply, term) for term in terms)


def explanation(book, item, question):
    """Match words to entries in this revision only. No student text is stored."""
    tokens = set(re.findall(r"[a-z]+", question.casefold()))
    vocabulary = {
        entry["word"].casefold(): entry for entry in book.get("vocabulary", [])
    }
    verb = focus.identify(item["target"], item["item"]) == "past"
    verb_question = tokens.intersection(
        {"prepare", "prepareed", "prepares", "preparing"}
    )
    asks_rule = re.search(
        r"时态|过去式?|动词|词尾|加.*d|怎么变|\b(?:tense|past)\b",
        question,
        re.IGNORECASE,
    )
    named = tokens.intersection(vocabulary)
    if named == {"gather"} and re.search(r"过去式|\bpast\b", question, re.IGNORECASE):
        return "gather 表示「集合」。它的过去式是 gathered，在词尾加 ed。"
    if "prepare" in vocabulary and (
        "prepared" in tokens
        or (
            verb
            and (
                (asks_rule and not (named - {"prepare"}))
                or (
                    verb_question
                    and re.search(
                        r"为什么|为啥|不能|区别|\bwhy\b", question, re.IGNORECASE
                    )
                )
            )
        )
    ):
        prefix = "在这道题里，" if verb else "以本课中老师准备故事的句子为例，"
        return prefix + PAST_REASON
    matches = [entry for key, entry in vocabulary.items() if key in tokens]
    if not matches:
        return None
    return " ".join(
        f"{entry['word']}（{entry['partOfSpeech']}）表示「{entry['meaningZh']}」。{entry['exampleEn']} {entry['exampleZh']}"
        for entry in matches[:2]
    )
