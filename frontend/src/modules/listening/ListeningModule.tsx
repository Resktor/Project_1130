import { SkipForward } from 'lucide-react';
import { useCallback, useEffect, useMemo, useRef, useState } from 'react';
import {
  buildLlmOverride,
  loadLlmConfig,
  subscribeLlmConfig,
  type LlmConfig,
} from '../../agent/llmClient';
import { memoryStore, type DualLayerMemorySnapshot } from '../../agent/memoryStore';
import { proactiveEngine, type EngineStatus } from '../../agent/proactiveEngine';
import { virtualWukongProxy } from '../../agent/robotProxy';
import {
  BACKEND_RECONNECTED_EVENT,
  fetchHealth,
  fetchStudentMemory,
  fetchUnitKb,
  fetchWukongHardwareStatus,
  getPerceptionStreamUrl,
  gradeQuizOnServer,
  postExternalEvent,
  requestNextStep,
  resetStudentMemory,
  toFriendlyMessage,
  type BackendHealth,
  type LivePerceptionState,
  type NextStepPayload,
  type PerceptionStreamEvent,
  type StepTrigger,
} from '../../api/backendClient';
import { DynamicStage } from '../../components/dynamic/DynamicStage';
import {
  TextbookCatalog,
  type CatalogLaunchTarget,
} from '../../components/dynamic/TextbookCatalog';
import { PlayerBar } from '../../components/PlayerBar';
import type { ServerGradeOutcome } from '../../components/QuizQuestionCard';
import { TelemetryDrawer } from '../../components/TelemetryDrawer';
import { TopBar, type WorkspaceViewMode } from '../../components/TopBar';
import { WukongMirrorDrawer } from '../../components/WukongMirrorDrawer';
import { useAudioTextbook } from '../../hooks/useAudioTextbook';
import { latencyMetrics } from '../../telemetry/latencyMetrics';
import {
  telemetryTracker,
  track,
  type TelemetryEvent,
} from '../../telemetry/tracker';
import type {
  DiagnosticChoice,
  DynamicStep,
  KnowledgeProgressItem,
  LatencyDashboardSnapshot,
  SilenceVisualState,
  SpeechDemoScenario,
  StepHistoryEntry,
  UnitKnowledgeBase,
} from '../../types/agentUi';
import type {
  Lesson,
  QuizQuestion,
  Unit,
} from '../../types/textbook';
import { setBeforeSpeakHandler, stopSpeech } from '../../utils/speechPlayer';
import type { CourseModuleProps } from '../registry';

/**
 * Listening & Speaking course module (frozen Unit 1 baseline with 7-section catalog,
 * real mic/VAD shadowing loop, multi-part Digital Mirror, and shared Wukong transport).
 */
