import {
  CheckCircle2,
  KeyRound,
  RotateCcw,
  Sparkles,
  Wifi,
  X,
} from 'lucide-react';
import { useEffect, useState, type FormEvent } from 'react';
import {
  DEFAULT_LLM_CONFIG,
  isGlobalLlmEnabled,
  isLocalLlmBaseUrl,
  loadLlmConfig,
  notifyLlmConfigChanged,
  saveLlmConfig,
  setGlobalLlmEnabled,
  testLlmConnection,
  type LlmConfig,
} from '../agent/llmClient';
import type { ModuleType } from '../modules/registry';

interface ApiSettingsModalProps {
  isOpen: boolean;
  onClose: () => void;
  moduleType?: ModuleType;
  onConfigSaved?: (config: LlmConfig, enabled: boolean) => void;
}

export function ApiSettingsModal({
  isOpen,
  onClose,
  moduleType,
  onConfigSaved,
}: ApiSettingsModalProps) {
  const isListening = moduleType === 'listening_speaking';

  const [enabled, setEnabled] = useState<boolean>(() => isGlobalLlmEnabled());
  const [onlineVoice, setOnlineVoice] = useState(false);
  const [images, setImages] = useState(false);
  const [observe, setObserve] = useState(true);
  const [form, setForm] = useState<LlmConfig>(() => loadLlmConfig());
  const [savedToast, setSavedToast] = useState(false);
  const [testing, setTesting] = useState(false);
  const [testResult, setTestResult] = useState<{
    ok: boolean;
    message: string;
  } | null>(null);

  useEffect(() => {
    if (isOpen) {
      setEnabled(isGlobalLlmEnabled());
      setForm(loadLlmConfig());
      setImages(sessionStorage.getItem('writing.dsImages') === '1');
      setOnlineVoice(sessionStorage.getItem('writing.onlineVoice') === '1');
      setObserve(sessionStorage.getItem('writing.visionPaused') !== '1');
      setTestResult(null);
      setSavedToast(false);
    }
  }, [isOpen, moduleType]);

  if (!isOpen) return null;

  const handleSubmit = (e: FormEvent) => {
    e.preventDefault();
    saveLlmConfig(form);
    setGlobalLlmEnabled(enabled);
    sessionStorage.setItem('writing.dsImages', images && enabled && observe ? '1' : '0');
    sessionStorage.setItem('writing.visionPaused', observe ? '0' : '1');
    sessionStorage.setItem('writing.onlineVoice', onlineVoice ? '1' : '0');
    notifyLlmConfigChanged();
    onConfigSaved?.(form, enabled);
    setSavedToast(true);
    window.setTimeout(() => {
      setSavedToast(false);
      onClose();
    }, 500);
  };

  const handleTestConnection = async () => {
    setTesting(true);
    setTestResult(null);
    const res = await testLlmConnection(form);
    setTestResult({ ok: res.ok, message: res.message });
    setTesting(false);
  };

  const handleReset = () => {
    const reset: LlmConfig = {
      ...DEFAULT_LLM_CONFIG,
      enableWukongVoice: form.enableWukongVoice,
    };
    setForm(reset);
    setEnabled(false);
    setImages(false);
    setTestResult(null);
    saveLlmConfig(reset);
    setGlobalLlmEnabled(false);
    sessionStorage.setItem('writing.dsImages', '0');
    notifyLlmConfigChanged();
    onConfigSaved?.(reset, false);
  };

  const hasEndpoint = Boolean(form.apiKey.trim()) || isLocalLlmBaseUrl(form.apiBaseUrl);

  return (
    <div
      data-testid="global-model-settings-dialog"
      className="fixed inset-0 z-50 flex items-center justify-center bg-slate-900/50 p-4 backdrop-blur-[1px]"
      role="dialog"
      aria-modal="true"
      aria-labelledby="api-settings-title"
    >
      <div className="max-h-full w-full max-w-md overflow-y-auto rounded-2xl border border-[#e4e5f1] bg-white shadow-2xl">
        <div className="flex items-center justify-between border-b border-slate-100 px-5 py-4">
          <div className="flex items-center gap-2">
            <KeyRound className="h-5 w-5 text-[#5146cb]" />
            <h2 id="api-settings-title" className="text-base font-semibold text-[#212541]">
              全局模型配置
            </h2>
          </div>
          <button
            type="button"
            onClick={onClose}
            aria-label="关闭配置"
            className="inline-flex h-8 w-8 items-center justify-center rounded-lg text-slate-400 hover:bg-slate-100 hover:text-slate-600"
          >
            <X className="h-4.5 w-4.5" />
          </button>
        </div>

        <form onChange={() => setTestResult(null)} onSubmit={handleSubmit} className="space-y-3.5 p-5">
          <div
            className={`flex items-start gap-2 rounded-xl border px-3 py-2.5 text-xs ${
              enabled && hasEndpoint
                ? 'border-[#b8b6de] bg-[#f1f0ff] text-[#1a155f]'
                : 'border-slate-200 bg-[#f8f8fe] text-[#425a60]'
            }`}
          >
            <Sparkles className="mt-0.5 h-4 w-4 shrink-0 text-[#5146cb]" />
            <div>
              所有课程单元共用本配置，支持 OpenAI 兼容接口与本地免 Key 服务器。密钥仅保存在本机浏览器，留空将尝试使用后端{' '}
              <code>.env</code> 配置；关闭总开关时自动使用本地规则引擎。
            </div>
          </div>

          {/* Section 1: Universal LLM Configuration */}
          <div>
            <label className="mb-1 block text-xs font-medium text-slate-700">
              OpenAI 兼容 API Base URL
            </label>
            <input
              type="text"
              value={form.apiBaseUrl}
              onChange={(e) => setForm({ ...form, apiBaseUrl: e.target.value })}
              placeholder="https://api.deepseek.com/v1 或 http://127.0.0.1:11434/v1"
              className="w-full rounded-xl border border-slate-200 px-3 py-2 font-mono text-xs text-slate-900 outline-none focus:border-[#5146cb] focus:ring-2 focus:ring-[#5146cb]/15"
            />
          </div>

          <div>
            <label className="mb-1 block text-xs font-medium text-slate-700">
              API Key（可留空适配本地免 Key 服务或后端配置）
            </label>
            <input
              type="password"
              value={form.apiKey}
              onChange={(e) => setForm({ ...form, apiKey: e.target.value })}
              placeholder="sk-...（仅保存在本地浏览器 localStorage）"
              className="w-full rounded-xl border border-slate-200 px-3 py-2 font-mono text-xs text-slate-900 outline-none focus:border-[#5146cb] focus:ring-2 focus:ring-[#5146cb]/15"
            />
          </div>

          <div>
            <label className="mb-1 block text-xs font-medium text-slate-700">
              模型 ID（如 deepseek-flash）
            </label>
            <input
              type="text"
              value={form.model}
              onChange={(e) => setForm({ ...form, model: e.target.value })}
              placeholder="deepseek-flash"
              className="w-full rounded-xl border border-slate-200 px-3 py-2 font-mono text-xs text-slate-900 outline-none focus:border-[#5146cb] focus:ring-2 focus:ring-[#5146cb]/15"
            />
          </div>

          {/* Universal 4 Learning Support Switches (shared across all units) */}
          <div className="space-y-2.5">
            <label className="block cursor-pointer rounded-xl border border-[#cfcde7] bg-[#f1f0ff] p-3 text-xs text-[#1a155f]">
              <span className="flex items-center gap-2 font-semibold">
                <input
                  type="checkbox"
                  checked={enabled}
                  onChange={(e) => setEnabled(e.target.checked)}
                  className="h-4 w-4 rounded accent-[#5146cb]"
                />
                本标签页启用大模型
              </span>
              <span className="mt-1 block text-[11px] leading-relaxed text-[#3e3b71]">
                所有课程单元通用。开启后自动复用上述模型接口；关闭时优先使用本地规则或后端默认配置。
              </span>
            </label>

            <label className="block cursor-pointer rounded-xl bg-emerald-50 p-3 text-xs text-emerald-900">
              <span className="flex items-center gap-2 font-medium">
                <input
                  type="checkbox"
                  checked={observe}
                  onChange={(e) => setObserve(e.target.checked)}
                  className="h-4 w-4 rounded accent-[#5146cb]"
                />
                允许悟空在停顿时短暂取景
              </span>
              <span className="mt-1 block text-[11px] leading-relaxed">
                学习过程中出现较长停顿或反复删改时，允许悟空通过摄像头短暂观察学习状态并在必要时提供帮助；未开启下方识图开关时仅在本机处理姿态摘要。
              </span>
            </label>

            <label className="block cursor-pointer rounded-xl bg-emerald-50 p-3 text-xs text-emerald-900">
              <span className="flex items-center gap-2 font-medium">
                <input
                  type="checkbox"
                  checked={images}
                  disabled={!enabled || !observe}
                  onChange={(e) => setImages(e.target.checked)}
                  className="h-4 w-4 rounded accent-[#5146cb]"
                />
                让大模型直接看悟空画面
              </span>
              <span className="mt-1 block text-[11px] leading-relaxed">
                仅本标签页生效。触发取景时将悟空摄像头照片发送给已配置的大模型接口用于画面理解（需先启用大模型并允许短暂取景，且已获拍摄与上传许可）。
              </span>
            </label>

            <label className="block cursor-pointer rounded-xl bg-emerald-50 p-3 text-xs text-emerald-900">
              {document.querySelector('meta[name="tablet-agent"]') ? (
                <span>平板使用内置语音提示，个性化反馈显示在屏幕上。</span>
              ) : (
                <>
                  <span className="flex items-center gap-2 font-medium">
                    <input
                      type="checkbox"
                      checked={onlineVoice}
                      onChange={(e) => setOnlineVoice(e.target.checked)}
                      className="h-4 w-4 rounded accent-[#5146cb]"
                    />
                    朗读个性化反馈
                  </span>
                  <span className="mt-1 block text-[11px] leading-relaxed">
                    本标签页开启后，自动朗读衔接语与个性化纠错反馈；关闭或网络异常时退回本地提示，文字反馈仍完整显示在页面上。
                  </span>
                </>
              )}
            </label>
          </div>

          {isListening && (
            <label className="flex cursor-pointer items-center justify-between rounded-xl border border-slate-200 bg-slate-50 px-3 py-2.5 text-xs text-slate-700">
              <span>听说课自习态 L2/L3 气泡自动朗读中文语音</span>
              <input
                type="checkbox"
                checked={form.enableWukongVoice}
                onChange={(e) =>
                  setForm({ ...form, enableWukongVoice: e.target.checked })
                }
                className="h-4 w-4 rounded accent-[#5146cb]"
              />
            </label>
          )}

          {testResult && (
            <div
              className={`rounded-xl border px-3 py-2 text-xs ${
                testResult.ok
                  ? 'border-emerald-200 bg-emerald-50 text-emerald-800'
                  : 'border-rose-200 bg-rose-50 text-rose-800'
              }`}
            >
              {testResult.message}
            </div>
          )}

          <div className="flex flex-wrap items-center justify-between gap-2 pt-1">
            <div className="flex items-center gap-1.5">
              <button
                type="button"
                onClick={handleReset}
                className="inline-flex h-9 items-center gap-1 rounded-xl border border-slate-200 px-2.5 text-xs font-medium text-slate-600 hover:bg-slate-50"
              >
                <RotateCcw className="h-3.5 w-3.5" />
                重置为规则
              </button>
              <button
                type="button"
                disabled={testing}
                onClick={() => void handleTestConnection()}
                className="inline-flex h-9 items-center gap-1 rounded-xl border border-[#b8b6de] bg-[#f1f0ff] px-2.5 text-xs font-medium text-[#5146cb] hover:bg-[#ebeaff] disabled:opacity-50"
              >
                <Wifi className="h-3.5 w-3.5" />
                {testing ? '测试中...' : '测试连接'}
              </button>
            </div>

            <div className="flex items-center gap-2">
              <button
                type="button"
                onClick={onClose}
                className="h-9 rounded-xl border border-slate-200 px-3 text-xs font-medium text-slate-700 hover:bg-slate-50"
              >
                取消
              </button>
              <button
                type="submit"
                className="inline-flex h-9 items-center gap-1 rounded-xl bg-[#5146cb] px-4 text-xs font-semibold text-white hover:bg-[#161164]"
              >
                {savedToast ? (
                  <>
                    <CheckCircle2 className="h-3.5 w-3.5" />
                    已保存
                  </>
                ) : (
                  '保存配置'
                )}
              </button>
            </div>
          </div>
        </form>
      </div>
    </div>
  );
}
