import { Database, GitBranch, Layers, Volume2 } from 'lucide-react';
import type { UnitKnowledgeBase } from '../../types/agentUi';
import type { PlaybackRate } from '../../types/textbook';
import { speakEnglish } from '../../utils/speechPlayer';

interface KnowledgeBaseInspectorProps {
  kb: UnitKnowledgeBase | null;
  playbackRate: PlaybackRate;
  onJumpToDynamicKp: (kpId: string) => void;
}

export function KnowledgeBaseInspector({
  kb,
  playbackRate,
  onJumpToDynamicKp,
}: KnowledgeBaseInspectorProps) {
  if (!kb) {
    return (
      <div className="mx-auto max-w-4xl rounded-2xl border border-slate-200 bg-white p-6 text-center text-xs text-slate-500">
        正在加载后端教材知识库 `unit1_kb.json`...
      </div>
    );
  }

  return (
    <div className="mx-auto flex w-full max-w-4xl flex-col gap-4 pb-20">
      <section className="rounded-2xl border border-slate-200 bg-white p-4 shadow-2xs sm:p-5">
        <div className="flex flex-wrap items-center justify-between gap-3">
          <div className="flex items-center gap-2.5">
            <span className="inline-flex h-9 w-9 items-center justify-center rounded-xl bg-indigo-50 text-indigo-600">
              <Database className="h-5 w-5" />
            </span>
            <div>
              <h2 className="text-sm font-bold text-slate-900">
                教材知识库后台视图 · {kb.code} {kb.title}
              </h2>
              <p className="text-xs text-slate-500">{kb.description}</p>
            </div>
          </div>
        </div>

        <div className="mt-4 rounded-xl border border-slate-200 bg-slate-50/70 p-3">
          <p className="text-xs font-bold text-slate-800">单元教学目标（RAG 唯一权威目标源）</p>
          <ul className="mt-1.5 space-y-1 text-xs text-slate-600">
            {kb.objectives.map((obj) => (
              <li key={obj}>• {obj}</li>
            ))}
          </ul>
        </div>
      </section>

      <section className="rounded-2xl border border-slate-200 bg-white p-4 shadow-2xs sm:p-5">
        <div className="mb-3 flex items-center gap-2">
          <GitBranch className="h-4 w-4 text-indigo-600" />
          <h3 className="text-sm font-bold text-slate-900">
            知识点依赖图（Knowledge Graph · {kb.knowledgeGraph.length} 节点）
          </h3>
        </div>
        <div className="grid gap-3 sm:grid-cols-2">
          {kb.knowledgeGraph.map((node) => (
            <div
              key={node.id}
              className="flex flex-col justify-between rounded-2xl border border-slate-200 bg-slate-50/60 p-3.5 text-xs"
            >
              <div>
                <div className="flex items-center justify-between gap-2">
                  <span className="font-bold text-slate-900">{node.titleZh}</span>
                  <span className="rounded bg-indigo-50 px-1.5 py-0.5 font-mono text-[10px] text-indigo-700">
                    {node.id}
                  </span>
                </div>
                <p className="mt-1 text-[11px] text-slate-600">{node.summaryZh}</p>
                <p className="mt-1.5 font-mono text-[10px] text-slate-400">
                  前置依赖：{node.prerequisites.length > 0 ? node.prerequisites.join(', ') : '无（入门节点）'}
                </p>
              </div>
              <button
                type="button"
                onClick={() => onJumpToDynamicKp(node.id)}
                className="mt-2.5 inline-flex h-7 items-center justify-center rounded-lg border border-indigo-200 bg-white px-2 text-[11px] font-semibold text-indigo-700 hover:bg-indigo-50"
              >
                在 AI 动态舞台练习此节点
              </button>
            </div>
          ))}
        </div>
      </section>

      <section className="rounded-2xl border border-slate-200 bg-white p-4 shadow-2xs sm:p-5">
        <div className="mb-3 flex items-center gap-2">
          <Layers className="h-4 w-4 text-indigo-600" />
          <h3 className="text-sm font-bold text-slate-900">
            核心词库与词块索引（{kb.vocabulary.length} 词 · {kb.chunks.length} 词块 ·{' '}
            {Object.keys(kb.audioIndex).length} 条音频片段）
          </h3>
        </div>
        <div className="flex flex-wrap gap-2">
          {kb.vocabulary.map((v) => (
            <button
              key={v.id}
              type="button"
              onClick={() => speakEnglish(v.word, playbackRate)}
              className="inline-flex items-center gap-1.5 rounded-xl border border-slate-200 bg-slate-50 px-3 py-1.5 text-xs text-slate-800 hover:border-indigo-300 hover:bg-white"
            >
              <Volume2 className="h-3.5 w-3.5 text-indigo-600" />
              <span className="font-semibold">{v.word}</span>
              <span className="text-slate-500">{v.meaningZh}</span>
            </button>
          ))}
        </div>
      </section>
    </div>
  );
}
