import {
  BackendError,
  proxyHint,
  proxyRoleplay,
  testBackendLlm,
  toFriendlyMessage,
} from '../api/backendClient';
import { telemetryTracker } from '../telemetry/tracker';
import type {
  ForegroundMode,
  SectionId,
  StudentState,
  TriggerLevel,
} from '../types/textbook';

export interface LlmConfig {
  apiBaseUrl: string;
  apiKey: string;
  model: string;
  enableWukongVoice: boolean;
}

const LLM_CONFIG_KEY = 'wukong_llm_config_v1';
const GLOBAL_LLM_ENABLED_KEY = 'wukong.llmEnabled';
const LEGACY_WRITING_MODEL_KEY = 'writing.model';
export const LLM_CONFIG_CHANGED_EVENT = 'wukong:llm-config-changed';
export const OPEN_MODEL_SETTINGS_EVENT = 'wukong:open-model-settings';

export function openGlobalModelSettings(): void {
  if (typeof window !== 'undefined') {
    window.dispatchEvent(new CustomEvent(OPEN_MODEL_SETTINGS_EVENT));
  }
}

export const DEFAULT_LLM_CONFIG: LlmConfig = {
  apiBaseUrl: 'https://api.deepseek.com/v1',
  apiKey: '',
  model: 'deepseek-flash',
  enableWukongVoice: false,
};

export function isGlobalLlmEnabled(): boolean {
  try {
    const v = sessionStorage.getItem(GLOBAL_LLM_ENABLED_KEY);
    if (v === 'on') return true;
    if (v === 'off') return false;
    return sessionStorage.getItem(LEGACY_WRITING_MODEL_KEY) === 'on';
  } catch {
    return false;
  }
}

export function setGlobalLlmEnabled(enabled: boolean): void {
  const flag = enabled ? 'on' : 'off';
  try {
    sessionStorage.setItem(GLOBAL_LLM_ENABLED_KEY, flag);
    sessionStorage.setItem(LEGACY_WRITING_MODEL_KEY, flag);
  } catch {
    // Ignore storage restriction
  }
}

export function notifyLlmConfigChanged(): void {
  if (typeof window !== 'undefined') {
    window.dispatchEvent(new CustomEvent(LLM_CONFIG_CHANGED_EVENT));
  }
}

export function subscribeLlmConfig(listener: () => void): () => void {
  if (typeof window === 'undefined') return () => {};
  window.addEventListener(LLM_CONFIG_CHANGED_EVENT, listener);
  return () => window.removeEventListener(LLM_CONFIG_CHANGED_EVENT, listener);
}

export function loadLlmConfig(): LlmConfig {
  try {
    const raw = localStorage.getItem(LLM_CONFIG_KEY);
    if (!raw) return { ...DEFAULT_LLM_CONFIG };
    const parsed = JSON.parse(raw) as Partial<LlmConfig>;
    const apiBaseUrl = parsed.apiBaseUrl?.trim() || DEFAULT_LLM_CONFIG.apiBaseUrl;
    const model = parsed.model?.trim() || DEFAULT_LLM_CONFIG.model;
    const official = /^https:\/\/api\.deepseek\.com(\/v1)?\/?$/.test(apiBaseUrl);
    const previous = !(parsed as {flashMigration?: boolean}).flashMigration && ['deepseek-chat', 'deepseek-reasoner', 'deepseek-v4-pro',
      'deepseek-v4-flash', 'deepseek-v4-flash-vision-exp'].includes(model);
    return {
      apiBaseUrl,
      apiKey: parsed.apiKey?.trim() || '',
      model: official && previous ? DEFAULT_LLM_CONFIG.model : model,
      enableWukongVoice: Boolean(parsed.enableWukongVoice),
    };
  } catch {
    return { ...DEFAULT_LLM_CONFIG };
  }
}

export function saveLlmConfig(config: LlmConfig): void {
  localStorage.setItem(LLM_CONFIG_KEY, JSON.stringify({...config, flashMigration:true}));
}

