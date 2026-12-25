"""Construct answerable variants from a single pinned textbook version."""

import re
import secrets

from .curriculum import TARGETS, Exercise, contains, minimum

INTERESTS = {
    "campus": (
        "校园生活",
        "a campus reading club",
        "students plan a book exchange",
        "books",
    ),
    "sports": (
        "运动",
        "the school basketball team",
        "players plan a weekend game",
        "sports",
    ),
    "arts": (
        "艺术",
        "a photography club",
        "students organize a photo exhibition",
        "art",
    ),
    "technology": (
        "科技",
        "the robotics club",
        "friends prepare a robot demonstration",
        "technology",
    ),
}


def select(options, recent):
    if not options:
        raise ValueError("no valid textbook item")
    # Avoid recycling a card until every eligible variant has been seen.
    untried = [key for key in options if key not in recent]
    if untried:
        key = secrets.choice(untried)
    else:
        key = max(options, key=lambda item: recent[::-1].index(item))
    return key, options[key]


def gap(
    item, key, source, sentence, answer, question, hint, *, audio=None, alternatives=()
):
    return Exercise(
        item=item,
        target=key,
        source=source,
        passage=re.sub(
            re.escape(answer), "______", sentence, count=1, flags=re.IGNORECASE
        ),
        question=question,
        instruction="只填空缺的英文内容。",
        example=answer,
        hint=hint,
        audio=audio,
        facts={"gap_fill": True, "alternatives": list(alternatives)},
    )


def listening(book, plan, options, recent):
    if plan.point:
        from .word_practice import generate

        return generate(book, plan, options, recent)
    key = plan.target
    kp = next(row for row in book["knowledgeGraph"] if row["id"] == key)
    candidates = {}
    for lesson in book["lessons"]:
        for row in lesson["sentences"]:
            if row["id"] not in kp["relatedSentenceIds"]:
                continue
            text = row["textEn"]
            terms = {
                "kp_time_place": [
                    "four thirty",
                    "Room 204",
                    "second floor",
                    "library gate",
                    "four fifteen",
                ],
                "kp_club_vocab": [v["word"] for v in book["vocabulary"]],
                "kp_chunks_invite": [
                    "What time",
                    "Are we going to",
                    "remember to bring",
                    "Let us meet",
                ],
                "kp_listening_detail": [
                    "space travel",
                    "notebook",
                    "tablet",
                    "headphones",
                    "math class",
                ],
            }[key]
            for term in terms:
                if contains(text, term):
                    candidates[row["id"] + "_" + term.replace(" ", "_")] = (
                        lesson,
                        row,
                        term,
                    )
    item, (lesson, row, term) = select(candidates, recent)
    audio = {"url": lesson["audioUrl"], "start": row["startMs"], "end": row["endMs"]}
    alternatives = {"four thirty": ["4:30"], "four fifteen": ["4:15"]}.get(term, [])
    role = INTERESTS[options["interest"]][0]
    prompt = f"为{role}小组整理英语社团的留言。听 {row['speaker']} 的原话，补全「{kp['titleZh']}」。"
    clue = row["textZh"]
    if plan.level == "easy":
        clue = f"这处有 {len(term.split())} 个单词，首字母是 {term[0].upper()}。" + clue
    elif plan.level == "hard":
        prompt = "先听原音，再根据上下文复原空缺。" + prompt
    return gap(
        item,
        key,
        lesson["title"] + " · " + row["speaker"],
        row["textEn"],
        term,
        prompt,
        TARGETS[key].clue + " " + clue,
        audio=audio,
        alternatives=alternatives,
    )


