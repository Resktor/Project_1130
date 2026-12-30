"""P0 playback projection of the installed textbook. No learner text or model audio."""
from dataclasses import dataclass
from app import social, speaking_workshop as campus, workshop
from app.agent.skills.adaptive import voice_bank

SUCCESS = {"independent", "assisted", "revised"}
PROMPTS = {"start", "next", "change"}
HEAD = {"nod", "tilt", "soft_nod", "listen_tilt", "shake"}
ARMS = {"arm_invite", "left_invite", "arm_praise", "arm_hello"}


@dataclass(frozen=True)
class Cue:
    face: str
    gestures: tuple = ()
    voice: str | None = None
    line: str | None = None
    recording: str | None = None
    writing: str | None = None
    event: str = ""

    def response(self, pose, transport):
        if not self.writing:
            return self.face, self.gestures
        profile = social.arm_profile(pose)[0]
        plan = social.lesson_response(self.writing, self.event, pose, profile, transport)
        return (next((x for x in plan if x in social.EXPRESSIONS), self.face),
                tuple(x for x in plan if x in social.MOTIONS))


def spoken_card(snap, voice):
    item = snap["exercise"]
    facts = item["facts"]
    scene = facts["scenario"]
    cards = campus.cards(scene)
    number = next(i for i,c in enumerate(cards) if c.key == facts["card"])
    step = cards[number]
    if item["passage"] != step.line or snap["required_id"] != step.key:
        raise ValueError("Textbook and original dialogue differ")
    history = [row for row in snap["rounds"] if row.get("required_id")]
    if [r["required_id"] for r in history] != [c.key for c in cards[:number]]:
        raise ValueError("No matching workshop history")
    # Reuse wording and the previous-answer adjustments from the original dialogue.
    context = {"scenarioId": scene, "workshop": {"answers": [
        {"key": row["required_id"], "revised": row["outcome"] == "revised"}
        for row in history]}}
    def emit(state, kind, stage, goal, line, *args):
        state["currentDirective"] = {"line": line}
    campus.prompt(context, emit)
    d = context["currentDirective"]
    moves = () if d["gesture"] == "rest" else (d["gesture"],)
    return Cue(d["expression"], moves, voice, d["line"] if voice != "xiaoyu" else item["question"])


def plan(snap, event, preferences):
    if snap.get("quiet") or snap.get("speaking") or not snap.get("exercise"):
        return None
    item, track = snap["exercise"], snap["track"]
    key = snap.get("required_id")
    face = snap.get("robot", {}).get("expression")
    if face not in ("smile", "thinking", "grin"):
        return None
    if event in PROMPTS and not snap.get("graded"):
        voice = preferences.get(track, "heart" if track == "speaking" else "xiaoyu")
        if track == "speaking" and key and item["facts"].get("kind") == "exchange":
            return spoken_card(snap, voice)
        line = voice_bank.line_for(snap, voice)
        if not line:
            return None
        return Cue(face, voice=voice, line=line,
                   writing="start" if track == "writing" and key == "start" else None)
    if event not in ("answer", "help") or snap.get("clarification"):
        return None
    passed = snap.get("graded") and snap.get("outcome") in SUCCESS
    if key and track == "writing":
        if passed:
            next_key = workshop.CUES[workshop.CUES.index(key)+1]
            cue = "pass_ready" if next_key == "outline" else "finish" if next_key == "finish" else "pass_"+next_key
            reason = {"revised":"revised", "assisted":"guided"}.get(snap["outcome"], "first")
        else:
            cue = snap.get("last_issue") if event == "answer" else None
            reason = "retry" if snap.get("attempts", 0)>1 else "mistake"
        if cue and cue in social.lines:
            return Cue(face, recording=cue, writing=cue, event=reason)
    if key and track == "speaking" and item["facts"].get("kind") == "exchange":
        if passed:
            # In the original workshop the next card carries the reaction. Never
            # insert another movement between an answer and that card.
            if key != campus.cards(item["facts"]["scenario"])[-1].key:
                return None
            return Cue("heart", ("nod",), preferences.get("english", "heart"), campus.FINISH)
        text = campus.SUPPORT if event == "help" else campus.CLUES.get(key, campus.NUDGE.get(key,(campus.REPAIR, "")))[0]
        return Cue(face, voice=preferences.get("english","heart"), line=text)
    if track == "listening" and passed and item["facts"].get("kind")=="quiz":
        line = item["facts"].get("explanation")
        if line:
            return Cue(face, ("nod",) if face == "grin" else (), "xiaoyu", line)
    # Only the actual shared classroom cue, with no invented transition line.
    return Cue(face, ("nod",) if face == "grin" else ())
