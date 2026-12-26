import HelpVoice from "./HelpVoice";
import { WritingObserver } from "../agent/writingObserver";
import { createPortal } from "react-dom";
import { useContext } from "react";
import {
  ObservationContext,
  type LearningEvent,
  type Reason,
} from "../agent/learningSupport";
import { useEffect, useRef, useState } from "react";
import { Camera, MessageCircle } from "lucide-react";
import type { FaceLandmarker, PoseLandmarker } from "@mediapipe/tasks-vision";
import { buildLlmOverride, loadLlmConfig } from "../agent/llmClient";
import { toFriendlyMessage } from "../api/backendClient";
import { offerLine } from "../agent/reader";
import { limit, pose, shoulders, HandObservation, VisionObserver, type Pose } from "../agent/visionObserver";

const labels = {
  hands_up: "双手举过肩膀",
  away: "未检测到人",
  look_away: "持续转头",
  posture_tilt: "头部侧倾",
};
const headers = { "X-Classroom": "social", "Content-Type": "application/json" };
type Props = {
  step: number;
  ai: boolean;
  connected: boolean;
  quiet: boolean;
  busy: boolean;
  speaking: boolean;
  revision?: {feedback: string; question: string};
  configure: () => void;
  allowed: () => boolean;
  askIfUnsure: () => void;
  remind: (cue: string) => void;
};
type Sample =
  | NonNullable<ReturnType<VisionObserver["update"]>>
  | { signal: "hands_up"; seconds: number }
  | { signal: "away"; tracked: true; seconds: number };
