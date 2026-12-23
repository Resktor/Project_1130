from __future__ import annotations

from typing import Any, Literal
from pydantic import BaseModel, Field


class LlmOverride(BaseModel):
    apiBaseUrl: str | None = None
    apiKey: str | None = None
    model: str | None = None


class KnowledgeProgressItem(BaseModel):
    kpId: str
    titleZh: str
    category: str
    mastery: float = Field(ge=0.0, le=1.0)
    status: Literal["unseen", "needs_work", "improving", "mastered"]
    attempts: int = 0
    missCount: int = 0
    prerequisites: list[str] = Field(default_factory=list)


class RobotActionDirective(BaseModel):
    deviceCue: str | None = None
    expression: Literal["neutral", "happy", "thinking", "encouraging", "curious", "silent"] = "curious"
    action: Literal[
        "idle",
        "nod",
        "tilt_head",
        "raise_hand",
        "wave",
        "cheer",
        "gentle_glow",
        "posture_remind",
        "locked_standby",
    ] = "nod"
    actionLabel: str
    bubbleText: str | None = None
    level: Literal["L0", "L1", "L2", "L3"] = "L0"


RobotPart = Literal["head", "arm", "eye", "speaker", "camera", "pad"]


class RobotAtomicOp(BaseModel):
    part: RobotPart
    op: str
    labelZh: str
    value: str | None = None
    durationMs: int = Field(default=800, ge=100, le=10000)


class RobotPlanStep(BaseModel):
    stepIndex: int
    mode: Literal["sequential", "parallel"] = "sequential"
    labelZh: str
    durationMs: int = Field(default=900, ge=150, le=10000)
    ops: list[RobotAtomicOp]


class RobotPlan(BaseModel):
    commandId: str
    stepId: str
    intent: str
    intentLabelZh: str
    steps: list[RobotPlanStep]


class StepMetrics(BaseModel):
    decisionMs: float
    llmMs: float = 0.0
    source: Literal["llm", "smart_mock"] = "smart_mock"


class NextStepOutcome(BaseModel):
    questionId: str | None = None
    isCorrect: bool | None = None
    studentResponse: str | list[str] | None = None
    errorDiagnosisZh: str | None = None
    targetKnowledgeIds: list[str] = Field(default_factory=list)
    score: float | None = Field(default=None, ge=0.0, le=100.0)
    sentenceId: str | None = None
    chunkId: str | None = None
    repeatCount: int | None = Field(default=None, ge=1)
    simulated: bool = False
    diagnosticChoice: Literal["speed_words", "meaning_logic"] | None = None


class ReadingAnswers(BaseModel):
    topic: str = Field(max_length=160)
    people: str = Field(max_length=160)
    scope: str = Field(max_length=160)
    length: str = Field(max_length=160)


class LastRevision(BaseModel):
    previous: str = Field(max_length=800)
    feedback: str = Field(max_length=180)
    question: str = Field(max_length=120)
    attempts: int = Field(ge=1, le=20)


class Draft(BaseModel):
    revision: LastRevision | None = None
    reading: ReadingAnswers | None = None
    phase: Literal["read", "story", "draft", "workshop"]
    section: int = Field(default=3, ge=3, le=12)
    text: str = Field(default="", max_length=12000)
    guidedEffect: str = Field(default="",max_length=160)
    previous: list[str] = Field(default_factory=list, max_length=2)
    marks: set[int]
    story: str = Field(max_length=600, default="")
    effect: str = Field(max_length=600, default="")
    stance: Literal["positive", "negative", "both"] | None = None
    sentence: str = Field(max_length=800, default="")


WidgetType = Literal[
    "writing_card",
    "vocab_card",
    "quiz_card",
    "shadowing_card",
    "listening_card",
    "remedial_card",
    "roleplay_card",
    "recording_card",
]


class NextStepRequest(BaseModel):
    writing: Draft | None = None
    writingAi: bool = False
    studentId: str = "stu_demo_01"
    sessionId: str = "default"
    unitId: str = "unit-1"
    trigger: Literal[
        "writing_guide",
        "writing_review",
        "writing_confirm",
        "initial",
        "answer_correct",
        "answer_wrong",
        "repeat_listen",
        "pause",
        "distracted",
        "posture_alert",
        "shadowing_complete",
        "shadowing_low_score",
        "roleplay_complete",
        "recording_complete",
        "manual_next",
        "jump_kp",
    ] = "initial"
    lastStepId: str | None = None
    focusKpId: str | None = None
    focusChunkId: str | None = None
    focusLessonId: str | None = None
    focusQuizId: str | None = None
    focusWidgetType: WidgetType | None = None
    lastOutcome: NextStepOutcome | None = None
    memorySnapshot: dict[str, Any] | None = None
    llmOverride: LlmOverride | None = None


class NextStepResponse(BaseModel):
    stepId: str
    rationaleZh: str
    targetKnowledgeIds: list[str]
    widgetType: WidgetType
    scaffoldLevel: Literal["high", "standard", "faded"]
    widgetProps: dict[str, Any]
    robotAction: RobotActionDirective
    robotPlan: RobotPlan | None = None
    metrics: StepMetrics
    knowledgeProgress: list[KnowledgeProgressItem]


class QuizGradeRequest(BaseModel):
    unitId: Literal["unit-1"] = "unit-1"
    questionId: str
    studentId: str = "stu_demo_01"
    sessionId: str = "default"
    studentResponse: str | list[str]


class QuizGradeResponse(BaseModel):
    questionId: str
    isCorrect: bool
    explanationZh: str
    errorDiagnosisZh: str | None = None
    targetKnowledgeIds: list[str]
    masteryDelta: float
    decisionMs: float
    knowledgeProgress: list[KnowledgeProgressItem]