def speaking(book, plan, options, recent):
    key = plan.target
    routes = book["routes"]
    names = book["nodes"]
    accessible = [k for k, r in routes.items() if not r["stairs"]]
    group = INTERESTS[options["interest"]][1]
    source = f"{names['G']} → {names['P']} → {names['D']}"
    rows = [
        {
            "name": names[k],
            **{
                field: routes[k][field]
                for field in ("meters", "seconds", "stairs", "side")
            },
        }
        for k in sorted(routes, key=lambda k: routes[k]["meters"])
    ]
    facts = {"routes": rows}
    clue = TARGETS[key].clue
    choices = {}
    if key == "destination":
        for index, (line, answer) in enumerate(
            (
                (
                    "It's my first day here. Can you help me?",
                    "Where would you like to go?",
                ),
                ("I'm lost and my phone is out of battery.", "Where are you going?"),
                (
                    "Excuse me, I can't find the right building.",
                    "Which building are you looking for?",
                ),
            )
        ):
            choices[f"ask_{index}"] = (
                line,
                "你在校门口接待新生。用英语询问对方想去哪里。",
                answer,
                {},
            )
    elif key in ("via", "detour"):
        for k in accessible:
            other = next(i for i in accessible if i != k)
            name, side = names[k], routes[k]["side"]
            if key == "via":
                text = f"How do I get to {names['D']} through {name}?"
                choices["via_" + k] = (
                    text,
                    "说明分支方向，再用表示途经的介词连接路线全名。",
                    f"Take the {side} path via {name}.",
                    {"name": name, "side": side, "wrong": routes[other]["side"]},
                )
            else:
                text = f"{names[other]} is closed. I need a step-free route."
                choices["detour_" + k] = (
                    text,
                    "避开台阶和封路，告诉对方可以走哪一条路。只说开放路线的全名。",
                    name,
                    {"name": name, "other": names[other]},
                )
    else:
        for scene in book["scenarios"].values():
            metric = scene["preference"]
            a, b = sorted(accessible, key=lambda k: routes[k][metric])
            difference = routes[b][metric] - routes[a][metric]
            label = "time" if metric == "seconds" else "distance"
            if key == "units":
                choices["gap_" + metric] = (
                    f"What is the difference in {label} between {names[a]} and {names[b]}?",
                    "计算两条路线的差值，只填写数字和英文单位。",
                    f"{difference} {metric}",
                    {"gap": difference, "unit": metric},
                )
            else:
                word = "faster" if metric == "seconds" else "shorter"
                choices["compare_" + metric] = (
                    scene["need"] + " Which step-free route should I take?",
                    "选出符合要求的无台阶路线。先说路线全名，再用比较级解释。",
                    f"{names[a]} is {word} than {names[b]}.",
                    {"name": names[a], "other": names[b], "metric": metric},
                )
    item, (line, question, answer, extra) = select(choices, recent)
    if key == "destination":
        facts = {}
    else:
        facts.update(extra)
    return Exercise(
        item=item,
        target=key,
        source=source,
        passage=f"I'm here for {group}. " + line,
        question=question,
        instruction="请用英文回答。"
        + ("需要帮助时可以点「提示」。" if plan.level == "easy" else ""),
        example=answer,
        hint=clue,
        facts=facts,
    )


def writing(book, plan, options, recent):
    key = plan.target
    passage = "".join(book["parts"])
    source = book["title"]
    if key == "writing_scope":
        values = {f"scope_{i}": (i, book["parts"][i]) for i in (1, 3, 7, 9)}
        item, (index, answer) = select(values, recent)
        prompt = {
            1: "题目讨论的是哪一群学生？",
            3: "这两个平台属于哪一类媒体？",
            7: "题目要求讨论生活的哪一方面？",
            9: "题目中如何表述文章的篇幅要求？",
        }[index]
        return gap(
            item,
            key,
            source,
            passage,
            answer,
            prompt,
            TARGETS[key].clue + " 回忆完整题目中的搭配。",
        )
    _, group, activity, noun = INTERESTS[options["interest"]]
    writing_target = next(
        row["titleZh"] for row in book["knowledgeGraph"] if row["id"] == key
    )
    examples = {
        "writing_opinion": "I believe social media helps college students make new friends when they organize activities together in a group chat.",
        "writing_example": f"For example, when {activity}, social media helps them invite classmates who would otherwise feel too shy to join.",
        "writing_explain": "Online groups can strengthen friendships because students use social media to arrange meetings and share their interests after class.",
        "writing_ending": "Overall, social media can improve the social lives of college students if they use it to build friendships offline.",
    }
    contexts = [
        f"Your classmates in {group} rely on social media to welcome new members.",
        f"While {activity}, some students spend more time on social media than talking to each other.",
        f"Students share posts about {noun} on social media but hardly ever meet in person.",
        f"An online group about {noun} encourages quiet students to join their first campus event.",
    ]
    item, scene = select(
        {f"{key}_{noun}_{i}": value for i, value in enumerate(contexts)}, recent
    )
    question = {
        "writing_opinion": "这种使用方式对大学生的社交生活有帮助吗？用表示个人立场的句式写出观点。",
        "writing_example": "用一个具体例子说明这件事怎样影响同学之间的关系。请使用举例连接词。",
        "writing_explain": "解释为什么这种行为会影响大学生的线下交往。请使用因果连接词。",
        "writing_ending": "写一句结论回应原题。请使用总结性连接词并重申观点。",
    }[key]
    return Exercise(
        item=item,
        target=key,
        source=source + " · " + writing_target,
        passage=scene,
        question=question,
        instruction=f"包含 social media，至少 {minimum(plan.level)} 个英文单词。只检查句式、关键词和长度。",
        anchor="social media",
        example=examples[key],
        hint=TARGETS[key].clue,
        facts={"original": passage},
    )


BUILDERS = {"listening": listening, "speaking": speaking, "writing": writing}


