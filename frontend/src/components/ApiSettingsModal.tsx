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
  loadLlmConfig,
  saveLlmConfig,
  testLlmConnection,
  type LlmConfig,
} from '../agent/llmClient';

interface ApiSettingsModalProps {
  isOpen: boolean;
  onClose: () => void;
  onConfigSaved: (config: LlmConfig) => void;
}

export function ApiSettingsModal({
  isOpen,
  onClose,
  onConfigSaved,
}: ApiSettingsModalProps) {
  const [form, setForm] = useState<LlmConfig>(() => loadLlmConfig());
  const [savedToast, setSavedToast] = useState(false);
  const [testing, setTesting] = useState(false);
  const [testResult, setTestResult] = useState<{
    ok: boolean;
    message: string;
  } | null>(null);

  // Always sync latest config (including voice toggle changed in Wukong sidebar) when opening
  useEffect(() => {
    if (isOpen) {
      setForm(loadLlmConfig());
      setTestResult(null);
      setSavedToast(false);
    }
  }, [isOpen]);

  if (!isOpen) return null;

  const handleSubmit = (e: FormEvent) => {
    e.preventDefault();
    saveLlmConfig(form);
    onConfigSaved(form);
    setSavedToast(true);
    window.setTimeout(() => {
      setSavedToast(false);
      onClose();
    }, 650);
  };

  const handleTestConnection = async () => {
    setTesting(true);
    setTestResult(null);
    const res = await testLlmConnection(form);
    setTestResult({ ok: res.ok, message: res.message });
    setTesting(false);
  };

  const handleResetToMock = () => {
    const reset = {
      ...DEFAULT_LLM_CONFIG,
      enableWukongVoice: form.enableWukongVoice,
    };
    setForm(reset);
    setTestResult(null);
    saveLlmConfig(reset);
    onConfigSaved(reset);
  };

  return (
    <div
      className="fixed inset-0 z-50 flex items-center justify-center bg-slate-900/50 p-4 backdrop-blur-[1px]"
      role="dialog"
      aria-modal="true"
      aria-labelledby="api-settings-title"
    >
      <div className="w-full max-w-md rounded-2xl border border-slate-200 bg-white shadow-2xl">
        <div className="flex items-center justify-between border-b border-slate-100 px-5 py-4">
          <div className="flex items-center gap-2">
            <KeyRound className="h-5 w-5 text-indigo-600" />
            <h2 id="api-settings-title" className="text-base font-semibold text-slate-900">
              大模型与伴学引擎配置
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

        <form onSubmit={handleSubmit} className="space-y-3.5 p-5">
          <div
            className={`flex items-start gap-2 rounded-xl border px-3 py-2.5 text-xs ${
              form.apiKey.trim()
                ? 'border-indigo-200 bg-indigo-50/70 text-indigo-900'
                : 'border-emerald-200 bg-emerald-50/70 text-emerald-900'
            }`}
          >
            <Sparkles className="mt-0.5 h-4 w-4 shrink-0" />
            <div>
              {form.apiKey.trim() ? (
                <span>
                  已配置前端透传 API Key：将通过后端统一代理调用 DeepSeek/兼容大模型（支持同时在后端 <code>.env</code> 配置）。
                </span>
              ) : (
                <span>
                  前端未填 Key：若后端 <code>.env</code> 已配 <code>DEEPSEEK_API_KEY</code> 则走后端 DeepSeek，否则自动启用<strong>智能 Mock 策略引擎</strong>。
                </span>
              )}
            </div>
          </div>

          <div>
            <label className="mb-1 block text-xs font-medium text-slate-700">
              OpenAI 兼容 API Base URL
            </label>
            <input
              type="text"
              value={form.apiBaseUrl}
              onChange={(e) => setForm({ ...form, apiBaseUrl: e.target.value })}
              placeholder="https://api.deepseek.com/v1"
              className="w-full rounded-xl border border-slate-200 px-3 py-2 font-mono text-xs text-slate-900 outline-none focus:border-indigo-500 focus:ring-2 focus:ring-indigo-500/15"
            />
          </div>

          <div>
            <label className="mb-1 block text-xs font-medium text-slate-700">
              API Key（可选，留空走内置 Mock）
            </label>
            <input
              type="password"
              value={form.apiKey}
              onChange={(e) => setForm({ ...form, apiKey: e.target.value })}
              placeholder="sk-...（仅保存在本地浏览器 localStorage）"
              className="w-full rounded-xl border border-slate-200 px-3 py-2 font-mono text-xs text-slate-900 outline-none focus:border-indigo-500 focus:ring-2 focus:ring-indigo-500/15"
            />
          </div>

          <div>
            <label className="mb-1 block text-xs font-medium text-slate-700">
              模型名称（Model）
            </label>
            <input
              type="text"
              value={form.model}
              onChange={(e) => setForm({ ...form, model: e.target.value })}
              placeholder="deepseek-chat"
              className="w-full rounded-xl border border-slate-200 px-3 py-2 font-mono text-xs text-slate-900 outline-none focus:border-indigo-500 focus:ring-2 focus:ring-indigo-500/15"
            />
          </div>

          <label className="flex cursor-pointer items-center justify-between rounded-xl border border-slate-200 bg-slate-50 px-3 py-2.5 text-xs text-slate-700">
            <span>自习态 L2/L3 气泡自动朗读中文语音</span>
            <input
              type="checkbox"
              checked={form.enableWukongVoice}
              onChange={(e) =>
                setForm({ ...form, enableWukongVoice: e.target.checked })
              }
              className="h-4 w-4 rounded accent-indigo-600"
            />
          </label>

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
                onClick={handleResetToMock}
                className="inline-flex h-9 items-center gap-1 rounded-xl border border-slate-200 px-2.5 text-xs font-medium text-slate-600 hover:bg-slate-50"
              >
                <RotateCcw className="h-3.5 w-3.5" />
                用 Mock
              </button>
              <button
                type="button"
                disabled={testing}
                onClick={() => void handleTestConnection()}
                className="inline-flex h-9 items-center gap-1 rounded-xl border border-indigo-200 bg-indigo-50 px-2.5 text-xs font-medium text-indigo-700 hover:bg-indigo-100 disabled:opacity-50"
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
                className="inline-flex h-9 items-center gap-1 rounded-xl bg-indigo-600 px-4 text-xs font-semibold text-white hover:bg-indigo-700"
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