async function consult(
  sample: Sample | { signal: "neutral"; seconds: number },
  idle: number,
  step: number,
  signal: AbortSignal,
  evidence: Record<string, number|string|boolean>,
  context?: LearningEvent,
) {
  const llmOverride = buildLlmOverride(loadLlmConfig());
  const res = await fetch("/api/social/vision/judge", {
    method: "POST",
    headers,
    signal,
    body: JSON.stringify({
      ...sample,
      ...evidence,
      context,

      idle,
      step,
      llmOverride,
    }),
  });
  const data = await res.json();
  if (!res.ok)
    throw Error(typeof data.detail === "string" ? data.detail : "模型不可用");
  return data;
}
export default function WritingVision(props: Props) {
  // WritingVision is keyed by lesson and settings in Writing.tsx.
  const reference = useRef<{pose: Pose; at: number} | null>(null);
  useEffect(() => { if (!props.connected) reference.current = null; }, [props.connected]);
  const channel = useContext(ObservationContext);
  const [images] = useState(() => sessionStorage.getItem("writing.dsImages") === "1");
  const [paused] = useState(
    () => sessionStorage.getItem("writing.visionPaused") === "1",
  );
  const [running, live] = useState(false);
  const [status, setStatus] = useState("");
  const [direct, setDirect] = useState(false);
  const [popup, show] = useState(false);
  const [evidence, describe] = useState("");
  const [shots, showShots] = useState<string[]>([]);
  const [trigger, explainTrigger] = useState("");
  const preview = useRef<HTMLCanvasElement>(null);
  const decision = useRef<((accept: boolean) => void) | undefined>(undefined);
  const lastOffer = useRef(-Infinity);
  const dismiss = useRef(() => {});
  const latest = useRef(props);
  latest.current = props;

  const readingOnly = props.step === 4 || props.step === 9;
  const armed =
    !readingOnly &&
    props.connected &&
    props.step < 12 &&
    !props.quiet &&
    !props.busy;
  const delay = 20;
  const cooldown = useRef(new WeakMap<Element, number>());
  useEffect(() => {
    live(false);
    setStatus("");
    show(false);
    setDirect(false);
    if (!armed) {
      if (props.quiet || props.busy || readingOnly || props.step === 12) return;
      let timer = 0;
      function cancel() {
        clearTimeout(timer);
        setStatus("");
      }
      function diagnose() {
        cancel();
        const target = document.activeElement;
        if (
          !(target instanceof HTMLTextAreaElement || target instanceof HTMLInputElement) ||
          !target.matches('[data-testid="writing-card"] textarea, [data-testid="writing-card"] .readingFields input')
        )
          return;
        timer = window.setTimeout(() => {
          if (
            document.activeElement !== target ||
            !document.hasFocus() ||
            document.hidden
          )
            return;
          setStatus(
            [!props.connected && "请先连接悟空", !props.ai && "模型陪写未启用", paused && "已暂停取景"]
              .filter(Boolean).join(" · ") + "，本次不取景",
          );
        }, 1500);
      }
      diagnose();
      document.addEventListener("focusin", diagnose);
      document.addEventListener("input", diagnose);
      document.addEventListener("focusout", cancel);
      return () => {
        cancel();
        document.removeEventListener("focusin", diagnose);
        document.removeEventListener("input", diagnose);
        document.removeEventListener("focusout", cancel);
      };
    }
    let timer = 0,
      deadline = 0;
    let controller: AbortController | undefined;
    let detector: FaceLandmarker | undefined;
    let body: PoseLandmarker | undefined;
    let hands = new HandObservation();
    let evidenceMode: "face" | "shoulders" | "inclined" = "face";
    let summary = { validFrames:0, shoulderFrames:0, inclinedFrames:0, reused:false };
    function release() {
      detector?.close();
      detector = undefined;
      body?.close();
      body = undefined;
    }
    let field: HTMLInputElement | HTMLTextAreaElement | undefined;
    let lastInput = 0;
    let reason: Reason = "draft";

    let frames = 0;
    let guidance = "";
    let calibrated = false;
    let singleFrames = 0;
    let hideStatus = 0,
      notice = 0;
    function draftContext(target: HTMLInputElement | HTMLTextAreaElement, idle: number): LearningEvent | undefined {
      if (!target.value.trim()) return;
      const issue = latest.current.revision;
      const invalid = props.step === 0 && target.getAttribute("aria-invalid") === "true";
      if (invalid || (props.step === 11 && issue)) {
        const hint = document.getElementById(target.getAttribute("aria-describedby") || "");
        return {reason:"draft", idle, review:"correct", draft:target.value.slice(-280),
          question:target.getAttribute("aria-label") || issue?.question || "",
          feedback:(invalid ? hint?.textContent || "" : issue?.feedback || "").slice(0,180), answer:""};
      }
      return channel?.context?.("draft",target,idle);
    }
    function learningContext(target:HTMLInputElement | HTMLTextAreaElement, idle:number): LearningEvent | undefined {
      if (reason === "idle") {
        const issue = draftContext(target,idle);
        if (issue) return issue;
      }
      return channel?.context?.(reason,target,idle) ?? {
        reason, idle, draft:target.value.slice(-280),
        question:target.getAttribute("aria-label") || "",answer:"",feedback:""
      };
    }
    const eligible = () =>
      field &&
      document.activeElement === field &&
      field.matches(":enabled") &&
      latest.current.allowed();

    function offerHelp(message: string) {
      if (!eligible()) return stop();
      const target = field;
      const priorReason = reason;
      stop(message);

      if (target && !channel?.independent) {
        clearTimeout(hideStatus);
        const now = performance.now();
        if (now - lastOffer.current >= 45000) {
          lastOffer.current = now;
          latest.current.askIfUnsure();
        }
        decision.current = (accept) => {
          if (!target.isConnected || !target.matches(":enabled")) return stop();
          target.focus({ preventScroll: true });
          stop();
          cooldown.current.set(target, performance.now() + 45000);
          if (!accept) {
            channel?.decline?.();
            return;
          }
          if (channel?.fallbackHelp) {
            channel.fallbackHelp(priorReason, target);
            return;
          }
          const hints: Record<string, string> = {
            主题: "看看 such as 前面的词组。微信和抖音属于哪一类平台？",
            对象: "看第一句。students 是学生，前面哪个词告诉你他们上什么学？",
            讨论范围: "读一读问句。their 后面的词说的是生活的哪一方面？",
            全文篇幅:
              "最后一句里，at least 是至少，no more than 是最多。找出后面的两个数吧。",
          };
          const hint =
            hints[target.getAttribute("aria-label") || ""] ||
            "先读首段和结尾。你的建议能帮到开头说的朋友吗？再看看中间两件小事，讲清原因了吗？";
          setDirect(priorReason === "erased");
          show(true);
          describe(
            "悟空 · " + (latest.current.step === 0 ? "审题提示" : "修订提示"),
          );
          setStatus(hint);
        };
      }
    }
    function stop(message = "") {
      decision.current = undefined;
      setDirect(false);
      clearTimeout(timer);
      clearTimeout(deadline);
      clearTimeout(hideStatus);
      clearTimeout(notice);
      controller?.abort();
      controller = undefined;
      release();

      field = undefined;
      live(false);
      setStatus(message);
      if (message)
        hideStatus = window.setTimeout(() => {
          setStatus("");
          showShots([]);
          show(false);
        }, 9000);
      else {
        showShots([]);
        show(false);
        describe("");
      }
    }
    const cancel = () => stop();
    dismiss.current = cancel;
    const escape = (e: KeyboardEvent) => {
      if (e.key === "Escape") cancel();
    };
    const inObservationUI = (node: EventTarget | null) =>
      node instanceof Element && !!node.closest(".posePopup, .visionActive");
    function leave(e: FocusEvent) {
      if (decision.current && inObservationUI(e.relatedTarget)) return;
      cancel();
    }
    // All lesson fields use one clock. A review response is not student activity.
    const edits = new WritingObserver();
    const selector = '[data-testid="writing-card"] textarea, [data-testid="writing-card"] .readingFields input, input[data-writing-guide]';
    let current: HTMLInputElement | HTMLTextAreaElement | undefined;
    let composing = false;
    function edit(e: Event) {
      // A pointerup on the settings button must not dismiss the banner before click.
      if (inObservationUI(e.target) || (e instanceof KeyboardEvent && e.key === "Escape")) return;
      const target = document.activeElement;
      if (!(target instanceof HTMLInputElement || target instanceof HTMLTextAreaElement) ||
          !target.matches(selector) || document.hidden) return;
      stop();
      if (target !== current || e.type === "focusin") {
        current = target;
        edits.reset(target.value);
        composing = false;
      }
      if (e.type === "compositionstart") composing = true;
      if (e.type === "compositionend") composing = false;
      if (composing || (e as InputEvent).isComposing) return;
      lastInput = performance.now();
      if (e.type === "input" || e.type === "compositionend") edits.edit(target.value,lastInput);
      field = target;
      reason = edits.repeated(lastInput) ? "erased"
        : edits.hasDuplicate() ? "duplicate"
        : target.dataset.writingGuide === "retry" ? "retry"
        : target.dataset.writingGuide ? "unanswered"
        : props.step === 8 && !target.value.trim() ? "blank" : "idle";
      if (reason !== "erased" && (paused || !props.ai)) {
        timer = window.setTimeout(() => {
          if (eligible()) setStatus((paused ? "已暂停取景" : "模型陪写未启用") + "，本次不取景");
        },1500);
        return;
      }
      const seconds = reason === "erased" ? 1.5 : reason === "duplicate" ? 6 : reason === "retry" ? 15 : delay;
      const remaining = Math.max(seconds * 1000, (cooldown.current.get(target) || 0) - lastInput);
      timer = window.setTimeout(begin, remaining);
      const due = lastInput + remaining;
      function countdown() {
        const left = Math.ceil((due - performance.now()) / 1000);
        if (left <= 0 || !eligible()) return;
        // The coach may be rearming after the student returned from help.
        if (channel?.independent) {
          notice = window.setTimeout(countdown, 500);
          return;
        }
        const why = reason === "duplicate" ? "重复输入" : "停笔";
        const cooling = left > seconds;
        setStatus((cooling ? "观察冷却中" : why) + " · " + left + " 秒后悟空将取景，继续输入可取消");
        notice = window.setTimeout(countdown, Math.max(1, Math.ceil(due - performance.now() - (left - 1) * 1000)));
      }
      if (reason !== "erased") notice = window.setTimeout(countdown, 0);
    }
    function begin() {
      if (!eligible() || !field || channel?.independent) return stop();
      if (latest.current.speaking) {
        if (reason !== "erased") setStatus("悟空说完这句话就开始观察");
        timer = window.setTimeout(begin,500);
        return;
      }
      const remaining = (field && cooldown.current.get(field) || 0) - performance.now();
      if (remaining > 0) {
        timer = window.setTimeout(begin, Math.ceil(remaining));
        return;
      }
      edits.reset(field.value);
      if (reason === "erased") {
        if (performance.now() - lastOffer.current < 45000) return stop();
        offerHelp("刚才你改了几次。");
        if (decision.current) {
          setDirect(true);
          showShots([]);
          describe("");
          explainTrigger("");
          show(true);
        }
        return;
      }
      if (paused || !props.ai) return stop();
      hands = new HandObservation();
      evidenceMode = "face";
      summary = {validFrames:0, shoulderFrames:0, inclinedFrames:0, reused:false};
      frames = 0;
      singleFrames = 0;
      guidance = "按平时的姿势读题就好。";
      calibrated = false;
      explainTrigger({
        idle:`作答框连续 ${delay} 秒没有操作`, blank:`第二段连续 ${delay} 秒没有操作`,
        duplicate:"重复输入后停笔 6 秒",
        draft:"收到修改提示后停笔 " + delay + " 秒", erased:"连续删改",
        retry:"连续两次需要修改后停顿 15 秒", unanswered:`引导框连续 ${delay} 秒没有操作`,
      }[reason]);
      showShots([]);
      show(true);
      describe("");
      controller = new AbortController();
      const signal = controller.signal;
      deadline = window.setTimeout(() => images ? offerHelp("取景超时，未上传照片。") : finish(signal), 18000);
      live(true);
      if (images) void captureImages(signal);
      else void start(signal);
    }
    async function finish(
      signal: AbortSignal,
      observation?: Sample | { signal: "neutral"; seconds: number },
    ) {
      if (signal.aborted) return;
      if (!eligible()) return stop();
      if (!observation) {
        describe(
          "本机识别 · 共 " +
            frames +
            " 帧，单人有效 " +
            singleFrames +
            " 帧 · " +
            (calibrated ? "已校准" : "未校准"),
        );
        return offerHelp(
          !frames
            ? "未收到画面，请检查悟空连接和相机权限。未请求大模型。"
            : "本轮不作姿态判断，未请求大模型。" + guidance,
        );
      }
      describe(
        (observation.signal === "neutral"
          ? ({face:"头部位置平稳", shoulders:"肩部可见", inclined:"头部俯仰"}[evidenceMode])
          : labels[observation.signal]) +
          "持续 " +
          observation.seconds +
          " 秒 · " +
          frames +
          " 帧" + (hands.frames ? " · 双手可见 " + hands.frames + " 帧" : " · 未同时看清双手"),
      );
      clearTimeout(timer);
      clearTimeout(deadline);
      release();
      live(false);
      deadline = window.setTimeout(
        () => offerHelp("已停止取景，模型判断超时。"),
        26000,
      );
      const idle = Math.min(
        600,
        Math.floor((performance.now() - lastInput) / 1000),
      );
      const context = observation.signal === "neutral" && field ? learningContext(field,idle) : undefined;
      setStatus(
        context
          ? "已停止取景 · 正在看看需不需要给你提示"
          : "已停止取景 · 正在查看刚才的观察结果",
      );
      try {
        const data = await consult(
          observation,
          idle,
          latest.current.step,
          signal,
          { ...summary, evidenceMode, frames, bothHandFrames:hands.frames, raisedFrames:hands.consecutive },
          context,
        );
        if (signal.aborted) return;
        if (!eligible()) return stop();
        const name = data.model || "本地";
        if (observation.signal === "hands_up") {
          if (data.source === "model" && data.decision === "offer")
            return offerHelp(name + " · 看到你举起了双手。你可以自己选。");
          if (field) cooldown.current.set(field, performance.now() + 15000);
          return stop(name + " · 看到双手举起，先等一等。");
        }
        if (
          observation.signal !== "neutral" &&
          data.source === "model" &&
          data.decision === "remind"
        ) {
          const tips = {
            away: "暂时离开画面，准备好再继续",
            look_away: "准备好后回到屏幕",
            posture_tilt: "放松肩膀，调整坐姿",
          };
          if (field) cooldown.current.set(field, performance.now() + 45000);
          if (observation.signal === "look_away" && field && !channel?.independent &&
              performance.now() - lastOffer.current >= 45000) {
            return offerHelp(name + " · 刚才你转头了一会儿。草稿还在这里。");
          }
          stop(name + " · " + tips[observation.signal]);
          latest.current.remind(
            observation.signal === "away" ? "look_away" : observation.signal,
          );
          return;
        }
        if (
          context &&
          field &&
          data.source === "model" &&
          data.checked &&
          data.decision === "offer"
        ) {
          if (!channel?.offer)
            return offerHelp(name + " · 这一步可以先看看提示。");
          const target = field;
          const message = {
            draft: "收到修改提示后停笔",
            idle: "停笔了一会儿",
            blank: "第二段还没开始写",
            retry: "还在试着修改",
            duplicate: "重复输入后停顿",
            erased: "反复删改后停顿",
            unanswered: "刚才的问题还没回答",
          }[reason];
          setStatus(
            name + " · " + message + "，准备询问是否需要帮助。",
          );
          clearTimeout(deadline);
          timer = window.setTimeout(() => {
            if (signal.aborted || !eligible()) return stop();
            stop();
            if (channel?.offer?.(reason, target))
              cooldown.current.set(target, performance.now() + 45000);
          }, 1600);
          return;
        }
        if (data.decision === "wait" && !data.checked) {
          if (field) cooldown.current.set(field, performance.now() + 15000);
          return stop(name + " · 继续等待，不打断你。");
        }
        if (!data.checked)
          return offerHelp(name + " · 这次我没看清，你可以自己选。");
        if (field) cooldown.current.set(field, performance.now() + 15000);
        stop(name + " · 仅凭姿势无法判断是否在写，先不打扰。");
      } catch (err) {
        if (!signal.aborted) {
          const msg = toFriendlyMessage(err);
          if (msg) offerHelp("判断请求失败 · " + msg);
        }
      }
    }
    // This path deliberately does not start a local face or pose detector.
    async function captureImages(signal: AbortSignal) {
      const cfg = loadLlmConfig();
      if (cfg.apiKey && (!/^https:\/\/api\.deepseek\.com(\/v1)?\/?$/.test(cfg.apiBaseUrl)
          || cfg.model !== "deepseek-flash"))
        return stop("未上传图片。请在模型配置选择官方 DeepSeek 接口和 deepseek-flash。");
      const photos: string[] = [];
      const canvas = document.createElement("canvas");
      const ctx = canvas.getContext("2d");
      const ready = () => eligible() && !latest.current.speaking &&
        sessionStorage.getItem("writing.dsImages") === "1";
      async function snap() {
        if (signal.aborted) return;
        if (!ready()) return stop();
        try {
          const res = await fetch("/api/social/vision/frame", {
            method:"POST", headers, signal, cache:"no-store",
          });
          if (!res.ok || !ctx) throw Error("无法读取悟空摄像头");
          const picture = await createImageBitmap(await res.blob());
          try {
            if (signal.aborted) return;
            if (!ready()) return stop();
            const ratio = Math.min(1,640/Math.max(picture.width,picture.height));
            canvas.width = Math.max(1,Math.round(picture.width*ratio));
            canvas.height = Math.max(1,Math.round(picture.height*ratio));
            ctx.drawImage(picture,0,0,canvas.width,canvas.height);
            preview.current?.getContext("2d")?.drawImage(picture,0,0,320,240);
            photos.push(canvas.toDataURL("image/jpeg",.8).split(",")[1]);
          } finally { picture.close(); }
          showShots(photos.map(jpeg => "data:image/jpeg;base64,"+jpeg));
          frames = photos.length;
          describe("悟空摄像头 · 已采集 " + frames + "/3 张");
          if (frames < 3) {
            timer = window.setTimeout(snap,2000);
            return;
          }
          clearTimeout(deadline);
          live(false);
          const idle = Math.min(600, Math.floor((performance.now()-lastInput)/1000));
          const context = field ? learningContext(field,idle) : undefined;
          const llmOverride = buildLlmOverride(cfg);
          setStatus("取景已停止 · DeepSeek 正在对比 3 张照片");
          deadline = window.setTimeout(()=>offerHelp("图片判断超时，可以自己选择。"),26000);
          const response = await fetch("/api/social/vision/snapshots",{
            method:"POST",signal,cache:"no-store",headers:{...headers,"X-Vision-Mode":"deepseek-images"},
            body:JSON.stringify({images:photos,context,idle,step:latest.current.step,
              llmOverride}),
          });
          photos.length = 0;
          if (signal.aborted) return;
          if (!ready()) return stop();
          const result = await response.json();
          if (!response.ok) throw Error(typeof result.detail === "string" ? result.detail : "图片判断失败");
          const handLabels: Record<string,string> = {raised:"双手举起",clasped:"双手交握",visible:"双手可见",partial:"部分可见",unknown:"看不清手"};
          const sceneLabels: Record<string,string> = {desk:"面向桌面或屏幕",paper:"低头看书或纸张",turned:"转向别处",empty:"未看到人",multiple:"多人入镜",obscured:"画面有遮挡",unclear:"看不清场景"};
          describe("DeepSeek 看图 · " + sceneLabels[result.scene] + " · " +
            result.hands.map((h:string)=>handLabels[h]).join(" → "));
          const explanations: Record<string,string> = {
            raised:"几张照片里，你都举起了双手。",
            clasped:"停笔后，后两张照片里你的双手握在一起。",
            turned:"你停了一会儿，刚才也换了看的方向。",
            unclear:"画面看不清，你可以自己选。",
            paper:"看起来你在对照材料。慢慢读，我等你。",
            no_repeat:"只短暂举手或最后一张已放下，先不打扰。",
            no_single_person:"没有看清单独一位同学，暂不判断。",
            inactive:"这次没有满足提示条件。",
            support_unavailable:"已读到画面，草稿分析没有完成。你可以自己选。",
          };
          if (result.decision === "offer" || result.decision === "uncertain")
            return offerHelp(explanations[result.reason] || "结合刚才的试写，看看是否需要提示。");
          if (field) cooldown.current.set(field,performance.now()+15000);
          stop(explanations[result.reason] || "结合刚才的作答，先留点时间给你。");
        } catch (err) {
          if (!signal.aborted) {
            const msg = toFriendlyMessage(err);
            if (msg) offerHelp("本轮没有得到看图结果 · " + msg);
          }
        }
      }
      setStatus("准备采集 3 张照片发送给 DeepSeek");
      await snap();
    }
    async function start(signal: AbortSignal) {
      const previous = reference.current;
      const tracker = new VisionObserver(previous && performance.now()-previous.at < 600000
        ? previous.pose : undefined);
      let bodySince = 0, seenHere = false, previousIncline = false;
      let missingSince = 0,
        lastFrame = 0;
      let normalSince = 0,
        failures = 0;
      async function tick() {
        if (signal.aborted || !detector) return;
        if (!eligible()) return stop();
        try {
          const r = await fetch("/api/social/vision/frame", {
            method: "POST",
            headers,
            signal,
            cache: "no-store",
          });
          if (signal.aborted) return;
          if (r.status === 403)
            return offerHelp("无线摄像头授权失败，请检查悟空配对。未请求大模型。");
          if (!r.ok) throw Error("无法读取悟空画面");
          const picture = await createImageBitmap(await r.blob());
          let event: Sample | null;
          const now = performance.now();
          try {
            if (signal.aborted) return;
            if (!eligible()) return stop();
            frames++;
            preview.current
              ?.getContext("2d")
              ?.drawImage(picture, 0, 0, 320, 240);
            const output = detector.detectForVideo(picture, now);
            let people: ReturnType<PoseLandmarker["detect"]>["landmarks"] = [];
            if (body) {
              try { people = body.detectForVideo(picture,now).landmarks; }
              catch { body.close(); body = undefined; }
            }
            const multiple = output.faceLandmarks.length > 1 || people.length > 1;
            const present = !multiple && shoulders(people);
            if (present) summary.shoulderFrames++;
            const gesture = hands.update(multiple ? [] : people, now);
            if (gesture.sustained)
              return finish(signal, {signal:"hands_up", seconds:gesture.seconds});
            const sample =
              !multiple && output.faceLandmarks.length === 1
                ? pose(
                    output.facialTransformationMatrixes[0]?.data ?? [],
                    output.faceLandmarks[0],
                  )
                : null;
            if (multiple) seenHere = false;
            if (lastFrame && now - lastFrame > 1800) {
              bodySince = 0;
              missingSince = 0;
              normalSince = 0;
            }
            lastFrame = now;
            if (present && !sample && !gesture.raised) {
              bodySince ||= now;
              if (now-bodySince >= 4000) {
                evidenceMode = "shoulders";
                return finish(signal,{signal:"neutral",seconds:4});
              }
            } else bodySince = 0;
            if (output.faceLandmarks.length === 0 && !people.length && seenHere && !tracker.reading) {
              missingSince ||= now;
              if (now - missingSince >= 8000)
                return finish(signal, {
                  signal: "away",
                  tracked: true,
                  seconds: Math.floor((now - missingSince) / 1000),
                });
            } else missingSince = 0;
            if (sample) singleFrames++;
            event = tracker.update(sample, now);
            calibrated = !!tracker.base;
            summary.validFrames = singleFrames;
            if (sample && tracker.base) {
              seenHere = true;
              summary.reused = tracker.reused;
              if (!event && !tracker.reading && !tracker.reused && !normalSince)
                reference.current = {pose:tracker.base, at:now};
              if (tracker.reading) summary.inclinedFrames++;
            }
            guidance =
              multiple
                ? "请让画面里只保留一人。"
                : present && !sample ? "能看到肩膀，保持自然坐姿就好。"
                : !output.faceLandmarks.length
                  ? "没有看到完整人脸。请老师帮忙看看光线和位置。"
                  : !sample
                    ? "面部特征不清。请老师帮忙看看画面。"
                    : !tracker.base && Math.abs(sample.yaw) > 55
                      ? "角度有点偏，可以继续自然读写。"
                      : !tracker.base && Math.abs(sample.tilt) > 22
                        ? "头部或相机倾斜。请老师看看悟空有没有放平。"
                        : tracker.base
                          ? "姿态变化时间不够长。请保持自然坐姿几秒。"
                          : "按平时的姿势读题就好。";
            if (!sample || event) normalSince = 0;
            const reason =
              multiple
                ? "多人入镜"
                : !sample
                  ? (present ? "检测到肩部" : "未稳定识别单人")
                  : !tracker.base
                    ? "正在适应你的坐姿"
                    : tracker.reused ? "已沿用本课坐姿" : "已适应当前坐姿";
            describe(reason + " · " + frames + " 帧" +
              (gesture.raised ? " · 双手举起" : gesture.visible ? " · 双手可见" : ""));
            if (!sample) setStatus(guidance);
            else if (!tracker.base && !tracker.samples.length)
              setStatus(guidance);
            else if (!tracker.base)
              setStatus(
                "校准 " + tracker.samples.length + "/7 · 不用看镜头",
              );
            else if (event)
              setStatus(labels[event.signal] + " · " + event.seconds + " 秒");
            else {
              if (previousIncline !== tracker.reading) normalSince = 0;
              previousIncline = tracker.reading;
              normalSince ||= now;
              evidenceMode = tracker.reading ? "inclined" : "face";
              if (now - normalSince >= 4000 && !gesture.raised)
                return finish(signal, { signal: "neutral", seconds: 4 });
              setStatus(tracker.reading ? "检测到头部俯仰，继续观察" : "已校准 · 自然坐姿");
            }
            failures = 0;
          } finally {
            picture.close();
          }

          if (event && hands.consecutive === 0 && event.seconds >= limit[event.signal]) {
            return finish(signal, event);
          }
        } catch {
          if (signal.aborted) return;
          bodySince = 0;
          missingSince = 0;
          hands.update([], performance.now());
          tracker.update(null, performance.now());
          normalSince = 0;
          if (++failures >= 3)
            return offerHelp(
              frames
                ? "已收到 " + frames + " 帧，后续画面处理失败。未请求大模型。"
                : "取帧失败，未请求大模型。请检查网络连接、桥接页和机身相机权限。",
            );
        }
        if (!signal.aborted) timer = window.setTimeout(tick, 330);
      }
      try {
        setStatus("停笔触发 · 加载本地识别模型…");
        const { FilesetResolver, FaceLandmarker, PoseLandmarker } =
          await import("@mediapipe/tasks-vision");
        const files = await FilesetResolver.forVisionTasks("/vision");
        if (signal.aborted) return;
        const model = await FaceLandmarker.createFromOptions(files, {
          baseOptions: {
            modelAssetPath: "/vision/face_landmarker.task",
            delegate: "CPU",
          },
          runningMode: "VIDEO",
          numFaces: 2,
          outputFacialTransformationMatrixes: true,
        });
        if (signal.aborted) return model.close();
        detector = model;
        if (PoseLandmarker) {
          // Optional local torso evidence. A failed model must not block face tracking.
          void PoseLandmarker.createFromOptions(files, {
            baseOptions: {modelAssetPath:"/vision/pose_landmarker_lite.task", delegate:"CPU"},
            runningMode:"VIDEO", numPoses:2,
          }).then(result => {
            if (signal.aborted || detector !== model) result.close();
            else body = result;
          }).catch(() => {});
        }
        setStatus("等待悟空摄像头…");
        void tick();
      } catch {
        if (!signal.aborted)
          return offerHelp("本地识别模型加载失败，已停止取景。");
      }
    }
    // A connection or model setting can become ready after focusin.
    if (document.hasFocus() && document.activeElement?.matches(selector))
      edit(new Event("focusin"));
    document.addEventListener("keydown", escape);
    document.addEventListener("keydown", edit);
    document.addEventListener("keyup", edit);
    document.addEventListener("pointerup", edit);
    document.addEventListener("wheel", edit, {passive:true});
    document.addEventListener("focusin", edit);
    document.addEventListener("input", edit);
    document.addEventListener("focusout", leave);
    document.addEventListener("compositionstart", edit);
    document.addEventListener("compositionend", edit);
    document.addEventListener("visibilitychange", cancel);
    window.addEventListener("blur", cancel);
    window.addEventListener("pagehide", cancel);
    return () => {
      document.removeEventListener("keydown", edit);
      document.removeEventListener("keyup", edit);
      document.removeEventListener("pointerup", edit);
      document.removeEventListener("wheel", edit);
      cancel();
      document.removeEventListener("keydown", escape);
      document.removeEventListener("focusin", edit);
      document.removeEventListener("input", edit);
      document.removeEventListener("focusout", leave);
      document.removeEventListener("compositionstart", edit);
      document.removeEventListener("compositionend", edit);
      document.removeEventListener("visibilitychange", cancel);
      window.removeEventListener("blur", cancel);
      window.removeEventListener("pagehide", cancel);
    };
  }, [
    channel,
    armed,
    props.step,
    delay,
    props.connected,
    props.ai,
    props.quiet,
    props.busy,
    paused,
    images,
    readingOnly,
  ]);
  if (!running && !status) return null;
  if (popup) {
    const content = (
      <section role="dialog" aria-label={direct ? "悟空写作帮助" : "悟空摄像头观察"} className="posePopup">
        <header>
          {direct ? <MessageCircle size={19} /> : <Camera size={19} />}
          <strong>{direct ? "悟空 · 写作陪伴" : running ? "悟空正在观察" : "悟空观察结果"}</strong>
          <button
            type="button"
            onPointerDown={(e) => e.preventDefault()}
            onMouseDown={(e) => e.preventDefault()}
            onClick={() => dismiss.current()}
          >
            {running ? "停止观察" : "关闭"}
          </button>
        </header>
        {!direct && <small>{images ? "DeepSeek 直接看图" : "本机识别 · 仅发送姿态摘要"}</small>}
        {running && (
          <canvas
            ref={preview}
            width="320"
            height="240"
            aria-label="悟空机身实时画面"
          />
        )}
        {images && !running && shots.length === 3 && <div style={{display:"flex",gap:4}}>
          {shots.map((src,i)=><img key={i} src={src} alt={"第"+(i+1)+"张取景"}
            style={{width:"32%",objectFit:"contain",borderRadius:6}}/>)}
        </div>}
        {!direct && trigger && <small>触发原因 · {trigger}</small>}
        {evidence && <small>{evidence}</small>}
        <p role="status">{status}</p>
        {!running && decision.current && (
          <div
            className="unsureHelp"
            onPointerDown={(e) => e.preventDefault()}
            onMouseDown={(e) => e.preventDefault()}
          >
            <b>{offerLine(props.step)}</b>
            <HelpVoice />
            <button
              type="button"
              className="primary"
              data-choice="yes" onClick={() => decision.current?.(true)}
            >
              需要帮助
            </button>
            <button type="button" data-choice="no" onClick={() => decision.current?.(false)}>
              我想自己写
            </button>
          </div>
        )}
        {running && <small>{images ? "本轮将发送 3 张照片给 DeepSeek。继续输入或停止观察可取消未发送的照片。" : "画面仅在本机处理，继续输入即停止。"}</small>}
      </section>
    );
    const dialog = document.querySelector("dialog.guidancePanel[open]");
    return dialog ? createPortal(content, dialog) : content;
  }
  const banner = (
    <div className="visionActive" role={status.includes("秒后悟空将取景") ? "timer" : "status"} title={status}>
      <Camera size={16} />
      {running ? "悟空短时观察中 · " + status : status}
      {(!props.ai || paused) && <button type="button"
        style={{pointerEvents:"auto",padding:"3px 9px",fontSize:13}}
        onMouseDown={e=>e.preventDefault()} onClick={props.configure}>打开模型配置</button>}
    </div>
  );
  const guide = document.querySelector("dialog.guidancePanel[open]");
  return guide ? createPortal(banner, guide) : banner;
}