export interface ScaffoldHintRequest {
  level: Extract<TriggerLevel, 'L1' | 'L2' | 'L3'>;
  signalType:
    | 'pause'
    | 'wrong_answer'
    | 'repeat_listen'
    | 'distracted'
    | 'posture_alert'
    | 'imitation_low_score';
  foregroundMode: ForegroundMode;
  studentState: StudentState;
  sectionId: SectionId;
  targetAnchor: string;
  label: string;
  safeHintContext: string;
  forbiddenTokens: string[];
}

export interface ScaffoldHintResponse {
  text: string;
  sourceLabel: string;
  antiSpoilerVerified: boolean;
}

function containsForbiddenToken(text: string, forbiddenTokens: string[]): boolean {
  const normalized = text.toLowerCase();
  return forbiddenTokens.some((token) => {
    const t = token.trim().toLowerCase();
    return t.length > 0 && normalized.includes(t);
  });
}

function buildSafeMockHint(req: ScaffoldHintRequest): string {
  if (req.signalType === 'posture_alert' || req.studentState === 'posture_alert') {
    return '悟空轻眨蓝眼提醒：距离屏幕有点近啦，先挺直腰背、稍微后靠一点，保护好眼睛再继续哦！';
  }
  if (req.signalType === 'distracted' || req.studentState === 'distracted') {
    return `悟空轻轻亮起提示灯：咱们正在「${req.label}」这里，先把目光拉回当前高亮卡片，跟着读一句试试？`;
  }
  if (req.foregroundMode === 'imitation' || req.signalType === 'imitation_low_score') {
    return '多轮跟读分数未提升，建议切到 0.5x 慢速，先把红色重读词拆开单练两遍，再连成整句！';
  }
  if (req.foregroundMode === 'expression') {
    return '先别追求完美整句！你可以先从一个简单句开始："Our English reading club starts at..."';
  }
  if (req.foregroundMode === 'dialogue') {
    return '这轮对话有点卡壳对吗？咱们先把问题简化：只需回答“你最期待社团里的哪件事？”并用快捷句起个头。';
  }
  if (req.level === 'L3') {
    return `连续尝试多次未过关，建议先暂停测验、复习对应知识点：${req.safeHintContext}`;
  }
  if (req.level === 'L1') {
    return `先别急，把注意力放到当前卡片的关键词上，试试借助 0.75x 慢速再听一遍。`;
  }
  return `给你搭个小台阶：${req.safeHintContext} 先排除明显不符的选项，再听一遍关键词验证！`;
}

export function isLocalLlmBaseUrl(apiBaseUrl: string): boolean {
  const raw = apiBaseUrl.trim();
  if (!raw) return false;
  try {
    const host = new URL(raw).hostname.toLowerCase();
    if (host === 'localhost' || host === '127.0.0.1' || host === '::1' || host === '[::1]') {
      return true;
    }
    const ipv4 = host.match(/^(\d{1,3})\.(\d{1,3})\.(\d{1,3})\.(\d{1,3})$/);
    if (!ipv4) return false;
    const [a, b] = [Number(ipv4[1]), Number(ipv4[2])];
    return a === 10 || (a === 192 && b === 168) || (a === 172 && b >= 16 && b <= 31);
  } catch {
    return false;
  }
}

export function buildLlmOverride(config: LlmConfig): {
  apiBaseUrl: string;
  apiKey: string;
  model: string;
} | undefined {
  const apiKey = config.apiKey.trim();
  if (!apiKey && !isLocalLlmBaseUrl(config.apiBaseUrl)) {
    return undefined;
  }
  return {
    apiBaseUrl: config.apiBaseUrl.trim(),
    apiKey,
    model: config.model.trim(),
  };
}