export default function ListeningModule({ unit }: CourseModuleProps) {
  const [viewMode, setViewMode] = useState<WorkspaceViewMode>('dynamic');
  const [hardwareConnected, setHardwareConnected] = useState(false);
  const [isTelemetryOpen, setIsTelemetryOpen] = useState(false);
  const [dynamicBusy, setDynamicBusy] = useState(false);

  const [backendOnline, setBackendOnline] = useState(false);
  const [backendHealth, setBackendHealth] = useState<BackendHealth | null>(null);
  const [backendError, setBackendError] = useState<string | null>(null);
  const [unitKb, setUnitKb] = useState<UnitKnowledgeBase | null>(null);
  const [activeLessonId, setActiveLessonId] = useState<string>('u1-l1');
  const [silenceVisualState, setSilenceVisualState] =
    useState<SilenceVisualState>('face_robot');
  const [speechDemoScenario, setSpeechDemoScenario] =
    useState<SpeechDemoScenario>('guided_omission_loop');
  const [currentStep, setCurrentStep] = useState<DynamicStep | null>(null);
  const [knowledgeProgress, setKnowledgeProgress] = useState<KnowledgeProgressItem[]>([]);
  const [stepHistory, setStepHistory] = useState<StepHistoryEntry[]>([]);
  const [isLoadingStep, setIsLoadingStep] = useState(false);
  const [pendingAdvanceBanner, setPendingAdvanceBanner] = useState<{
    isCorrect: boolean;
    trigger: 'answer_correct' | 'answer_wrong' | 'repeat_listen';
    messageZh: string;
    questionId?: string;
    targetKnowledgeIds: string[];
    studentResponse?: string | string[];
    sentenceId?: string;
    repeatCount?: number;
    simulated?: boolean;
  } | null>(null);

  const [llmConfig, setLlmConfig] = useState<LlmConfig>(() => loadLlmConfig());
  useEffect(() => subscribeLlmConfig(() => setLlmConfig(loadLlmConfig())), []);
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
  const distractedTimestampsRef = useRef<number[]>([]);
  const currentStepRef = useRef<DynamicStep | null>(currentStep);
  const viewModeRef = useRef<WorkspaceViewMode>(viewMode);
  const isLoadingStepRef = useRef<boolean>(false);
  const inFlightStepCountRef = useRef<number>(0);
  const unitKbRef = useRef<UnitKnowledgeBase | null>(unitKb);
  const isLoadingKbRef = useRef<boolean>(false);
  const isMountedRef = useRef<boolean>(true);
  currentStepRef.current = currentStep;
  viewModeRef.current = viewMode;
  unitKbRef.current = unitKb;

  useEffect(() => {
    isMountedRef.current = true;
    return () => {
      isMountedRef.current = false;
    };
  }, []);

  const recordDistractionInWindow = useCallback(() => {
    const now = Date.now();
    const recent = distractedTimestampsRef.current.filter((ts) => now - ts <= 60_000);
    recent.push(now);
    distractedTimestampsRef.current = recent;
    return recent.length;
  }, []);

  useEffect(() => {
    virtualWukongProxy.setVoiceEnabled(llmConfig.enableWukongVoice);
  }, [llmConfig.enableWukongVoice]);

  // Probe shared Wukong hardware transport on mount: when connected, audio routes to Wukong speaker & browser mutes
  useEffect(() => {
    let active = true;
    void fetchWukongHardwareStatus()
      .then((hw) => {
        if (active) {
          setHardwareConnected(hw.connected);
          virtualWukongProxy.setHardwareConnection(hw.connected, hw.transport);
        }
      })
      .catch(() => {
        if (active) {
          setHardwareConnected(false);
          virtualWukongProxy.setHardwareConnection(false, 'virtual');
        }
      });
    return () => {
      active = false;
      virtualWukongProxy.setHardwareConnection(false, 'virtual');
    };
  }, []);

  // Subscribe to telemetry, latency metrics, ProactiveEngine, and MemoryStore
  useEffect(() => {
    const unsubTelemetry = telemetryTracker.subscribe(setTelemetryEvents);
    const unsubLatency = latencyMetrics.subscribe(setLatencySnapshot);
    const unsubEngine = proactiveEngine.subscribe(setEngineStatus);
    const unsubMemory = memoryStore.subscribe(setMemorySnapshot);

    proactiveEngine.setForegroundMode('instruction', 'textbook_task', 'dynamic_stage_init');
    track('session_start', {
      viewMode: 'dynamic',
      unitId: unit.unitId,
      userAgent: navigator.userAgent,
    });

    return () => {
      unsubTelemetry();
      unsubLatency();
      unsubEngine();
      unsubMemory();
      stopSpeech();
    };
  }, [unit.unitId]);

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
    if (!unitKb || unitKb.lessons.length === 0) return null;
    return (
      unitKb.lessons.find((item) => item.id === activeLessonId) ??
      unitKb.lessons[0]
    );
  }, [activeLessonId, unitKb]);

  const applyRobotDirective = useCallback((step: DynamicStep) => {
    if (proactiveEngine.getStatus().mode === 'exam_locked') return;
    if (step.robotPlan && step.robotPlan.steps.length > 0) {
      virtualWukongProxy.executePlan(step.robotPlan, { speak: false });
    } else {
      virtualWukongProxy.setExpression(step.robotAction.expression);
      virtualWukongProxy.performAction(
        step.robotAction.action,
        step.robotAction.actionLabel,
      );
    }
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
              : '悟空多部件编排',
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
      if (trigger !== 'distracted') {
        distractedTimestampsRef.current = [];
      }
      inFlightStepCountRef.current += 1;
      isLoadingStepRef.current = true;
      setIsLoadingStep(true);
      setBackendError(null);
      try {
        const cfg = loadLlmConfig();
        const step = await requestNextStep({
          studentId: memoryStore.getSnapshot().individualNotes.studentId,
          sessionId: telemetryTracker.getSessionId(),
          unitId: unit.unitId,
          trigger,
          lastStepId: currentStep?.stepId ?? null,
          memorySnapshot: memoryStore.getSnapshot(),
          llmOverride: buildLlmOverride(cfg),
          ...extra,
        });
        if (!isMountedRef.current) return;
        setBackendOnline(true);
        setCurrentStep(step);
        setKnowledgeProgress(step.knowledgeProgress);
        if (
          step.widgetType === 'listening_card' &&
          typeof step.widgetProps.lessonId === 'string'
        ) {
          setActiveLessonId(step.widgetProps.lessonId);
        }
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
        if (!isMountedRef.current) return;
        const msg = toFriendlyMessage(err);
        if (!msg) return;
        setBackendOnline(false);
        setBackendError(msg);
      } finally {
        inFlightStepCountRef.current = Math.max(0, inFlightStepCountRef.current - 1);
        const stillLoading = inFlightStepCountRef.current > 0;
        isLoadingStepRef.current = stillLoading;
        if (isMountedRef.current) {
          setIsLoadingStep(stillLoading);
        }
      }
    },
    [applyRobotDirective, currentStep?.stepId, unit.unitId],
  );

  const hydrateUnitKbSilently = useCallback(() => {
    if (unitKbRef.current || isLoadingKbRef.current) return;
    isLoadingKbRef.current = true;
    void fetchHealth()
      .then((h) => {
        if (!isMountedRef.current) return;
        setBackendHealth(h);
        return fetchUnitKb().then((kb) => {
          if (!isMountedRef.current) return;
          setUnitKb(kb);
          const firstLesson = kb.lessons[0];
          if (firstLesson) {
            telemetryTracker.setContext({
              unitId: kb.unitId,
              lessonId: firstLesson.id,
            });
          }
        });
      })
      .catch(() => {
        // Error display during reconnect recovery is owned by fetchDynamicStep
      })
      .finally(() => {
        isLoadingKbRef.current = false;
      });
  }, []);

  // Boot backend health, Unit 1 KB, and initial Generative UI step
  useEffect(() => {
    let mounted = true;
    void fetchHealth()
      .then((h) => {
        if (!mounted) return;
        setBackendOnline(h.ok);
        setBackendHealth(h);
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
          const msg = toFriendlyMessage(err);
          if (!msg) return;
          setBackendOnline(false);
          setBackendError(msg);
        }
      });

    if (!isLoadingStepRef.current) {
      void fetchDynamicStep('initial', undefined, '初始诊断');
    }
    return () => {
      mounted = false;
    };
    // Run once on initial mount
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, []);

  const openDiagnosticPrompt = useCallback(
    (params: {
      trigger: 'answer_wrong' | 'repeat_listen';
      messageZh: string;
      targetKnowledgeIds: string[];
      questionId?: string;
      studentResponse?: string | string[];
      sentenceId?: string;
      repeatCount?: number;
      simulated?: boolean;
    }) => {
      setPendingAdvanceBanner({
        isCorrect: false,
        ...params,
      });
      if (proactiveEngine.getStatus().mode !== 'exam_locked') {
        virtualWukongProxy.setExpression('curious');
        virtualWukongProxy.performAction('tilt_head', '诊断定位错因');
        virtualWukongProxy.presentBubble(
          {
            id: `diag_${Date.now()}`,
            level: 'L2',
            text: '先别急着刷题～告诉我刚才主要是语速太快没听清词，还是没理清句意？选一下我马上为你定制补练卡！',
            targetAnchor: params.targetKnowledgeIds[0] ?? 'kp_time_place',
            antiSpoilerVerified: true,
            sourceLabel: '悟空诊断式问询',
            foregroundMode: proactiveEngine.getStatus().foregroundMode,
            studentState: 'stuck',
            feedbackOrigin: 'supervisor_proactive',
            createdAtMs: Date.now(),
          },
          false,
        );
      }
    },
    [],
  );

  const handleSentenceRepeat = useCallback(
    (sentenceId: string, count: number) => {
      const sentence = activeLesson?.sentences.find((s) => s.id === sentenceId);
      if (viewMode === 'dynamic') {
        void postExternalEvent({
          sessionId: telemetryTracker.getSessionId(),
          source: 'frontend',
          eventType: 'repeat_listen',
          payload: { sentenceId, count },
        }).catch(() => {});
        openDiagnosticPrompt({
          trigger: 'repeat_listen',
          messageZh: `检测到第 ${sentence?.index ?? ''} 句连续重听 ${count} 次，悟空先问一句：是语速太快没听清词，还是没理清句意？`,
          targetKnowledgeIds: currentStep?.targetKnowledgeIds ?? ['kp_time_place'],
          sentenceId,
          repeatCount: count,
        });
      }
    },
    [activeLesson, currentStep?.targetKnowledgeIds, openDiagnosticPrompt, viewMode],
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
  fetchDynamicStepRef.current = fetchDynamicStep;

  useEffect(() => {
    const handleBackendReconnected = () => {
      setBackendError(null);
      setBackendOnline(true);
      if (!currentStepRef.current && !isLoadingStepRef.current) {
        void fetchDynamicStepRef.current('initial', undefined, '初始诊断');
        if (!unitKbRef.current) {
          hydrateUnitKbSilently();
        }
      }
    };
    window.addEventListener(BACKEND_RECONNECTED_EVENT, handleBackendReconnected);
    return () => {
      window.removeEventListener(BACKEND_RECONNECTED_EVENT, handleBackendReconnected);
    };
  }, [hydrateUnitKbSilently]);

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
        latencyMetrics.recordPerceptionAsr(evt.clientLatencyMs);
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
        const activeKps = currentStepRef.current?.targetKnowledgeIds ?? ['kp_time_place'];
        const activeKp = activeKps[0] ?? 'kp_time_place';
        const nextStreak = recordDistractionInWindow();
        void proactiveEngine.emitSignal({
          type: 'distracted',
          sectionId: 'listening',
          targetAnchor: activeKp,
          label: '视觉感知走神',
          safeHintContext: '',
          source: 'supervisor_proactive',
        });
        const engineNow = proactiveEngine.getStatus();
        if (
          nextStreak >= 2 &&
          viewModeRef.current === 'dynamic' &&
          engineNow.mode !== 'exam_locked' &&
          !engineNow.isTaskBusy &&
          !isLoadingStepRef.current &&
          Date.now() - lastSseDistractedAtRef.current > 5000
        ) {
          lastSseDistractedAtRef.current = Date.now();
          void fetchDynamicStepRef.current(
            'distracted',
            {
              focusKpId: activeKp,
              lastOutcome: { targetKnowledgeIds: activeKps, repeatCount: nextStreak },
            },
            `连续走神×${nextStreak}`,
          );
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
  }, [activeStudentId, recordDistractionInWindow]);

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
          trigger: 'answer_correct',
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
        openDiagnosticPrompt({
          trigger: 'answer_wrong',
          messageZh: '悟空先帮你定位一下：是语速太快没听清词，还是没理清句意？',
          questionId: question.id,
          targetKnowledgeIds: targetIds,
          studentResponse: result.studentResponse,
        });
      }
    },
    [currentStep?.targetKnowledgeIds, openDiagnosticPrompt],
  );

  const handleAdvanceFromBanner = useCallback(
    (diagnosticChoice?: DiagnosticChoice) => {
      if (!pendingAdvanceBanner) return;
      if (diagnosticChoice === 'speed_words') {
        player.setPlaybackRate(0.75);
      }
      const trailLabel = pendingAdvanceBanner.isCorrect
        ? '答对进阶'
        : diagnosticChoice === 'speed_words'
          ? '0.75x精听拆解'
          : diagnosticChoice === 'meaning_logic'
            ? '句意对比微练'
            : '错因拆解';
      void fetchDynamicStep(
        pendingAdvanceBanner.trigger,
        {
          lastOutcome: {
            questionId: pendingAdvanceBanner.questionId,
            isCorrect: pendingAdvanceBanner.isCorrect,
            studentResponse: pendingAdvanceBanner.studentResponse,
            targetKnowledgeIds: pendingAdvanceBanner.targetKnowledgeIds,
            sentenceId: pendingAdvanceBanner.sentenceId,
            repeatCount: pendingAdvanceBanner.repeatCount,
            simulated: pendingAdvanceBanner.simulated,
            diagnosticChoice,
          },
        },
        trailLabel,
      );
    },
    [fetchDynamicStep, pendingAdvanceBanner, player],
  );

  const handleLocateSentence = useCallback(
    (sentenceId: string) => {
      if (unitKb) {
        const owner = unitKb.lessons.find((l) =>
          l.sentences.some((s) => s.id === sentenceId),
        );
        if (owner && owner.id !== activeLessonId) {
          setActiveLessonId(owner.id);
        }
      }
      proactiveEngine.setForegroundMode('instruction', 'supervisor_proactive', 'locate_sentence');
      window.setTimeout(() => {
        player.playSentence(sentenceId);
      }, 150);
    },
    [activeLessonId, player, unitKb],
  );

  const handleSyncMemoryFromServer = useCallback(() => {
    void fetchStudentMemory(activeStudentId)
      .then((mem) => {
        setKnowledgeProgress(mem.knowledgeProgress);
        memoryStore.hydrateIndividualNotesFromServer(mem.individualNotes);
      })
      .catch(() => {});
  }, [activeStudentId]);

  const handleLaunchFromCatalog = useCallback(
    (target: CatalogLaunchTarget) => {
      stopSpeech();
      player.pause();
      if (target.lessonId) {
        setActiveLessonId(target.lessonId);
      }
      setViewMode('dynamic');
      void fetchDynamicStep(
        'jump_kp',
        {
          focusKpId: target.kpId,
          focusChunkId: target.chunkId ?? null,
          focusLessonId: target.lessonId ?? null,
          focusQuizId: target.quizId ?? null,
          focusWidgetType: target.widgetType ?? null,
        },
        target.labelZh,
      );
    },
    [fetchDynamicStep, player],
  );

  const handleManualSkipCard = useCallback(() => {
    if (currentStep?.widgetProps?.isRefreshBreak) {
      const returnKpId = String(
        currentStep.widgetProps.returnKpId ??
          currentStep.targetKnowledgeIds[0] ??
          'kp_time_place',
      );
      void fetchDynamicStep('jump_kp', { focusKpId: returnKpId }, '换脑回归主线');
      return;
    }
    void fetchDynamicStep(
      'manual_next',
      {
        lastOutcome: {
          targetKnowledgeIds: currentStep?.targetKnowledgeIds ?? [],
        },
      },
      '手动下一卡',
    );
  }, [currentStep, fetchDynamicStep]);

  const handleSimulateThinking = useCallback(() => {
    void proactiveEngine.emitSignal({
      type: 'thinking_pause',
      sectionId: 'listening',
      targetAnchor: currentStep?.targetKnowledgeIds[0] ?? 'kp_time_place',
      label: '专注思考',
      safeHintContext: '',
      isDemoSimulated: true,
    });
  }, [currentStep?.targetKnowledgeIds]);

  const handleSimulateWrongStreak = useCallback(() => {
    const targetIds = currentStep?.targetKnowledgeIds ?? ['kp_time_place'];
    void postExternalEvent({
      sessionId: telemetryTracker.getSessionId(),
      source: 'frontend',
      eventType: 'wrong_streak_simulated',
      payload: { targetKnowledgeIds: targetIds },
    }).catch(() => {});
    openDiagnosticPrompt({
      trigger: 'answer_wrong',
      messageZh: '检测到连续卡壳，悟空先问一句：是语速太快没听清词，还是没理清句意？',
      targetKnowledgeIds: targetIds,
      simulated: true,
    });
  }, [currentStep?.targetKnowledgeIds, openDiagnosticPrompt]);

  const handleSimulateDistracted = useCallback(() => {
    const activeKps = currentStep?.targetKnowledgeIds ?? ['kp_time_place'];
    const activeKp = activeKps[0] ?? 'kp_time_place';
    const nextStreak = recordDistractionInWindow();
    void proactiveEngine.emitSignal({
      type: 'distracted',
      sectionId: 'listening',
      targetAnchor: activeKp,
      label: '当前学习卡片',
      safeHintContext: '',
      isDemoSimulated: true,
    });
    void postExternalEvent({
      sessionId: telemetryTracker.getSessionId(),
      source: 'perception_cv',
      eventType: 'distracted',
      payload: { gazeOffScreenSec: 6.2, streak: nextStreak },
    }).catch(() => {});
    const engineNow = proactiveEngine.getStatus();
    if (
      nextStreak >= 2 &&
      engineNow.mode !== 'exam_locked' &&
      !engineNow.isTaskBusy
    ) {
      void fetchDynamicStep(
        'distracted',
        {
          focusKpId: activeKp,
          lastOutcome: { targetKnowledgeIds: activeKps, repeatCount: nextStreak },
        },
        `连续走神×${nextStreak}`,
      );
    }
  }, [currentStep?.targetKnowledgeIds, fetchDynamicStep, recordDistractionInWindow]);

  const handleSimulatePosture = useCallback(() => {
    const activeKps = currentStep?.targetKnowledgeIds ?? ['kp_time_place'];
    const activeKp = activeKps[0] ?? 'kp_time_place';
    void proactiveEngine.emitSignal({
      type: 'posture_alert',
      sectionId: 'listening',
      targetAnchor: activeKp,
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
    const engineNow = proactiveEngine.getStatus();
    if (engineNow.mode !== 'exam_locked' && !engineNow.isTaskBusy) {
      void fetchDynamicStep(
        'posture_alert',
        {
          focusKpId: activeKp,
          lastOutcome: { targetKnowledgeIds: activeKps },
        },
        '坐姿护眼',
      );
    }
  }, [currentStep?.targetKnowledgeIds, fetchDynamicStep]);

  const handleSimulateImitationOrRepeat = useCallback(() => {
    const isShadowing = currentStep?.widgetType === 'shadowing_card';
    void postExternalEvent({
      sessionId: telemetryTracker.getSessionId(),
      source: 'frontend',
      eventType: isShadowing ? 'imitation_low_score' : 'repeat_listen',
      payload: { simulated: true },
    }).catch(() => {});
    if (isShadowing) {
      const currentChunkId =
        typeof (currentStep?.widgetProps?.chunk as { id?: string } | undefined)?.id === 'string'
          ? (currentStep?.widgetProps?.chunk as { id: string }).id
          : 'chk-3';
      void fetchDynamicStep(
        'shadowing_low_score',
        {
          focusChunkId: currentChunkId,
          lastOutcome: {
            chunkId: currentChunkId,
            simulated: true,
          },
        },
        '跟读降难',
      );
      return;
    }
    openDiagnosticPrompt({
      trigger: 'repeat_listen',
      messageZh: '检测到高频重听（3 次），悟空先问一句：是语速太快没听清词，还是没理清句意？',
      targetKnowledgeIds: currentStep?.targetKnowledgeIds ?? ['kp_time_place'],
      sentenceId: 'u1-l1-s4',
      repeatCount: 3,
      simulated: true,
    });
  }, [
    currentStep?.targetKnowledgeIds,
    currentStep?.widgetProps?.chunk,
    currentStep?.widgetType,
    fetchDynamicStep,
    openDiagnosticPrompt,
  ]);

  return (
    <div className="flex h-full w-full flex-col overflow-hidden bg-[#f6f5ef] text-[#1b3741]">
      <div className="listening-shell flex min-h-0 flex-1 flex-col overflow-hidden">
      <TopBar
        activeUnit={activeUnit}
        activeLesson={activeLesson}
        viewMode={viewMode}
        isDevDrawerOpen={isTelemetryOpen}
        onChangeViewMode={(nextMode) => {
          stopSpeech();
          player.pause();
          setViewMode(nextMode);
        }}
        onToggleDevDrawer={() => setIsTelemetryOpen((prev) => !prev)}
      />

      <div className="relative flex min-h-0 flex-1 overflow-hidden">
        <main className="thin-scrollbar min-h-0 flex-1 overflow-y-auto px-4 py-6 sm:px-8 sm:py-8">
          <div className="mx-auto w-full max-w-[1140px]">
          {viewMode === 'dynamic' ? (
            <DynamicStage
              currentStep={currentStep}
              studentId={activeStudentId}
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
              silenceVisualState={silenceVisualState}
              speechDemoScenario={speechDemoScenario}
              onSelectSentence={handleLocateSentence}
              onChangePlaybackRate={player.setPlaybackRate}
              onBusyChange={handleDynamicBusyChange}
              onKnowledgeProgressChange={setKnowledgeProgress}
              onSyncMemoryFromServer={handleSyncMemoryFromServer}
              onServerGrade={handleServerGrade}
              onQuizGraded={handleDynamicQuizGraded}
              onAdvanceFromBanner={handleAdvanceFromBanner}
              onSelectKp={(kpId) =>
                void fetchDynamicStep('jump_kp', { focusKpId: kpId }, `切换:${kpId}`)
              }
              onManualNext={handleManualSkipCard}
              onShadowingComplete={(score, chunkId) => {
                if (currentStep?.widgetProps?.isRefreshBreak) {
                  const returnKpId = String(
                    currentStep.widgetProps.returnKpId ??
                      currentStep.targetKnowledgeIds[0] ??
                      'kp_time_place',
                  );
                  void fetchDynamicStep('jump_kp', { focusKpId: returnKpId }, '换脑回归主线');
                  return;
                }
                void fetchDynamicStep(
                  'shadowing_complete',
                  {
                    lastOutcome: {
                      score,
                      chunkId,
                      targetKnowledgeIds: ['kp_chunks_invite'],
                    },
                  },
                  `跟读${score}分`,
                );
              }}
              onRoleplayComplete={() => {
                if (currentStep?.widgetProps?.isRefreshBreak) {
                  const returnKpId = String(
                    currentStep.widgetProps.returnKpId ??
                      currentStep.targetKnowledgeIds[0] ??
                      'kp_time_place',
                  );
                  void fetchDynamicStep('jump_kp', { focusKpId: returnKpId }, '换脑回归主线');
                  return;
                }
                void fetchDynamicStep('roleplay_complete', undefined, '对话达标');
              }}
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
            <TextbookCatalog
              kb={unitKb}
              knowledgeProgress={knowledgeProgress}
              playbackRate={player.playbackRate}
              onLaunchTask={handleLaunchFromCatalog}
            />
          )}
          </div>
        </main>
        <TelemetryDrawer
          isOpen={isTelemetryOpen}
          events={telemetryEvents}
          memory={memorySnapshot}
          engineStatus={engineStatus}
          latencySnapshot={latencySnapshot}
          activeSentenceId={player.activeSentenceId}
          backendOnline={backendOnline}
          backendHealth={backendHealth}
          hasApiKey={Boolean(llmConfig.apiKey.trim())}
          livePerception={livePerception}
          silenceVisualState={silenceVisualState}
          speechDemoScenario={speechDemoScenario}
          onChangeSilenceVisualState={setSilenceVisualState}
          onChangeSpeechDemoScenario={setSpeechDemoScenario}
          onSelectForegroundMode={(fgMode) =>
            proactiveEngine.setForegroundMode(
              fgMode,
              'student_request',
              'manual_wukong_switch',
            )
          }
          onSimulateThinking={handleSimulateThinking}
          onSimulateWrongStreak={handleSimulateWrongStreak}
          onSimulateDistracted={handleSimulateDistracted}
          onSimulatePosture={handleSimulatePosture}
          onSimulateImitationOrRepeat={handleSimulateImitationOrRepeat}
          onResetCooldown={() => {
            distractedTimestampsRef.current = [];
            proactiveEngine.resetCooldownForDemo();
          }}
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
      </div>

      <WukongMirrorDrawer hidden={hardwareConnected}>
        {viewMode === 'dynamic' && (
          <button
            type="button"
            data-testid="listening-debug-skip-card-btn"
            disabled={isLoadingStep}
            onClick={handleManualSkipCard}
            className="flex w-full items-center justify-center gap-1.5 rounded-lg border border-[#dcdbd2] bg-[#f6f5ef] px-2.5 py-1.5 text-xs font-semibold text-[#1b3741] transition hover:border-[#116859]/40 hover:bg-[#e1f1e9] hover:text-[#116859] disabled:cursor-not-allowed disabled:opacity-50"
          >
            <SkipForward className="h-3.5 w-3.5" />
            跳过当前卡片
          </button>
        )}
      </WukongMirrorDrawer>
    </div>
  );
}
