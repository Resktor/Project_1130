"""Unit 3 continuation. Check observable form, never assign a semantic grade."""
import re

CUES = ["start","story","draft","outline","model","point","example","explain",
        "solo","identify","ending","revise","finish"]


def essay_format(text):
    return {"words": len(re.findall(r"[A-Za-z]+(?:['’-][A-Za-z]+)*", text)),
            "paragraphs": len([part for part in re.split(r"\n\s*\n", text.strip()) if part.strip()])}


def check(section, text, previous, guided_effect=""):
    words = re.findall(r"[A-Za-z]+(?:['’-][A-Za-z]+)*", text)
    if section == 4:
        return None if text == "3" else "retry_model"
    if section == 9:
        return review_roles(text, previous)[0]
    if section == 11:
        counts = essay_format(text)
        if not 100 <= counts["words"] <= 150 or counts["paragraphs"] != 4:
            return "revise_length"
        return None
    if section == 8 and len(paragraph_rows([text])) < 3:
        return "more_detail"
    if len(words) < 4 or not text.strip().endswith((".", "!", "?")):
        return "short_text"
    if section == 3:
        if re.search(r"i (think|believe|feel)|in my opinion",text,re.IGNORECASE):
            return "background_fact"
        if not SCENE.search(text):
            return "off_topic"
    if section in (5,8,10) and not SOCIAL.search(text):
        return "off_topic"
    if section == 6 and not SCENE.search(text):
        return "detail_again"
    if section == 10 and not re.search(r"should|could|try|avoid|recommend|suggest|need to|let.s|put|limit|must|make time|turn off|remember|instead|can ",text,re.IGNORECASE):
        return "advice"
    if section == 7:
        normalized = lambda s: re.findall("[a-z]+", s.lower())
        if any(normalized(text) == normalized(line) for line in previous):
            return "repeat_example"
        if not SOCIAL.search(text):
            return "off_topic"
        if any(direction(idea)*direction(text)<0 for idea in [guided_effect,*previous[:1]]) and not re.search("not |instead of|rather than|without|avoid",text,re.IGNORECASE):
            return "conflict"
        if not re.search(r"because|so |therefore|thus|allow|let |make|made|help|mean|give|gave|lead|enable|result|build|create|show|by |can |could |which|why|understand|know|learn|keep|feel|prevent|reduce|offer|encourage|remind|bring|explain|leave|less |more |easier|harder|support|deepen|strengthen", text,re.IGNORECASE):
            return "reason"
    return None

# Cue codes map to fixed teacher prompts and vetted device gestures.
SOCIAL = re.compile(r"联系|了解|交流|沟通|距离|亲[密近]|聊天|话题|通话|友[谊情]|疏[远离]|说话|互动|见面|交谈|相[处聚]|孤独|感情|信任|关系|陪伴|共鸣|分享|倾听|忽略|关心|冷落|关怀|误解|陌生|矛盾|尴尬|支持|熟悉|理解|问候|安慰|归属|connect|contact|conversation|face.to.face|bond|talk|communicat|relation|friend|trust|sociali[sz]|understand|interaction|together|touch|close|drift|lonel|apart|isolat|support|chat|belong|compan|daily li|each other|one another|discuss|listen|misunderstand|feel|distance|share|know more|catch up|attention|meet|company|care about",re.IGNORECASE)
SCENE = re.compile(r"群|发[了送]|微信|照片|聚餐|同[学桌]|室友|朋友|视频|手机|昨天|消息|刷|见面|聊天|信息|社交|平台|使用|网络|photo|dinner|phone|message|chat|classmate|roommate|friend|wechat|post|video|call|media|online|platform|social network|texted|screen|scroll",re.IGNORECASE)
VAGUE = re.compile(r"^(不知道|不清楚|没想好|没什么|挺好|很好|好|不好|有影响|随便|不知道怎么说|i don't know|it is good|it is bad|yes|no|ok|idk)[。.!！ ]*$",re.IGNORECASE)


def direction(text):
    plus = re.search(r"亲[密近]|更了解|拉近|更频繁|更紧密|增进|更熟悉|更容易|加深|更多交流|closer|strengthen|easier|more often|more connected|stay in touch|deepen|build trust|improve|keep in touch",text,re.IGNORECASE)
    minus = re.search(r"疏远|更少|减少|更难|冷落|不了解|越来越远|陌生|失去联系|隔阂|孤独|少了|less often|less time|less connected|weaken|apart|harder|reduce|drift|fewer|isolat|lonel|lose touch|more distant",text,re.IGNORECASE)
    return int(bool(plus))-int(bool(minus))


