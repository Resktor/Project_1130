"""Local evidence for asking a question in the campus dialogue.

Check both the communicative purpose and the object being asked about.
An unmatched open response is a clarification request, never a guessed error.
"""

import re

from .curriculum import Grade, words


def _has(text, pattern):
    return bool(re.search(r"\b(?:" + pattern + r")\b", text))


def _access(text):
    if not _has(
        text, r"steps?|stairs?|staircase|step free|stair free|accessible|elevator|lift"
    ):
        return False
    if _has(text, r"how many|where (?:are|is)|count|find|locate|do you know"):
        return False
    return _has(
        text,
        r"(?:can|could|would|do|are|will|might) you (?:[a-z']+ ){0,4}"
        r"(?:climb|walk|carry|manage|use|take|avoid|handle|go|need|prefer|mind|like|want|comfortable|okay|ok|able|fine|happy)",
    ) or _has(
        text,
        r"(?:would|will|could|are|is) (?:[a-z']+ ){0,6}"
        r"(?:okay|ok|fine|comfortable|possible|easier|preferable|problem|trouble|difficult|hard|work|suit)"
        r"|(?:do|would|will) (?:the )?(?:steps|stairs) (?:bother|trouble|work for) you",
    )


def _priority(text):
    speed = _has(
        text,
        r"fast(?:er|est)?|quick(?:er|est)?|hurry|rush|late|time|speed|sooner|earlier|early",
    )
    distance = _has(
        text,
        r"distance|short(?:er|est)?|less walking|walk(?:ing)? less|fewer steps|closer",
    )
    if _has(text, r"what time is it|time of day|what's the time|tell me the time"):
        return False
    if speed and distance:
        return _has(
            text, r"or|prefer|rather|priority|important|matters?|choose|which|care|want"
        )
    if _has(
        text,
        r"(?:are you|you're) (?:in a (?:hurry|rush)|running late)|do you need to hurry",
    ):
        return True
    return (
        (speed or distance)
        and _has(
            text,
            r"do you (?:want|prefer|need|care)|would you (?:prefer|like|rather)|(?:matters?|important) (?:more )?to you",
        )
        and _has(
            text,
            r"path|route|walk|walking|arrive|get there|save time|distance|sooner|earlier",
        )
    )


def _directions(text):
    return _has(text, r"student cent(?:er|re)") and _has(
        text,
        r"where (?:is|can i find)|where's|how (?:[a-z']+ ){0,5}(?:get|go|reach|walk|find)"
        r"|how to get|directions (?:for|to)|(?:which|what|the) (?:way|path|route)|show me (?:how|where)",
    )


def _follow(text):
    if _has(
        text,
        r"(?:not|never|cannot|[a-z]+n't) (?:want to |need to )?(?:avoid|skip) (?:the )?(?:steps?|stairs?)"
        r"|(?:not|[a-z]+n't) (?:need|want|prefer) (?:a |the )?(?:step free|stair free|accessible)",
    ):
        return False
    avoids = _has(
        text,
        r"step free|stair free|accessible|(?:no|without|avoid|skip|can't use|cannot use|can't climb|can't manage) (?:the |any )?(?:steps?|stairs?)",
    )
    return avoids and _has(
        text,
        r"which (?:[a-z]+ ){0,2}(?:path|way|route)|is there|what (?:path|route|way)|how (?:can|do) i|can i (?:go|use|take)|could you (?:show|tell|suggest|recommend)",
    )


def _details(text):
    if _has(
        text,
        r"what time is it|(?:does|will) (?:it|the center) (?:open|close)|what's the time",
    ):
        return False
    return _has(
        text,
        r"how (?:far|long)(?:$| (?:is|will|would|does|do|to|from|until|away|a|of|should|can))"
        r"|how many (?:seconds?|minutes?|met(?:er|re)s?|kilomet(?:er|re)s?)|how much time"
        r"|(?:what(?:'s| is)|tell me) (?:[a-z]+ ){0,3}(?:distance|travel time|walking time|length)",
    )


CHECKS = {
    "access": (
        _access,
        "问到了对方是否方便走台阶或是否需要无台阶路线。",
        "可以问对方带着行李能不能走台阶。",
    ),
    "priority": (
        _priority,
        "你问到了选路时更看重什么。",
        "试着问对方想少走路，还是早点到。",
    ),
    "switch": (
        _directions,
        "你说清了目的地，并向向导问了路。",
        "现在你是新生，请问怎么到学生中心。",
    ),
    "follow": (
        _follow,
        "你说明了要避开台阶，也追问了路线。",
        "说清你要避开台阶，再问可以走哪条路。",
    ),
    "details": (_details, "你追问了这条路的用时或路程。", "问这条路走多久，或走多远。"),
}


def grade_request(key, answer):
    text = " ".join(words(answer))
    matches, praise, reminder = CHECKS[key]
    asking = "?" in answer or _has(
        text,
        r"how|where|which|what|what's|where's|is|are|do|does|can|could|would|will|might|tell me",
    )
    if asking and matches(text):
        return Grade(True, key, praise)
    return Grade(
        None, "unresolved", "我还不能确认这句话的意思。" + reminder + "这次不计入对错。"
    )
