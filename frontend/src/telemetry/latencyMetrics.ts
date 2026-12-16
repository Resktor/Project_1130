import type { LatencyBucketStats, LatencyDashboardSnapshot } from '../types/agentUi';

function percentile(sorted: number[], p: number): number {
  if (sorted.length === 0) return 0;
  if (sorted.length === 1) return Math.round(sorted[0] * 10) / 10;
  const rank = (sorted.length - 1) * p;
  const low = Math.floor(rank);
  const high = Math.ceil(rank);
  const value =
    low === high
      ? sorted[low]
      : sorted[low] + (sorted[high] - sorted[low]) * (rank - low);
  return Math.round(value * 10) / 10;
}

export function computeStats(samples: readonly number[]): LatencyBucketStats {
  if (samples.length === 0) {
    return { count: 0, latest: 0, mean: 0, p50: 0, p95: 0 };
  }
  const sorted = [...samples].sort((a, b) => a - b);
  const sum = samples.reduce((acc, v) => acc + v, 0);
  return {
    count: samples.length,
    latest: Math.round(samples[samples.length - 1] * 10) / 10,
    mean: Math.round((sum / samples.length) * 10) / 10,
    p50: percentile(sorted, 0.5),
    p95: percentile(sorted, 0.95),
  };
}

class LatencyMetricsStore {
  private readonly edgeRules: number[] = [];
  private readonly perceptionAsr: number[] = [];
  private readonly agentDecisions: number[] = [];
  private readonly llmGenerates: number[] = [];
  private readonly endToEndSteps: number[] = [];
  private readonly listeners = new Set<(snap: LatencyDashboardSnapshot) => void>();

  recordEdgeRule(ms: number): void {
    this.push(this.edgeRules, ms);
  }

  recordPerceptionAsr(ms: number): void {
    this.push(this.perceptionAsr, ms);
  }

  recordAgentDecision(ms: number): void {
    this.push(this.agentDecisions, ms);
  }

  recordLlmGenerate(ms: number): void {
    if (ms > 0) {
      this.push(this.llmGenerates, ms);
    }
  }

  recordEndToEndStep(ms: number): void {
    this.push(this.endToEndSteps, ms);
  }

  getSnapshot(): LatencyDashboardSnapshot {
    return {
      edgeRuleMs: computeStats(this.edgeRules),
      perceptionAsrMs: computeStats(this.perceptionAsr),
      agentDecisionMs: computeStats(this.agentDecisions),
      llmGenerateMs: computeStats(this.llmGenerates),
      endToEndStepMs: computeStats(this.endToEndSteps),
    };
  }

  subscribe(listener: (snap: LatencyDashboardSnapshot) => void): () => void {
    this.listeners.add(listener);
    return () => {
      this.listeners.delete(listener);
    };
  }

  clear(): void {
    this.edgeRules.length = 0;
    this.perceptionAsr.length = 0;
    this.agentDecisions.length = 0;
    this.llmGenerates.length = 0;
    this.endToEndSteps.length = 0;
    this.notify();
  }

  private push(bucket: number[], ms: number): void {
    bucket.push(Math.max(0, Math.round(ms * 10) / 10));
    if (bucket.length > 200) {
      bucket.shift();
    }
    this.notify();
  }

  private notify(): void {
    const snap = this.getSnapshot();
    for (const listener of this.listeners) {
      listener(snap);
    }
  }
}

export const latencyMetrics = new LatencyMetricsStore();
