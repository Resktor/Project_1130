import {ClassroomTransfer} from "../../components/ClassroomTransfer";
import {
  ObservationContext,
  type ObservationChannel,
} from "../../agent/learningSupport";
import RobotBattery from "../../components/RobotBattery";
import {ReaderKey} from "../../components/ReaderKey";
import {readerQuestion, offerLine} from "../../agent/reader";
import WritingVision from "../../components/WritingVision";
import type { Reaction } from "../../agent/writingReaction";
import { useState, useEffect, useRef } from "react";
import { Feather, RotateCcw, Volume2, Wifi, NotebookPen } from "lucide-react";
import "./writing.css";

import { DynamicStage } from "../../components/dynamic/DynamicStage";
import { KnowledgeProgressBar } from "../../components/dynamic/KnowledgeProgressBar";
import {
  empty,
  positions,
  type Resource,
} from "../../components/dynamic/widgets/WritingAtomicCard";
import {
  BackendError,
  postExternalEvent,
  requestNextStep,
  toFriendlyMessage,
  type NextStepPayload,
} from "../../api/backendClient";
import type { DynamicStep } from "../../types/agentUi";
import { proactiveEngine } from "../../agent/proactiveEngine";
import { virtualWukongProxy } from "../../agent/robotProxy";
import {
  buildLlmOverride,
  isGlobalLlmEnabled,
  loadLlmConfig,
  openGlobalModelSettings,
  subscribeLlmConfig,
} from "../../agent/llmClient";
import {
  mergeMissingWritingDraft,
  WritingMirrorDrawer,
} from "../../components/WritingMirrorDrawer";
import type { RobotAtomicOp, RobotPlan } from "../../types/agentUi";
const studentId = (() => {
  const fresh = crypto.randomUUID();
  try {
    const id = localStorage.getItem("writing.student") || fresh;
    localStorage.setItem("writing.student", id);
    return id;
  } catch {
    return fresh;
  }
})();
import {
  compose,
  headings,
  cues,
} from "../../components/dynamic/widgets/EssayWorkshop";
const key = "writing.social.v1";
const phases = ["read", "story", "draft"] as const;
function isAllowedWriting422Detail(err: BackendError): boolean {
  if (err.status !== 422) return false;
  const text = err.detailText.trim();
  if (!text || /[\r\n]/.test(err.detailText) || err.detailText.length > 120) {
    return false;
  }
  if (!/[\u4e00-\u9fff]/.test(text)) return false;
  if (/http/i.test(text)) return false;
  if (
    /[A-Za-z]:\\|\\\\|\/[A-Za-z0-9_.-]+\/|\.(?:py|ts|tsx|js|jsx|json|sql|db|sqlite)\b/i.test(
      text,
    )
  ) {
    return false;
  }
  if (/Traceback|Exception|Error:|SQL|sqlite|token/i.test(text)) {
    return false;
  }
  return true;
}
function payload(
  d: typeof empty,
  index: number,
  trigger: NextStepPayload["trigger"],
  ai = false,
): NextStepPayload {
  const { marks, story, effect, stance, sentence } = d;
  const id = d.attemptId || studentId;
  const config = loadLlmConfig();
  return {
    studentId: id,
    sessionId: "writing-" + id,
    unitId: "unit-3",
    trigger,
    writing: {
      marks,
      revision: ai && index === d.step ? d.revision : undefined,
      reading:
        index === 0 && trigger === "writing_review" ? d.reading : undefined,
      story,
      effect,
      stance,
      sentence,
      phase: index >= 3 ? "workshop" : phases[index],
      ...(index >= 3
        ? {
            section: index,
            text:
              index === 11 ? (d.texts[11] ?? compose(d)) : d.texts[index] || "",
            previous:
              index === 9
                ? [d.texts[8] || ""]
                : index === 8 || index === 10
                  ? [
                      [d.texts[5], d.texts[6], d.texts[7]]
                        .filter(Boolean)
                        .join(" "),
                      index === 10 ? d.texts[8] || "" : "",
                    ]
                  : [d.texts[5] || "", d.texts[6] || ""],
            guidedEffect: d.chains?.[7]?.[0] || "",
          }
        : {}),
    },
    writingAi: ai,
    llmOverride: ai ? buildLlmOverride(config) : undefined,
  };
}
export default function Writing() {
  const channel = useRef<ObservationChannel>({});
  const standDialog = useRef<HTMLDialogElement>(null);
  const restartDialog = useRef<HTMLDialogElement>(null);
  const [restartError, setRestartError] = useState("");
  const played = useRef(new Set<string>());
  const missedBlanks = useRef(new Set<string>());
  const mistakes = useRef(new Map<number, number>());
  const assisted = useRef(new Set<number>());
  const [reader, setReader] = useState<ReturnType<typeof readerQuestion>>();
  const [configVersion, setConfigVersion] = useState(0);
  const [coachCue, showCoachCue] = useState("");
  const [sending, send] = useState(false);
  const [active, render] = useState<DynamicStep>();
  const [ai, setAi] = useState(() => isGlobalLlmEnabled()),
    [quiet, setQuiet] = useState(false);

  useEffect(() => {
    return subscribeLlmConfig(() => {
      setAi(isGlobalLlmEnabled());
      setConfigVersion((v) => v + 1);
    });
  }, []);
  const [d, set] = useState<typeof empty>(() => {
    try {
      const restored = JSON.parse(localStorage.getItem(key) || "null");
      return {
        ...empty,
        ...restored,
        chains: {},
        ...(restored?.cue === "done" ? { cue: "outline" } : {}),
      };
    } catch {
      return empty;
    }
  });
  const [connected, connect] = useState(false),
    [reconnect, setReconnect] = useState(() => sessionStorage.getItem("writing.robot") === "on"),
    [status, report] = useState("未连接实体悟空"),
    [checking, wait] = useState(false),
    [error, warn] = useState(""),
    [saved, save] = useState(true);
  const busy = checking || sending;
  const [waveReady, setWaveReady] = useState(false);
  useEffect(() => {
    if (!waveReady) return;
    const timeout = window.setTimeout(() => {
      setWaveReady(false);
      report("站姿检查已过期，挥手前请重新检查");
    }, 10000);
    return () => window.clearTimeout(timeout);
  }, [waveReady]);
  async function recoverGestures() {
    if (busy || quiet || !connected || !canRespond()) return;
    if (!window.confirm("先检查站姿。已就位或等待回位确认时只复查，否则可能移动双臂、腰和腿。请老师确认站稳、周围无遮挡、线缆松弛、无异常且有人看护。继续吗？")) return;
    setWaveReady(false);
    send(true);
    report("正在核对站姿和回位状态…");
    try {
      const reply = await fetch("/api/social/robot/recover-gestures?volume=0", {
        method: "POST", headers: {"X-Classroom":"social", "X-Recovery-Confirm":"clear-floor"}
      });
      const data = await reply.json();
      if (!reply.ok || !data.okReady) {
        report(data.detail || "恢复未确认，请先检查悟空");
        return;
      }
      const checked = data.readOnly ? "已复查，未移动" : "已收到复位回执";
      report(checked + (data.fullReady ? " · 课堂站姿已就绪" :
        data.armMode === "sdk" ? " · 当前仍为原厂站姿，尚未确认课堂手势" : " · 双臂手势条件尚未满足"));
    } catch {
      report("未收到恢复回执，请检查悟空，勿连续操作");
    } finally { send(false); }
  }
  async function checkWavePose() {
    if (busy || !connected || quiet) return;
    setWaveReady(false);
    send(true);
    report("正在检查站姿，不会移动…");
    try {
      const result = await virtualWukongProxy.sendToDevice("connect", "bluetooth", 0);
      const ready = result.state === "connected" && result.motionPaused === false;
      setWaveReady(ready);
      report(ready ? "站姿检查通过，确认手臂周围无遮挡后可挥手" : result.poseIssue || "站姿未确认，手势已暂停");
    } catch {
      report("未获取到站姿，请检查悟空连接");
    } finally {
      send(false);
    }
  }
  const [volume, setVolume] = useState(() => {
    try {
      const n = Number(localStorage.getItem("writing.volume") ?? 25);
      return Number.isInteger(n) && n >= 0 && n <= 100 ? n : 25;
    } catch {
      return 25;
    }
  });
  const [output, setOutput] = useState<"browser" | "bluetooth" | "robot">(() => {
    try {
      const saved = localStorage.getItem("writing.output");
      if (saved === "browser" || saved === "bluetooth" || saved === "robot") return saved;
    } catch {}
    return "browser";
  });
  const browserAudioRef = useRef<HTMLAudioElement | null>(null);
  useEffect(() => {
    return () => {
      if (browserAudioRef.current) {
        browserAudioRef.current.pause();
        browserAudioRef.current = null;
      }
    };
  }, []);
  const [device, setDevice] = useState("");
  useEffect(() => {
    let live = true;
    const update = () =>
      fetch("/api/social/output")
        .then((r) => r.json())
        .then((x) => {
          if (live) setDevice(x.name || "");
        })
        .catch(() => {
          if (live) setDevice("");
        });
    void update();
    const interval = setInterval(update, 5000);
    return () => {
      live = false;
      clearInterval(interval);
    };
  }, []);

  useEffect(() => {
    let live = true;
    requestNextStep(payload(d, d.step, "initial"))
      .then((result) => {
        if (!live) return;
        render(result);
        const lines = (result.widgetProps as Resource).lines;
        set(old => old.step === 5 && /棋社|下棋|旧的社团范例/.test(old.transition) && !old.submission?.bridge
          ? { ...old, transition: lines.pass_point }
          : old.step === 4 && /棋社|下棋|旧的社团范例/.test(old.transition) && !old.submission?.bridge
            ? { ...old, transition: lines.pass_model }
            : old);
      })
      .catch(() => warn("教材加载失败，请检查后端连接后刷新。"));
    return () => {
      live = false;
    };
  }, []);
  useEffect(() => {
    try {
      localStorage.setItem(key, JSON.stringify({ ...d, chains: {} }));
      save(true);
    } catch {
      save(false);
    }
  }, [d]);
  useEffect(() => {
    if (!connected) return;
    sessionStorage.setItem("writing.robot", "on");
  }, [connected]);
  useEffect(() => {
    if (!reconnect || connected || busy) return;
    let live = true;
    async function check() {
      if (document.hidden) return;
      try {
        const result = await virtualWukongProxy.sendToDevice("connect", "bluetooth", 0);
        if (!live) return;
        connect(true);
        setReconnect(false);
        report(result.transport + " 已连接" + (result.motionPaused ? " · " + (result.poseIssue || "关节动作已暂停") : " · 表情与手势已开启"));
      } catch {
        if (live) report("悟空暂未连接 · 正在重连");
      }
    }
    const timer = window.setInterval(check, 12000);
    void check();
    return () => { live = false; clearInterval(timer); };
  }, [reconnect, connected, busy]);
  const { step, story, effect, stance, sentence, original, cue } = d;
  if (!active) return <p className="p-12">{error || "正在打开写作课…"}</p>;
  const { lines, parts } = active.widgetProps as Resource;
  function change(update: Partial<typeof empty>) {
    setReader(undefined);
    if (
      update.texts &&
      step !== 11 &&
      d.texts[11] !== undefined &&
      update.texts[step] !== d.texts[step] &&
      d.texts[11] === compose(d)
    ) {
      delete update.texts[11];
    }
    if (
      update.step === undefined &&
      (update.texts ||
        update.story !== undefined ||
        update.effect !== undefined ||
        update.sentence !== undefined ||
        update.stance !== undefined)
    )
      update.submission = null;
    if (update.sentence !== undefined) update.cue = cues[step];
    showCoachCue("");
    set((old) => ({ ...old, ...update }));
    warn("");
  }
  function canRespond() {
    return (
      !quiet &&
      !document.hidden &&
      document.hasFocus() &&
      !document.querySelector('[data-testid="global-model-settings-dialog"]') &&
      !restartDialog.current?.open
    );
  }
  function reactToAnswer(reaction: Reaction, draftOnly = false, feedback?: string) {
    if (!draftOnly) assisted.current.add(step);
    if ((!connected && output !== "browser") || busy || !canRespond()) return;
    const cue = reaction === "thinking" ? "review_task"
      : reaction === "nod" ? "pass_fixed" : "pass_guide";
    void robot("teach-" + cue, undefined, feedback, draftOnly ? "draft" : undefined);
  }
  function askReader(chest = false) {
    const source = chest ? "chest" : "question";
    if (busy || !canRespond() || document.querySelector("dialog[open], .posePopup, .offerTitle")) return;
    const item = readerQuestion(d);
    if (!item) return;
    assisted.current.add(step);
    if (ai && channel.current.reader?.(item.question, source)) {
      setReader(undefined);
      return;
    }
    setReader(item);
    if (connected || output === "browser") void robot("teach-" + item.cue, undefined, item.question, source);
  }
  async function playLocalBrowserDemo(rawId: string, feedback?: string) {
    const labels: Record<string, string> = {
      thinking: "思考表情",
      nod: "点头确认",
      soft_nod: "轻点头鼓励",
      listen_tilt: "侧头倾听",
      shake: "摇头提示重读",
      tilt: "歪头询问",
      arm_hello: "挥手致意并回位",
      left_invite: "左手邀请并回位",
      both_cheer: "双手鼓励并回位",
      arm_praise: "抬手鼓励并回位",
      arm_invite: "抬手引导并回位",
      smile: "微笑",
      clever: "机智表情",
      curious: "疑问表情",
      energized: "振奋鼓励",
      reader_glasses: "戴眼镜细读",
      reflect: "抬眼思考",
      cool: "酷表情",
      blink: "眨眼",
      listening_blink: "眨眼倾听",
      surprise: "惊喜",
      determined: "加油鼓劲",
      expectant: "期待",
      heart: "爱心鼓励",
      proofread: "戴眼镜通读",
      grin: "憨笑",
      thumbs_up: "点赞",
      ok_sign: "OK 手势并收手",
      invite_example: "伸手邀请举例",
      wow: "惊喜鼓励",
      goodbye: "挥手告别",
      invite: "邀请手势",
      raise_hand: "举手提问",
      short_wave: "短挥右手",
    };
    const query = feedback ? `?event=${encodeURIComponent(feedback)}` : "";
    const res = await fetch(`/api/social/virtual-plan/${encodeURIComponent(rawId)}${query}`);
    if (!res.ok) throw new Error("virtual-plan unavailable");
    const plan = (await res.json()) as {
      prompt: string;
      motion: string | null;
      motionPart: "head" | "arm" | null;
      face: string | null;
      audioUrl: string;
      text: string;
    };

    const ops: RobotAtomicOp[] = [];
    if (plan.motion && plan.motionPart === "head") {
      ops.push({
        part: "head",
        op: plan.motion === "tilt" || plan.motion === "listen_tilt" ? "tilt_head" : "nod",
        labelZh: labels[plan.motion] || plan.motion,
        durationMs: 2800,
      });
    } else if (plan.motion && plan.motionPart === "arm") {
      const armOp =
        plan.motion === "both_cheer" || plan.motion === "arm_praise" || plan.motion === "thumbs_up" || plan.motion === "wow"
          ? "cheer"
          : plan.motion === "arm_invite" || plan.motion === "left_invite" || plan.motion === "invite_example"
            ? "point_to_pad"
            : "invite_speak";
      ops.push({
        part: "arm",
        op: armOp,
        labelZh: labels[plan.motion] || plan.motion,
        durationMs: 2800,
      });
    }
    if (plan.face) {
      const eyeOp = ["smile", "grin", "heart", "energized", "cool", "clever", "surprise"].includes(plan.face)
        ? "happy"
        : ["reader_glasses", "proofread", "determined"].includes(plan.face)
          ? "focus"
          : ["curious", "expectant"].includes(plan.face)
            ? "curious"
            : "thinking";
      ops.push({
        part: "eye",
        op: eyeOp,
        labelZh: labels[plan.face] || plan.face,
        durationMs: 2800,
      });
    }
    const canSpeak = !quiet && volume > 0;
    ops.push({
      part: "speaker",
      op: "play_audio",
      labelZh: canSpeak ? `本机浏览器播报 (${plan.prompt}.wav)` : "语音已静音",
      durationMs: 2800,
    });

    const summaryParts = [
      plan.motion ? labels[plan.motion] || plan.motion : null,
      plan.face ? labels[plan.face] || plan.face : null,
      canSpeak ? "本机浏览器" : "语音已静音",
    ].filter(Boolean);

    const robotPlan: RobotPlan = {
      commandId: `writing-virtual-${Date.now()}`,
      stepId: `writing-step-${step}`,
      intent: plan.prompt,
      intentLabelZh: summaryParts.join(" + ") || "本地演示播报",
      steps: [
        {
          stepIndex: 1,
          mode: "parallel",
          labelZh: summaryParts.join(" + ") || "本地演示播报",
          durationMs: 2800,
          ops,
        },
      ],
    };
    virtualWukongProxy.executePlan(robotPlan, { speak: false });
    report("本地演示 · " + summaryParts.join(" · "));

    if (canSpeak) {
      if (browserAudioRef.current) {
        browserAudioRef.current.pause();
        browserAudioRef.current = null;
      }
      const audio = new Audio(plan.audioUrl);
      audio.volume = Math.max(0, Math.min(1, volume / 100));
      browserAudioRef.current = audio;
      await new Promise<void>((resolve) => {
        const finish = () => {
          if (browserAudioRef.current === audio) browserAudioRef.current = null;
          resolve();
        };
        audio.onended = finish;
        audio.onerror = () => {
          report("本地演示 · 音频文件播放失败，请检查 WAV 资源");
          finish();
        };
        void audio.play().catch(() => {
          report("本地演示 · 浏览器拦截了自动播报，可点「听提示」播放");
          finish();
        });
      });
    }
    if (rawId === "teach-start") played.current.add("teach-start");
  }
  async function robot(id: string, newLessonId?: string, spoken?: string, feedback?: string) {
    setWaveReady(false);
    // The replay control sends a bare audio cue. New answers keep their gesture.
    if (id === "teach-start" && played.current.has(id)) id = "start";
    if (!connected && id !== "connect" && output === "browser") {
      send(true);
      try {
        await playLocalBrowserDemo(id, feedback);
      } catch {
        report("本地演示计划获取失败，请检查后端连接");
      } finally {
        send(false);
      }
      return;
    }
    const standalone = !connected && !newLessonId && id !== "connect";
    const lessonId = newLessonId || d.attemptId || studentId;
    if (standalone) {
      if (id === "reading-passed") id = "pass_story";
      else id = id.replace(/^(teach|corrected)-/, "");
    }
    if (standalone && output === "robot") {
      report("请先连接悟空");
      return;
    }
    send(true);
    try {
      report(id === "connect" ? "配对检查中…" : "等待真机回执…");
      const deviceOutput: "bluetooth" | "robot" =
        output === "bluetooth" ? "bluetooth" : "robot";
      if (id === "arm_hello") {
        try {
          const wave = await virtualWukongProxy.sendToDevice(id, deviceOutput, 0);
          report(wave.finished?.includes("short_wave") ? "已完成 · 短挥右手并回位" :
            wave.finished?.includes("arm_hello") ? "已完成 · 挥手致意并回位" :
            wave.poseIssue || "手势未确认，请检查站姿和手臂");
        } catch {
          report("挥手未确认，请检查站姿和手臂，勿重复操作");
        }
        return;
      }

      const dispatch = (opening?: { choice: "stand" | "skip"; token: string }) =>
        virtualWukongProxy.sendToDevice(id, deviceOutput, quiet ? 0 : volume, standalone, spoken, opening, feedback);
      let result = await dispatch();
      if (id === "teach-start" && result.state === "confirm_stand") {
        const dialog = standDialog.current;
        if (!dialog) return;
        report("等待确认开课方式");
        const choice = await new Promise<string>((resolve) => {
          dialog.returnValue = "";
          dialog.addEventListener("close", () => resolve(dialog.returnValue), { once: true });
          dialog.showModal();
        });
        if (choice !== "stand" && choice !== "skip") {
          connect(true);
          setReconnect(false);
          report("已取消开课，可点「请悟空开课」重试");
          return;
        }
        report(choice === "stand" ? "悟空正在起立，站稳后将挥手问好…" : "保持当前姿势，准备开课…");
        try {
          result = await dispatch({ choice, token: result.openingToken });
        } catch {
          connect(true);
          setReconnect(false);
          report("未收到开课确认，请检查悟空姿态和连接后重试");
          return;
        }
      }
      if (id === "teach-offer" && !quiet && volume && result.channels?.voice && result.helpTicket) {
        window.dispatchEvent(new CustomEvent("writing-offer-ended",{detail:result.helpTicket}));
      }
      // Replaying an opening must never repeat a physical command.
      if (id === "teach-start") played.current.add(id);
      if (!standalone) {
        connect(!result.deviceError);
        setReconnect(!!result.deviceError);
      }
      if (feedback !== "reader" && result.finished && !result.deviceError && !result.finished.includes("unavailable"))
        played.current.add(id);
      if (result.finished && !standalone)
        void postExternalEvent({
          sessionId: "writing-" + lessonId,
          studentId: "unit-3:" + lessonId,
          source: "robot_hardware",
          eventType: "writing_completed",
          payload: { actions: result.finished, channels: result.channels, cue: id, poseIssue: result.poseIssue },
        }).catch(() => {});

      const labels: Record<string, string> = {
        headphones: "蓝牙耳机",
        muted: "语音已静音",
        unavailable: "蓝牙不可用，已停播",
        thinking: "思考表情",
        nod: "点头确认",
        soft_nod: "轻点头鼓励",
        listen_tilt: "侧头倾听",
        shake: "摇头提示重读",
        tilt: "歪头询问",
        arm_hello: "挥手致意并回位",
        left_invite: "左手邀请并回位",
        both_cheer: "双手鼓励并回位",
        arm_praise: "抬手鼓励并回位",
        arm_invite: "抬手引导并回位",
        smile: "微笑",
        clever: "机智表情",
        curious: "疑问表情",
        energized: "振奋鼓励",
        reader_glasses: "戴眼镜细读",
        reflect: "抬眼思考",
        cool: "酷表情",
        blink: "眨眼",
        listening_blink: "眨眼倾听",
        surprise: "惊喜",
        determined: "加油鼓劲",
        expectant: "期待",
        heart: "爱心鼓励",
        proofread: "戴眼镜通读",
        grin: "憨笑",
        thumbs_up: "点赞",
        ok_sign: "OK 手势并收手",
        invite_example: "伸手邀请举例",
        wow: "惊喜鼓励",
        goodbye: "挥手告别",
        invite: "邀请手势",
        raise_hand: "举手提问",
        short_wave: "短挥右手",
      };
      if (result.state === "stand_failed") {
        const audio = result.finished?.map((x: string) => labels[x]).join("、");
        report([result.poseIssue, "未执行开课手势", audio || "未播放语音"].join(" · "));
        return;
      }
      if (result.channels) {
        const { motion, face, voice } = result.channels;
        const steps: string[] = result.motions ?? (motion ? [motion] : []);
        const missing = (result.plannedMotions || []).slice(steps.length);
        const movement = steps.length ? [...steps.map(x => labels[x] || x),
          ...missing.map((x: string) => (labels[x] || x) + "未确认")].join(" → ") : feedback === "chest" ? "按胸键时不动关节"
          : result.poseIssue || result.armIssue || (id === "reading-passed" ? "点头未确认" : "动作未确认");
        const speech = voice === "headphones" ? "蓝牙耳机" : voice ? "悟空播音"
          : result.finished.includes("muted") ? "语音已静音"
          : result.finished.includes("unavailable") ? "蓝牙不可用，已停播" : "语音未确认";
        const title = motion && face && voice && !missing.length && result.state !== "partial" ? "已完成" : "反馈未全部完成";
        const feedbackSteps = steps.length === 2 && face
          ? [result.finished.filter((x: string) => steps.includes(x) || x === face).map((x: string) => labels[x] || x).join(" → ")]
          : [movement, face ? labels[face] : "表情未确认"];
        report([title, ...feedbackSteps, speech,
          result.deviceError ? "正在重连" : ""].filter(Boolean).join(" · "));
        return;
      }
      if (result.headError) {
        report("头部动作未确认 · " + result.finished.map((x: string) => labels[x] || "语音").join("、"));
        return;
      }
      if (result.armError) {
        report((result.armIssue || "手势未确认，请检查站姿和手臂") + " · " + result.finished.map((x: string) => labels[x] || "语音").join("、"));
        return;
      }
      if (result.deviceError) {
        report("悟空未确认 · 正在重连 · " + result.finished.map((x: string) => labels[x] || x).join("、"));
        return;
      }
      if (id === "teach-start" && !standalone && !result.finished?.includes("smile")) {
        report("设备未确认微笑 · " + result.finished?.map((x: string) => labels[x] || "语音").join("、"));
        return;
      }
      if (result.motionPaused) {
        const activity = id === "connect"
          ? result.transport + " 已连接"
          : result.finished?.map((x: string) => labels[x] || "语音").join("、");
        report([activity, result.poseIssue || "关节动作已暂停"].filter(Boolean).join(" · "));
        return;
      }
      report(
        id === "connect"
          ? result.transport + " 已连接 · 等待开始"
          : (result.finished?.includes("unavailable") ? "" : "已完成 · ") +
              (result.finished || [id])
                .map((x: string) => labels[x] || "语音")
                .join("、"),
      );
    } catch {
      if (!standalone) {
        connect(false);
        setReconnect(true);
      }
      report(
        newLessonId
          ? "已重新开始，未收到微笑回执 · 请连接悟空后点「请悟空开课」"
          : standalone
            ? "蓝牙试听不可用，已停播"
            : "未获设备确认 · 正在重连",
      );
    } finally {
      send(false);
    }
  }
  const atTransition = Boolean(d.transition && cue === cues[step] &&
    (!coachCue || coachCue.startsWith("pass_") || coachCue === "finish"));
  const openingCard = step === 0 && cue === "start" && !coachCue && !reader;
  async function listen() {
    if (openingCard) return robot("read_task");
    const reviewing = d.submission && d.submission.kind !== "pass";
    await robot(
      coachCue || cue,
      undefined,
      reviewing
        ? d.submission?.question
        : atTransition
          ? d.transition
          : undefined,
    );
  }
  function move(next: number, update: Partial<typeof empty>) {
    change({ step: next, ...update });
    requestAnimationFrame(() => {
      const target =
        next !== step
          ? '[data-testid="writing-card"]'
          : next === 9 && document.querySelector(".extended .roleIssue")
            ? ".extended .roleIssue"
          : update.submission
            ? '[data-testid="writing-card"] .submissionReview'
            : next === 0 && Object.keys(update.readingEvidence || {}).length
              ? '[data-testid="writing-card"] .paper'
              : '[data-testid="writing-card"] .writing-advance';
      document.querySelector(target)?.scrollIntoView({
        block:
          next !== step || next === 0
            ? "start"
            : update.submission
              ? "center"
              : "nearest",
      });
    });
  }
  async function run(
    trigger: "writing_guide" | "writing_review" | "writing_confirm" | "jump_kp",
    index = step,
    draftOverride?: typeof empty,
  ) {
    const current = draftOverride || d;
    wait(true);

    try {
      const result = await requestNextStep({
        ...payload(
          current,
          index,
          trigger,
          ai && ![4, 12].includes(index) && trigger === "writing_review",
        ),
        lastStepId: active?.stepId,
      });
      const {
        phase,
        cue: id,
        submission,
        passCue,
        roleIssues,
        readingEvidence,
        readingFeedback,
        guidedMarks,
        corrections,
      } = result.widgetProps as Resource;
      render(result);
      const reviewing = trigger === "writing_review";
      const tries = mistakes.current.get(index) || 0;
      const missedBlank = Object.entries(readingFeedback || {}).find(([,hint]) => hint)?.[0];
      const repeated = missedBlank ? missedBlanks.current.has(missedBlank) : tries > 0;
      const feedback = !reviewing ? undefined : !passCue ? (repeated ? "retry" : "mistake")
        : tries >= 2 ? "breakthrough" : tries ? "revised"
        : assisted.current.has(index) || current.chains[index]?.length ? "guided" : "first";
      if (reviewing) {
        if (index === 0) {
          missedBlanks.current = new Set(Object.entries(readingFeedback || {}).filter(([, hint]) => hint).map(([key]) => key));
        }
        if (!passCue) mistakes.current.set(index, tries + 1);
        else {
          mistakes.current.delete(index);
          assisted.current.delete(index);
        }
      }
      setReader(undefined);
      const advancing = phase !== step && trigger !== "jump_kp";
      const effectText = current.effect.trim().replace(/[。.!！?？]+$/, "");
      const transition = !advancing ? "" :
        submission?.bridge?.trim() ||
        (phase === 5 && effectText && effectText.length <= 60
          ? "例子里，有人约吃午饭，新同学就敢开口了。你写到「" + effectText + "」。回到你的中心句，选一点，用一句英语说清楚。"
          : lines[passCue || id] || "");
      const issue = submission && submission.kind !== "pass";
      const previous =
        index === 1 ? [current.story, current.effect].join(" ") : current.texts[index] || "";
      move(phase, {
        transition: phase !== step ? transition : current.transition,
        revision: issue
          ? {
              previous:
                previous.length > 800
                  ? submission.quote || previous.slice(-800)
                  : previous,
              feedback: submission.feedback,
              question: submission.question,
              attempts: Math.min(20, (current.revision?.attempts || 0) + 1),
            }
          : undefined,
        ...(phase !== step ? { chains: {} } : {}),
        cue: id,
        submission: submission || null,
        corrections,
        guided: trigger === "writing_guide",
        readingFeedback: readingFeedback || {},
        readingEvidence: readingEvidence || {},
        marks: guidedMarks || current.marks,
        reviewed: reviewing && phase === 2 && step === 2,
        ...(phase === 11 && index === 10 && current.texts[11] === undefined
          ? { texts: { ...current.texts, 11: compose(current) } }
          : {}),
        original: reviewing && step === 2 ? current.original || current.sentence : current.original,
      });
      if (passCue) showCoachCue(passCue);
      proactiveEngine.setForegroundMode(phase === 0 ? "quiz" : "expression");
      if (
        trigger !== "jump_kp" &&
        canRespond() &&
        proactiveEngine.presentStep(result) &&
        result.robotAction.deviceCue &&
        (connected || (output === "browser" && volume > 0) || (output === "bluetooth" && volume > 0 && !!device)) &&
        !sending
      ) {
        if (passCue) {
          void robot(
            passCue === "pass_story" ? "reading-passed" : "teach-" + passCue,
            undefined,
            transition || submission?.bridge || lines[passCue],
            feedback,
          );
        } else if (roleIssues?.length) {
          const first = roleIssues[0];
          void robot("teach-" + id, undefined, "请看第" + (first.index + 1) + "句。" + first.why, feedback);
        } else if (readingFeedback) {
          const first = Object.values(readingFeedback).find(Boolean);
          if (first)
            void robot(
              "teach-" + result.robotAction.deviceCue,
              undefined,
              first,
              feedback,
            );
        } else
          void robot(
            "teach-" + result.robotAction.deviceCue,
            undefined,
            transition || (submission ? submission.feedback + " " + submission.question : undefined),
            feedback,
          );
      }
    } catch (error) {
      if (error instanceof BackendError && isAllowedWriting422Detail(error)) {
        warn(error.detailText.trim());
      } else {
        const base = toFriendlyMessage(error);
        if (base) {
          warn(`${base}草稿还在，请再试一次。`);
        }
      }
    } finally {
      wait(false);
    }
  }
  const note = [
    "Unit 3 · Social Media",
    parts.join(""),
    ...Object.values(d.reading),
    "我的经历",
    story,
    "对关系的影响",
    effect,
    "立场",
    stance && positions[stance],
    "初稿",
    original,
    "确认稿",
    sentence,
  ].join("\n\n");
  async function restartLesson() {
    if (busy) return;
    wait(true);
    setRestartError("");
    const next = { ...empty, attemptId: crypto.randomUUID() };
    try {
      // Prepare a separate progress record before replacing the current draft.
      const first = await requestNextStep(payload(next, 0, "initial"));
      localStorage.setItem(key, JSON.stringify(next));
      played.current.clear();
      mistakes.current.clear();
      missedBlanks.current.clear();
      assisted.current.clear();
      setReader(undefined);
      proactiveEngine.setTaskBusy(false);
      proactiveEngine.resetCooldownForDemo();
      proactiveEngine.setForegroundMode("quiz");
      showCoachCue("");
      report(connected ? "悟空已连接 · 等待开始" : "未连接实体悟空");
      warn("");
      render(first);
      set(next);
      restartDialog.current?.close();
      requestAnimationFrame(() => window.scrollTo(0, 0));
      await robot("teach-start", next.attemptId);
    } catch {
      setRestartError("新课未能载入，请检查本机服务和浏览器存储后重试。");
    } finally {
      wait(false);
    }
  }
  const draftExport = [
    note,
    ...Object.entries(d.texts).map(
      ([index, text]) => headings[Number(index)] + "\n" + text,
    ),
    ...(d.chains[step] || []),
  ].join("\n\n");
  function talk(id: string, nod = false, spoken?: string) {
    showCoachCue(id);
    if (!canRespond() || busy) return;
    if (connected) {
      if (id === "returning") {
        void robot(nod ? "teach-pass_fixed" : "teach-pass_guide");
        return;
      }
      void robot((nod ? "corrected-" : "teach-") + id, undefined, spoken || (id === "offer" ? offerLine(step) : undefined));
    } else if (output === "browser" && volume) {
      if (id === "returning") {
        void robot(nod ? "teach-pass_fixed" : "teach-pass_guide");
        return;
      }
      void robot((nod ? "corrected-" : "teach-") + id, undefined, spoken || (id === "offer" ? offerLine(step) : undefined));
    } else if (output === "bluetooth" && device && volume) void robot(id);
  }
  function back(n: number) {
    void run("jump_kp", n);
  }
  return (
    <>
      <div className="writing">
        <dialog className="restartLesson" ref={standDialog} aria-labelledby="standTitle">
          <h2 id="standTitle">让悟空站起来问好吗？</h2>
          <p>悟空现在坐着或蹲着。请确认它在平整、宽敞的地面上，周围没有人或障碍物，线缆没有牵扯，也没有异响或抖动。</p>
          <p>确认后，悟空会起立一次，站稳后抬手、微笑并播放开课提示。保持原姿势也可以听课。</p>
          <form method="dialog" className="actions">
            <button value="cancel">取消</button>
            <button value="skip">保持原姿势开课</button>
            <button className="primary" value="stand">确认安全，起立开课</button>
          </form>
        </dialog>
        <dialog
          className="restartLesson"
          ref={restartDialog}
          aria-labelledby="restartTitle"
          onCancel={(e) => {
            if (busy) e.preventDefault();
          }}
        >
          <h2 id="restartTitle">从审题重新开始整节课？</h2>
          <p>
            当前草稿、选项、对话和本轮检查进度都会重置。模型和声音设置会保留。
          </p>
          <a
            download="悟空伴写-本轮草稿.txt"
            href={
              "data:text/plain;charset=utf-8," + encodeURIComponent(draftExport)
            }
          >
            先下载当前草稿
          </a>
          {restartError && <p role="alert">{restartError}</p>}
          <div className="actions">
            <button
              disabled={busy}
              onClick={() => restartDialog.current?.close()}
            >
              取消
            </button>
            <button className="primary" disabled={busy} onClick={restartLesson}>
              {busy ? "正在准备…" : "确认重新开始"}
            </button>
          </div>
        </dialog>
        <header>
          <strong>
            <Feather />
            悟空伴学 · 英语写作
          </strong>
          <button
            disabled={busy}
            onClick={() => {
              setRestartError("");
              restartDialog.current?.showModal();
            }}
          >
            <RotateCcw size={16} />
            重新开始
          </button>
          <ClassroomTransfer draft={d} student={studentId} busy={busy}/>
          <div className="soundOptions">
            <select
              disabled={busy}
              aria-label="播报设备"
              value={output}
              onChange={(e) => {
                const next = e.target.value === "robot"
                  ? "robot"
                  : e.target.value === "bluetooth"
                    ? "bluetooth"
                    : "browser";
                setOutput(next);
                try {
                  localStorage.setItem("writing.output", next);
                } catch {}
              }}
            >
              <option value="browser">本机浏览器（默认）</option>
              <option value="bluetooth">{document.querySelector('meta[name="tablet-agent"]') ? "平板蓝牙耳机" : "Mac 蓝牙耳机"}</option>
              <option value="robot">悟空外放</option>
            </select>
            <input
              type="range"
              min="0"
              max="100"
              aria-label="Agent 音量"
              value={volume}
              onChange={(e) => {
                setVolume(Number(e.target.value));
                try {
                  localStorage.setItem("writing.volume", e.target.value);
                } catch {}
              }}
            />
            <output>{volume ? volume + "%" : "静音"}</output>
            <button
              disabled={
                busy || !volume || quiet || (output === "robot" && !connected)
              }
              onClick={() => robot("test_voice")}
            >
              试听
            </button>
            <div role="status">
              {output === "browser"
                ? "本机浏览器扬声器"
                : output === "bluetooth"
                  ? device || "蓝牙未连接 · 停播"
                  : "悟空扬声器"}{" "}
              · 下一句生效
            </div>
          </div>
          <div className="robotControls">
            <RobotBattery connected={connected} />
            <button
              disabled={busy}
              title={status}
              onClick={async () => {
                if (connected || reconnect) {
                  sessionStorage.removeItem("writing.robot");
                  setReconnect(false);
                  connect(false);
                  report("未连接实体悟空");
                  setQuiet(false);
                  proactiveEngine.setMode("self_study");
                  return;
                }
                await robot("connect");
              }}
            >
              <Wifi size={17} />
              {connected ? "断开悟空" : reconnect ? "取消重连" : "连接悟空"}
            </button>
          </div>
        </header>
        <div className="desk">
          <div className="heading">
            <div>
              <small>WRITING WORKSHOP　 /　03</small>
              {sessionStorage.getItem("writing.dsImages") === "1" &&
                <p>DeepSeek 看图 · {!ai || sessionStorage.getItem("writing.visionPaused") === "1"
                  ? "请在模型配置启用陪写和取景" : quiet ? "静默中，不取景" : "触发后发送 3 张悟空照片"} · 可在模型配置关闭</p>}
              <h1>Social Media</h1>
              <p>
                {step === 0
                  ? "阅读英文题目，找出写作要求。"
                  : "社交媒体如何影响大学生的社交生活？"}
              </p>
            </div>
            <nav className="journey">
              {["审题与立场", "开篇", "第一段", "第二段", "定稿"].map(
                (name, i) => {
                  const start = [0, 3, 4, 8, 10][i];
                  const end = [3, 4, 8, 10, 13][i];
                  return (
                    <button
                      key={name}
                      className={step >= start && step < end ? "active" : ""}
                      disabled={checking || start >= step}
                      onClick={() => back(start)}
                    >
                      {i + 1} {name}
                    </button>
                  );
                },
              )}
            </nav>
          </div>
          <div className="journeyProgress">
            <span>
              {step + 1} / 13　{headings[step]}
            </span>
            <progress max={13} value={step + 1} />
          </div>
          <ObservationContext.Provider value={channel.current}>
            <WritingVision
              key={d.attemptId + "-" + configVersion}
              step={step}
              ai={ai}
              connected={connected}
              quiet={quiet}
              busy={checking}
              speaking={sending}
              revision={d.submission && d.submission.kind !== "pass" ? d.submission : undefined}
              remind={talk}
              askIfUnsure={() => talk("offer")}
              configure={openGlobalModelSettings}
              allowed={() => canRespond()}
            />
            <div className="columns" key={d.attemptId}>
              <DynamicStage
                writing={d}
                ai={ai}
                configVersion={configVersion}
                reactToAnswer={reactToAnswer}
                talk={talk}
                guideVoice={(id, text, source) => {
                  assisted.current.add(step);
                  if (busy || !canRespond() || !id) return;
                  const clue = id.startsWith("clue_");
                  if (clue) { setReader(undefined); showCoachCue(id); }
                  if (connected) void robot("teach-" + id, undefined, clue ? undefined : text, source || "reader");
                  else if (output === "browser" && volume) void robot("teach-" + id, undefined, clue ? undefined : text, source || "reader");
                  else if (clue && output === "bluetooth" && device && volume) void robot(id);
                }}
                quiet={quiet}
                currentStep={active}
                busy={checking}
                pendingRobot={sending}
                error={error}
                configure={openGlobalModelSettings}
                change={change}
                review={() => run("writing_review")}
                confirm={() => run("writing_confirm")}
                saved={saved}
                note={note}
                back={back}
              />
              <aside>
                <section aria-live="polite">
                  <b>悟空 · {step === 8 ? "独立练习" : "写作陪伴"}</b>
                  <small>{status}</small>
                  {["chat", "phone", "detail"].includes(cue) && (
                    <blockquote>「{story}」</blockquote>
                  )}
                  {reader && !quiet ? <div className="readerQuestion" role="status">
                    <strong>悟空来当读者</strong>
                    {reader.quote && <blockquote>{reader.quote}</blockquote>}
                    <p>{reader.question}</p>
                    <button onClick={() => setReader(undefined)}>继续自己写</button>
                  </div> : openingCard ? (
                    <div className="lessonOpening">
                      <p><strong>今天的写作课</strong>{lines.start}</p>
                      <p><strong>第一步 · 审题填空</strong>{lines.read_task}</p>
                    </div>
                  ) : <p>
                    {d.submission && d.submission.kind !== "pass"
                      ? d.submission.question
                      : atTransition
                        ? (step === 12 ? "全文已完成" : "本步任务 · " + headings[step])
                        : lines[coachCue || cue]}
                  </p>}
                  {connected && !quiet && step < 12 && (
                    <ReaderKey ask={askReader} disabled={busy} />
                  )}
                  {!connected && !quiet && step < 12 && <button disabled={busy} onClick={() => askReader()}>预览读者提问</button>}
                  {d.submission?.kind === "pass" && !d.submission.report && (
                    <p className="acceptedReview">
                      上一步通过 · {d.submission.feedback}
                    </p>
                  )}

                  {
                    <button
                      disabled={busy}
                      onClick={() => {
                        proactiveEngine.setMode(
                          quiet ? "self_study" : "classroom",
                        );
                        setWaveReady(false);
                        setQuiet(!quiet);
                      }}
                    >
                      {quiet ? "恢复动作与讲解" : "静默陪写"}
                    </button>
                  }
                  {(connected || output === "browser" || (output === "bluetooth" && !!device)) && !quiet && step === 0 && cue === "start" && (
                    <button
                      disabled={busy}
                      onClick={async () => {
                        await robot("teach-start");
                      }}
                    >
                      {(played.current.has("teach-start") || (!connected && played.current.has("start")))
                        ? "重听开课提示"
                        : "请悟空开课"}
                    </button>
                  )}
                  {connected && !quiet && <button disabled={busy} onClick={recoverGestures}>恢复手势</button>}
                  {connected && !quiet && step === 0 && (
                    <button disabled={busy} onClick={waveReady ? () => void robot("arm_hello") : checkWavePose}>
                      {waveReady ? "确认安全，挥手一次" : "检查挥手条件"}
                    </button>
                  )}
                  <button disabled={busy || quiet} onClick={listen}>
                    <Volume2 size={16} />
                    {openingCard ? "听审题提示" : connected ? "请悟空讲解" : "听提示"}
                  </button>
                  {[1, 2, 3, 5, 6, 7, 8, 10].includes(step) && (
                    <button
                      disabled={busy || sending}
                      onClick={() => channel.current.help?.()}
                    >
                      主动求助
                    </button>
                  )}
                  {error && <p>{error}</p>}
                </section>
                <section>
                  <b>
                    <NotebookPen size={19} />
                    写作笔记
                  </b>
                  {step === 0 ? (
                    <p>完成审题后，题目要求会记在这里。</p>
                  ) : (
                    <>
                      <p>
                        主题　社交媒体
                        <br />
                        对象　大学生
                        <br />
                        范围　社交生活
                        <br />
                        篇幅　全文 100–150 词
                      </p>
                      {stance && <p>立场　{positions[stance]}</p>}
                    </>
                  )}
                  <small>
                    {step === 0
                      ? ai
                        ? "大模型审题"
                        : "规则审题"
                      : active.metrics.source === "llm"
                        ? "模型辅助检查"
                        : ai && d.reviewed
                          ? "模型不可用，已用规则检查"
                          : "规则检查"}{" "}
                    · 不计分
                  </small>
                </section>
                <details className="writing-progress">
                  <summary>查看各步检查记录</summary>
                  <KnowledgeProgressBar
                    writing
                    items={active.knowledgeProgress}
                    activeKpIds={step === 12 ? [] : active.targetKnowledgeIds}
                    backendOnline
                    isLoadingStep={busy}
                  />
                </details>
                <p className="privacy">悟空问完后，说「需要」或「不需要」。没听清时也可以点选。</p>
                <a href="/prototype">Unit 1 · 听说教材 ↗</a>
              </aside>
            </div>
          </ObservationContext.Provider>
        </div>
      </div>
      <WritingMirrorDrawer
        hidden={connected}
        step={step}
        onApplyDebugPatch={(patch) =>
          change({
            ...patch,
            ...(patch.reading ? { reading: { ...d.reading, ...patch.reading } } : {}),
            ...(patch.texts ? { texts: { ...d.texts, ...patch.texts } } : {}),
          })
        }
        onJumpStep={(targetStep, patch) => {
          const nextDraft = mergeMissingWritingDraft(d, patch);
          set(nextDraft);
          void run("jump_kp", targetStep, nextDraft);
        }}
      />
    </>
  );
}
