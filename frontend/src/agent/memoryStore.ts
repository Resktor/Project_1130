import { track } from '../telemetry/tracker';
import type { SectionId, TriggerLevel } from '../types/textbook';

const DEFAULT_SHARED_CONCEPTS: string[] = [
  '校园社团邀约句式：What time does ... start? / Let us meet at ...',
  '重点时间与地点表达：at four thirty / Room 204 on the second floor',
  '英语实词重读规则：名词、实义动词、数词与时间词重读',
  '影子跟读技巧：听完示范后停顿 500ms 即刻开口跟读 3 遍',
];

export interface WeakPointNote {
  id: string;
  label: string;
  anchor: string;
  sectionId: SectionId;
  reason: string;
  missCount: number;
  status: 'needs_work' | 'improving' | 'mastered';
  updatedAtIso: string;
}

export interface HintHistoryNote {
  id: string;
  level: TriggerLevel;
  anchor: string;
  summary: string;
  outcome: 'pending' | 'accept' | 'ignore' | 'interrupt';
  timestampIso: string;
}

export interface SharedClassroomContext {
  unitTitle: string;
  taughtConcepts: string[];
  visitedSections: SectionId[];
}

export interface IndividualStudentNotes {
  studentId: string;
  weakPoints: WeakPointNote[];
  hintHistory: HintHistoryNote[];
  independentWins: string[];
  pacePreference: string;
  lastUpdateSummary: string;
  updatedAtIso: string;
}

export interface DualLayerMemorySnapshot {
  sharedContext: SharedClassroomContext;
  individualNotes: IndividualStudentNotes;
}

const STORAGE_KEY = 'wukong_embodied_memory_v1';

function createInitialSnapshot(): DualLayerMemorySnapshot {
  return {
    sharedContext: {
      unitTitle: 'Unit 1 · Campus Morning & Space Reading Club',
      taughtConcepts: [...DEFAULT_SHARED_CONCEPTS],
      visitedSections: [],
    },
    individualNotes: {
      studentId: 'stu_demo_01',
      weakPoints: [],
      hintHistory: [],
      independentWins: [],
      pacePreference: '1.0x 标准语速',
      lastUpdateSummary: '会话初始化完成，等待学习行为记录',
      updatedAtIso: new Date().toISOString(),
    },
  };
}

function loadFromStorage(): DualLayerMemorySnapshot {
  try {
    const raw = localStorage.getItem(STORAGE_KEY);
    if (!raw) return createInitialSnapshot();
    const parsed = JSON.parse(raw) as DualLayerMemorySnapshot;
    if (!parsed.sharedContext || !parsed.individualNotes) {
      return createInitialSnapshot();
    }
    return parsed;
  } catch {
    return createInitialSnapshot();
  }
}

export class DualLayerMemoryStore {
  private snapshot: DualLayerMemorySnapshot = loadFromStorage();
  private readonly listeners = new Set<(snap: DualLayerMemorySnapshot) => void>();

  getSnapshot(): DualLayerMemorySnapshot {
    return structuredClone(this.snapshot);
  }

  subscribe(listener: (snap: DualLayerMemorySnapshot) => void): () => void {
    this.listeners.add(listener);
    return () => {
      this.listeners.delete(listener);
    };
  }

  markSectionVisited(sectionId: SectionId): void {
    if (this.snapshot.sharedContext.visitedSections.includes(sectionId)) return;
    this.snapshot.sharedContext.visitedSections.push(sectionId);
    this.persistAndNotify(`共享上下文新增板块进度：${sectionId}`);
  }

  updatePacePreference(rateLabel: string): void {
    if (this.snapshot.individualNotes.pacePreference === rateLabel) return;
    this.snapshot.individualNotes.pacePreference = rateLabel;
    this.snapshot.individualNotes.lastUpdateSummary = `语速偏好更新为 ${rateLabel}`;
    this.snapshot.individualNotes.updatedAtIso = new Date().toISOString();
    this.persistAndNotify(this.snapshot.individualNotes.lastUpdateSummary);
  }

  recordWeakPoint(params: {
    anchor: string;
    label: string;
    sectionId: SectionId;
    reason: string;
  }): void {
    const nowIso = new Date().toISOString();
    const existing = this.snapshot.individualNotes.weakPoints.find(
      (item) => item.anchor === params.anchor,
    );

    if (existing) {
      existing.missCount += 1;
      existing.reason = params.reason;
      existing.status = 'needs_work';
      existing.updatedAtIso = nowIso;
    } else {
      this.snapshot.individualNotes.weakPoints.unshift({
        id: `wp_${Date.now()}`,
        label: params.label,
        anchor: params.anchor,
        sectionId: params.sectionId,
        reason: params.reason,
        missCount: 1,
        status: 'needs_work',
        updatedAtIso: nowIso,
      });
    }

    const summary = `个体薄弱点更新：${params.label}（${params.reason}）`;
    this.snapshot.individualNotes.lastUpdateSummary = summary;
    this.snapshot.individualNotes.updatedAtIso = nowIso;
    this.persistAndNotify(summary);
  }

