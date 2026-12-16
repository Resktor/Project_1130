import {
  ArrowRight,
  CheckCircle2,
  Eye,
  RotateCcw,
  Send,
  Sparkles,
  Volume2,
} from 'lucide-react';
import { useState, type FormEvent } from 'react';
import { generateRoleplayReply } from '../../../agent/llmClient';
import { track } from '../../../telemetry/tracker';
import type { RoleplayWidgetProps } from '../../../types/agentUi';
import type { PlaybackRate, SubtitleMode } from '../../../types/textbook';
import { speakEnglish } from '../../../utils/speechPlayer';

interface RoleplayAtomicCardProps {
  propsData: RoleplayWidgetProps;
  playbackRate: PlaybackRate;
  subtitleMode: SubtitleMode;
  onComplete: () => void;
}

interface ChatMessage {
  id: string;
  role: 'ai' | 'user';
  textEn: string;
  textZh?: string;
  coachFeedbackZh?: string;
  polishedSentenceEn?: string;
  sourceLabel?: string;
}

export function RoleplayAtomicCard({
  propsData,
  playbackRate,
  subtitleMode,
  onComplete,
}: RoleplayAtomicCardProps) {
  const turns = propsData.turns;
  const totalRounds = turns.length;
  const [roundIndex, setRoundIndex] = useState(0);
  const [messages, setMessages] = useState<ChatMessage[]>(() => [
    {
      id: 'dyn-init-1',
      role: 'ai',
      textEn: turns[0]?.aiPromptEn ?? 'Hi! Ready for the English reading club?',
      textZh: turns[0]?.aiPromptZh,
    },
  ]);
  const [inputText, setInputText] = useState('');
  const [isReplying, setIsReplying] = useState(false);
  const [showScaffoldHints, setShowScaffoldHints] = useState(
    !propsData.hideQuickRepliesByDefault,
  );

  const currentTurn = turns[roundIndex] ?? null;
  const isFinished = roundIndex >= totalRounds;
  const showZh = subtitleMode === 'bilingual' || subtitleMode === 'zh';

  const submitTurn = async (text: string) => {
    const clean = text.trim();
    if (!clean || isReplying || isFinished || !currentTurn) return;

    setMessages((prev) => [
      ...prev,
      { id: `usr_${Date.now()}`, role: 'user', textEn: clean },
    ]);
    setInputText('');
    setIsReplying(true);

    const nextTurn = turns[roundIndex + 1];
    const reply = await generateRoleplayReply({
      round: currentTurn.round,
      totalRounds,
      aiPromptEn: currentTurn.aiPromptEn,
      userReply: clean,
      nextPromptEn: nextTurn?.aiPromptEn,
      nextPromptZh: nextTurn?.aiPromptZh,
      scenarioFocus: propsData.scenarioFocus,
    });

    setMessages((prev) => [
      ...prev,
      {
        id: `ai_${Date.now()}`,
        role: 'ai',
        textEn: reply.replyEn,
        textZh: reply.replyZh,
        coachFeedbackZh: reply.coachFeedbackZh,
        polishedSentenceEn: reply.polishedSentenceEn,
        sourceLabel: reply.sourceLabel,
      },
    ]);
    setRoundIndex((prev) => prev + 1);
    setIsReplying(false);

    track('speaking_turn', {
      round: currentTurn.round,
      totalRounds,
      sourceLabel: reply.sourceLabel,
      dynamicStage: true,
    });
  };

  const handleSubmit = (e: FormEvent) => {
    e.preventDefault();
    void submitTurn(inputText);
  };

  const handleReset = () => {
    setRoundIndex(0);
    setMessages([
      {
        id: `dyn_init_${Date.now()}`,
        role: 'ai',
        textEn: turns[0]?.aiPromptEn ?? '',
        textZh: turns[0]?.aiPromptZh,
      },
    ]);
    setInputText('');
  };

  return (
    <div data-testid="roleplay-atomic-card" className="space-y-4">
      <div className="flex flex-wrap items-center justify-between gap-2 border-b border-slate-100 pb-3">
        <div>
          <h3 className="text-sm font-bold text-slate-900">{propsData.titleZh}</h3>
          <p className="mt-0.5 text-xs text-slate-500">
            {propsData.scenarioDescZh}（第 {Math.min(roundIndex + 1, totalRounds)} / {totalRounds} 轮）
          </p>
        </div>
        <button
          type="button"
          onClick={handleReset}
          className="inline-flex h-7.5 items-center gap-1 rounded-lg px-2.5 text-xs text-slate-500 hover:bg-slate-100 hover:text-slate-800"
        >
          <RotateCcw className="h-3.5 w-3.5" />
          重开
        </button>
      </div>

      <div className="thin-scrollbar max-h-72 space-y-2.5 overflow-y-auto pr-1">
        {messages.map((msg) => (
          <div
            key={msg.id}
            className={`flex flex-col ${msg.role === 'user' ? 'items-end' : 'items-start'}`}
          >
            <div
              className={`max-w-[88%] rounded-2xl px-3.5 py-2.5 text-xs leading-relaxed ${
                msg.role === 'user'
                  ? 'bg-indigo-600 text-white'
                  : 'bg-slate-50/90 text-slate-800'
              }`}
            >
              <div className="flex items-start justify-between gap-2">
                <p className="font-medium">{msg.textEn}</p>
                {msg.role === 'ai' && (
                  <button
                    type="button"
                    onClick={() => speakEnglish(msg.textEn, playbackRate)}
                    className="shrink-0 rounded-md p-1 text-indigo-600 hover:bg-indigo-100"
                  >
                    <Volume2 className="h-3.5 w-3.5" />
                  </button>
                )}
              </div>
              {msg.textZh && showZh && (
                <p className="mt-1 text-[11px] text-slate-500">{msg.textZh}</p>
              )}
            </div>

            {msg.coachFeedbackZh && (
              <div className="mt-1 max-w-[88%] rounded-xl border border-emerald-200 bg-emerald-50/70 px-3 py-1.5 text-[11px] text-emerald-900">
                <span className="inline-flex items-center gap-1 font-semibold">
                  <Sparkles className="h-3 w-3 text-emerald-600" />
                  {msg.coachFeedbackZh}
                </span>
                {msg.sourceLabel && (
                  <span className="ml-2 text-[10px] text-emerald-700">({msg.sourceLabel})</span>
                )}
              </div>
            )}
          </div>
        ))}
      </div>

      {!isFinished && currentTurn ? (
        <div className="space-y-2 border-t border-slate-100 pt-2.5">
          {propsData.hideQuickRepliesByDefault && !showScaffoldHints ? (
            <div className="flex items-center justify-between rounded-xl border border-indigo-200 bg-indigo-50/60 px-3 py-2 text-xs text-indigo-900">
              <span>🚀 撤支架进阶模式：请尝试自己组织英文回答！</span>
              <button
                type="button"
                onClick={() => setShowScaffoldHints(true)}
                className="inline-flex items-center gap-1 rounded-lg bg-white px-2 py-1 text-[11px] font-semibold text-indigo-700 shadow-2xs"
              >
                <Eye className="h-3 w-3" />
                需要参考句？
              </button>
            </div>
          ) : (
            <div className="space-y-1.5">
              <p className="text-[11px] text-slate-500">💡 {currentTurn.coachTipZh}</p>
              <div className="flex flex-wrap gap-1.5">
                {currentTurn.quickReplies.map((reply) => (
                  <button
                    key={reply}
                    type="button"
                    disabled={isReplying}
                    onClick={() => void submitTurn(reply)}
                    className="rounded-xl border border-indigo-200 bg-indigo-50/60 px-2.5 py-1.5 text-left text-xs font-medium text-indigo-800 hover:bg-indigo-100"
                  >
                    {reply}
                  </button>
                ))}
              </div>
            </div>
          )}

          <form onSubmit={handleSubmit} className="flex items-center gap-2">
            <input
              type="text"
              value={inputText}
              onChange={(e) => setInputText(e.target.value)}
              placeholder="输入英文回复..."
              className="h-9 flex-1 rounded-xl border border-slate-200 px-3 text-xs text-slate-900 outline-none focus:border-indigo-500"
            />
            <button
              type="submit"
              disabled={!inputText.trim() || isReplying}
              className="inline-flex h-9 items-center gap-1 rounded-xl bg-indigo-600 px-3.5 text-xs font-semibold text-white hover:bg-indigo-700 disabled:bg-slate-200 disabled:text-slate-400"
            >
              <Send className="h-3.5 w-3.5" />
              {isReplying ? '回复中...' : '发送'}
            </button>
          </form>
        </div>
      ) : (
        <div className="flex flex-wrap items-center justify-between gap-2 rounded-xl border border-emerald-200 bg-emerald-50 px-3.5 py-2.5 text-xs font-semibold text-emerald-800">
          <span className="inline-flex items-center gap-1.5">
            <CheckCircle2 className="h-4 w-4 text-emerald-600" />
            太棒了！你已完成全部 {totalRounds} 轮情景对话！
          </span>
          <button
            type="button"
            onClick={onComplete}
            className="inline-flex h-8 items-center gap-1 rounded-lg bg-emerald-600 px-3 text-xs font-semibold text-white hover:bg-emerald-700"
          >
            {propsData.isRefreshBreak ? '换脑完成 · 回到原卡' : '进阶到口语作品录制'}
            <ArrowRight className="h-3.5 w-3.5" />
          </button>
        </div>
      )}
    </div>
  );
}
