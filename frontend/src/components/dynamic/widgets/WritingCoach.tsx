import HelpVoice from "../../HelpVoice";
import {
  ObservationContext,
  type Reason,
} from "../../../agent/learningSupport";
import {
  writingReaction,
  type DialogueAction,
} from "../../../agent/writingReaction";
import { buildLlmOverride, loadLlmConfig } from "../../../agent/llmClient";
import { isSafeChineseErrorMessage } from "../../../api/backendClient";
import { offerLine } from "../../../agent/reader";
import {
  type ReactNode,
  useContext,
  useLayoutEffect,
  useEffect,
  useRef,
  useState,
} from "react";
import type { WritingCardProps } from "./WritingAtomicCard";
type Mode =
  "wait" | "ask" | "logic" | "contrast" | "phrases" | "resume" | "dismiss";
const questions: Record<number, string[]> = {
  1: [
    "编个小故事吧。两个朋友在网上做了什么？",
    "后来，他们聊天时有什么变化？",
  ],
  2: ["你的例子里，最重要的变化是什么？", "其他大学生也可能遇到这种情况吗？"],
  3: [
    "想象一下，大学生平时怎么用手机联系朋友？",
    "先不说好坏，只说他们做了什么，好吗？",
  ],
  5: ["这一段，你最想告诉大家什么？", "开头哪一点和这个想法有关？"],
  6: ["把故事想成一幅画。谁在做什么？", "哪一个细节最能说明你的观点？"],
  7: [
    "故事里的朋友后来怎么聊天了？",
    "如果没有这个变化，两个人的关系会怎样？",
  ],
  8: [
    "除了第一段写的影响，还有哪一种变化值得写？",
    "你能想起另一个不同的场景吗？",
  ],
  10: [
    "你希望读者最后记住什么？",
    "下次和朋友在一起时，可以做哪一个具体改变？",
  ],
};
const phrases: Record<number, string> = {
  1: "keep in touch 保持联系 · talk less 聊得更少",
  2: "help students … 帮助学生…… · make it harder to … 让……更难",
  3: "Many college students … 许多大学生…… · often 经常",
  5: "One good thing is … 一个好处是…… · One problem is … 一个问题是……",
  6: "For example, … 比如…… · Last week, … 上周……",
  7: "so 所以 · as a result 结果 · because 因为",
  8: "However, … 不过…… · Also, … 还有……",
  10: "In short, … 总之…… · We can … 我们可以……",
};
function GuidancePanel({
  inline,
  children,
  close,
}: {
  inline: boolean;
  children: ReactNode;
  close: () => void;
}) {
  const dialog = useRef<HTMLDialogElement>(null);
  useLayoutEffect(() => {
    if (inline) return;
    const el = dialog.current!;
    el.showModal();
    return () => el.close();
  }, [inline]);
  if (inline) return <>{children}</>;
  return (
    <dialog
      ref={dialog}
      className="guidancePanel"
      aria-label="悟空写作引导"
      onCancel={(e) => {
        e.preventDefault();
        close();
      }}
    >
      <h2>悟空 · 写作引导</h2>
      {children}
    </dialog>
  );
}

