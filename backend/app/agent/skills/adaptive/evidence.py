"""Which correct answers can establish mastery, independent of their grade."""

import re

from fastapi import HTTPException

from . import focus
from .curriculum import Grade


def listening(group, item):
    return focus.identify(group, item) in focus.AURAL


def check_playback(task, item, played_task):
    if played_task is None:
        return
    if played_task != task:
        raise HTTPException(409, "播放记录属于另一道题，请重新同步。")
    if not item.get("audio") or not listening(item["target"], item["item"]):
        raise HTTPException(422, "本题没有需要核对的听辨原音。")


def record_playback(item, grade, played):
    if grade.passed is None or not listening(item.target, item.item):
        return grade
    if not grade.passed:
        # Keep the error type, so spelling/selection can still be practised.
        prefix = "audio_error:" if played else "text_only:"
        return Grade(False, prefix + grade.issue, grade.feedback)
    if played:
        return Grade(True, "audio_verified", grade.feedback)
    return Grade(
        True,
        "text_only",
        "文字作答正确。本题没有完整的原音播放记录，暂不计入听辨掌握。",
    )


def basis(group, item):
    # Legacy "verified" rows contain neither the transcript nor proof of
    # playback. Preserve their grades without endorsing a stronger inference.
    if listening(group, item):
        return "audio_verified"
    if group == "destination":
        return "current_destination"
    if group in ("start", "detour", "via"):
        return "direction"
    if focus.identify(group, item) == "recap":
        return "recap"
    return None


def eligible(group, item, issue):
    if group in focus.GROUPS and not focus.identify(group, item):
        return False
    required = basis(group, item)
    return not required or issue == required


def writing_id(item):
    """Earlier writing tasks put the interest in the ID, even for identical choices."""
    return re.sub(
        r"^((?:extra_)?writing_[a-z]+)_(?:art|books|sports|technology)_(\d+)$",
        r"\1_\2",
        item,
    )


def test_id(item):
    # Two lead-in lengths use the same final line and the same listening
    # question. The textbook sentence cloze is a different task.
    if item.startswith("transfer:subject:audio"):
        return "transfer:subject:audio"
    return writing_id(item)


def counts_as_review(group, item, outcome, issue):
    if outcome == "independent":
        return eligible(group, item, issue)
    if listening(group, item):
        return issue == "audio_verified" or issue.startswith("audio_error:")
    return True


def label(name, group, item, outcome, issue):
    if listening(group, item):
        if issue == "text_only" or issue.startswith("text_only:"):
            return name + "（仅文字作答）"
        if (
            outcome in ("independent", "assisted", "revised")
            and issue != "audio_verified"
        ):
            return name + "（原音未核验）"
    return name