def stress(book, plan, recent):
    from .mandatory import choice_task

    key, rule = select({row["id"]: row for row in book["pronunciationRules"]}, recent)
    return choice_task(
        key,
        plan.target,
        book["code"] + " · " + rule["titleZh"],
        rule["sampleEn"],
        "再听一句，标出传递主要信息的重读词。",
        {
            "type": "stress_mark",
            "words": rule["sampleEn"].rstrip(".").split(),
            "answerKey": rule["stressedWords"],
            "explanationZh": rule["ruleZh"],
        },
        {"url": rule["audioUrl"], "start": 0, "end": None},
    )


def extra_exchange(book, plan, options, recent):
    from .mandatory import exchange

    prompts = {
        "access": (
            "access",
            "I have a very heavy bag with me.",
            "My suitcase has a broken wheel. Can you help?",
        ),
        "preference": (
            "priority",
            "I can take either step-free path. What should we consider?",
            "Both paths look fine to me. What should I decide first?",
        ),
        "start": (
            "start",
            "I'm at the main entrance. Which landmark should I head for first?",
            "Let's start from the gate. Where do we go first?",
        ),
        "ask_route": (
            "switch",
            "I'm the guide now. What would you like to ask me?",
            "You are a visitor at the gate. Ask me for directions.",
        ),
        "details": (
            "details",
            "I suggest the ramp. What else would you like to know?",
            "The path through Glass Hall is open. Do you have another question?",
        ),
        "verify": (
            "verify",
            "The middle path via Market Ramp leads to the Student Center. Is that right?",
            "I'll go through Glass Hall on the right to the Student Center. Is that correct?",
        ),
    }
    key, first, second = prompts[plan.target]
    variant, line = select({key + "_a": first, key + "_b": second}, recent)
    scenario = "B" if variant.endswith("_a") else "A"
    card = next(c for c in book["cards"][scenario] if c["key"] == key)
    task = exchange(book, {**card, "line": line}, scenario, options)
    task.item = variant
    return task


def extra_writing(book, plan, options, recent):
    from .mandatory import choice_task

    _, group, activity, noun = INTERESTS[options["interest"]]
    scenes = [
        (
            f"For example, members of {group} met after seeing a message in a group chat.",
            "The message helped shy students find someone to talk to.",
        ),
        (
            f"Yesterday, our classmates shared photos about {noun} on social media.",
            "The photos gave them a common topic and made conversations easier.",
        ),
    ]
    item, (example, reason) = select(
        {f"extra_{plan.target}_{noun}_{i}": scene for i, scene in enumerate(scenes)},
        recent,
    )
    claim = "Group chats can help new students make friends."
    opener = f"Some college students use social media while {activity}."
    prompts = {
        "writing_evidence": ("哪一句描述了一个具体事件？", example, [reason, claim]),
        "writing_model": (
            "哪一句解释了同学之间的交流为何发生变化？",
            reason,
            [example, claim],
        ),
        "writing_opening": (
            "哪一句适合介绍社交媒体的使用背景？",
            opener,
            [reason, claim],
        ),
        "writing_point": ("哪一句概括了要论证的观点？", claim, [example, opener]),
        "writing_solo": (
            "观点和例子已经写好。选一句补上解释。",
            reason,
            [opener, example],
        ),
        "writing_identify": ("哪一句属于例证？", example, [claim, reason]),
        "writing_revise": (
            "根据原题，哪份草稿同时符合字数和本课段落要求？",
            "Four paragraphs, " + ("125" if item.endswith("_0") else "115") + " words.",
            ["Three paragraphs, 120 words.", "Four paragraphs, 170 words."],
        ),
    }
    question, correct, others = prompts[plan.target]
    labels = [correct, *others]
    secrets.SystemRandom().shuffle(labels)
    return choice_task(
        item,
        plan.target,
        book["code"] + " · 写作加练",
        "".join(book["parts"])
        if plan.target == "writing_revise"
        else f"You are editing an essay for {group}.",
        question,
        {
            "type": "single_choice",
            "options": [{"id": str(i + 1), "label": s} for i, s in enumerate(labels)],
            "answerKey": str(labels.index(correct) + 1),
        },
    )


def supplement(track, book, plan, options, recent):
    if plan.target == "kp_content_stress":
        return stress(book, plan, recent)
    if track == "speaking" and plan.target not in (
        "destination",
        "via",
        "units",
        "comparison",
        "detour",
    ):
        return extra_exchange(book, plan, options, recent)
    if track == "writing" and plan.target not in (
        "writing_scope",
        "writing_opinion",
        "writing_example",
        "writing_explain",
        "writing_ending",
    ):
        return extra_writing(book, plan, options, recent)
    return BUILDERS[track](book, plan, options, recent)
