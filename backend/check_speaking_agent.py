"""Opt-in online smoke run. Uses public textbook text and simulated receipts only."""
import argparse
import asyncio
from copy import deepcopy

from fastapi import HTTPException

from app import llm_service, speaking_agent, speaking_dialogue, speaking_workshop
from app.speaking_api import Input, reduce


async def run(scenario):
    config = await speaking_agent.check(None)
    state = speaking_dialogue.new_session("textbook", scenario, [])
    state["workshop"] = dict(answers=[], repairs=0, attempted=False, attempts=0,
                             memory=[], extensions=[], practice=[], agent="deepseek", demo=True)

    async def submit(kind, **fields):
        event = Input(studentId="textbook", version=0, type=kind, **fields)
        # Simulate the UI's explicit retry with the unchanged persisted state.
        for attempt in range(2):
            pending = deepcopy(state)
            try:
                if not await reduce(pending, event):
                    raise RuntimeError(f"Rejected {kind}")
            except HTTPException as exc:
                if attempt or exc.status_code != 503 or kind != "asr_final":
                    raise
                print("Retry after 503", type(exc.__context__).__name__, flush=True)
                continue
            state.update(pending)
            break

    await submit("ready")
    for i in range(30):
        directive = state["currentDirective"]
        for status in ("sent", "running", "completed"):
            await submit("receipt", directiveId=directive["directiveId"], status=status)
        lesson = state["workshop"]
        if state["completed"]:
            print("Completed", len(lesson["answers"]), "main tasks,", len(lesson["practice"]), "extensions")
            if len(lesson["answers"]) != 20:
                raise RuntimeError("Unexpected completion")
            return
        if lesson["attempts"] >= 2:
            raise RuntimeError(f"Repeated correction at {lesson['key']}")
        if lesson.get("pointRequired"):
            await submit("point", pointing=speaking_workshop.target(state, lesson["key"]))
        key = lesson.get("bonus") or lesson["key"]
        await submit("asr_final", text=lesson["example"], speechId=i+1,
                     llmOverride={"apiBaseUrl":speaking_agent.BASE,"model":config["model"],"apiKey":""})
        result = state["currentDirective"]["agent"]
        print(i+1, key, result["action"], result["model"], flush=True)
    raise RuntimeError("Lesson exceeded 30 responses")


async def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--online", action="store_true", required=True, help="Use billable DeepSeek API calls")
    parser.add_argument("--scenario", choices=["A","B"], default="A")
    args = parser.parse_args()
    try:
        await run(args.scenario)
    finally:
        await llm_service.close_http_client()


if __name__ == "__main__":
    asyncio.run(main())