export function WritingCoach({ card }: { card: WritingCardProps }) {
  const { writing: d, change, talk, quiet, busy, pendingRobot } = card;
  const [mode, set] = useState<Mode>("wait");
  const [response, answer] = useState("");
  const [checking, check] = useState(false);
  const [feedback, comment] = useState("");
  const [retry, again] = useState(false);
  const acknowledged = useRef(false);
  const revision = useRef(0);

  const channel = useContext(ObservationContext);
  const [initiated, initiate] = useState<Reason>();
  const errors = useRef(0);
  const offered = useRef(new Set<Reason>());
  const returnedToWriting = useRef(false);
  const [independent, setIndependent] = useState(false);
  const origin = useRef<HTMLTextAreaElement | null>(null);
  const [idleOffer, setIdleOffer] = useState(false);
  const latest = useRef(card);
  latest.current = card;
  const anchor = useRef<HTMLDivElement>(null);
  const helper = questions[d.step];
  const chain = d.chains?.[d.step] || [];
  type Intent = "start" | "reader" | "reply" | "phrases" | "simplify";
  type Result = {
    action: DialogueAction;
    feedback: string;
    question: string;
    model: string;
    stop?: boolean;
  };
  const [notes, setNotes] = useState<string[]>([]);
  const [result, display] = useState<Result>();
  // A fast model can answer while the robot is still finishing its invitation.
  // Keep only the visible prompt. Never replay it after typing or dismissal.
  const readerSource = useRef<"question" | "chest" | undefined>(undefined);
  const pendingFeedback = useRef<{ result: Result; reaction?: ReturnType<typeof writingReaction> } | undefined>(undefined);
  useEffect(() => {
    const pending = pendingFeedback.current;
    if (!pending) return;
    const next = pending.result;
    if (quiet || response || !["logic", "resume", "phrases"].includes(mode) || next !== result || checking) {
      pendingFeedback.current = undefined;
      return;
    }
    if (pendingRobot || busy) return;
    pendingFeedback.current = undefined;
    if (next.action === "resume" || next.action === "phrases") {
      if (pending.reaction && next.action === "resume")
        latest.current.reactToAnswer(pending.reaction, false, next.feedback);
      else latest.current.guideVoice(next.action === "resume" ? "returning" : "phrases", next.feedback, readerSource.current);
      return;
    }
    const cue = next.action === "correct" ? "review_task" :
      d.step === 7 ? "logic" : ["read_help","story","draft","outline","model","point","example","explain","solo","identify","ending","revise"][d.step];
    latest.current.guideVoice(cue, next.question, readerSource.current);
  }, [mode, pendingRobot, busy, quiet, response, checking, result, d.step]);
  const [history, remember] = useState<{ question: string; answer: string }[]>(
    [],
  );
  const [failed, fail] = useState<Intent>();
  useEffect(() => {
    revision.current++;
    fail(undefined);
    comment("");
  }, [card.configVersion]);
  const inputRef = useRef<HTMLInputElement>(null);
  const useDraft = useRef(false);
  const question =
    result?.question ||
    (card.ai && d.step === 1
      ? "想一想，你最近用社交媒体和朋友做了什么？"
      : helper?.[mode === "contrast" ? 1 : 0]);

  function fresh(next: Mode, withDraft = false, preserve = false) {
    setIndependent(false);
    setNotes([]);
    useDraft.current = withDraft;
    setIdleOffer(false);
    initiate(undefined);
    errors.current = 0;
    acknowledged.current = false;
    remember([]);
    answer("");
    if (!preserve) change({ chains: {}, revision: undefined, submission: null });
    choose(
      next,
      !card.ai && next === "logic" && d.step === 7 ? "logic" : undefined,
    );
  }
  useEffect(() => {
    if (!checking && (mode === "logic" || mode === "contrast"))
      inputRef.current?.focus();
  }, [mode, checking]);
  useEffect(() => {
    revision.current++;
    display(undefined);
    remember([]);
    fail(undefined);
    comment("");
    if (mode === "resume" || mode === "phrases") set("ask");
  }, [card.ai]);

  const restoreFocus = useRef(false);
  useLayoutEffect(() => {
    if (mode !== "dismiss" || !restoreFocus.current) return;
    const fields = anchor.current
      ?.closest("article")
      ?.querySelectorAll("textarea");
    const field =
      origin.current ?? fields?.[d.step === 1 && d.story.trim() ? 1 : 0];
    field?.focus({ preventScroll: true });
    restoreFocus.current = false;
    field?.scrollIntoView({ block: "nearest" });
  }, [mode, d.step, d.story]);
  function returnToDraft() {
    returnedToWriting.current = true;
    if (mode === "ask") setIndependent(true);
    setIdleOffer(false);
    initiate(undefined);
    restoreFocus.current = true;
    choose("dismiss");
  }

  function wantPhrases() {
    if (!card.ai) return choose("phrases", "phrases");
    useDraft.current = true;
    void consult("phrases");
  }
  async function consult(intent: Intent, fallback?: string, source?: "question" | "chest") {
    if (checking) return;
    readerSource.current = source;
    const seq = ++revision.current;
    const llmOverride = buildLlmOverride(loadLlmConfig());
    const value = intent === "reply" ? response.trim() : "";
    const turns = intent === "start" || intent === "reader" ? [] : history;
    check(true);
    comment("");
    fail(undefined);
    function localReader() {
      if (intent !== "reader" || !fallback) return false;
      const local: Result = {model:"", action:"ask", question:fallback, feedback:"咱们先看当前这一步需要写清什么。"};
      pendingFeedback.current = {result: local};
      display(local);
      return true;
    }
    try {
      const res = await fetch("/api/social/guidance", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({
          section: d.step,
          answer: value,
          dialogue: {
            intent,
            history: turns.slice(-16),

            question:
              intent === "reply" || intent === "simplify" ? question : "",
            draft:
              d.step === 1 && !useDraft.current
                ? {}
                : {
                    story: d.story,
                    effect: d.effect,
                    stance: d.stance || "",
                    sentence: d.sentence,
                    current: d.texts[d.step] || "",
                    point: d.texts[5] || "",
                    example: d.texts[6] || "",
                    explanation: d.texts[7] || "",
                    secondParagraph: d.step >= 10 ? d.texts[8] || "" : "",
                    lastHint: d.revision
                      ? d.revision.feedback + " " + d.revision.question
                      : "",
                  },
            llmOverride,
          },
        }),
      });
      if (!res.ok) {
        const error = await res.json().catch(() => null);
        if (seq !== revision.current) return;
        if (localReader()) return;
        fail(intent);
        comment(
          typeof error?.detail === "string" && isSafeChineseErrorMessage(error.detail)
            ? error.detail.trim()
            : "请求失败，请检查本机服务。",
        );
        return;
      }
      const next: Result = await res.json();
      if (seq !== revision.current) return;
      const updated = value ? [...turns, { question, answer: value }] : turns;
      remember(updated);
      if (next.stop) {
        latest.current.guideVoice("phrases", next.feedback, source);
        setNotes([next.feedback]);
        answer("");
        returnToDraft();
        return;
      }
      if (value) errors.current = next.action === "correct" ? errors.current + 1 : 0;
      pendingFeedback.current = {
        result: next,
        reaction: value ? writingReaction(d.step, result?.action, next.action, updated.length) : undefined,
      };
      if (value && next.action !== "correct") {
        change({ chains: { ...d.chains, [d.step]: [...chain, value] } });
      }
      answer("");
      if (next.action === "resume" || next.action === "phrases") {
        setNotes((old) =>
          [
            ...old.filter((note) => note !== next.feedback),
            next.feedback,
          ].slice(-2),
        );
      }
      display(next);
      again(false);
      set(
        next.action === "resume"
          ? "resume"
          : next.action === "phrases"
            ? "phrases"
            : "logic",
      );
    } catch (e) {
      if (seq !== revision.current) return;
      if (localReader()) return;
      fail(intent);
      comment(
        e instanceof Error && e.message === "409"
          ? "尚未配置 API Key，请打开顶部「模型配置」。"
          : "模型未能返回有效反馈。请重试或检查模型配置，当前内容已保留。",
      );
    } finally {
      check(false);
    }
  }
  const [assessment, assess] = useState<Result>();
  const lastAssessment = useRef<Result | undefined>(undefined);
  const assessedField = useRef<HTMLTextAreaElement | null>(null);
  const editing = mode === "wait" || mode === "dismiss";
  const assessmentBox = useRef<HTMLDivElement>(null);
  useEffect(() => {
    if (assessment) assessmentBox.current?.scrollIntoView({ block: "nearest" });
  }, [assessment]);
  const [reviewState, reviewStatus] = useState("");
  useEffect(() => {
    const root = anchor.current?.closest("article");
    assess(undefined);
    if (
      !root ||
      !helper ||
      !card.ai ||
      busy ||
      quiet ||
      independent ||
      !editing
    )
      return;
    let timer = 0,
      pending: AbortController | undefined;
    function cancel() {
      clearTimeout(timer);
      pending?.abort();
      reviewStatus("");
    }
    function edit(e: Event) {
      const field = e.target;
      if (!(field instanceof HTMLTextAreaElement)) return;
      cancel();
      assess(undefined);
      if ((e as InputEvent).isComposing || !field.value.trim()) return;
      const value = field.value;
      const name =
        d.step === 1
          ? field === root?.querySelector("textarea")
            ? "经历"
            : "交流变化"
          : d.step === 2
            ? "中心句"
            : "英文正文";
      timer = window.setTimeout(async () => {
        if (
          field !== document.activeElement ||
          document.querySelector('.posePopup[aria-label="悟空写作帮助"]') ||
          document.hidden ||
          !document.hasFocus()
        )
          return;
        const { writing: w } = latest.current;
        const llmOverride = buildLlmOverride(loadLlmConfig());
        pending = new AbortController();
        const signal = pending.signal;
        reviewStatus("悟空正在检查" + name + "…");
        try {
          const res = await fetch("/api/social/guidance", {
            method: "POST",
            headers: { "Content-Type": "application/json" },
            signal,
            body: JSON.stringify({
              section: w.step,
              answer: "",
              dialogue: {
                intent: "review",
                draft: {
                  field: name,
                  current: value,
                  story: w.story,
                  effect: w.effect,
                  stance: w.stance || "",
                  sentence: w.sentence,
                  point: w.texts[5] || "",
                  example: w.texts[6] || "",
                  lastHint: w.revision?.feedback || "",
                  explanation: w.texts[7] || "",
                  secondParagraph: w.step >= 10 ? w.texts[8] || "" : "",
                },
                llmOverride,
              },
            }),
          });
          const data = await res.json();
          if (
            signal.aborted ||
            field.value !== value ||
            field !== document.activeElement
          )
            return;
          if (!res.ok || data.source !== "model") {
            reviewStatus(
              typeof data.detail === "string" && isSafeChineseErrorMessage(data.detail)
                ? data.detail.trim()
                : "本次未能检查，请重试。",
            );
            return;
          }
          reviewStatus("");
          assessedField.current = field;
          assess(data);
          lastAssessment.current = data;
          // Speak the coach’s feedback, never the student’s draft.
          latest.current.reactToAnswer(data.action === "resume" ? "nod" : "thinking", true, data.feedback);
        } catch {
          if (!signal.aborted) reviewStatus("检查失败，草稿已保留。");
        }
      }, 4000);
    }
    root.addEventListener("input", edit);
    root.addEventListener("compositionend", edit);
    root.addEventListener("compositionstart", cancel);
    root.addEventListener("focusout", cancel);
    window.addEventListener("blur", cancel);
    return () => {
      cancel();
      root.removeEventListener("input", edit);
      root.removeEventListener("compositionend", edit);
      root.removeEventListener("compositionstart", cancel);
      root.removeEventListener("focusout", cancel);
      window.removeEventListener("blur", cancel);
    };
  }, [
    card.ai,
    card.configVersion,
    busy,
    quiet,
    independent,
    editing,
    helper,
    d.step,
  ]);
  useLayoutEffect(() => {
    if (!channel || !helper) return;
    const valid = (field: Element) =>
      !quiet &&
      !independent &&
      !(returnedToWriting.current && editing) &&
      !busy &&
      !pendingRobot &&
      !checking &&
      document.activeElement === field &&
      !document.hidden &&
      document.hasFocus() &&
      anchor.current?.closest("article")?.contains(field);
    channel.reader = (question, source) => {
      if (!card.ai || checking || !editing) return false;
      fresh("logic", true, true);
      void consult("reader", question, source);
      return true;
    };
    channel.help = () => {
      if (d.revision && card.ai) {
        setIndependent(false);
        useDraft.current = true;
        remember([]);
        answer("");
        comment("");
        set("logic");
        display({
          action: "correct",
          feedback: d.revision.feedback,
          question: d.revision.question,
          model: d.submission?.model || "悟空",
        });
        return;
      }
      fresh("ask", true);
    };
    channel.independent = independent || (returnedToWriting.current && editing);
    channel.decline = () => {
      setIndependent(true);
      if (mode === "logic" || mode === "contrast") returnToDraft();
    };
    channel.fallbackHelp = (why, target) => {
      if (target instanceof HTMLTextAreaElement) {
        origin.current = target;
      }
      setIndependent(false);
      setIdleOffer(false);
      initiate(undefined);
      useDraft.current = true;
      set("logic");
      if (
        why === "draft" &&
        target === assessedField.current &&
        assessment?.question &&
        (assessment.action === "ask" || assessment.action === "correct")
      ) {
        display(assessment);
        remember([]);
        answer("");
        comment("");
        return;
      }
      void consult(
        why === "retry" || why === "unanswered" ? "simplify" : "start",
      );
    };
    channel.context = (reason, field, idle) => {
      if (!valid(field) || offered.current.has(reason)) return;
      if (
        reason === "draft" &&
        (assessedField.current !== field ||
          !assessment ||
          assessment.action === "resume" ||
          assessment.action === "phrases")
      )
        return;
      const review = reason === "draft" || (reason === "idle" && field === assessedField.current)
        ? assessment : result;
      return {
        reason,
        idle,
        draft: (reason === "draft" || field === inputRef.current
          ? field.value
          : d.step === 1
            ? [d.story, d.effect].join(" ")
            : d.step === 2
              ? d.sentence
              : d.texts[d.step] || d.texts[5] || ""
        ).slice(-280),
        question:
          reason === "draft"
            ? assessment?.question || ""
            : field === inputRef.current
              ? question || ""
              : "",
        answer: (history.at(-1)?.answer || "").slice(-160),
        feedback: (review?.feedback || "").slice(0, 180),
        review: review?.action === "phrases" ? undefined : review?.action,
      };
    };
    channel.offer = (reason, field) => {
      if (!valid(field) || offered.current.has(reason)) return false;
      offered.current.add(reason);
      setIdleOffer(reason === "idle");
      initiate(reason);
      set("ask");
      latest.current.talk("offer", false, offerLine(d.step, reason));
      return true;
    };
    return () => {
      delete channel.reader;
      delete channel.help;
      delete channel.independent;
      delete channel.decline;
      delete channel.fallbackHelp;
      delete channel.context;
      delete channel.offer;
    };
  });
  useEffect(() => {
    const root = anchor.current?.closest("article");
    if (!root || !helper) return;
    // A fresh interaction starts a new attempt. Restoring focus on dialog close
    // must not start a second camera session by itself.
    function rearm(e: Event) {
      const field = e.target;
      if (!(field instanceof HTMLTextAreaElement) || latest.current.quiet) return;
      if (e.type === "focusin" && (restoreFocus.current ||
          ((e as FocusEvent).relatedTarget as Element | null)?.closest?.("dialog,.posePopup"))) return;
      if (!returnedToWriting.current && !channel?.independent && !offered.current.size) return;
      offered.current.clear();
      returnedToWriting.current = false;
      setIndependent(false);
    }
    root.addEventListener("pointerdown", rearm, true);
    root.addEventListener("focusin", rearm, true);
    root.addEventListener("input", rearm, true);
    function focus(e: Event) {
      if (e.target instanceof HTMLTextAreaElement) {
        origin.current = e.target;
      }
    }
    function input(e: Event) {
      if (!(e.target instanceof HTMLTextAreaElement)) return;
      revision.current++;
      setIdleOffer(false);
      display(undefined);
      fail(undefined);
      comment("");
      set((old) =>
        old === "ask" ||
        old === "phrases" ||
        old === "resume" ||
        old === "logic" ||
        old === "contrast"
          ? "dismiss"
          : old,
      );
    }
    root.addEventListener("focusin", focus);
    root.addEventListener("input", input);
    return () => {
      revision.current++;
      root.removeEventListener("pointerdown", rearm, true);
      root.removeEventListener("focusin", rearm, true);
      root.removeEventListener("input", rearm, true);
      root.removeEventListener("focusin", focus);
      root.removeEventListener("input", input);
    };
  }, [helper]);
  useEffect(() => {
    if (quiet) {
      revision.current++;
      set("wait");
    }
  }, [quiet]);
  useEffect(() => {
    if (mode !== "ask") return;
    function escape(e: KeyboardEvent) {
      if (e.key === "Escape") returnToDraft();
    }
    document.addEventListener("keydown", escape);
    return () => document.removeEventListener("keydown", escape);
  }, [mode]);
  const issue =
    d.submission && d.submission.kind !== "pass" ? d.submission : null;
  const reviewBox = issue && (
    <div className="draftAssessment submissionReview" role="alert">
      <b>
        {
          {
            topic: "我们再看看题目",
            task: "还差一小步",
            logic: "把例子和想法连起来",
            language: "一起改改这句英语",
            pass: "已通过",
          }[issue.kind]
        }{" "}
        · {issue.model}
      </b>
      {issue.quote && (
        <p>
          <mark>{issue.quote}</mark>
        </p>
      )}
      <p>{issue.feedback}</p>
      <p>
        <strong>{issue.question}</strong>
      </p>
      {helper && card.ai && (
        <button
          type="button"
          disabled={busy || checking}
          onClick={() => {
            useDraft.current = true;
            display({ ...issue, action: "correct" });
            remember([]);
            answer("");
            comment("");
            set("logic");
          }}
        >
          跟悟空一起修改
        </button>
      )}
    </div>
  );
  if (!helper) return reviewBox;
  function choose(next: Mode, cue?: string, nod = false) {
    revision.current++;
    comment("");
    fail(undefined);
    display(undefined);
    again(false);
    set(next);
    if (cue) talk(cue, nod);
  }
  async function add() {
    if (checking || !response.trim()) return;
    if (card.ai) return consult("reply");
    const first = mode === "logic",
      seq = ++revision.current;
    check(true);
    try {
      const res = await fetch("/api/social/guidance", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({
          section: d.step,
          answer: response.trim(),
          first: first ? "" : chain[0],
          retry,
          context:
            d.step === 7 ? [d.texts[5], d.texts[6]] : [d.story, d.effect],
        }),
      });
      if (!res.ok) throw Error();
      const { accepted, cue, corrected } = await res.json();
      if (seq !== revision.current) return;
      if (!accepted) {
        const resource = card.currentStep.widgetProps as {
          lines: Record<string, string>;
        };
        comment(resource.lines[cue]);
        again(true);
        talk(cue);
        return;
      }
      change({
        chains: {
          ...d.chains,
          [d.step]: first ? [response.trim()] : [chain[0], response.trim()],
        },
      });
      comment("");
      again(false);
      answer("");
      const nod = corrected && !acknowledged.current;
      if (nod) {
        acknowledged.current = true;
      }
      if (d.step !== 7) latest.current.reactToAnswer(nod ? "nod" : "smile");
      choose(
        first ? "contrast" : "resume",
        d.step === 7 ? cue : undefined,
        nod,
      );
    } catch {
      comment("没有收到反馈，请重试。你的回答还在。");
    } finally {
      check(false);
    }
  }
  return (
    <div
      role={mode === "ask" ? "dialog" : undefined}
      aria-label={mode === "ask" ? "悟空询问是否需要帮助" : undefined}
      data-independent={independent}
      className={"coach " + mode}
      ref={anchor}
      aria-live="polite"
    >
      {mode === "wait" || mode === "dismiss" ? (
        <>
          {reviewBox}
          {card.ai && !quiet && !independent && reviewState && (
            <small role="status">{reviewState}</small>
          )}
          {card.ai && !quiet && !independent && assessment && (
            <div
              ref={assessmentBox}
              className="draftAssessment"
              data-action={assessment.action}
              role="status"
            >
              <b>
                {assessment.action === "resume"
                  ? "这部分写对了"
                  : assessment.action === "correct"
                    ? "这里需要调整"
                    : "再补充一点"}
              </b>
              <p>{assessment.feedback}</p>
              {assessment.action !== "resume" && (
                <>
                  <p>{assessment.question}</p>
                  <button
                    onClick={() => {
                      useDraft.current = true;
                      display(assessment);
                      remember([]);
                      answer("");
                      comment("");
                      assess(undefined);
                      set("logic");
                    }}
                  >
                    回答这个问题
                  </button>
                </>
              )}
            </div>
          )}
          {mode === "dismiss" && !quiet && (
            <button onClick={() => fresh("ask", true)}>再次求助</button>
          )}
          {!quiet &&
            card.ai &&
            d.step === 1 &&
            !d.effect.trim() &&
            d.story.trim() && (
              <button
                className="primary"
                disabled={checking || busy}
                onClick={() => {
                  fresh("ask", true);
                  void consult("start");
                }}
              >
                让悟空追问
              </button>
            )}
        </>
      ) : (
        <GuidancePanel inline={mode === "ask"} close={returnToDraft}>
          {mode === "ask" && (
            <strong className="offerTitle">悟空 · 写作陪伴</strong>
          )}
          {initiated && mode === "ask" && (
            <small>
              {
                {
                  idle: "停了一会儿，需要一起想想吗？",
                  draft: "刚才这句还有一点可以调整，需要一起看看吗？",
                  duplicate: "好像有一段写了两遍，要一起读一读吗？",
                  erased: "刚才改了几次，要一起想想怎么写吗？",
                  blank: "第二段，想一起找个新想法吗？",
                  retry: "要把这一步拆小一点吗？",
                  unanswered: "需要我换个问法吗？",
                }[initiated]
              }
            </small>
          )}
          {mode !== "ask" && (
            <small style={{ width: "100%" }}>
              {card.ai
                ? checking
                  ? "悟空正在思考…"
                  : result
                    ? result.model ? "模型回复 · " + result.model : "模型暂不可用，使用本地读者提示"
                    : "模型陪写"
                : "规则引导"}
            </small>
          )}
          {result && mode !== "ask" && (
            <p>
              {result.action === "correct" && <strong>再想一想</strong>}
              {result.feedback}
            </p>
          )}
          <b>
            {mode === "ask" && idleOffer
              ? offerLine(d.step, initiated)
              : mode === "ask" && initiated
                ? "你可以选一种帮助，也可以继续自己写。"
                : result
                  ? result.action === "resume"
                    ? "可以回到写作了"
                    : result.question
                  : mode === "ask"
                    ? "需要一起想一想吗？"
                    : mode === "phrases"
                      ? "试试这些表达"
                      : mode === "resume"
                        ? "把刚才想到的写下来吧"
                        : question}
          </b>
          {mode === "ask" && (
            <div className="actions">
              {initiated && <HelpVoice />}
              <button data-choice="yes"
                disabled={checking}
                onClick={() => {
                  if (!card.ai) return fresh("logic");
                  if (initiated === "draft" && lastAssessment.current) {
                    useDraft.current = true;
                    display(lastAssessment.current);
                    remember([]);
                    answer("");
                    comment("");
                    set("logic");
                    return;
                  }
                  set("logic");
                  useDraft.current = true;
                  void consult(
                    initiated === "retry" || initiated === "unanswered"
                      ? "simplify"
                      : "start",
                  );
                }}
              >
                {idleOffer
                  ? "需要"
                  : card.ai
                    ? initiated === "retry" || initiated === "unanswered"
                      ? "需要，换个简单问法"
                      : "需要，帮我理思路"
                    : "帮我理思路"}
              </button>
              {!idleOffer && (
                <button disabled={checking} onClick={wantPhrases}>
                  给我英文表达
                </button>
              )}
            </div>
          )}
          {(mode === "logic" || mode === "contrast") && (
            <>
              <input
                ref={inputRef}
                data-writing-guide={errors.current >= 2 ? "retry" : "unanswered"}
                onKeyDown={(e) => {
                  if (
                    e.key === "Enter" &&
                    !e.nativeEvent.isComposing &&
                    e.keyCode !== 229 &&
                    !e.repeat
                  ) {
                    e.preventDefault();
                    void add();
                  }
                }}
                aria-label="我的思路"
                value={response}
                maxLength={160}
                disabled={checking}
                onChange={(e) => answer(e.target.value)}
                placeholder="只写一个想法，中英文都可以"
              />
              <small style={{ width: "100%" }}>
                {response.trim()
                  ? "按回车或点击下方按钮提交"
                  : "输入后按回车提交"}
              </small>
              {feedback && (
                <div className="inlineNote" role="alert">
                  {feedback}
                </div>
              )}
              <button
                className="primary"
                disabled={checking || !response.trim()}
                onClick={add}
              >
                {checking
                  ? "检查中…"
                  : card.ai
                    ? "发送给悟空"
                    : retry
                      ? "改好再试"
                      : mode === "logic"
                        ? "接着想"
                        : "整理思路"}
              </button>
            </>
          )}
          {mode === "phrases" && !result && <p>{phrases[d.step]}</p>}
          {mode === "resume" && (
            <button disabled={checking} onClick={wantPhrases}>
              再给我英文表达
            </button>
          )}
          {failed && failed !== "reply" && mode !== "logic" && (
            <div role="alert" className="inlineNote">
              {feedback}
            </div>
          )}
          {mode === "logic" && (
            <button disabled={checking} onClick={wantPhrases}>
              给我英文表达
            </button>
          )}
          {mode === "logic" && card.ai && (
            <button disabled={checking} onClick={() => consult("simplify")}>
              换个简单问法
            </button>
          )}
          {mode !== "ask" && (
            <button disabled={checking} onClick={() => fresh("logic")}>
              重新开始引导
            </button>
          )}
          <button data-choice="no" onClick={returnToDraft}>
            {mode === "ask" ? "我想自己写" : "回到写作"}
          </button>
        </GuidancePanel>
      )}
      {mode === "dismiss" && notes.length > 0 && (
        <div className="inlineNote">
          <b>写作提示</b>
          {notes.map((note) => (
            <p key={note}>{note}</p>
          ))}
          {card.ai && <button disabled={checking} onClick={wantPhrases}>给我英文表达</button>}
          <button onClick={() => setNotes([])}>收起提示</button>
        </div>
      )}
      {chain.length > 0 && <p>我的想法　{chain.join(" → ")}</p>}
      {card.ai && history.length > 0 && (
        <details style={{ width: "100%" }}>
          <summary>回看对话 · {history.length} 轮</summary>
          {history.map((turn, i) => (
            <p key={i}>
              {turn.question}
              <br />
              我：{turn.answer}
            </p>
          ))}
        </details>
      )}
      {pendingRobot && mode !== "ask" && <small>悟空正在回应</small>}
      {busy && <small>正在检查</small>}
    </div>
  );
}
