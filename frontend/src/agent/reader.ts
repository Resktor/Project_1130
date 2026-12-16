// A reader points to one missing link. Never generate a grade or change a draft.
type Draft = {
  reading?: Record<string, string>; readingFeedback?: Record<string, string>; stance?: string | null;
  step: number; story: string; effect: string; sentence: string;
  texts: Record<number, string>; revision?: {question: string};
};
export function readerQuestion(d: Draft) {
  const t = d.texts;
  const item = (cue: string, question: string, quote = "") =>
    ({ cue, question, quote: quote.trim().slice(0, 160) });
  if (d.revision?.question) return item("review_task", d.revision.question);
  switch (d.step) {
    case 0: {
      const hints = {
        topic: "微信和抖音都是例子。往前找找，它们都叫什么？",
        people: "找找 students 前面的词。它说的是哪一群学生？",
        scope: "第二句问的是生活中的哪一方面？看看 their 后面的词组。",
        length: "最后一句有两个数字。最少和最多各写多少词？",
      };
      const keys = Object.keys(hints) as (keyof typeof hints)[];
      const key = keys.find(k => d.readingFeedback?.[k]) || keys.find(k => !d.reading?.[k]?.trim());
      return item(key ? "clue_" + key : "read_help", key ? hints[key] : "四栏都填好了。对照原文核对一遍，再提交检查。");
    }
    case 1: return !d.story.trim()
      ? item("story", "想象两个朋友在网上聊天。他们做了什么？")
      : !d.effect.trim()
        ? item("detail", "这件事发生后，你们的交流和以前有什么不同？", d.story)
        : item("story", "两栏都有内容了。把它们连起来读，能看出这件事带来的变化吗？", d.effect);
    case 2: return !d.stance ? item("draft", "你想强调好处、问题，还是两面都写？", d.effect)
      : item("draft", "只读中心句，我能看出社交媒体怎样影响大学生的交往吗？", d.sentence || d.effect);
    case 3: return item("outline", t[3]?.trim() ? "这句只写了大家常做的事吗？好坏留给下一句说。" : "大学生常用手机和朋友做什么？", t[3] || d.sentence);
    case 4: return item("model", "哪一句解释了午餐邀请怎样帮助新同学交朋友？选一句，再检查。");
    case 5: return item("point", "这一段只讲一种影响。它对应中心句里的哪一点？", t[5] || d.sentence);
    case 6: return item("example", t[6]?.trim() ? "我能从这句话中看出谁做了什么吗？" : "能讲一件小事，让我明白你的想法吗？", t[6] || t[5]);
    case 7: return item("explain", t[7]?.trim() ? "连起来读一遍，例子和观点之间的变化说清楚了吗？" : "例子中的行为让交流发生了什么变化？", t[7] || t[6]);
    case 8: return t[8]?.trim()
      ? item("solo", "读完这件小事，我能看出朋友之间有什么变化吗？", t[8])
      : item("solo", d.stance === "both" ? "第一段已经写了一面。另一面会怎样影响交流？" : "除了第一段写的影响，还有哪一点支持你的立场？", t[5]);
    case 9: return item("identify", "一句一句来。这句话是说想法、举例子、讲原因，还是再点题？", t[8]);
    case 10: return item("ending", "读完两段，下次和同学交流时，我可以具体做什么？", t[10] || d.sentence);
    case 11: return item("revise", "把结尾和开头对照一下。照着你的建议做，能帮到开头提到的朋友吗？", t[11]?.trim().split(/\n\s*\n/).at(-1) || t[10]);
  }
}

export function offerLine(step: number, reason?: string) {
  if (reason === "retry" || reason === "unanswered") return "要不要换个更简单的问法？";
  const goals = ["对照原文找这一栏的答案", "理清这次交流有什么变化", "把经历变成中心句",
    "想一个校园里的现象", "", "选出这段的观点", "找一个能支持观点的细节",
    "想想例子为什么能说明观点", "给第二段换个角度", "", "把建议写得更具体", "对照开头检查结尾"];
  return goals[step] ? "需要我陪你" + goals[step] + "吗？" : "需要我帮你理一理思路吗？";
}
