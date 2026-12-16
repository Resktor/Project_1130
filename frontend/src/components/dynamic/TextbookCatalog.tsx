import {
  ArrowRight,
  BookOpen,
  Film,
  Headphones,
  MessageSquare,
  Mic,
  Sparkles,
  Volume2,
  Waves,
} from 'lucide-react';
import type {
  KnowledgeProgressItem,
  UnitKnowledgeBase,
  WidgetType,
} from '../../types/agentUi';
import type { PlaybackRate } from '../../types/textbook';
import { speakEnglish } from '../../utils/speechPlayer';

export interface CatalogLaunchTarget {
  kpId: string;
  labelZh: string;
  chunkId?: string;
  lessonId?: string;
  quizId?: string;
  widgetType?: WidgetType;
}

interface TextbookCatalogProps {
  kb: UnitKnowledgeBase | null;
  knowledgeProgress: KnowledgeProgressItem[];
  playbackRate: PlaybackRate;
  onLaunchTask: (target: CatalogLaunchTarget) => void;
}

export function TextbookCatalog({
  kb,
  knowledgeProgress,
  playbackRate,
  onLaunchTask,
}: TextbookCatalogProps) {
  if (!kb) {
    return (
      <div className="mx-auto max-w-4xl rounded-3xl bg-white p-8 text-center text-xs text-slate-500 ring-1 ring-slate-200/70">
        正在加载教材目录资源...
      </div>
    );
  }

  const kpProgressMap = new Map(knowledgeProgress.map((item) => [item.kpId, item]));
  const quizzesBySection = (sectionId: string) =>
    kb.quizBank.filter((q) => q.sectionId === sectionId);

  const renderMasteryBadge = (kpId: string) => {
    const prog = kpProgressMap.get(kpId);
    if (!prog) return null;
    const pct = Math.round(prog.mastery * 100);
    const tone =
      prog.status === 'mastered'
        ? 'bg-emerald-50 text-emerald-700'
        : prog.status === 'needs_work'
          ? 'bg-rose-50 text-rose-700'
          : prog.status === 'improving'
            ? 'bg-amber-50 text-amber-700'
            : 'bg-slate-100 text-slate-500';
    return (
      <span className={`rounded-full px-2 py-0.5 font-mono text-[10px] font-semibold ${tone}`}>
        掌握 {pct}%
      </span>
    );
  };

  return (
    <div
      data-testid="textbook-catalog"
      className="mx-auto flex w-full max-w-4xl flex-col gap-4 pb-20"
    >
      {/* Unit Banner */}
      <section className="rounded-3xl bg-white p-5 shadow-[0_2px_16px_rgba(15,23,42,0.04)] ring-1 ring-slate-200/70">
        <div className="flex flex-wrap items-center justify-between gap-3">
          <div>
            <span className="inline-flex items-center gap-1 rounded-full bg-indigo-50 px-2.5 py-0.5 text-[11px] font-semibold text-indigo-700">
              <BookOpen className="h-3.5 w-3.5" />
              {kb.code} 教材目录 · 7 大听说读板块
            </span>
            <h2 className="mt-1.5 text-base font-bold text-slate-900">{kb.title}</h2>
            <p className="mt-0.5 text-xs text-slate-500">
              按教材结构浏览全部单元资源，点击任意具体任务即刻进入智能伴学动态舞台练习。
            </p>
          </div>
          <button
            type="button"
            data-testid="catalog-quick-chk3-btn"
            onClick={() =>
              onLaunchTask({
                kpId: 'kp_chunks_invite',
                chunkId: 'chk-3',
                widgetType: 'shadowing_card',
                labelZh: '重点示范 · chk-3 跟读',
              })
            }
            className="inline-flex h-9 items-center gap-1.5 rounded-xl bg-indigo-600 px-3.5 text-xs font-semibold text-white shadow-xs transition hover:bg-indigo-700"
          >
            <Mic className="h-3.5 w-3.5" />
            直达重点词块跟读 (chk-3)
            <ArrowRight className="h-3.5 w-3.5" />
          </button>
        </div>
      </section>

      {/* 1. Opening Video & 2. Warm-Up */}
      <div className="grid gap-4 md:grid-cols-2">
        <section className="flex flex-col justify-between rounded-3xl bg-white p-4 shadow-[0_2px_12px_rgba(15,23,42,0.03)] ring-1 ring-slate-200/70">
          <div>
            <div className="flex items-center justify-between gap-2">
              <div className="flex items-center gap-2">
                <span className="inline-flex h-7 w-7 items-center justify-center rounded-xl bg-slate-100 text-slate-600">
                  <Film className="h-4 w-4" />
                </span>
                <div>
                  <h3 className="text-xs font-bold text-slate-900">1. Opening Video</h3>
                  <p className="text-[11px] text-slate-500">单元情境导入（本期不含视频播放器）</p>
                </div>
              </div>
              {renderMasteryBadge('kp_club_vocab')}
            </div>

            <div className="mt-3 space-y-1.5">
              {quizzesBySection('opening_video').map((q) => (
                <button
                  key={q.id}
                  type="button"
                  onClick={() =>
                    onLaunchTask({
                      kpId: q.knowledgeIds?.[0] ?? 'kp_club_vocab',
                      quizId: q.id,
                      widgetType: 'vocab_card',
                      labelZh: `Opening Video · ${q.id}`,
                    })
                  }
                  className="flex w-full items-center justify-between gap-2 rounded-xl border border-slate-200/80 bg-slate-50/70 px-3 py-2 text-left text-xs transition hover:border-indigo-300 hover:bg-indigo-50/40"
                >
                  <span className="truncate font-medium text-slate-700">{q.promptZh}</span>
                  <ArrowRight className="h-3.5 w-3.5 shrink-0 text-indigo-500" />
                </button>
              ))}
            </div>
          </div>
        </section>

        <section className="flex flex-col justify-between rounded-3xl bg-white p-4 shadow-[0_2px_12px_rgba(15,23,42,0.03)] ring-1 ring-slate-200/70">
          <div>
            <div className="flex items-center justify-between gap-2">
              <div className="flex items-center gap-2">
                <span className="inline-flex h-7 w-7 items-center justify-center rounded-xl bg-amber-50 text-amber-600">
                  <Sparkles className="h-4 w-4" />
                </span>
                <div>
                  <h3 className="text-xs font-bold text-slate-900">2. Warm-Up</h3>
                  <p className="text-[11px] text-slate-500">热身听辨与下午行程排序</p>
                </div>
              </div>
              {renderMasteryBadge('kp_time_place')}
            </div>

            <div className="mt-3 space-y-1.5">
              {quizzesBySection('warm_up').map((q) => (
                <button
                  key={q.id}
                  type="button"
                  onClick={() =>
                    onLaunchTask({
                      kpId: q.knowledgeIds?.[0] ?? 'kp_time_place',
                      quizId: q.id,
                      lessonId: 'u1-l1',
                      widgetType: 'listening_card',
                      labelZh: `Warm-Up · ${q.id}`,
                    })
                  }
                  className="flex w-full items-center justify-between gap-2 rounded-xl border border-slate-200/80 bg-slate-50/70 px-3 py-2 text-left text-xs transition hover:border-indigo-300 hover:bg-indigo-50/40"
                >
                  <span className="truncate font-medium text-slate-700">{q.promptZh}</span>
                  <ArrowRight className="h-3.5 w-3.5 shrink-0 text-indigo-500" />
                </button>
              ))}
            </div>
          </div>
        </section>
      </div>

      {/* 3. Vocabulary */}
      <section className="rounded-3xl bg-white p-4 shadow-[0_2px_12px_rgba(15,23,42,0.03)] ring-1 ring-slate-200/70 sm:p-5">
        <div className="flex flex-wrap items-center justify-between gap-2">
          <div className="flex items-center gap-2">
            <span className="inline-flex h-7 w-7 items-center justify-center rounded-xl bg-sky-50 text-sky-600">
              <BookOpen className="h-4 w-4" />
            </span>
            <div>
              <h3 className="text-xs font-bold text-slate-900">
                3. Vocabulary（{kb.vocabulary.length} 个核心词）
              </h3>
              <p className="text-[11px] text-slate-500">点击单词试听原声，或进入词汇辨析任务</p>
            </div>
          </div>
          <div className="flex items-center gap-2">
            {renderMasteryBadge('kp_club_vocab')}
            <button
              type="button"
              onClick={() =>
                onLaunchTask({
                  kpId: 'kp_club_vocab',
                  quizId: 'voc-q1',
                  widgetType: 'vocab_card',
                  labelZh: 'Vocabulary · 词汇点读辨析',
                })
              }
              className="inline-flex h-7.5 items-center gap-1 rounded-lg bg-sky-50 px-2.5 text-[11px] font-semibold text-sky-700 hover:bg-sky-100"
            >
              进入词汇学习
              <ArrowRight className="h-3 w-3" />
            </button>
          </div>
        </div>

        <div className="mt-3 grid gap-2 sm:grid-cols-3">
          {kb.vocabulary.map((v) => (
            <button
              key={v.id}
              type="button"
              onClick={() => speakEnglish(v.word, playbackRate)}
              className="flex items-center justify-between rounded-xl border border-slate-200/80 bg-slate-50/60 px-3 py-2 text-left text-xs transition hover:border-sky-300 hover:bg-white"
            >
              <div className="min-w-0">
                <p className="font-bold text-slate-900">
                  {v.emoji} {v.word}{' '}
                  <span className="font-normal text-[10px] text-slate-400">{v.partOfSpeech}</span>
                </p>
                <p className="truncate text-[11px] text-slate-500">{v.meaningZh}</p>
              </div>
              <Volume2 className="h-3.5 w-3.5 shrink-0 text-sky-600" />
            </button>
          ))}
        </div>
      </section>

      {/* 4. Chunks (Core Shadowing Section) */}
      <section className="rounded-3xl bg-gradient-to-br from-indigo-50/60 via-white to-sky-50/50 p-4 shadow-[0_2px_14px_rgba(79,70,229,0.06)] ring-1 ring-indigo-200/80 sm:p-5">
        <div className="flex flex-wrap items-center justify-between gap-2">
          <div className="flex items-center gap-2">
            <span className="inline-flex h-7 w-7 items-center justify-center rounded-xl bg-indigo-600 text-white">
              <Mic className="h-4 w-4" />
            </span>
            <div>
              <h3 className="text-xs font-bold text-slate-900">
                4. Chunks · 500ms 影子跟读与语音评测（{kb.chunks.length} 组词块）
              </h3>
              <p className="text-[11px] text-slate-600">
                点击任一词块直接进入真实麦克风跟读闭环（含 5s 沉默分支、漏词高亮与三遍验证）
              </p>
            </div>
          </div>
          {renderMasteryBadge('kp_chunks_invite')}
        </div>

        <div className="mt-3 grid gap-2.5 sm:grid-cols-2">
          {kb.chunks.map((chunk) => {
            const isFeatured = chunk.id === 'chk-3';
            return (
              <button
                key={chunk.id}
                type="button"
                data-testid={`catalog-chunk-${chunk.id}`}
                onClick={() =>
                  onLaunchTask({
                    kpId: 'kp_chunks_invite',
                    chunkId: chunk.id,
                    widgetType: 'shadowing_card',
                    labelZh: `Chunks · ${chunk.id}`,
                  })
                }
                className={`flex flex-col justify-between rounded-2xl border p-3.5 text-left transition ${
                  isFeatured
                    ? 'border-indigo-400 bg-white shadow-xs ring-2 ring-indigo-500/15 hover:border-indigo-500'
                    : 'border-slate-200/90 bg-white/90 hover:border-indigo-300 hover:bg-white'
                }`}
              >
                <div>
                  <div className="flex items-center justify-between gap-2">
                    <span className="font-mono text-[10px] font-bold text-indigo-600">
                      {chunk.id}
                    </span>
                    {isFeatured && (
                      <span className="rounded-full bg-indigo-600 px-2 py-0.5 text-[10px] font-semibold text-white">
                        重点示范闭环
                      </span>
                    )}
                  </div>
                  <p className="mt-1 text-xs font-bold text-slate-900">{chunk.chunkEn}</p>
                  <p className="mt-0.5 text-[11px] text-slate-700">{chunk.exampleEn}</p>
                  <p className="mt-0.5 text-[11px] text-slate-500">{chunk.exampleZh}</p>
                </div>
                <div className="mt-2.5 flex items-center justify-between text-[11px] font-semibold text-indigo-700">
                  <span>重读词：{chunk.stressedWords.join(' / ')}</span>
                  <span className="inline-flex items-center gap-0.5">
                    开始跟读 <ArrowRight className="h-3.5 w-3.5" />
                  </span>
                </div>
              </button>
            );
          })}
        </div>
      </section>

      {/* 5. Pronunciation */}
      <section className="rounded-3xl bg-white p-4 shadow-[0_2px_12px_rgba(15,23,42,0.03)] ring-1 ring-slate-200/70 sm:p-5">
        <div className="flex flex-wrap items-center justify-between gap-2">
          <div className="flex items-center gap-2">
            <span className="inline-flex h-7 w-7 items-center justify-center rounded-xl bg-violet-50 text-violet-600">
              <Waves className="h-4 w-4" />
            </span>
            <div>
              <h3 className="text-xs font-bold text-slate-900">
                5. Pronunciation（{kb.pronunciationRules.length} 条重音规律 ·{' '}
                {quizzesBySection('pronunciation').length} 题）
              </h3>
              <p className="text-[11px] text-slate-500">实词重读与词内重音节奏训练</p>
            </div>
          </div>
          {renderMasteryBadge('kp_content_stress')}
        </div>

        <div className="mt-3 grid gap-2 sm:grid-cols-2">
          {quizzesBySection('pronunciation').map((q, idx) => {
            const rule = kb.pronunciationRules[idx];
            return (
              <button
                key={q.id}
                type="button"
                onClick={() =>
                  onLaunchTask({
                    kpId: 'kp_content_stress',
                    quizId: q.id,
                    widgetType: 'quiz_card',
                    labelZh: `Pronunciation · ${q.id}`,
                  })
                }
                className="flex flex-col justify-between rounded-2xl border border-slate-200/80 bg-slate-50/70 p-3 text-left text-xs transition hover:border-violet-300 hover:bg-violet-50/40"
              >
                <div>
                  <p className="font-bold text-slate-900">
                    {rule ? rule.titleZh : `重音标选 ${idx + 1}`}
                  </p>
                  <p className="mt-1 text-[11px] text-slate-600">{q.promptZh}</p>
                </div>
                <span className="mt-2 inline-flex items-center gap-1 text-[11px] font-semibold text-violet-700">
                  进入标重音练习 <ArrowRight className="h-3 w-3" />
                </span>
              </button>
            );
          })}
        </div>
      </section>

      {/* 6. Listening */}
      <section className="rounded-3xl bg-white p-4 shadow-[0_2px_12px_rgba(15,23,42,0.03)] ring-1 ring-slate-200/70 sm:p-5">
        <div className="flex flex-wrap items-center justify-between gap-2">
          <div className="flex items-center gap-2">
            <span className="inline-flex h-7 w-7 items-center justify-center rounded-xl bg-emerald-50 text-emerald-600">
              <Headphones className="h-4 w-4" />
            </span>
            <div>
              <h3 className="text-xs font-bold text-slate-900">
                6. Listening（{kb.lessons.length} 篇课文原声 · {quizzesBySection('listening').length} 题）
              </h3>
              <p className="text-[11px] text-slate-500">支持自由切换 Lesson 1 / Lesson 2 原声与对应精听题</p>
            </div>
          </div>
          <div className="flex items-center gap-1.5">
            {renderMasteryBadge('kp_time_place')}
            {renderMasteryBadge('kp_listening_detail')}
          </div>
        </div>

        <div className="mt-3 grid gap-2.5 sm:grid-cols-2">
          {kb.lessons.map((lesson) => (
            <button
              key={lesson.id}
              type="button"
              data-testid={`catalog-lesson-${lesson.id}`}
              onClick={() =>
                onLaunchTask({
                  kpId: lesson.id === 'u1-l2' ? 'kp_club_vocab' : 'kp_time_place',
                  lessonId: lesson.id,
                  quizId: lesson.id === 'u1-l2' ? 'voc-q1' : 'lis-q1',
                  widgetType: 'listening_card',
                  labelZh: `Listening · ${lesson.id}`,
                })
              }
              className="flex flex-col justify-between rounded-2xl border border-slate-200/80 bg-slate-50/70 p-3.5 text-left text-xs transition hover:border-emerald-300 hover:bg-emerald-50/40"
            >
              <div>
                <div className="flex items-center justify-between gap-2">
                  <span className="font-bold text-slate-900">{lesson.title}</span>
                  <span className="rounded bg-white px-1.5 py-0.5 font-mono text-[10px] text-slate-500">
                    {lesson.sentences.length} 句
                  </span>
                </div>
                <p className="mt-1 text-[11px] text-slate-500">{lesson.subtitle}</p>
              </div>
              <span className="mt-2.5 inline-flex items-center gap-1 text-[11px] font-semibold text-emerald-700">
                加载本课音频并精听 <ArrowRight className="h-3.5 w-3.5" />
              </span>
            </button>
          ))}
        </div>

        <div className="mt-2.5 flex flex-wrap gap-1.5">
          {quizzesBySection('listening').map((q) => (
            <button
              key={q.id}
              type="button"
              onClick={() =>
                onLaunchTask({
                  kpId: q.knowledgeIds?.[0] ?? 'kp_listening_detail',
                  lessonId: 'u1-l1',
                  quizId: q.id,
                  widgetType: 'listening_card',
                  labelZh: `精听题 · ${q.id}`,
                })
              }
              className="inline-flex items-center gap-1 rounded-xl border border-slate-200 bg-white px-2.5 py-1.5 text-[11px] font-medium text-slate-700 hover:border-emerald-300 hover:text-emerald-700"
            >
              <span>{q.id}</span>
              <span className="max-w-[16rem] truncate text-slate-500">{q.promptZh}</span>
            </button>
          ))}
        </div>
      </section>

      {/* 7. Speaking */}
      <section className="rounded-3xl bg-white p-4 shadow-[0_2px_12px_rgba(15,23,42,0.03)] ring-1 ring-slate-200/70 sm:p-5">
        <div className="flex flex-wrap items-center justify-between gap-2">
          <div className="flex items-center gap-2">
            <span className="inline-flex h-7 w-7 items-center justify-center rounded-xl bg-rose-50 text-rose-600">
              <MessageSquare className="h-4 w-4" />
            </span>
            <div>
              <h3 className="text-xs font-bold text-slate-900">7. Speaking · 口语对话与作品输出</h3>
              <p className="text-[11px] text-slate-500">社团迎新角色扮演与个人口语作品录制</p>
            </div>
          </div>
          {renderMasteryBadge('kp_speaking_transfer')}
        </div>

        <div className="mt-3 grid gap-2.5 sm:grid-cols-2">
          <button
            type="button"
            onClick={() =>
              onLaunchTask({
                kpId: 'kp_speaking_transfer',
                widgetType: 'roleplay_card',
                labelZh: 'Speaking · 情景对话',
              })
            }
            className="flex items-center justify-between rounded-2xl border border-slate-200/80 bg-slate-50/70 p-3.5 text-left text-xs transition hover:border-rose-300 hover:bg-rose-50/40"
          >
            <div>
              <p className="font-bold text-slate-900">社团迎新情景对话</p>
              <p className="mt-0.5 text-[11px] text-slate-500">与 Liam 完成 3 轮社团话题问答</p>
            </div>
            <ArrowRight className="h-4 w-4 shrink-0 text-rose-600" />
          </button>

          <button
            type="button"
            onClick={() =>
              onLaunchTask({
                kpId: 'kp_speaking_transfer',
                widgetType: 'recording_card',
                labelZh: 'Speaking · 作品录制',
              })
            }
            className="flex items-center justify-between rounded-2xl border border-slate-200/80 bg-slate-50/70 p-3.5 text-left text-xs transition hover:border-rose-300 hover:bg-rose-50/40"
          >
            <div>
              <p className="font-bold text-slate-900">个人口语作品录制</p>
              <p className="mt-0.5 text-[11px] text-slate-500">录制 3–4 句英文介绍你的英语阅读社团</p>
            </div>
            <ArrowRight className="h-4 w-4 shrink-0 text-rose-600" />
          </button>
        </div>
      </section>
    </div>
  );
}