def guidance(section, answer, first, context, retry):
    s=answer.strip().lower()
    norm=lambda x: re.sub(r"[^a-z一-鿿]","",x.lower())
    if section == 1 and not first and re.fullmatch(r"(?:我(?:们)?人?)?(?:在|at |in )?(?:学校|校园|家里?|宿舍|寝室|教室|食堂|操场|图书馆|公交车上|咖啡店|school|home|campus|library|dorm)[。.!！]?", s):
        return None
    if len(norm(s))<3 or VAGUE.match(s) or len(set(norm(s)))<3:
        return "vague"
    if first and norm(s)==norm(first):
        return "opposite" if retry else "same"
    if section==7 and any(norm(s)==norm(x) for x in context if x.strip()):
        return "retell"
    if section in (1,3,6) and not first:
        return None if SCENE.search(s) or SOCIAL.search(s) else "detail_again"
    if section==10 and first:
        return None if re.search("可以|建议|应该|不再|关掉|放下|少用|多和|尽量|避免|不要|should|could|try|limit|put|avoid|turn off",s) else "advice"
    if section==7 and not first and re.search("发|分享|照片|聊天|sent|posted|shared|photo",s) and not re.search("了解|关系|亲|话题|更|减少|增加|交流|感情|熟悉|知道|信任|拉近|understand|closer|help|conversation|talk|know|because|made|feel|trust",s):
        return "impact" if retry else "retell"
    if re.search("成绩|学习效率|考试|做题|grades?|exam score|test score",s,re.IGNORECASE) and not re.search("关系|交流|友谊|关系|沟通|friendship|relationship|communication",s,re.IGNORECASE):
        return "off_topic"
    if not SOCIAL.search(s):
        return "off_topic"
    if section==7:
        if not re.search(r"更|多|少|了|会|能|让|变|有|加|互相|彼此|不|增|失|减|难|容易|使|更加|建立|维持|保持|less|more|can|could|would|feel|understand|know|become|build|stay|keep|help|improve|lost|lose|strengthen|deepen|drift|closer|harder|easier|creates?|makes?|made|gives?|gave",s):
            return "vague"
        if first and direction(first)*direction(s)>0 and not re.search("不再|不会|不那么|不能|不容易|would not|wouldn't|couldn't",s):
            return "opposite"
        if not first and context and direction(context[0])*direction(s)<0:
            return "conflict"
    return None


ROLE_NAMES = {"P": "观点", "Ev": "例证", "Ex": "解释", "L": "回扣"}


def paragraph_rows(previous):
    """Keep titles, decimals and common abbreviations inside their sentence."""
    text = previous[0] if previous else ""
    rows = []
    start = 0
    # Match whole abbreviations before looking for individual stops. Use
    # offsets into the original so punctuation survives in the worksheet.
    tokens = r"""\b(?:mr|mrs|ms|dr|prof|e\.g|i\.e)\.|(?<=\d)\.(?=\d)|(?P<stop>[.!?]+["'”’]?)"""
    for mark in re.finditer(tokens, text, re.IGNORECASE):
        if not mark["stop"]:
            continue
        end = mark.end()
        if sentence := text[start:end].strip():
            rows.append(sentence)
        start = end
    return rows


def review_roles(text, previous, analysis=None, *, rows=None):
    # A resumed worksheet must use the sentences the student actually saw.
    if rows is None:
        rows = paragraph_rows(previous)
    tags = text.split(",")
    issues = []
    for i, row in enumerate(rows):
        chosen = tags[i] if i < len(tags) else ""
        role, why = "", ""
        if analysis is not None:
            role, why = analysis[i].role, analysis[i].why.strip()
        else:
            # Only classify clear cues locally. Consecutive examples are allowed.
            match = re.match(r"(for example|for instance|last week|yesterday|as a result|this shows|this means|therefore|consequently|in this way|in short|overall)\b",row,re.IGNORECASE)
            if match:
                cue = match[0]
                if cue.lower() in {"for example","for instance","last week","yesterday"}:
                    role, why = "Ev", f"“{cue}”引出具体情境，写的是实际发生的事，用来支持本段观点。"
                elif cue.lower() in {"in this way","in short","overall"}:
                    role, why = "L", f"“{cue}”把前面的分析收回到本段主张。"
                else:
                    role, why = "Ex", f"“{cue}”说明前面那件事带来了什么结果，连接例子和观点。"
            elif i == 0 and re.search(r"\b(can|may|could|often|tends? to|helps?|makes?)\b",row,re.IGNORECASE):
                role, why = "P", "这句概括了本段要论证的影响，后面的具体经历用来支持这个判断。"
        if role and chosen != role:
            issues.append({"index": i, "chosen": chosen, "expected": role, "why": why})
    if issues:
        return "label_fix", issues
    if len(tags)!=len(rows) or not {"P","Ev","Ex"} <= set(tags) or any(t not in ROLE_NAMES for t in tags):
        return "tag_again", []
    return None, []