class QuizRevealRequest(BaseModel):
    unitId: Literal["unit-1"] = "unit-1"
    questionId: str
    studentId: str = "stu_demo_01"
    sessionId: str = "default"
    runtimeMode: Literal["self_study", "classroom", "exam_locked"] = "self_study"


class QuizRevealResponse(BaseModel):
    questionId: str
    answerDisplayZh: str
    explanationZh: str


class EventIngestRequest(BaseModel):
    sessionId: str = "default"
    studentId: str = "stu_demo_01"
    source: Literal["frontend", "perception_cv", "robot_hardware"] = "frontend"
    eventType: str
    payload: dict[str, Any] = Field(default_factory=dict)
    clientLatencyMs: float | None = None


PerceptionEventType = Literal[
    "map_point",
    "gaze_change",
    "behavior_start",
    "behavior_end",
    "speech_start",
    "speech_end",
    "asr_partial",
    "asr_final",
]


class PerceptionEventRequest(BaseModel):
    type: PerceptionEventType
    t: float
    source: Literal["video", "audio"]
    start: float | None = None
    end: float | None = None
    detected_t: float
    confidence: float = Field(ge=0.0, le=1.0)
    data: dict[str, Any] = Field(default_factory=dict)
    studentId: str | None = None
    sessionId: str | None = None


class HintProxyRequest(BaseModel):
    level: Literal["L1", "L2", "L3"]
    signalType: Literal[
        "pause",
        "wrong_answer",
        "repeat_listen",
        "distracted",
        "posture_alert",
        "imitation_low_score",
    ]
    foregroundMode: str
    studentState: str
    sectionId: str
    targetAnchor: str
    label: str
    safeHintContext: str
    forbiddenTokens: list[str] = Field(default_factory=list)
    sessionId: str = "default"
    llmOverride: LlmOverride | None = None


class HintProxyResponse(BaseModel):
    text: str
    sourceLabel: str
    antiSpoilerVerified: bool
    llmMs: float = 0.0


class RoleplayProxyRequest(BaseModel):
    round: int
    totalRounds: int = 6
    aiPromptEn: str
    userReply: str
    nextPromptEn: str | None = None
    nextPromptZh: str | None = None
    scenarioFocus: str | None = None
    sessionId: str = "default"
    llmOverride: LlmOverride | None = None


class RoleplayProxyResponse(BaseModel):
    replyEn: str
    replyZh: str
    coachFeedbackZh: str
    polishedSentenceEn: str
    sourceLabel: str
    llmMs: float = 0.0


class LlmTestRequest(BaseModel):
    llmOverride: LlmOverride | None = None


class LlmTestResponse(BaseModel):
    ok: bool
    latencyMs: float
    message: str
    model: str | None = None


class MemorySyncRequest(BaseModel):
    unitId: Literal["unit-1"] = "unit-1"
    sharedContext: dict[str, Any]
    individualNotes: dict[str, Any]


class SpeechScoreDetail(BaseModel):
    total: float = Field(ge=0.0, le=100.0)
    accuracy: float | None = Field(default=None, ge=0.0, le=100.0)
    fluency: float | None = Field(default=None, ge=0.0, le=100.0)
    integrity: float | None = Field(default=None, ge=0.0, le=100.0)
    scale: int = 100


class SpeechWordEvidence(BaseModel):
    word: str
    wordIndex: int
    indexBase: int = 1
    status: Literal["ok", "omission", "corrected", "mispronounced", "insertion"]
    issue: str | None = None
    dp_message: int = 0


class SpeechAttemptRequest(BaseModel):
    unitId: Literal["unit-1"] = "unit-1"
    studentId: str = "stu_demo_01"
    sessionId: str = "default"
    stepId: str | None = None
    taskId: str
    chunkId: str
    round: int = Field(ge=1, le=5)
    attemptNonce: str
    scaffoldActive: bool = False
    playbackRate: float = Field(default=1.0, ge=0.5, le=1.5)
    durationMs: int = Field(default=0, ge=0, le=60000)
    peakRms: float = Field(default=0.0, ge=0.0, le=1.0)
    speechDetected: bool = True
    audioMimeType: str | None = None
    audioBase64: str | None = None
    previousTotalScore: float | None = Field(default=None, ge=0.0, le=100.0)
    demoScenario: Literal["guided_omission_loop", "first_try_pass", "unusable_audio"] = (
        "guided_omission_loop"
    )


class SpeechAttemptResponse(BaseModel):
    attemptId: str
    taskId: str
    chunkId: str
    round: int
    source: Literal["local_mock_evaluator", "xunfei_ise"]
    modeLabel: str
    audioQuality: Literal["usable", "unusable"]
    unusableReasonZh: str | None = None
    score: SpeechScoreDetail | None = None
    previousScore: float | None = None
    scoreDelta: float | None = None
    evidence: list[SpeechWordEvidence] = Field(default_factory=list)
    decision: Literal[
        "retry_capture",
        "practice_target",
        "verify_independent",
        "completed_independent",
    ]
    targetWord: str | None = None
    padHighlightWord: str | None = None
    nextRecommendedRate: float = 1.0
    nextScaffoldActive: bool = False
    independentVerified: bool = False
    robotFeedbackZh: str
    robotPlan: RobotPlan
    updateMastery: bool = False
    evalLatencyMs: float = 0.0
    knowledgeProgress: list[KnowledgeProgressItem]


class WukongPlayAudioRequest(BaseModel):
    audioUrl: str | None = None
    text: str | None = Field(default=None, max_length=240)
    rate: float = Field(default=1.0, ge=0.5, le=1.5)
    volume: int = Field(default=100, ge=0, le=100)


class WukongCommandRequest(BaseModel):
    action: str | None = None
    expression: str | None = None
