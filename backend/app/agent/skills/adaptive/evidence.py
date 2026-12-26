"""Which correct answers can establish mastery, independent of their grade."""

import re

from fastapi import HTTPException

from . import focus
from .curriculum import Grade


def listening(group, item):
    return focus.identify(group, item) in focus.AURAL


def playback_kind(track, group, item):
    if track != "listening":
        return None
    if listening(group, item):
        return "listening_check"
    if focus.identify(group, item) == "past":
        return "answer_audio"
    return None


def check_playback(task, item, played_task, track):
    if played_task is None:
        return
    if played_task != task:
        raise HTTPException(409, "播放记录属于另一道题，请重新同步。")
    if not item.get("audio") or not playback_kind(track, item["target"], item["item"]):
        raise HTTPException(422, "本题没有需要核对的听辨原音。")


def record_playback(item, grade, played, track):
    if track != "listening":
        return grade
    if grade.passed and focus.identify(item.target, item.item) == "past":
        return Grade(True, "audio_clue" if played else "form_checked", grade.feedback)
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


def basis(group, item, track=None):
    if track not in (None, "speaking", "listening"):
        return None
    point = focus.identify(group, item, track)
    if point in ("access", "priority", "follow") or group in ("ask_route", "details"):
        return "request_checked"
    if group == "comparison" or (group == "units" and item.startswith("campus_")):
        return "comparison_checked"
    if point == "past":
        return "form_checked"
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


def eligible(group, item, issue, track=None, last_error=None):
    # A detour names the alternative. Its delta alone cannot establish
    # which route the learner believes to be longer.
    if (
        track == "speaking"
        and group == "units"
        and last_error == "direction"
        and (issue != "comparison_checked" or item.endswith("_impact"))
    ):
        return False
    if focus.grouped(group, track) and not focus.identify(group, item, track):
        return False
    required = basis(group, item, track)
    return not required or issue == required


def writing_id(item):
    """Earlier writing tasks put the interest in the ID, even for identical choices."""
    return re.sub(
        r"^((?:extra_)?writing_[a-z]+)_(?:art|books|sports|technology)_(\d+)$",
        r"\1_\2",
        item,
    )


def test_id(item, track=None):
    if track not in (None, "listening", "writing"):
        return item
    # Two lead-in lengths use the same final line and the same listening
    # question. The textbook sentence cloze is a different task.
    if item.startswith("transfer:subject:audio"):
        return "transfer:subject:audio"
    return writing_id(item)


def counts_as_review(group, item, outcome, issue, track=None, last_error=None):
    if outcome == "independent":
        return eligible(group, item, issue, track, last_error)
    if track in (None, "listening") and listening(group, item):
        return issue == "audio_verified" or issue.startswith("audio_error:")
    return True


def label(name, group, item, outcome, issue, track=None):
    if track in (None, "listening") and listening(group, item):
        if issue == "text_only" or issue.startswith("text_only:"):
            return name + "（仅文字作答）"
        if (
            outcome in ("independent", "assisted", "revised")
            and issue != "audio_verified"
        ):
            return name + "（原音未核验）"
    return name


def form_attempt(snap, item, changing):
    """Restore a sentence's retry metadata without retaining the student's text."""
    saved = snap.setdefault("form_attempts", {})
    if changing:
        saved[snap["exercise"]["item"]] = {
            k: snap[k]
            for k in (
                "task",
                "attempts",
                "assisted",
                "help_count",
                "last_issue",
                "retry_prior",
            )
            if k in snap
        }
    previous = saved.pop(item, {})
    # A completed exercise may already have displayed the solution.
    if any(
        r["item"] == item and not r.get("excluded") and r["outcome"] != "skipped"
        for r in snap["rounds"]
    ):
        previous["assisted"] = True
    return previous