export async function testLlmConnection(
  config: LlmConfig,
): Promise<{ ok: boolean; latencyMs: number; message: string }> {
  try {
    return await testBackendLlm(buildLlmOverride(config));
  } catch (err) {
    if (err instanceof BackendError) {
      const statusLabel = err.status !== null ? `（状态码 ${err.status}）` : '';
      return {
        ok: false,
        latencyMs: 0,
        message: `连接测试未通过${statusLabel}：${err.friendlyMessage || '请求已取消。'}`,
      };
    }
    return {
      ok: false,
      latencyMs: 0,
      message: `连接测试未通过：${toFriendlyMessage(err) || '请求已取消。'}`,
    };
  }
}

export async function generateScaffoldHint(
  req: ScaffoldHintRequest,
): Promise<ScaffoldHintResponse> {
  const config = loadLlmConfig();

  try {
    const res = await proxyHint({
      ...req,
      sessionId: telemetryTracker.getSessionId(),
      llmOverride: buildLlmOverride(config),
    });
    return {
      text: res.text,
      sourceLabel: res.sourceLabel,
      antiSpoilerVerified: res.antiSpoilerVerified,
    };
  } catch {
    const mockText = buildSafeMockHint(req);
    const leaked = containsForbiddenToken(mockText, req.forbiddenTokens);
    return {
      text: leaked
        ? '悟空提醒：先结合句中的时间、地点或词性线索缩小范围，再用 0.75x 语速确认一下吧！'
        : mockText,
      sourceLabel: 'Built-in Mock 策略 (离线)',
      antiSpoilerVerified: true,
    };
  }
}

export interface RoleplayRequest {
  round: number;
  totalRounds?: number;
  aiPromptEn: string;
  userReply: string;
  nextPromptEn?: string;
  nextPromptZh?: string;
  scenarioFocus?: string;
}

export interface RoleplayResponse {
  replyEn: string;
  replyZh: string;
  coachFeedbackZh: string;
  polishedSentenceEn: string;
  sourceLabel: string;
}

function buildMockRoleplay(req: RoleplayRequest): RoleplayResponse {
  const wordCount = req.userReply.trim().split(/\s+/).filter(Boolean).length;
  const praise =
    wordCount < 5
      ? '意思清晰，可以试着多加一个时间、地点或原因让句子更饱满。'
      : '表达很自然，关键信息完整！';
  const polishedSentenceEn =
    wordCount >= 7
      ? req.userReply
      : `${req.userReply.replace(/[.!?]+$/, '')}, and I am looking forward to our reading club!`;

  if (req.nextPromptEn && req.nextPromptZh) {
    return {
      replyEn: `Nice! ${req.nextPromptEn}`,
      replyZh: `太好了！${req.nextPromptZh}`,
      coachFeedbackZh: praise,
      polishedSentenceEn,
      sourceLabel: '离线 Mock 陪练',
    };
  }
  return {
    replyEn:
      'Wonderful conversation! You used clear club expressions and sounded confident today. See you next Wednesday!',
    replyZh: '太棒了！你今天流畅地运用了社团交际句式，表达既清晰又自信！下周三见！',
    coachFeedbackZh: `${praise} 已完成本轮情景角色扮演！`,
    polishedSentenceEn,
    sourceLabel: '离线 Mock 陪练',
  };
}

export async function generateRoleplayReply(
  req: RoleplayRequest,
): Promise<RoleplayResponse> {
  const config = loadLlmConfig();
  try {
    const res = await proxyRoleplay({
      round: req.round,
      totalRounds: req.totalRounds ?? 6,
      aiPromptEn: req.aiPromptEn,
      userReply: req.userReply,
      nextPromptEn: req.nextPromptEn,
      nextPromptZh: req.nextPromptZh,
      scenarioFocus: req.scenarioFocus,
      sessionId: telemetryTracker.getSessionId(),
      llmOverride: buildLlmOverride(config),
    });
    return {
      replyEn: res.replyEn,
      replyZh: res.replyZh,
      coachFeedbackZh: res.coachFeedbackZh,
      polishedSentenceEn: res.polishedSentenceEn,
      sourceLabel: res.sourceLabel,
    };
  } catch {
    return buildMockRoleplay(req);
  }
}
