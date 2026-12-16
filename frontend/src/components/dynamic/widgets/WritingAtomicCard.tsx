import { LessonBridge } from "./LessonBridge";
import { ArrowRight, Download } from "lucide-react";
import type { DynamicStep } from "../../../types/agentUi";
import { proactiveEngine } from "../../../agent/proactiveEngine";
const fields = {
  topic: "主题",
  people: "对象",
  scope: "讨论范围",
  length: "全文篇幅",
} as const;
type Reading = Record<keyof typeof fields, string>;
type Submission = {
  report?: Record<"thesis" | "argument1" | "argument2" | "coherence" | "ending" | "language", string>;
  bridge?: string;
  kind: "pass" | "topic" | "task" | "logic" | "language";
  quote: string;
  feedback: string;
  question: string;
  model: string;
};
export type Resource = {
  roleIssues?: {index:number; chosen:string; expected:string; why:string}[];
  submission?: Submission | null;
  passCue?: string | null;
  readingEvidence?: Partial<Reading>;
  readingFeedback?: Reading | null;
  parts: string[];
  lines: Record<string, string>;
  phase: number;
  corrections: number[];
  guidedMarks: number[] | null;
  cue: string;
};
export const stages = ["理解题意", "整理经历", "写中心句", "我的笔记"];
const prompts = [
  "读题，完成下面四个空。",
  "讲一件网上的小事，再说说后来怎样了。",
  "选一选，用一句英语说出你的想法。",
  "这是你想表达的观点。",
];
export const positions = {
  positive: "拉近距离",
  negative: "疏远彼此",
  both: "两面都有",
};
type Position = keyof typeof positions;
import { EssayWorkshop } from "./EssayWorkshop";
import { ChildHint } from "./ChildHint";
import { WritingCoach } from "./WritingCoach";
export const empty = {
  attemptId: "",
  submission: null as Submission | null,
  transition: "",
  revision: undefined as
    | { previous: string; feedback: string; question: string; attempts: number }
    | undefined,
  reading: { topic: "", people: "", scope: "", length: "" },
  readingFeedback: {} as Partial<Reading>,
  readingEvidence: {} as Partial<Reading>,
  texts: {} as Record<number, string>,
  chains: {} as Record<number, string[]>,
  step: 0,
  corrections: [] as number[],
  guided: false,
  marks: [] as number[],
  story: "",
  effect: "",
  stance: null as Position | null,
  sentence: "",
  original: "",
  cue: "start",
  reviewed: false,
};

