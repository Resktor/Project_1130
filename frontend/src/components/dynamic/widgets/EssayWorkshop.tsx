import { LessonBridge } from "./LessonBridge";
import type { WritingCardProps, Resource } from "./WritingAtomicCard";
import { ChildHint } from "./ChildHint";
import { WritingCoach } from "./WritingCoach";
type Draft = WritingCardProps["writing"];
export const headings = [
  "审题",
  "经历",
  "立场",
  "搭建开头",
  "拆解范例",
  "提出论点",
  "给出例证",
  "解释原因",
  "独立成段",
  "回看方法",
  "写结尾",
  "修订全文",
  "完成",
];
export const cues = [
  "start",
  "story",
  "draft",
  "outline",
  "model",
  "point",
  "example",
  "explain",
  "solo",
  "identify",
  "ending",
  "revise",
  "finish",
];
export function compose(d: Draft) {
  const t = d.texts;
  return [
    [t[3], d.sentence].join(" "),
    [t[5], t[6], t[7]].join(" "),
    t[8],
    t[10],
  ].join("\n\n");
}
export function count(text: string) {
  return text.match(/[a-z]+(?:['’-][a-z]+)*/gi)?.length || 0;
}
const reviewTopics = [
  ["thesis", "开头写清想法了吗？"], ["argument1", "第一件小事说明了什么？"], ["argument2", "第二件小事有什么不同？"],
  ["coherence", "前后读起来顺吗？"], ["ending", "最后的建议能做到吗？"], ["language", "英语写得清楚吗？"],
] as const;
const examples = [
  [
    "P",
    "Class group chats can help new students make friends.",
    "它说的是群聊能帮人交朋友。这是想法。再找找，哪句告诉你为什么？",
  ],
  [
    "Ev",
    "For example, a classmate invited us to lunch in our WeChat group.",
    "这句写同学在群里约午餐，交代了发生的事。再找一句，看看邀请带来了什么变化。",
  ],
  [
    "Ex",
    "The invitation gave shy students an easy way to start a conversation.",
    "邀请给了害羞的同学一个开口的机会，说明群聊为什么有助于交朋友。",
  ],
  [
    "L",
    "In this way, an online chat can lead to a new friendship on campus.",
    "这句说的是结果。再往前读一句，邀请帮了新同学什么忙？",
  ],
];
const task: Record<number, string> = {
  3: "第一句写大学生常用社交媒体做什么。你刚才写的想法会跟在后面，只填第一句就好。",
  4: "读这四句。哪一句讲清了约人吃午饭为什么能帮新同学交朋友？选好后点「检查分析」。",
  5: "看一看你的中心句。只挑一点，用一句英语写出朋友之间有什么变化。",
  6: "举一件能看见的小事。用一句英语写清谁做了什么。",
  7: "读读刚才的小事。它让朋友们的交流有什么变化？用一两句英语说清楚。",
  8: "再选一个变化，至少写三句英语。先说想法，再举例子，最后讲原因。选了“两面都有”，这次就写另一面。",
  9: "给每句话贴一个标签。找出想法、例子和原因。可以再点题，也可以不用。标签可以重复选。",
  10: "换个说法讲一遍你的想法，再用英语给朋友一个能做到的小建议。",
  11: "先读开头和结尾，看看说的是同一件事吗？再读中间两段，看看每个例子后面有没有讲原因。四段共写 100–150 词。",
  12: "读读自己的文章。喜欢就点「导出全文」，想再改一改就点「继续修改」。",
};
export function EssayWorkshop(card: WritingCardProps) {
  const {
    writing: d,
    change,
    review,
    error,
    busy,
    back,
    currentStep,
    note,
    saved,
  } = card;
  const { step: i, texts: t } = d;
  const { lines, roleIssues = [] } = currentStep.widgetProps as Resource;
  const roleNames: Record<string,string> = { P:"观点", Ev:"例证", Ex:"解释", L:"回扣" };
  const raw = t[i] || "";
  const text = i === 11 || i === 12 ? (t[11] ?? compose(d)) : raw;
  const words = count(text);
  const paragraphs = text
    .trim()
    .split(/\n\s*\n/)
    .filter(Boolean).length;
  const rows = (t[8] || "").match(/[^.!?]+[.!?]+/g) || [];
  const tags = raw.split(",");
  function update(value: string) {
    const texts = { ...t, [i]: value };
    if (i === 8) delete texts[9];
    change({ texts, cue: cues[i] });
  }
  const invalid = i === 9 ? rows.some((_, n) => !tags[n]) : !text.trim();

  const missingRoles = ["P","Ev","Ex"].filter(k => !tags.includes(k)).map(k => roleNames[k]);
  const feedback = i === 9 && d.cue === "tag_again" && missingRoles.length
    ? "还缺少" + missingRoles.join("、") + "。再读一遍，看看哪句能贴这个标签。如果还没写，可以点「上一步」补上。"
    : !d.submission && d.cue !== cues[i] ? lines[d.cue] : null;
  const essay = t[11] ?? compose(d);
  const report = i >= 11 ? d.submission?.report : undefined;
  const counts = [
    paragraphs !== 4 && `目前有 ${paragraphs} 段，请用空行分隔开头、中间两段和结尾。`,
    words < 100 && `还差 ${100 - words} 词，可以把小事或原因写得再清楚些。`,
    words > 150 && `超出 ${words - 150} 词，找找有没有说了两次的话。`,
  ].filter(Boolean);
  const download =
    note + "\n\n四段原稿\n\n" + compose(d) + "\n\n修订稿\n\n" + essay;
  return (
    <article data-testid="writing-card" className="extended">
      <small>
        UNIT 03　 /　{String(i + 1).padStart(2, "0")}　 {headings[i]}
      </small>
      <LessonBridge writing={d} />
      <h2>
        {
          [
            "",
            "",
            "",
            "开头先说大家常做的事",
            "哪一句讲了原因？",
            "P · 说说你的想法",
            "Ev · 举个小例子",
            "Ex · 讲讲为什么",
            "第二段，试着自己写",
            "给每句话贴个标签",
            "写个结尾，给朋友一个建议",
            "把四段连起来读一遍",
            "我的议论文",
          ][i]
        }
      </h2>
      <p>{task[i]}</p>
      <ChildHint step={i} />
      <fieldset disabled={busy}>
        {i === 3 && (
          <>
            <div className="plan">
              {[
                "开头 · 背景与立场",
                "第一段 · 举例说明",
                "第二段 · 换个角度",
                "结尾 · 观点与建议",
              ].map((x) => (
                <span key={x}>{x}</span>
              ))}
            </div>
            <blockquote>
              <b>看一个同主题的开头</b>Many first-year students join a class group chat on WeChat.
              <br />
              <small>背景 · 大家做什么</small>
              <br />I believe these chats make it easier for new students to make friends.
              <br />
              <small>观点 · 我怎么看</small>
            </blockquote>
            <p>你的中心句　{d.sentence}</p>
          </>
        )}
        {i === 4 && (
          <div className="model">
            {examples.map(([tag, line, why], j) => (
              <button
                key={tag}
                aria-pressed={raw === String(j + 1)}
                onClick={() => update(String(j + 1))}
              >
                <span>{j + 1}</span>
                <div>
                  {line}
                  {d.cue === "retry_model" && raw === String(j + 1) && (
                    <p>
                      第 {j + 1} 句是{roleNames[tag]}。{why}
                    </p>
                  )}
                </div>
              </button>
            ))}
          </div>
        )}
        {i >= 5 && i <= 7 && (
          <>
            <div className="plan">
              {["P 说想法", "Ev 举例子", "Ex 讲原因", "L 再点题（可选）"].map(
                (x, n) => (
                  <span key={x} className={n === i - 5 ? "current" : ""}>
                    {x}
                  </span>
                ),
              )}
            </div>
            <blockquote>
              {i === 5 ? "我的中心句　" + d.sentence : "本段观点　" + t[5]}
              <br />
              {i === 7 ? "我的例子　" + t[6] : i === 6 ? "刚才的小故事　" + d.story : "经历中的变化　" + d.effect}
            </blockquote>
          </>
        )}
        {i === 8 && (
          <details>
            <summary>回看我的第一段</summary>
            <blockquote>
              {t[5]} {t[6]} {t[7]}
            </blockquote>
          </details>
        )}
        {i === 9 &&
          rows.map((line, n) => {
            const issue = roleIssues.find(x => x.index === n && x.chosen === tags[n]);
            return <label key={n} className={issue ? "roleIssue" : undefined}>
              {issue ? <mark>{line.trim()}</mark> : line}
              <select
                aria-label={"第" + (n + 1) + "句"}
                aria-invalid={!!issue}
                aria-describedby={issue ? "role-hint-" + n : undefined}
                value={tags[n] || ""}
                onChange={(e) => {
                  tags[n] = e.target.value;
                  update(tags.join(","));
                }}
              >
                <option value="">选择作用</option>
                {["P 观点", "Ev 例证", "Ex 解释", "L 回扣"].map((x) => (
                  <option key={x} value={x.split(" ")[0]}>
                    {x}
                  </option>
                ))}
              </select>
              {issue && <span className="roleHint" id={"role-hint-" + n} role="status">
                <strong>第 {n + 1} 句 · 你选了{roleNames[issue.chosen]}，这句更适合选 {issue.expected} {roleNames[issue.expected]}</strong>
                {issue.why}
              </span>}
            </label>;
          })}
        {i === 10 && <blockquote>回看我的立场　{d.sentence}</blockquote>}
        {i !== 4 && i !== 9 && i !== 12 && (
          <>
            <textarea
              key={i}
              aria-label={headings[i]}
              value={text}
              maxLength={i === 11 ? 12000 : 1600}
              className="english"
              onChange={(e) => update(e.target.value)}
              placeholder={
                ({
                  3: "只写背景句，不必重复中心句。",
                  5: "朋友之间有什么变化？用一句英语说说。",
                  6: "用一句英语写出谁做了什么。",
                  7: "后来，他们怎么聊天了？用英语写下来。",
                  8: "另一个影响 → 具体例子 → 原因或结果",
                  10: "用英文写下你的结论和建议。",
                  11: "四段之间留一个空行。",
                } as Record<number, string>)[i]
              }
            />
            <p>
              {words} 词{" "}
              {i === 11
                ? " · " + paragraphs + " 段 · 目标 100–150 词，四段之间请留空行"
                : ""}
            </p>
            {i === 11 && (
              <details>
                <summary>对照拼接原稿</summary>
                <blockquote style={{ whiteSpace: "pre-wrap" }}>
                  {compose(d)}
                </blockquote>
              </details>
            )}
          </>
        )}
        {i === 11 && (
          <div className="inlineNote">
            <strong>{card.ai ? "确认定稿时，悟空会通读这一版全文。" : "模型陪写未启用，目前只检查词数和段数。"}</strong>
            {!card.ai && <button type="button" onClick={card.configure}>配置并启用模型</button>}
            {counts.length > 0 && <p>{counts.join(" ")}</p>}
          </div>
        )}
        {i === 12 && (
          <>
            <div className="paper" style={{ whiteSpace: "pre-wrap" }}>
              {essay}
            </div>
            <b>{count(essay)} 词 · 四段</b>
            <blockquote>
              方法回顾　你先说了自己的想法，又举了两个例子，还讲了为什么。下次写小短文也能用这三步。
            </blockquote>
            <small>
              {d.submission?.kind === "pass"
                ? "大模型已检查全文内容和结构，未计分。"
                : "只数了段落和单词，还没有检查内容和英语。"}
            </small>
          </>
        )}
        <WritingCoach key={i} card={card} />
        {report && (
          <section aria-label="全文点评" className="essayReport">
            <h3>悟空的全文点评</h3>
            {i === 12 && <p>{d.submission?.feedback}</p>}
            <dl>
              {reviewTopics.map(([key,title]) => (
                <div key={key}><dt>{title}</dt><dd>{report[key]}</dd></div>
              ))}
            </dl>
          </section>
        )}
        {feedback && !(i === 9 && roleIssues.length) && (
          <div className="inlineNote" role="status">
            {feedback}
          </div>
        )}
        {error && <p role="alert">{error}</p>}
        <div className="actions writing-advance">
          {i < 12 && (
            <button
              className="primary"
              disabled={invalid || busy || card.pendingRobot}
              onClick={review}
            >
              {busy
                ? "正在检查…"
                : i === 11
                  ? "确认定稿"
                  : i === 4
                    ? "检查分析"
                    : "继续 · " + headings[i + 1]}
            </button>
          )}
          {i >= 11 && (
            <a
              className="primary"
              download="Social-Media.txt"
              href={
                "data:text/plain;charset=utf-8," + encodeURIComponent(download)
              }
            >
              导出全文
            </a>
          )}
          <button onClick={() => back(i - 1)}>
            {i === 12 ? "继续修改" : "上一步"}
          </button>
        </div>
      </fieldset>
      <footer>
        {saved ? "草稿自动保存在此浏览器" : "本机存储不可用"}　·　{headings[i]}
      </footer>
    </article>
  );
}
