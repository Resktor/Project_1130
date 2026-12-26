import { ChevronLeft, ChevronRight, Sparkles } from 'lucide-react';
import { useEffect, useState, type ReactNode } from 'react';
import {
  virtualWukongProxy,
  type RobotPartStatus,
  type RobotProxyState,
} from '../agent/robotProxy';
import { WukongMirrorWidget } from './WukongCard';

const ENGLISH_LABEL_MAP: Record<string, string> = {
  happy: '开心微笑',
  thinking: '思考观察',
  curious: '好奇倾听',
  encouraging: '专注鼓励',
  focus: '专注注视',
  listen: '倾听波纹',
  neutral: '柔和注视',
  silent: '静默待命',
  nod: '点头确认',
  tilt_head: '歪头倾听',
  cheer: '挥手鼓励',
  wave: '挥手致意',
  idle: '待机中',
  look_at_pad: '转头看平板',
  look_at_student: '面向学生',
  point_to_pad: '指向平板',
  invite_speak: '抬手邀请',
};

function cleanChineseLabel(label: string): string {
  const trimmed = label.trim();
  if (!trimmed) return '待机中';

  let cleaned = trimmed.replace(/\s*\([a-z0-9_.-]+\.wav\)/gi, '');
  if (cleaned === '本机浏览器播报') {
    cleaned = '本机浏览器语音播报';
  }

  cleaned = cleaned.replace(
    /\b(happy|thinking|curious|encouraging|focus|listen|neutral|silent|nod|tilt_head|cheer|wave|idle|look_at_pad|look_at_student|point_to_pad|invite_speak)\b/gi,
    (match) => ENGLISH_LABEL_MAP[match.toLowerCase()] ?? match,
  );
  return cleaned;
}

function cleanPart(part: RobotPartStatus): RobotPartStatus {
  return {
    ...part,
    labelZh: cleanChineseLabel(part.labelZh),
  };
}

function formatRobotForMirrorDrawer(
  raw: RobotProxyState,
  planPrefix?: string,
): RobotProxyState {
  const hasMatchingPlan = Boolean(
    raw.activePlan &&
      (!planPrefix || raw.activePlan.commandId.startsWith(planPrefix)),
  );
  const hasActivePart =
    !planPrefix &&
    (raw.action !== 'idle' ||
      raw.capabilities.head.active ||
      raw.capabilities.arm.active ||
      raw.capabilities.eye.active ||
      raw.capabilities.speaker.active);

  if (!hasMatchingPlan && !hasActivePart) {
    return {
      ...raw,
      expression: 'curious',
      action: 'idle',
      actionLabel: '待机中，触发互动后实时同步',
      activePlan: null,
      capabilities: {
        ...raw.capabilities,
        head: { state: 'look_at_student', labelZh: '面向学生', active: false },
        arm: { state: 'rest', labelZh: '自然垂放', active: false },
        eye: { state: 'curious', labelZh: '柔和待命', active: false },
        speaker: { state: 'idle', labelZh: '静音待机', active: false, value: null },
      },
    };
  }

  return {
    ...raw,
    actionLabel: cleanChineseLabel(raw.actionLabel),
    activePlan:
      hasMatchingPlan && raw.activePlan
        ? {
            ...raw.activePlan,
            intentLabelZh: cleanChineseLabel(raw.activePlan.intentLabelZh),
          }
        : null,
    capabilities: {
      ...raw.capabilities,
      head: cleanPart(raw.capabilities.head),
      arm: cleanPart(raw.capabilities.arm),
      eye: cleanPart(raw.capabilities.eye),
      speaker: cleanPart(raw.capabilities.speaker),
    },
  };
}

export interface WukongMirrorDrawerProps {
  preview?: RobotProxyState;
  hidden?: boolean;
  subtitle?: string;
  planPrefix?: string;
  children?: ReactNode;
}

/**
 * Shared Wukong mirror with a reserved side rail or bottom dock.
 * Collapsed by default; returns null when hidden.
 */
export function WukongMirrorDrawer({
  preview,
  hidden = false,
  subtitle = '本地演示 · 动作与表情映射',
  planPrefix,
  children,
}: WukongMirrorDrawerProps) {
  const [open, setOpen] = useState(false);
  const [robotState, setRobotState] = useState<RobotProxyState>(() =>
    virtualWukongProxy.getState(),
  );

  useEffect(() => {
    return virtualWukongProxy.subscribe(setRobotState);
  }, []);

  if (hidden) return null;

  const displayRobot = preview ?? formatRobotForMirrorDrawer(robotState, planPrefix);
  const isAnimating = Boolean(
    (displayRobot.activePlan && displayRobot.activePlan.status === 'running') ||
      displayRobot.capabilities.head.active ||
      displayRobot.capabilities.arm.active ||
      displayRobot.capabilities.eye.active ||
      displayRobot.capabilities.speaker.active,
  );

  if (!open) {
    return (
      <button
        type="button"
        data-testid="wukong-mirror-drawer-toggle"
        aria-expanded={false}
        aria-label="展开悟空镜像面板"
        onClick={() => setOpen(true)}
        className="wukong-mirror-toggle fixed z-40 flex items-center justify-center gap-1.5 rounded-2xl border border-[#d9dbeb] bg-white/95 px-2.5 py-3 text-xs font-semibold text-[#212541] shadow-lg backdrop-blur-xs transition hover:border-[#5146cb]/40 hover:bg-[#eeeeff] hover:text-[#5146cb]"
      >
        <span
          className={`h-2 w-2 rounded-full ${
            isAnimating ? 'animate-pulse bg-[#5146cb]' : 'bg-emerald-500'
          }`}
        />
        <ChevronLeft className="h-3.5 w-3.5 text-[#5b617c]" />
        <span className="wukong-mirror-label tracking-widest">悟空镜像</span>
      </button>
    );
  }

  return (
    <div
      data-testid="wukong-mirror-drawer"
      role="complementary"
      aria-label="悟空本地数字镜像抽屉"
      className="wukong-mirror-panel fixed z-40 overflow-y-auto rounded-2xl border border-[#e4e5f1] bg-white/98 p-3 shadow-2xl backdrop-blur-xs"
    >
      <div className="wukong-mirror-header sticky top-0 z-10 mb-2 flex items-center justify-between gap-2 border-b border-[#eeeff8] bg-white pb-2">
        <span className="inline-flex items-center gap-1.5 text-xs font-bold text-[#212541]">
          <Sparkles className="h-3.5 w-3.5 text-[#5146cb]" />
          悟空镜像
        </span>
        <button
          type="button"
          data-testid="wukong-mirror-drawer-close"
          onClick={() => setOpen(false)}
          className="inline-flex items-center gap-0.5 rounded-lg border border-[#d9dbeb] bg-[#f6f6fc] px-2 py-1 text-[11px] font-medium text-[#414969] transition hover:border-[#5146cb]/40 hover:bg-[#eeeeff] hover:text-[#5146cb]"
        >
          <span>收起</span>
          <ChevronRight className="h-3.5 w-3.5" />
        </button>
      </div>

      <div className="wukong-mirror-content">
        <div className="min-w-0 [&>div]:mb-0 [&>div]:border-0 [&>div]:p-0 [&>div]:shadow-none">
          <WukongMirrorWidget robot={displayRobot} subtitle={subtitle} />
        </div>
        {children && (
          <div className="wukong-mirror-tools min-w-0 mt-3 border-t border-[#eeeff8] pt-2.5">{children}</div>
        )}
      </div>
    </div>
  );
}