import type { Reaction } from "../../../agent/writingReaction";
export interface WritingCardProps {
  reactToAnswer: (reaction: Reaction, draftOnly?: boolean, feedback?: string) => void;
  ai: boolean;
  configVersion: number;
  talk: (id: string, nod?: boolean, spoken?: string) => void;
  guideVoice: (cue: string, text: string, source?: "question" | "chest") => void;
  quiet: boolean;
  writing: typeof empty;
  currentStep: DynamicStep;
  busy: boolean;
  pendingRobot: boolean;
  error: string;
  configure: () => void;
  change: (update: Partial<typeof empty>) => void;
  review: () => void;
  confirm: () => void;
  saved: boolean;
  note: string;
  back: (n: number) => void;
}
export function WritingAtomicCard(card: WritingCardProps) {
  if (card.writing.step >= 3) return <EssayWorkshop {...card} />;
  const {
    writing: d,
    currentStep,
    busy,
    pendingRobot,
    error,
    configure,
    change,
    review,
    confirm,
    saved,
    note,
    back,
  } = card;
  const { step, story, effect, stance, sentence, original, cue } = d;
  const keys = Object.keys(fields) as (keyof Reading)[];
  const hasFeedback = keys.some((k) => d.readingFeedback[k] !== undefined);
  const complete = keys.every((k) => d.reading[k].trim());
  const { parts, lines } = currentStep.widgetProps as Resource;
  const prompt = parts.join("");
  const highlights = keys
    .flatMap((key) => {
      const quote = d.readingEvidence[key];
      if (!d.readingFeedback[key] || !quote) return [];
      const start = prompt.indexOf(quote);
      return start < 0 ? [] : [{ key, start, end: start + quote.length }];
    })
    .sort((a, b) => a.start - b.start);
  return (
    <article
      data-testid="writing-card"
      onFocus={(e) => {
        if (e.target.tagName === "TEXTAREA") proactiveEngine.setTaskBusy(true);
      }}
      onBlur={() => proactiveEngine.setTaskBusy(false)}
    >
      <small>
        0{step + 1}　/　{stages[step]}
      </small>
      <LessonBridge writing={d} />
      <h2>{prompts[step]}</h2>
      {currentStep.scaffoldLevel === "high" && (
        <small>再试一次 · 换个角度</small>
      )}
      <fieldset disabled={busy}>
        {step === 0 ? (
          <>
            <p>先读一遍英文。四个空，一次找一个答案。写中文或抄原文里的短语都可以。</p>
            <div className="paper" lang="en">
              {highlights.map(({ key, start, end }, i) => (
                <span key={key}>
                  {prompt.slice(highlights[i - 1]?.end ?? 0, start)}
                  <mark title={fields[key]} aria-describedby={"hint-" + key}>
                    {prompt.slice(start, end)}
                  </mark>
                </span>
              ))}
              {prompt.slice(highlights.at(-1)?.end ?? 0)}
            </div>
            <div className="readingFields">
              {keys.map((key, index) => {
                const hint = d.readingFeedback[key];
                return (
                  <div key={key} className="littleQuestion">
                    <div>
                      <label htmlFor={"read-" + key}>
                        <span aria-hidden="true" className="readingIndex">{index + 1}</span>
                        {["两种平台合起来叫什么？","说的是哪一群学生？","生活的哪一方面变了？","最少和最多写多少词？"][index]}
                      </label>
                      <button type="button" aria-label={"听第" + (index+1) + "空提示"}
                        disabled={card.quiet || pendingRobot || busy}
                        onClick={() => card.guideVoice("clue_" + key, lines["clue_" + key])}>听线索</button>
                    </div>
                    <input id={"read-" + key}
                      aria-label={fields[key]}
                      aria-invalid={!!hint}
                      aria-describedby={"hint-" + key}
                      maxLength={160}
                      value={d.reading[key]}
                      placeholder={
                        [
                          "写它们共同的名字",
                          "写清他们上什么学",
                          "生活中的哪一方面",
                          "把两个数字写在一起",
                        ][index]
                      }
                      onChange={(e) =>
                        change({
                          reading: { ...d.reading, [key]: e.target.value },
                          readingEvidence: {
                            ...d.readingEvidence,
                            [key]: undefined,
                          },
                          readingFeedback: {
                            ...d.readingFeedback,
                            [key]: undefined,
                          },
                          marks: [],
                          cue: "start",
                        })
                      }
                      onKeyDown={(e) => {
                        if (
                          e.key !== "Enter" ||
                          e.nativeEvent.isComposing ||
                          e.keyCode === 229 ||
                          e.repeat
                        )
                          return;
                        e.preventDefault();
                        const next =
                          keys[index + 1] ??
                          keys.find((k) => !d.reading[k].trim());
                        if (next)
                          e.currentTarget
                            .closest("fieldset")
                            ?.querySelector<HTMLInputElement>(
                              'input[aria-label="' + fields[next] + '"]',
                            )
                            ?.focus();
                        else if (complete && !busy && !pendingRobot)
                          review();
                      }}
                    />
                    <small id={"hint-" + key} aria-live="polite">
                      {hint && d.readingEvidence[key] && (
                        <strong lang="en">{d.readingEvidence[key]}</strong>
                      )}
                      {hint === "" ? "✓ 正确" : hint || (
                        <span className="readingClue">{{
                          topic: "such as 是“比如”。往前找，这两个例子都属于哪一类？",
                          people: "看 students 前面，还有一个词告诉你他们上什么学。",
                          scope: "读问句，看看 their 后面具体指哪一方面。",
                          length: "at least 表示至少，no more than 表示至多。",
                        }[key]}</span>
                      )}
                    </small>
                  </div>
                );
              })}
            </div>
            <p role="status">
              {busy
                ? "悟空正在逐项检查…"
                : hasFeedback
                  ? `已经找对 ${keys.filter(k => d.readingFeedback[k] === "").length} 个。看看有提示的格子，改好再试。`
                  : !card.ai
                    ? "当前为本地规则检查，四项答对后自动进入写经历（也可随时点下方或顶部「模型配置」切换大模型陪写）。"
                    : "四项都答对后，自动进入写经历。"}
            </p>
          </>
        ) : (
          <>
            <details>
              <summary>查看写作原题 · 全文 100–150 词</summary>
              <p>{parts.join("")}</p>
            </details>
            {step === 1 ? (
              <>
                <div className="guideBox" role="status">
                  <b>
                    {d.guided ? "一起读懂题目了" : "审题完成"} ·
                    接下来写一件小事
                  </b>
                  社交媒体 → 大学生 → 社交生活 · 全文 100–150 词<br />
                  可以编一个两位大学生的小故事。先写他们在网上做了什么，再写他们的交流有什么变化。用小名就好，不用写真实信息。
                </div>
                <label>
                  一次具体的经历
                  <textarea
                    maxLength={600}
                    value={story}
                    onChange={(e) =>
                      change({ story: e.target.value, cue: "story" })
                    }
                    placeholder="用中文或英文写下谁在社交媒体上做了什么。"
                  />
                </label>
                <label>
                  这件事怎样改变了他们的交流？
                  <textarea
                    maxLength={600}
                    value={effect}
                    onChange={(e) => change({ effect: e.target.value })}
                    placeholder="从那以后，他们聊天的次数或话题变了吗？"
                  />
                </label>
              </>
            ) : (
              <>
                <blockquote>
                  {story}
                  <br />
                  {effect}
                </blockquote>
                {step === 2 ? (
                  <>
                    <p>中心句就是你最想告诉读者的一句话。想想刚才的故事，选一选。</p><b>我想强调</b>
                    <div className="options">
                      {(Object.keys(positions) as Position[]).map((v) => (
                        <button
                          aria-pressed={stance === v}
                          key={v}
                          onClick={() =>
                            change({
                              stance: v,
                              reviewed: false,
                              cue: "draft",
                            })
                          }
                        >
                          {positions[v]}
                        </button>
                      ))}
                    </div>
                    <label>
                      我的英文中心句
                      <textarea
                        className="english"
                        maxLength={800}
                        value={sentence}
                        onChange={(e) =>
                          change({
                            sentence: e.target.value,
                            reviewed: false,
                          })
                        }
                        placeholder="写清社交媒体给大学生的交往带来了什么影响。"
                      />
                    </label>
                    <p>
                      {sentence.match(/[a-z]+(?:['-][a-z]+)*/gi)?.length || 0}{" "}
                      词 · 这里写一句就好
                    </p>
                    {original && original !== sentence && (
                      <blockquote>
                        初稿
                        <br />
                        {original}
                      </blockquote>
                    )}
                  </>
                ) : (
                  <>
                    <b>我的立场 · {stance && positions[stance]}</b>
                    <blockquote>
                      初稿
                      <br />
                      {original}
                    </blockquote>
                    <b>确认稿</b>
                    <div className="paper">{sentence}</div>
                  </>
                )}
              </>
            )}
          </>
        )}
        <ChildHint step={step} />
        <WritingCoach key={step} card={card} />
        <div className="inlineNote" role="status">
          {!d.submission &&
            step !== 0 &&
            !["start", "story", "draft", "done"].includes(cue) &&
            lines[cue]}
        </div>
        {error && <p role="alert">{error}</p>}
        {step === 2 && !stance && <p>先选择你想强调的影响，再写一句英文。</p>}
        <div className="actions writing-advance">
          {step === 1 && card.ai && !effect.trim() ? null : step < 3 ? (
            <button
              className="primary"
              disabled={
                busy ||
                pendingRobot ||
                (step === 0
                  ? !complete
                  : step === 1
                    ? !story.trim()
                    : !stance || !sentence.trim())
              }
              onClick={review}
            >
              {busy
                ? "正在检查…"
                : [
                    hasFeedback ? "重新检查" : "提交给悟空检查",
                    effect.trim() ? "开始写中心句" : "让悟空追问",
                    "请悟空看看",
                  ][step]}
              <ArrowRight size={18} />
            </button>
          ) : (
            <a
              className="primary"
              href={"data:text/plain;charset=utf-8," + encodeURIComponent(note)}
              download="Social-Media.txt"
            >
              <Download size={17} />
              导出写作笔记
            </a>
          )}
          {step === 0 && !card.ai && (
            <button type="button" onClick={configure}>
              配置并启用模型
            </button>
          )}
          {step === 2 && d.reviewed && /[a-z]/i.test(sentence) && (
            <button disabled={pendingRobot} onClick={confirm}>
              {cue === "ready" ? "确认观点" : "保留我的写法"}
            </button>
          )}
          {step === 3 && <button onClick={() => back(2)}>继续修改</button>}
        </div>
        {pendingRobot && <p role="status">悟空正在回应，你可以继续填写。</p>}
      </fieldset>
      <footer>
        {saved ? "文字已保存在此浏览器" : "本机存储不可用，请及时复制文字"}
      </footer>
    </article>
  );
}