  recordIndependentWin(anchor: string, label: string): void {
    const nowIso = new Date().toISOString();
    const weak = this.snapshot.individualNotes.weakPoints.find(
      (item) => item.anchor === anchor,
    );
    if (weak && weak.status !== 'mastered') {
      weak.status = 'mastered';
      weak.updatedAtIso = nowIso;
    }

    if (!this.snapshot.individualNotes.independentWins.includes(label)) {
      this.snapshot.individualNotes.independentWins.unshift(label);
      if (this.snapshot.individualNotes.independentWins.length > 10) {
        this.snapshot.individualNotes.independentWins.pop();
      }
    }

    const summary = weak
      ? `薄弱点已攻克：${label}`
      : `独立作答表现优秀：${label}`;
    this.snapshot.individualNotes.lastUpdateSummary = summary;
    this.snapshot.individualNotes.updatedAtIso = nowIso;
    this.persistAndNotify(summary);
  }

  addHintHistory(params: {
    id: string;
    level: TriggerLevel;
    anchor: string;
    summary: string;
  }): void {
    const nowIso = new Date().toISOString();
    this.snapshot.individualNotes.hintHistory.unshift({
      id: params.id,
      level: params.level,
      anchor: params.anchor,
      summary: params.summary,
      outcome: 'pending',
      timestampIso: nowIso,
    });
    if (this.snapshot.individualNotes.hintHistory.length > 12) {
      this.snapshot.individualNotes.hintHistory.pop();
    }
    this.snapshot.individualNotes.lastUpdateSummary = `新增 ${params.level} 介入记录（${params.anchor}）`;
    this.snapshot.individualNotes.updatedAtIso = nowIso;
    this.persistAndNotify(this.snapshot.individualNotes.lastUpdateSummary);
  }

  recordHintOutcome(
    hintId: string,
    outcome: 'accept' | 'ignore' | 'interrupt',
  ): void {
    const target = this.snapshot.individualNotes.hintHistory.find(
      (item) => item.id === hintId,
    );
    if (!target) return;
    target.outcome = outcome;
    const nowIso = new Date().toISOString();
    const outcomeLabel =
      outcome === 'accept' ? '采纳' : outcome === 'ignore' ? '忽略' : '打断';
    this.snapshot.individualNotes.lastUpdateSummary = `提示反馈更新：${target.anchor} → ${outcomeLabel}`;
    this.snapshot.individualNotes.updatedAtIso = nowIso;
    this.persistAndNotify(this.snapshot.individualNotes.lastUpdateSummary);
  }

  hydrateIndividualNotesFromServer(serverNotes: Record<string, unknown>): void {
    const cur = this.snapshot.individualNotes;
    const nextWeakPoints = Array.isArray(serverNotes.weakPoints)
      ? (serverNotes.weakPoints as WeakPointNote[])
      : cur.weakPoints;
    const nextWins = Array.isArray(serverNotes.independentWins)
      ? (serverNotes.independentWins as string[])
      : cur.independentWins;
    const nextSummary =
      typeof serverNotes.lastUpdateSummary === 'string'
        ? serverNotes.lastUpdateSummary
        : cur.lastUpdateSummary;

    this.snapshot = {
      ...this.snapshot,
      individualNotes: {
        ...cur,
        weakPoints: nextWeakPoints,
        independentWins: nextWins,
        lastUpdateSummary: nextSummary,
        updatedAtIso: new Date().toISOString(),
      },
    };
    this.persistAndNotify(nextSummary);
  }

  resetIndividualNotes(): void {
    const fresh = createInitialSnapshot();
    this.snapshot = {
      sharedContext: this.snapshot.sharedContext,
      individualNotes: {
        ...fresh.individualNotes,
        lastUpdateSummary: '已清空个体学习笔记（共享课堂上下文保持不变）',
      },
    };
    this.persistAndNotify(this.snapshot.individualNotes.lastUpdateSummary);
  }

  private persistAndNotify(summary: string): void {
    localStorage.setItem(STORAGE_KEY, JSON.stringify(this.snapshot));
    track('memory_update', {
      summary,
      weakPointCount: this.snapshot.individualNotes.weakPoints.length,
      hintCount: this.snapshot.individualNotes.hintHistory.length,
      winCount: this.snapshot.individualNotes.independentWins.length,
    });
    const next = this.getSnapshot();
    for (const listener of this.listeners) {
      listener(next);
    }
  }
}

export const memoryStore = new DualLayerMemoryStore();
