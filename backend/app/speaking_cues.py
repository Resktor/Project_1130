# Use the same vendor catalogue as the writing module. Select from classroom
# intent and facts only, never from arbitrary student text or an LLM action.
def expression(d):
    intent = d["intent"]
    if intent == "greet_and_state_need":
        return "smile" if not d["pad"]["needs"] else "expectant"
    if intent == "listen_and_react":
        if d["mapFocus"] == "T":
            return "surprise"
        return "listening_blink"
    if intent == "ask_clarification":
        return "proofread" if d.get("clarification") == "verify" else "curious"
    if intent == "decide_and_retell":
        return ("determined", "reader_glasses", "reflect", "expectant")[d["pad"]["segment"]]
    if intent == "repeat_utterance":
        return "reflect" if d["speechRate"] < 0.9 else "blink"
    return {
        "request_turn": "thinking", "explain_meaning": "reader_glasses",
        "accept_shared_map": "grin", "yield_with_scaffold": "clever",
        "confirm_and_thank": "heart",
    }.get(intent, "listening_blink")


def gesture(d):
    """One gesture per conversational event. Avoid repetitive motion on multi-line turns."""
    intent = d["intent"]
    if intent == "greet_and_state_need" and not d["pad"]["needs"]:
        return "nod"
    if intent == "decide_and_retell" and d["pad"]["segment"] == 0:
        return "nod"
    if intent == "listen_and_react" and d["mapFocus"] == "T":
        return "tilt"
    return {
        "accept_shared_map": "nod", "request_turn": "arm_invite",
        "ask_clarification": "tilt", "yield_with_scaffold": "arm_invite",
        "confirm_and_thank": "arm_praise",
    }.get(intent, "rest")
