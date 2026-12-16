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
  writingEnabled?: boolean;
  onConfigSaved: (config: LlmConfig, enabled?:boolean) => void;
}

export function ApiSettingsModal({
  isOpen,
  onClose,
  onConfigSaved, writingEnabled,
}: ApiSettingsModalProps) {
  const [onlineVoice, setOnlineVoice] = useState(false);
  const [images, setImages] = useState(false);
  const [observe, setObserve] = useState(true);
  const [enabled, enable] = useState(!!writingEnabled);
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
      enable(!!writingEnabled);
      setImages(sessionStorage.getItem("writing.dsImages") === "1");
      setOnlineVoice(sessionStorage.getItem("writing.onlineVoice") === "1");
      if(writingEnabled!==undefined)setObserve(sessionStorage.getItem("writing.visionPaused")!=="1");
      setForm(loadLlmConfig());
      setTestResult(null);
      setSavedToast(false);
    }
  }, [isOpen,writingEnabled]);

  if (!isOpen) return null;

  const handleSubmit = (e: FormEvent) => {
    e.preventDefault();
    saveLlmConfig(form);
    if (writingEnabled !== undefined) sessionStorage.setItem("writing.dsImages",images && enabled && observe ? "1" : "0");
    if(writingEnabled!==undefined) sessionStorage.setItem("writing.visionPaused",observe?"0":"1");
    if (writingEnabled !== undefined) sessionStorage.setItem("writing.onlineVoice", onlineVoice ? "1" : "0");
    onConfigSaved(form, enabled);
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
    setImages(false);
    setForm(reset);
    setTestResult(null);
    if(writingEnabled !== undefined){enable(false);return;}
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
      <div className="max-h-full overflow-y-auto w-full max-w-md rounded-2xl border border-slate-200 bg-white shadow-2xl">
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

        <form onChange={()=>setTestResult(null)} onSubmit={handleSubmit} className="space-y-3.5 p-5">
          <div
            className={`flex items-start gap-2 rounded-xl border px-3 py-2.5 text-xs ${
              form.apiKey.trim()
                ? 'border-indigo-200 bg-indigo-50/70 text-indigo-900'
                : 'border-emerald-200 bg-emerald-50/70 text-emerald-900'
            }`}
          >
            <Sparkles className="mt-0.5 h-4 w-4 shrink-0" />
            <div>
              {writingEnabled !== undefined ? <span>支持 OpenAI 兼容的 Chat Completions 和 JSON 输出。密钥保存在本机浏览器，留空使用后端配置。请仅填写可信服务地址。</span> : form.apiKey.trim() ? (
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
              API Key（可留空使用后端配置）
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
              模型 ID（DeepSeek 最新 Flash · deepseek-flash）
            </label>
            <input
              type="text"
              value={form.model}
              onChange={(e) => setForm({ ...form, model: e.target.value })}
              placeholder="deepseek-flash"
              className="w-full rounded-xl border border-slate-200 px-3 py-2 font-mono text-xs text-slate-900 outline-none focus:border-indigo-500 focus:ring-2 focus:ring-indigo-500/15"
            />
          </div>

          {writingEnabled !== undefined ? <><label className="block rounded-xl bg-emerald-50 p-3 text-xs text-emerald-900">
            <input type="checkbox" checked={enabled} onChange={e=>enable(e.target.checked)} /> 本标签页启用模型陪写
            <span className="mt-1 block">审题时发送题目和四项回答，提交求助时发送相关草稿、问答和立场，检查中心句时发送立场和中心句。停笔后检查当前栏。提交段落时发送原题、当前内容和相关上文，定稿时发送全文。</span>
          </label>
          <label className="block rounded-xl bg-emerald-50 p-3 text-xs text-emerald-900">
            <input type="checkbox" checked={observe} onChange={e=>setObserve(e.target.checked)}/> 允许悟空在写作停顿等事件发生时短暂取景
            <span className="block mt-1">点进空白或已有文字的作答框，立即显示 20 秒倒计时。没有操作就开始取景，继续输入会重新计时。在同一框里，5 秒内连续退格 3 次或 45 秒内删改两轮，停 1.5 秒会直接询问是否需要帮助，不取景。选中替换也算删改。相邻短语明显重复时，停 6 秒也会触发。每轮最多 18 秒，继续输入即停止。只使用悟空摄像头，无需正对镜头。未勾选下方选项时只发送姿态摘要，照片在本机处理。关闭后仍可主动求助。</span>
          </label>
          <label className="block rounded-xl bg-emerald-50 p-3 text-xs text-emerald-900">
            <input type="checkbox" checked={images} disabled={!enabled || !observe} onChange={e=>setImages(e.target.checked)} /> 让 DeepSeek 直接看悟空画面
            <span className="block mt-1">仅本标签页。每轮自动发送 3 张悟空摄像头照片到 DeepSeek 官方接口，可能包含面孔、书本和周围环境。需已获拍摄和上传许可。只支持 deepseek-flash。图片判断和草稿分析分开发送。</span>
          </label>
          <label className="block rounded-xl bg-emerald-50 p-3 text-xs text-emerald-900">
            {document.querySelector('meta[name="tablet-agent"]') ? <span>平板使用内置晓伊语音提示，个性化反馈显示在屏幕上。</span> : <><input type="checkbox" checked={onlineVoice} onChange={e=>setOnlineVoice(e.target.checked)} /> 晓伊在线朗读个性化反馈
            <span className="block mt-1">本标签页开启后，会把要朗读的衔接语和纠错提示发给微软语音服务，可能含作答片段。关闭或网络异常时播放本地晓伊提示，具体反馈仍显示在网页上。</span></>}
          </label></> : <label className="flex cursor-pointer items-center justify-between rounded-xl border border-slate-200 bg-slate-50 px-3 py-2.5 text-xs text-slate-700">
            <span>自习态 L2/L3 气泡自动朗读中文语音</span>
            <input
              type="checkbox"
              checked={form.enableWukongVoice}
              onChange={(e) =>
                setForm({ ...form, enableWukongVoice: e.target.checked })
              }
              className="h-4 w-4 rounded accent-indigo-600"
            />
          </label>}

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
                {writingEnabled !== undefined ? "重置" : "用 Mock"}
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
