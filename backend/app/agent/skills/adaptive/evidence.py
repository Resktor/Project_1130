"""Which correct answers can establish mastery, independent of their grade."""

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
    if not grade.passed or not listening(item.target, item.item):
        return grade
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


def label(name, group, item, outcome, issue):
    if outcome in ("independent", "assisted", "revised") and listening(group, item):
        if issue == "text_only":
            return name + "（仅文字作答）"
        if issue != "audio_verified":
            return name + "（原音未核验）"
    return name
