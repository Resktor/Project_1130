import { X } from 'lucide-react';
import { useCallback, useEffect, useMemo, useRef, useState } from 'react';
import { loadLlmConfig, saveLlmConfig, type LlmConfig } from './agent/llmClient';
import { memoryStore, type DualLayerMemorySnapshot } from './agent/memoryStore';
import { proactiveEngine, type EngineStatus } from './agent/proactiveEngine';
import { virtualWukongProxy, type RobotProxyState } from './agent/robotProxy';
import {
  fetchHealth,
  fetchUnitKb,
  getPerceptionStreamUrl,
  gradeQuizOnServer,
  postExternalEvent,
  requestNextStep,
  resetStudentMemory,
  type LivePerceptionState,
  type NextStepPayload,
  type PerceptionStreamEvent,
  type StepTrigger,
} from './api/backendClient';
import { ApiSettingsModal } from './components/ApiSettingsModal';
import { DynamicStage } from './components/dynamic/DynamicStage';
import { KnowledgeBaseInspector } from './components/dynamic/KnowledgeBaseInspector';
import { PlayerBar } from './components/PlayerBar';
import type { ServerGradeOutcome } from './components/QuizQuestionCard';
import { TelemetryDrawer } from './components/TelemetryDrawer';
import { TopBar, type WorkspaceViewMode } from './components/TopBar';
import { WukongCard } from './components/WukongCard';
import { useAudioTextbook } from './hooks/useAudioTextbook';
import { latencyMetrics } from './telemetry/latencyMetrics';
import {
  telemetryTracker,
  track,
  type TelemetryEvent,
} from './telemetry/tracker';
import type {
  DynamicStep,
  KnowledgeProgressItem,
  LatencyDashboardSnapshot,
  StepHistoryEntry,
  UnitKnowledgeBase,
} from './types/agentUi';
import type {
  InterventionCommand,
  Lesson,
  QuizQuestion,
  Unit,
} from './types/textbook';
import { setBeforeSpeakHandler, stopSpeech } from './utils/speechPlayer';

