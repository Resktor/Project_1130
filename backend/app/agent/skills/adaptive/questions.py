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
    # Bind the mobility verb to its object, not to any noun in the question.
    if not _has(
        text,
        r"(?:use|take|avoid|manage|handle|climb|walk|go|carry|mind|prefer|need|want|like|with|using|taking|climbing) "
        r"(?:(?:your|that|this) (?:bag|suitcase) )?(?:(?:up|down|on|via) )?"
        r"(?:(?:a|an|the|these|those|some|any) )?(?:flight of )?"
        r"(?:stairs?|steps?|staircase|elevator|lift|step free|stair free|accessible)"
        r"|(?:steps|stairs|staircase) (?:be|a problem|an issue|a challenge|okay|ok|fine|possible|difficult|hard|bother|trouble|work|for)",
    ):
        return False
    return _has(
        text,
        r"(?:can|could|would|do|are|will|might) you (?:[a-z']+ ){0,4}"
        r"(?:climb|walk|carry|manage|use|take|avoid|handle|go|need|prefer|mind|like|want|comfortable|okay|ok|able|fine|happy)",
    ) or _has(
        text,
        r"(?:would|will|could|are|is) (?:[a-z']+ ){0,6}"
        r"(?:okay|ok|fine|comfortable|possible|easier|preferable|problem|issue|challenge|trouble|difficult|hard|work|suit)"
        r"|(?:do|would|will) (?:the )?(?:steps|stairs) (?:bother|trouble|work for) you",
    )


def _priority(text):
    speed = _has(
        text,
        r"fast(?:er|est)?|quick(?:er|est|ly)?|hurry|rush|late|time|speed|sooner|earlier|early",
    )
    distance = _has(
        text,
        r"distance|short(?:er|est)?|less walking|walk(?:ing)? less|fewer steps|closer",
    )
    if _has(text, r"what time is it|time of day|what's the time|tell me the time"):
        return False
    if (
        speed
        and distance
        and _has(
            text,
            r"arrive|get there|save time|matters?|important|priority|walk|walking|route|path|distance|less time",
        )
    ):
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
    destination = r"(?:the )?student cent(?:er|re)"
    return _has(
        text,
        rf"(?:where is|where's|where can i find|where to find|which way is) {destination}"
        rf"|(?:point me in the direction of|directions (?:for|to)|(?:which|what|the) (?:way|path|route) (?:leads |goes )?(?:to|towards?)) {destination}"
        # "How long will it take to get to X?" asks about time, not directions.
        rf"|(?:how (?!(?:long|far|many|much|fast|quickly)\b)(?:[a-z']+ ){{0,5}}|show me where to )"
        rf"(?:reach|find|(?:get|go|walk) (?:from (?:the )?(?:main gate|central plaza|here) )?(?:to|towards?)) {destination}",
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
        r"step free|stair free|accessible|(?:no|without(?: using| taking| climbing)?|avoid|skip|(?:can't|cannot|can not) (?:use|take|climb|manage|walk up|walk down)) (?:the |any )?(?:steps?|stairs?)",
    )
    route = r"(?:path|way|route|ramp|lift|elevator)"
    option = rf"(?:(?:a|an|any|the|another) )?(?:(?:best|shortest|fastest) )?(?:(?:step free|stair free|accessible|alternative|different|other) )?{route}"
    return avoids and _has(
        text,
        rf"(?:can|could|would) you (?:please )?(?:show|tell|suggest|recommend) (?:me )?{option}"
        rf"|is there {option}|(?:which|what) (?:[a-z]+ ){{0,2}}(?:path|way|route)"
        rf"|(?:can|could|should) i (?:use|take|follow) (?:{option}|market ramp|glass hall)"
        r"|how (?:can i|do i|could i|to) (?:go|get|walk) (?:there|to|around|past|through|without)"
        r"|(?:can|could) i (?:go|walk|get) (?:via|through|around|without|there|to)",
    )


def _details(text):
    # "How long does it take?" refers to the route by default. An explicit
    # activity overrides that reference and needs a travel predicate.
    activity = re.search(r"\btake(?: me| us)? to (.+)", text)
    if activity and not re.match(
        r"(?:walk|(?:go|get) (?:there|to|from|through|via|across|back|over)|reach|travel|arrive|make it)\b",
        activity[1],
    ):
        return False
    if _has(
        text,
        r"what time is it|(?:does|will) (?:it|the center) (?:open|close)|what's the time",
    ):
        return False
    # A landmark can be the venue of an unrelated event. Require it to
    # be a route endpoint, a waypoint or the object of the measurement.
    landmark = r"(?:the )?(?:student cent(?:er|re)|glass hall|market ramp)"
    if not _has(
        text,
        r"walk(?:ing)?|route|path|journey|trip|travel|get there|from here"
        rf"|(?:to|from|via|through|along|reach) {landmark}"
        rf"|how (?:far(?: away)?|long|many (?:minutes|seconds|metres|meters)) is {landmark}"
        r"|(?:is|will|would|does|should|can) it(?: take| be|$)|^(?:how (?:far|long)|how many (?:minutes|seconds|metres|meters))$"
        r"|(?:the|what) distance",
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
    text = re.sub(r"\bhow (long|far)'s\b", r"how \1 is", text)
    matches, praise, reminder = CHECKS[key]
    asking = "?" in answer or _has(
        text,
        r"how|where|which|what|what's|where's|is|are|do|does|can|could|would|will|might|tell me",
    )
    if _has(text, r"maybe|perhaps|unsure|not sure|wonder if"):
        asking = False
    conflicts = {
        "access": r"(?:take|shoot) (?:a |the )?(?:photo|picture|video)",
        "priority": r"which (?:train|bus|car|plane|flight)",
        "switch": r"from (?:the )?student cent(?:er|re) to (?:the )?(?:(?:main )?gate|central plaza)",
        "follow": r"(?:(?:cannot|can't|won't|must not|can not|do not|don't) (?:want to |need to )?(?:use|take|walk on)|(?:need to|must|want to) avoid) (?:a |the |an )?(?:step free|stair free|accessible)",
        "details": r"take (?:me |us )?to (?:finish|do|complete) (?:the |my |our )?(?:homework|assignment|project)|how long (?:is|does|will) (?:the |my |your )?(?:english )?(?:class|lesson|movie|meeting|break)",
    }
    if asking and _has(text, conflicts[key]):
        return Grade(False, "intent", reminder)
    if key == "follow" and _has(
        text,
        r"(?:not|never|cannot|[a-z]+n't) (?!(?:use|take|climb|manage|walk up|walk down) (?:the |any )?(?:stairs|steps))",
    ):
        asking = False
    if key != "follow" and _has(text, r"not|never|cannot|[a-z]+n't"):
        asking = False
    if key == "switch" and _has(text, r"from (?:the )?student cent(?:er|re)"):
        asking = False
    if asking and matches(text):
        return Grade(True, "request_checked", praise)
    return Grade(
        None, "unresolved", "我还不能确认这句话的意思。" + reminder + "这次不计入对错。"
    )