export function App() {
  const [viewMode, setViewMode] = useState<WorkspaceViewMode>('dynamic');
  const [isWukongMobileOpen, setIsWukongMobileOpen] = useState(false);
  const [isApiSettingsOpen, setIsApiSettingsOpen] = useState(false);
  const [isTelemetryOpen, setIsTelemetryOpen] = useState(false);
  const [dynamicBusy, setDynamicBusy] = useState(false);

  const [backendOnline, setBackendOnline] = useState(false);
  const [backendError, setBackendError] = useState<string | null>(null);
  const [unitKb, setUnitKb] = useState<UnitKnowledgeBase | null>(null);
  const [currentStep, setCurrentStep] = useState<DynamicStep | null>(null);
  const [knowledgeProgress, setKnowledgeProgress] = useState<KnowledgeProgressItem[]>([]);
  const [stepHistory, setStepHistory] = useState<StepHistoryEntry[]>([]);
  const [isLoadingStep, setIsLoadingStep] = useState(false);
  const [pendingAdvanceBanner, setPendingAdvanceBanner] = useState<{
    isCorrect: boolean;
    messageZh: string;
    questionId: string;
    targetKnowledgeIds: string[];
    studentResponse?: string | string[];
  } | null>(null);

  const [llmConfig, setLlmConfig] = useState<LlmConfig>(() => loadLlmConfig());
  const [robotState, setRobotState] = useState<RobotProxyState>(() =>
    virtualWukongProxy.getState(),
  );
  const [engineStatus, setEngineStatus] = useState<EngineStatus>(() =>
    proactiveEngine.getStatus(),
  );
  const [memorySnapshot, setMemorySnapshot] = useState<DualLayerMemorySnapshot>(() =>
    memoryStore.getSnapshot(),
  );
  const [telemetryEvents, setTelemetryEvents] = useState<readonly TelemetryEvent[]>(() =>
    telemetryTracker.getEvents(),
  );
  const [latencySnapshot, setLatencySnapshot] = useState<LatencyDashboardSnapshot>(() =>
    latencyMetrics.getSnapshot(),
  );
  const [livePerception, setLivePerception] = useState<LivePerceptionState>({
    connected: false,
    gazeState: 'unknown',
    isSpeaking: false,
    lastAsrText: null,
    lastAsrMs: null,
    lastEventLabel: null,
    lastReceivedAtIso: null,
  });

  const lastActivityAtRef = useRef<number>(Date.now());
  const pauseTriggeredForIdleRef = useRef<boolean>(false);
  const lastSseDistractedAtRef = useRef<number>(0);

  useEffect(() => {
    virtualWukongProxy.setVoiceEnabled(llmConfig.enableWukongVoice);
  }, [llmConfig.enableWukongVoice]);

  // Subscribe to telemetry, latency metrics, RobotProxy, ProactiveEngine, and MemoryStore
  useEffect(() => {
    const unsubTelemetry = telemetryTracker.subscribe(setTelemetryEvents);
    const unsubLatency = latencyMetrics.subscribe(setLatencySnapshot);
    const unsubRobot = virtualWukongProxy.subscribe(setRobotState);
    const unsubEngine = proactiveEngine.subscribe(setEngineStatus);
    const unsubMemory = memoryStore.subscribe(setMemorySnapshot);

    proactiveEngine.setForegroundMode('instruction', 'textbook_task', 'dynamic_stage_init');
    track('session_start', { viewMode: 'dynamic', userAgent: navigator.userAgent });

    return () => {
      unsubTelemetry();
      unsubLatency();
      unsubRobot();
      unsubEngine();
      unsubMemory();
      stopSpeech();
    };
  }, []);

  // Periodic cooldown countdown ticker + natural 12s idle pause detection
  useEffect(() => {
    const markActivity = () => {
      lastActivityAtRef.current = Date.now();
      pauseTriggeredForIdleRef.current = false;
    };

    window.addEventListener('pointerdown', markActivity);
    window.addEventListener('keydown', markActivity);

    const ticker = window.setInterval(() => {
      const current = proactiveEngine.getStatus();
      setEngineStatus(current);

      if (current.isTaskBusy) {
        lastActivityAtRef.current = Date.now();
        pauseTriggeredForIdleRef.current = false;
        return;
      }

      const idleMs = Date.now() - lastActivityAtRef.current;
      if (
        idleMs >= 12_000 &&
        !pauseTriggeredForIdleRef.current &&
        current.mode !== 'exam_locked'
      ) {
        pauseTriggeredForIdleRef.current = true;
        const activeKp = currentStep?.targetKnowledgeIds[0] ?? 'kp_time_place';
        void proactiveEngine.emitSignal({
          type: 'pause',
          sectionId: 'listening',
          targetAnchor: activeKp,
          label: currentStep?.widgetType ?? '当前学习卡片',
          safeHintContext: '先放慢语速至 0.75x，聚焦句中关键词再做判断。',
        });
      }
    }, 1000);

    return () => {
      window.removeEventListener('pointerdown', markActivity);
      window.removeEventListener('keydown', markActivity);
      window.clearInterval(ticker);
    };
  }, [currentStep?.targetKnowledgeIds, currentStep?.widgetType]);

  const activeUnit = useMemo<Unit | null>(() => {
    if (!unitKb) return null;
    return {
      id: unitKb.unitId,
      code: unitKb.code,
      title: unitKb.title,
      description: unitKb.description,
      lessons: unitKb.lessons,
    };
  }, [unitKb]);

  const activeLesson = useMemo<Lesson | null>(() => {
    return unitKb?.lessons[0] ?? null;
  }, [unitKb]);

  const applyRobotDirective = useCallback((step: DynamicStep) => {
    if (proactiveEngine.getStatus().mode === 'exam_locked') return;
    virtualWukongProxy.setExpression(step.robotAction.expression);
    virtualWukongProxy.performAction(
      step.robotAction.action,
      step.robotAction.actionLabel,
    );
    if (step.robotAction.bubbleText) {
      virtualWukongProxy.presentBubble(
        {
          id: `dyn_bub_${step.stepId}`,
          level: step.robotAction.level,
          text: step.robotAction.bubbleText,
          targetAnchor: step.targetKnowledgeIds[0] ?? step.stepId,
          antiSpoilerVerified: true,
          sourceLabel:
            step.metrics.source === 'llm'
              ? 'DeepSeek 动态编排'
              : 'Agent 智能策略',
          foregroundMode: proactiveEngine.getStatus().foregroundMode,
          studentState: proactiveEngine.getStatus().studentState,
          feedbackOrigin: 'supervisor_proactive',
          createdAtMs: Date.now(),
        },
        false,
      );
    }
  }, []);

  const fetchDynamicStep = useCallback(
    async (
      trigger: StepTrigger,
      extra?: Partial<NextStepPayload>,
      outcomeLabelForTrail?: string,
    ) => {
      setIsLoadingStep(true);
      setBackendError(null);
      try {
        const cfg = loadLlmConfig();
        const step = await requestNextStep({
          studentId: memoryStore.getSnapshot().individualNotes.studentId,
          sessionId: telemetryTracker.getSessionId(),
          unitId: 'unit-1',
          trigger,
          lastStepId: currentStep?.stepId ?? null,
          memorySnapshot: memoryStore.getSnapshot(),
          llmOverride: cfg.apiKey.trim()
            ? {
                apiBaseUrl: cfg.apiBaseUrl,
                apiKey: cfg.apiKey,
                model: cfg.model,
              }
            : undefined,
          ...extra,
        });
        setBackendOnline(true);
        setCurrentStep(step);
        setKnowledgeProgress(step.knowledgeProgress);
        setPendingAdvanceBanner(null);
        setStepHistory((prev) => [
          ...prev,
          {
            stepId: step.stepId,
            widgetType: step.widgetType,
            targetKnowledgeIds: step.targetKnowledgeIds,
            rationaleZh: step.rationaleZh,
            outcomeLabel: outcomeLabelForTrail ?? trigger,
            decisionMs: step.metrics.decisionMs,
            llmMs: step.metrics.llmMs,
          },
        ]);
        applyRobotDirective(step);
        track('dynamic_step_generated', {
          stepId: step.stepId,
          trigger,
          widgetType: step.widgetType,
          scaffoldLevel: step.scaffoldLevel,
          targetKnowledgeIds: step.targetKnowledgeIds,
          decisionMs: step.metrics.decisionMs,
          llmMs: step.metrics.llmMs,
          source: step.metrics.source,
        });
      } catch (err) {
        const msg = err instanceof Error ? err.message : String(err);
        setBackendOnline(false);
        setBackendError(msg);
      } finally {
        setIsLoadingStep(false);
      }
    },
    [applyRobotDirective, currentStep?.stepId],
  );

  // Boot backend health, Unit 1 KB, and initial Generative UI step
  useEffect(() => {
    let mounted = true;
    void fetchHealth()
      .then((h) => {
        if (!mounted) return;
        setBackendOnline(h.ok);
        return fetchUnitKb().then((kb) => {
          if (mounted) {
            setUnitKb(kb);
            const firstLesson = kb.lessons[0];
            if (firstLesson) {
              telemetryTracker.setContext({
                unitId: kb.unitId,
                lessonId: firstLesson.id,
              });
            }
          }
        });
      })
      .catch((err) => {
        if (mounted) {
          setBackendOnline(false);
          setBackendError(err instanceof Error ? err.message : String(err));
        }
      });

    void fetchDynamicStep('initial', undefined, '初始诊断');
    return () => {
      mounted = false;
    };
    // Run once on initial mount
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, []);

  const handleSentenceRepeat = useCallback(
    (sentenceId: string, count: number) => {
      const sentence = activeLesson?.sentences.find((s) => s.id === sentenceId);
      void proactiveEngine.emitSignal({
        type: 'repeat_listen',
        sectionId: 'listening',
        targetAnchor: sentenceId,
        label: sentence
          ? `第 ${sentence.index} 句（重听 ${count} 次）`
          : `句子 ${sentenceId}`,
        safeHintContext:
          '先切到 0.75x 慢速只抓主语、动作和时间地点词，再对照双语字幕验证一遍。',
        relatedSentenceId: sentenceId,
      });

      if (viewMode === 'dynamic') {
        void postExternalEvent({
          sessionId: telemetryTracker.getSessionId(),
          source: 'frontend',
          eventType: 'repeat_listen',
          payload: { sentenceId, count },
        }).catch(() => {});
        void fetchDynamicStep(
          'repeat_listen',
          { lastOutcome: { sentenceId, repeatCount: count } },
          `重听×${count}`,
        );
      }
    },
    [activeLesson, fetchDynamicStep, viewMode],
  );

  const player = useAudioTextbook({
    lesson: activeLesson,
    onSentenceRepeat: handleSentenceRepeat,
  });

  useEffect(() => {
    memoryStore.updatePacePreference(`${player.playbackRate}x 倍速`);
  }, [player.playbackRate]);

  useEffect(() => {
    proactiveEngine.setTaskBusy(
      player.isPlaying || dynamicBusy || livePerception.isSpeaking,
    );
  }, [dynamicBusy, livePerception.isSpeaking, player.isPlaying]);

  const fetchDynamicStepRef = useRef(fetchDynamicStep);
  const currentStepRef = useRef(currentStep);
  const viewModeRef = useRef(viewMode);
  const isLoadingStepRef = useRef(isLoadingStep);
  fetchDynamicStepRef.current = fetchDynamicStep;
  currentStepRef.current = currentStep;
  viewModeRef.current = viewMode;
  isLoadingStepRef.current = isLoadingStep;

  const activeStudentId = memorySnapshot.individualNotes.studentId;

  useEffect(() => {
    const sessionId = telemetryTracker.getSessionId();
    const es = new EventSource(getPerceptionStreamUrl(activeStudentId, sessionId));

    es.addEventListener('connected', () => {
      setLivePerception((prev) => ({ ...prev, connected: true }));
    });

    es.onerror = () => {
      setLivePerception((prev) => ({ ...prev, connected: false }));
    };

    es.addEventListener('perception', (rawEvent) => {
      const evt = JSON.parse((rawEvent as MessageEvent).data) as PerceptionStreamEvent;
      track('external_event_ingested', {
        source: evt.source,
        type: evt.type,
        mappedSignal: evt.mappedSignal,
        detectionDelayMs: evt.detectionDelayMs,
      });
      if (evt.type === 'asr_final' && typeof evt.clientLatencyMs === 'number') {
        latencyMetrics.recordEdgeRule(evt.clientLatencyMs);
      }

      setLivePerception((prev) => {
        const gazeTo = evt.data.to;
        const nextGaze =
          evt.type === 'gaze_change' &&
          (gazeTo === 'camera' || gazeTo === 'away' || gazeTo === 'unknown')
            ? gazeTo
            : evt.mappedSignal === 'distracted'
              ? 'away'
              : evt.mappedSignal === 'focus_restored'
                ? 'camera'
                : prev.gazeState;

        const nextSpeaking =
          evt.mappedSignal === 'speech_busy'
            ? true
            : evt.mappedSignal === 'speech_idle' || evt.type === 'asr_final'
              ? false
              : prev.isSpeaking;

        const asrText =
          (evt.type === 'asr_partial' || evt.type === 'asr_final') &&
          typeof evt.data.text === 'string'
            ? evt.data.text
            : prev.lastAsrText;

        const asrMs =
          evt.type === 'asr_final' && typeof evt.clientLatencyMs === 'number'
            ? evt.clientLatencyMs
            : prev.lastAsrMs;

        return {
          connected: true,
          gazeState: nextGaze,
          isSpeaking: nextSpeaking,
          lastAsrText: asrText,
          lastAsrMs: asrMs,
          lastEventLabel: evt.mappedSignal ?? evt.type,
          lastReceivedAtIso: evt.receivedAtIso,
        };
      });

      if (evt.mappedSignal === 'distracted') {
        void proactiveEngine.emitSignal({
          type: 'distracted',
          sectionId: 'listening',
          targetAnchor: currentStepRef.current?.targetKnowledgeIds[0] ?? 'kp_time_place',
          label: '视觉感知走神',
          safeHintContext: '',
          source: 'supervisor_proactive',
        });
        if (
          viewModeRef.current === 'dynamic' &&
          proactiveEngine.getStatus().mode !== 'exam_locked' &&
          !isLoadingStepRef.current &&
          Date.now() - lastSseDistractedAtRef.current > 5000
        ) {
          lastSseDistractedAtRef.current = Date.now();
          void fetchDynamicStepRef.current('distracted', undefined, '感知走神');
        }
      } else if (
        evt.mappedSignal === 'focus_restored' ||
        evt.mappedSignal === 'distracted_end'
      ) {
        proactiveEngine.markFocusRestored();
      }
    });

    return () => {
      es.close();
    };
  }, [activeStudentId]);

  useEffect(() => {
    setBeforeSpeakHandler(player.pause);
    return () => setBeforeSpeakHandler(null);
  }, [player.pause]);

  const handleDynamicBusyChange = useCallback((busy: boolean) => {
    setDynamicBusy(busy);
  }, []);

  const handleServerGrade = useCallback(
    async (
      questionId: string,
      studentResponse: string | string[],
    ): Promise<ServerGradeOutcome> => {
      const res = await gradeQuizOnServer({
        questionId,
        studentId: memorySnapshot.individualNotes.studentId,
        sessionId: telemetryTracker.getSessionId(),
        studentResponse,
      });
      setKnowledgeProgress(res.knowledgeProgress);
      track('server_quiz_graded', {
        questionId,
        isCorrect: res.isCorrect,
        targetKnowledgeIds: res.targetKnowledgeIds,
        decisionMs: res.decisionMs,
      });
      return {
        isCorrect: res.isCorrect,
        explanationZh: res.explanationZh,
        errorDiagnosisZh: res.errorDiagnosisZh,
      };
    },
    [memorySnapshot.individualNotes.studentId],
  );

  const handleDynamicQuizGraded = useCallback(
    (
      question: QuizQuestion,
      result: ServerGradeOutcome & { studentResponse: string | string[] },
    ) => {
      const targetIds = currentStep?.targetKnowledgeIds ?? ['kp_time_place'];
      if (result.isCorrect) {
        proactiveEngine.setForegroundMode('quiz', 'textbook_task', `dyn_correct_${question.id}`);
        void proactiveEngine.emitSignal({
          type: 'correct_answer',
          sectionId: question.sectionId,
          targetAnchor: question.targetAnchor,
          label: question.promptZh.slice(0, 18),
          safeHintContext: question.safeHintContext,
        });
        setPendingAdvanceBanner({
          isCorrect: true,
          messageZh: '回答正确！Agent 已更新知识点掌握度，可继续下一张个性化卡片。',
          questionId: question.id,
          targetKnowledgeIds: targetIds,
          studentResponse: result.studentResponse,
        });
      } else {
        proactiveEngine.setForegroundMode('quiz', 'textbook_task', `dyn_wrong_${question.id}`);
        memoryStore.recordWeakPoint({
          anchor: targetIds[0] ?? question.targetAnchor,
          label: question.promptZh.slice(0, 20),
          sectionId: question.sectionId,
          reason: result.errorDiagnosisZh || '知识点待巩固',
        });
        setPendingAdvanceBanner({
          isCorrect: false,
          messageZh: '继续练习，核对本次作答涉及的知识点。',
          questionId: question.id,
          targetKnowledgeIds: targetIds,
          studentResponse: result.studentResponse,
        });
      }
    },
    [currentStep?.targetKnowledgeIds],
  );

  const handleAdvanceFromBanner = useCallback(() => {
    if (!pendingAdvanceBanner) return;
    const trigger: StepTrigger = pendingAdvanceBanner.isCorrect
      ? 'answer_correct'
      : 'answer_wrong';
    void fetchDynamicStep(
      trigger,
      {
        lastOutcome: {
          questionId: pendingAdvanceBanner.questionId,
          isCorrect: pendingAdvanceBanner.isCorrect,
          studentResponse: pendingAdvanceBanner.studentResponse,
          targetKnowledgeIds: pendingAdvanceBanner.targetKnowledgeIds,
        },
      },
      pendingAdvanceBanner.isCorrect ? '答对进阶' : '错因拆解',
    );
  }, [fetchDynamicStep, pendingAdvanceBanner]);

  const handleLocateSentence = useCallback(
    (sentenceId: string) => {
      proactiveEngine.setForegroundMode('instruction', 'supervisor_proactive', 'locate_sentence');
      window.setTimeout(() => {
        player.playSentence(sentenceId);
      }, 120);
    },
    [player],
  );

  const handleExecuteCommand = useCallback(
    (cmd: InterventionCommand) => {
      track('strategy_executed', {
        commandType: cmd.type,
        label: cmd.label,
        payload: cmd.payload ?? null,
      });
      proactiveEngine.submitFeedback('accept');

      if (cmd.type === 'slow_down_075') {
        player.setPlaybackRate(0.75);
      } else if (cmd.type === 'locate_sentence' && cmd.payload) {
        handleLocateSentence(cmd.payload);
      } else if (cmd.type === 'step_down_imitation') {
        void fetchDynamicStep('shadowing_low_score', undefined, '跟读降难');
      } else if (cmd.type === 'switch_to_chunks') {
        void fetchDynamicStep('jump_kp', { focusKpId: 'kp_chunks_invite' }, '切至词块');
      } else if (cmd.type === 'insert_starter' || cmd.type === 'simplify_dialogue') {
        void fetchDynamicStep('jump_kp', { focusKpId: 'kp_speaking_transfer' }, '口语支架');
      }
    },
    [fetchDynamicStep, handleLocateSentence, player],
  );

  const wukongPanel = (
    <WukongCard
      robot={robotState}
      engine={engineStatus}
      livePerception={livePerception}
      onChangeMode={(mode) => proactiveEngine.setMode(mode)}
      onSelectForegroundMode={(fgMode) =>
        proactiveEngine.setForegroundMode(
          fgMode,
          'student_request',
          'manual_wukong_switch',
        )
      }
      onToggleVoice={(enabled) => {
        const updated = { ...llmConfig, enableWukongVoice: enabled };
        saveLlmConfig(updated);
        setLlmConfig(updated);
        virtualWukongProxy.setVoiceEnabled(enabled);
      }}
      onHeadPat={() => {
        void proactiveEngine.emitSignal({
          type: 'head_pat',
          sectionId: 'listening',
          targetAnchor: currentStep?.targetKnowledgeIds[0] ?? 'kp_time_place',
          label: '摸头互动',
          safeHintContext: '',
        });
      }}
      onFeedback={(fb) => proactiveEngine.submitFeedback(fb)}
      onExecuteCommand={handleExecuteCommand}
      onLocateSentence={handleLocateSentence}
      onSimulateThinking={() => {
        void proactiveEngine.emitSignal({
          type: 'thinking_pause',
          sectionId: 'listening',
          targetAnchor: currentStep?.targetKnowledgeIds[0] ?? 'kp_time_place',
          label: '专注思考',
          safeHintContext: '',
          isDemoSimulated: true,
        });
      }}
      onSimulateWrongStreak={() => {
        void postExternalEvent({
          sessionId: telemetryTracker.getSessionId(),
          source: 'frontend',
          eventType: 'wrong_streak_simulated',
          payload: { targetKnowledgeIds: currentStep?.targetKnowledgeIds ?? ['kp_time_place'] },
        }).catch(() => {});
        void fetchDynamicStep(
          'answer_wrong',
          {
            lastOutcome: {
              isCorrect: false,
              targetKnowledgeIds: currentStep?.targetKnowledgeIds ?? ['kp_time_place'],
              simulated: true,
            },
          },
          '模拟连错',
        );
      }}
      onSimulateDistracted={() => {
        void proactiveEngine.emitSignal({
          type: 'distracted',
          sectionId: 'listening',
          targetAnchor: currentStep?.targetKnowledgeIds[0] ?? 'kp_time_place',
          label: '疑似走神',
          safeHintContext: '',
          isDemoSimulated: true,
        });
        void postExternalEvent({
          sessionId: telemetryTracker.getSessionId(),
          source: 'perception_cv',
          eventType: 'distracted',
          payload: { gazeOffScreenSec: 6.2 },
        }).catch(() => {});
        void fetchDynamicStep('distracted', undefined, '走神切换');
      }}
      onSimulatePosture={() => {
        void proactiveEngine.emitSignal({
          type: 'posture_alert',
          sectionId: 'listening',
          targetAnchor: currentStep?.targetKnowledgeIds[0] ?? 'kp_time_place',
          label: '屏幕过近姿态提醒',
          safeHintContext: '',
          isDemoSimulated: true,
        });
        void postExternalEvent({
          sessionId: telemetryTracker.getSessionId(),
          source: 'perception_cv',
          eventType: 'posture_alert',
          payload: { distanceCm: 24 },
        }).catch(() => {});
        void fetchDynamicStep('posture_alert', undefined, '坐姿护眼');
      }}
      onSimulateImitationOrRepeat={() => {
        const isShadowing = currentStep?.widgetType === 'shadowing_card';
        void postExternalEvent({
          sessionId: telemetryTracker.getSessionId(),
          source: 'frontend',
          eventType: isShadowing ? 'imitation_low_score' : 'repeat_listen',
          payload: { simulated: true },
        }).catch(() => {});
        void fetchDynamicStep(
          isShadowing ? 'shadowing_low_score' : 'repeat_listen',
          {
            lastOutcome: {
              sentenceId: 'u1-l1-s4',
              repeatCount: isShadowing ? undefined : 3,
              simulated: true,
            },
          },
          isShadowing ? '跟读降难' : '高频重听',
        );
      }}
      onResetCooldown={() => {
        proactiveEngine.resetCooldownForDemo();
      }}
    />
  );

  return (
    <div className="flex h-dvh w-full flex-col overflow-hidden bg-[#F7F9FC] text-slate-900">
      <TopBar
        activeUnit={activeUnit}
        activeLesson={activeLesson}
        runtimeMode={engineStatus.mode}
        viewMode={viewMode}
        backendOnline={backendOnline}
        hasApiKey={Boolean(llmConfig.apiKey.trim())}
        isTelemetryOpen={isTelemetryOpen}
        eventCount={telemetryEvents.length}
        onChangeViewMode={(nextMode) => {
          stopSpeech();
          player.pause();
          setViewMode(nextMode);
        }}
        onOpenApiSettings={() => setIsApiSettingsOpen(true)}
        onToggleWukongMobile={() => setIsWukongMobileOpen((prev) => !prev)}
        onToggleTelemetry={() => setIsTelemetryOpen((prev) => !prev)}
      />

      <div className="relative flex min-h-0 flex-1 overflow-hidden">
        <main className="thin-scrollbar min-h-0 flex-1 overflow-y-auto px-4 py-5 sm:px-8 sm:py-6">
          {viewMode === 'dynamic' ? (
            <DynamicStage
              currentStep={currentStep}
              knowledgeProgress={knowledgeProgress}
              stepHistory={stepHistory}
              isLoadingStep={isLoadingStep}
              backendOnline={backendOnline}
              backendError={backendError}
              pendingAdvanceBanner={pendingAdvanceBanner}
              activeSentenceId={player.activeSentenceId}
              isPlaying={player.isPlaying}
              playbackRate={player.playbackRate}
              subtitleMode={player.subtitleMode}
              highlightedAnchor={engineStatus.highlightedAnchor}
              onSelectSentence={handleLocateSentence}
              onChangePlaybackRate={player.setPlaybackRate}
              onBusyChange={handleDynamicBusyChange}
              onServerGrade={handleServerGrade}
              onQuizGraded={handleDynamicQuizGraded}
              onAdvanceFromBanner={handleAdvanceFromBanner}
              onSelectKp={(kpId) =>
                void fetchDynamicStep('jump_kp', { focusKpId: kpId }, `切换:${kpId}`)
              }
              onManualNext={() =>
                void fetchDynamicStep(
                  'manual_next',
                  {
                    lastOutcome: {
                      targetKnowledgeIds: currentStep?.targetKnowledgeIds ?? [],
                    },
                  },
                  '手动下一卡',
                )
              }
              onShadowingComplete={(score) =>
                void fetchDynamicStep(
                  'shadowing_complete',
                  { lastOutcome: { score, targetKnowledgeIds: ['kp_chunks_invite'] } },
                  `跟读${score}分`,
                )
              }
              onShadowingLowScore={() =>
                void fetchDynamicStep('shadowing_low_score', undefined, '跟读降难')
              }
              onRoleplayComplete={() =>
                void fetchDynamicStep('roleplay_complete', undefined, '对话达标')
              }
              onRecordingComplete={() =>
                void fetchDynamicStep('recording_complete', undefined, '作品达标')
              }
              onRestartDynamicFlow={() => {
                memoryStore.resetIndividualNotes();
                setStepHistory([]);
                void resetStudentMemory(memorySnapshot.individualNotes.studentId)
                  .catch(() => null)
                  .finally(() => {
                    void fetchDynamicStep('initial', undefined, '重新诊断');
                  });
              }}
            />
          ) : (
            <KnowledgeBaseInspector
              kb={unitKb}
              playbackRate={player.playbackRate}
              onJumpToDynamicKp={(kpId) => {
                setViewMode('dynamic');
                void fetchDynamicStep('jump_kp', { focusKpId: kpId }, `KB跳转:${kpId}`);
              }}
            />
          )}
        </main>

        {/* Right Wukong Companion Panel (Tablet landscape lg+ & Desktop) */}
        <div className="hidden w-80 shrink-0 overflow-y-auto border-l border-slate-200/70 bg-white/40 p-3.5 lg:block xl:w-84">
          {wukongPanel}
        </div>

        {/* Mobile / Portrait Wukong Slide-over */}
        {isWukongMobileOpen && (
          <div className="fixed inset-0 z-40 flex justify-end lg:hidden">
            <button
              type="button"
              aria-label="关闭悟空面板遮罩"
              onClick={() => setIsWukongMobileOpen(false)}
              className="fixed inset-0 bg-slate-900/40 backdrop-blur-[1px]"
            />
            <div className="relative z-10 flex h-full w-88 max-w-[92vw] flex-col bg-slate-50 p-3 shadow-2xl">
              <div className="mb-2 flex justify-end">
                <button
                  type="button"
                  onClick={() => setIsWukongMobileOpen(false)}
                  className="inline-flex h-8 w-8 items-center justify-center rounded-lg bg-white text-slate-600 shadow-2xs"
                >
                  <X className="h-4 w-4" />
                </button>
              </div>
              <div className="min-h-0 flex-1 overflow-y-auto">{wukongPanel}</div>
            </div>
          </div>
        )}

        <TelemetryDrawer
          isOpen={isTelemetryOpen}
          events={telemetryEvents}
          memory={memorySnapshot}
          engineStatus={engineStatus}
          latencySnapshot={latencySnapshot}
          activeSentenceId={player.activeSentenceId}
          onClose={() => setIsTelemetryOpen(false)}
          onClearTelemetry={() => telemetryTracker.clear()}
          onResetIndividualMemory={() => {
            memoryStore.resetIndividualNotes();
            void resetStudentMemory(memorySnapshot.individualNotes.studentId)
              .then((res) => setKnowledgeProgress(res.knowledgeProgress))
              .catch(() => {});
          }}
        />
      </div>

      <PlayerBar
        isPlaying={player.isPlaying}
        currentTimeMs={player.currentTimeMs}
        durationMs={player.durationMs}
        playbackRate={player.playbackRate}
        playbackMode={player.playbackMode}
        subtitleMode={player.subtitleMode}
        sentences={activeLesson?.sentences ?? []}
        onTogglePlay={player.togglePlay}
        onPrevSentence={player.prevSentence}
        onNextSentence={player.nextSentence}
        onSeekToMs={(ms) => player.seekToMs(ms, 'scrubber')}
        onChangePlaybackRate={player.setPlaybackRate}
        onChangePlaybackMode={player.setPlaybackMode}
        onChangeSubtitleMode={player.setSubtitleMode}
      />

      <ApiSettingsModal
        isOpen={isApiSettingsOpen}
        onClose={() => setIsApiSettingsOpen(false)}
        onConfigSaved={setLlmConfig}
      />
    </div>
  );
}

export default App;
