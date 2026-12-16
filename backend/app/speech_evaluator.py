from __future__ import annotations

import base64
import os
import re
from abc import ABC, abstractmethod
from dataclasses import dataclass
from typing import Any

from .robot_gateway import build_robot_plan, op
from .schemas import (
    RobotPlan,
    RobotPlanStep,
    SpeechAttemptRequest,
    SpeechScoreDetail,
    SpeechWordEvidence,
)


@dataclass
class SpeechEvalResult:
    source: str
    mode_label: str
    audio_quality: str
    unusable_reason_zh: str | None
    score: SpeechScoreDetail | None
    evidence: list[SpeechWordEvidence]
    decision: str
    target_word: str | None
    pad_highlight_word: str | None
    next_recommended_rate: float
    next_scaffold_active: bool
    independent_verified: bool
    robot_feedback_zh: str
    robot_plan: RobotPlan
    update_mastery: bool


class SpeechEvaluator(ABC):
    """Pluggable speech evaluation adapter.

    Default implementation uses LocalMockSpeechEvaluator ([本地评测模拟模式]).
    Swap to XunfeiIseSpeechEvaluator once real Xunfei ISE credentials are configured.
    """

    engine_name: str
    mode_label: str
    is_mock: bool

    @abstractmethod
    async def evaluate(
        self,
        req: SpeechAttemptRequest,
        chunk: dict[str, Any],
        audio_bytes: bytes | None,
    ) -> SpeechEvalResult:
        raise NotImplementedError


def _tokenize_reference_words(sentence: str) -> list[str]:
    return [tok for tok in re.findall(r"[A-Za-z0-9']+", sentence) if tok]


def _pick_target_word(chunk: dict[str, Any], words: list[str]) -> tuple[str, int]:
    stressed: list[str] = list(chunk.get("stressedWords", []))
    # Prefer "bring" for chk-3, or the primary target stressed word for other chunks
    preferred = "bring" if chunk.get("id") == "chk-3" else (stressed[-1] if stressed else words[0])
    for idx, word in enumerate(words, start=1):
        if word.lower() == preferred.lower():
            return word, idx
    for target in stressed:
        for idx, word in enumerate(words, start=1):
            if word.lower() == target.lower():
                return word, idx
    return words[0], 1


class LocalMockSpeechEvaluator(SpeechEvaluator):
    engine_name = "local_mock_evaluator"
    mode_label = "[本地评测模拟模式]"
    is_mock = True

    async def evaluate(
        self,
        req: SpeechAttemptRequest,
        chunk: dict[str, Any],
        audio_bytes: bytes | None,
    ) -> SpeechEvalResult:
        step_id = req.stepId or f"shadow_{req.chunkId}_r{req.round}"
        ref_sentence = str(chunk["exampleEn"])
        words = _tokenize_reference_words(ref_sentence)
        target_word, target_index = _pick_target_word(chunk, words)
        chunk_label = str(chunk.get("chunkEn", target_word))

        # 1. Audio quality gate (no fake score on unusable/missing/silent audio)
        is_unusable = (
            req.demoScenario == "unusable_audio"
            or audio_bytes is None
            or len(audio_bytes) < 256
            or not req.speechDetected
            or req.durationMs < 350
            or req.peakRms < 0.015
        )
        if is_unusable:
            reason = "未检测到有效语音，请重读（本次未评分，不扣分也不消耗遍数）。"
            plan = build_robot_plan(
                step_id=step_id,
                intent="retry_unusable_audio",
                intent_label_zh="音质未通过 · 引导重录",
                steps=[
                    RobotPlanStep(
                        stepIndex=1,
                        mode="parallel",
                        labelZh="面向学生并温和提示检查麦克风",
                        durationMs=900,
                        ops=[
                            op("head", "tilt_head", "歪头倾听确认"),
                            op("eye", "curious", "眼屏显示疑问微光"),
                            op("speaker", "speak", "播报未听清提示", value=reason),
                        ],
                    ),
                    RobotPlanStep(
                        stepIndex=2,
                        mode="parallel",
                        labelZh="重新抬手邀请跟读",
                        durationMs=700,
                        ops=[
                            op("head", "look_at_student", "转头面向学生"),
                            op("arm", "invite_speak", "抬手示意重新开口"),
                            op("eye", "listen", "眼屏进入倾听态"),
                        ],
                    ),
                ],
            )
            return SpeechEvalResult(
                source=self.engine_name,
                mode_label=self.mode_label,
                audio_quality="unusable",
                unusable_reason_zh=reason,
                score=None,
                evidence=[],
                decision="retry_capture",
                target_word=target_word,
                pad_highlight_word=None,
                next_recommended_rate=req.playbackRate,
                next_scaffold_active=req.scaffoldActive,
                independent_verified=False,
                robot_feedback_zh=reason,
                robot_plan=plan,
                update_mastery=False,
            )

        # 2. First-try-pass demo scenario (proves we don't fabricate errors when student reads well)
        if req.demoScenario == "first_try_pass":
            evidence = [
                SpeechWordEvidence(
                    word=w,
                    wordIndex=i,
                    indexBase=1,
                    status="ok",
                    dp_message=0,
                )
                for i, w in enumerate(words, start=1)
            ]
            score = SpeechScoreDetail(total=88, accuracy=89, fluency=87, integrity=96, scale=100)
            is_final = req.round >= 3
            feedback = (
                f"首遍就读得非常完整（88 分），所有目标词均已对齐！"
                + (
                    f"「{chunk_label}」独立验证通过！"
                    if is_final
                    else "我们撤掉提示，再独立连读一遍巩固一下。"
                )
            )
            plan = build_robot_plan(
                step_id=step_id,
                intent="praise_first_pass" if is_final else "fade_scaffold_next",
                intent_label_zh="首遍完整达标 · 正反馈",
                steps=[
                    RobotPlanStep(
                        stepIndex=1,
                        mode="parallel",
                        labelZh="点头鼓励并撤去提示",
                        durationMs=950,
                        ops=[
                            op("head", "nod", "开心点头肯定"),
                            op("arm", "cheer", "抬手点赞鼓励"),
                            op("eye", "happy", "眼屏切换微笑表情"),
                            op("pad", "clear_highlight", "Pad 撤去多余提示"),
                        ],
                    ),
                    RobotPlanStep(
                        stepIndex=2,
                        mode="sequential",
                        labelZh="音箱播报肯定反馈",
                        durationMs=1000,
                        ops=[op("speaker", "speak", "播报鼓励反馈", value=feedback)],
                    ),
                ],
            )
            return SpeechEvalResult(
                source=self.engine_name,
                mode_label=self.mode_label,
                audio_quality="usable",
                unusable_reason_zh=None,
                score=score,
                evidence=evidence,
                decision="completed_independent" if is_final else "verify_independent",
                target_word=target_word,
                pad_highlight_word=None,
                next_recommended_rate=1.0,
                next_scaffold_active=False,
                independent_verified=is_final,
                robot_feedback_zh=feedback,
                robot_plan=plan,
                update_mastery=is_final,
            )

        # 3. Default 3-round guided omission -> correction -> independent verification loop
        if req.round == 1:
            evidence = [
                SpeechWordEvidence(
                    word=w,
                    wordIndex=i,
                    indexBase=1,
                    status="omission" if i == target_index else "ok",
                    issue="omission" if i == target_index else None,
                    dp_message=16 if i == target_index else 0,
                )
                for i, w in enumerate(words, start=1)
            ]
            score = SpeechScoreDetail(total=82, accuracy=80, fluency=85, integrity=76, scale=100)
            feedback = (
                f"整句 82 分，但词级对齐检测到漏读了「{target_word}」。"
                f"我已在屏幕标出 {target_word}，先听 0.75x 慢速示范，再把它补读回来！"
            )
            plan = build_robot_plan(
                step_id=step_id,
                intent="correct_omission",
                intent_label_zh=f"多部件协同纠错 · 漏读 {target_word}",
                steps=[
                    RobotPlanStep(
                        stepIndex=1,
                        mode="parallel",
                        labelZh=f"转头看 Pad + 手指 Pad + 高亮「{target_word}」",
                        durationMs=1100,
                        ops=[
                            op("head", "look_at_pad", "转头朝向 Pad 屏幕"),
                            op("arm", "point_to_pad", "手臂引向 Pad 词块区"),
                            op("eye", "focus", "眼屏切换聚焦提示图标"),
                            op(
                                "pad",
                                "highlight_word",
                                f"Pad 高亮漏读词 {target_word}",
                                value=target_word,
                            ),
                        ],
                    ),
                    RobotPlanStep(
                        stepIndex=2,
                        mode="sequential",
                        labelZh=f"音箱播报「{target_word}」局部纠错与 0.75x 带练说明",
                        durationMs=1200,
                        ops=[
                            op(
                                "speaker",
                                "speak",
                                f"播报漏读 {target_word} 纠错语音",
                                value=feedback,
                            )
                        ],
                    ),
                    RobotPlanStep(
                        stepIndex=3,
                        mode="parallel",
                        labelZh="转头面向学生 + 抬手交棒邀请第 2 遍补读",
                        durationMs=850,
                        ops=[
                            op("head", "look_at_student", "转头面向学生"),
                            op("arm", "invite_speak", "抬手示意准备开口"),
                            op("eye", "listen", "眼屏进入倾听等待态"),
                        ],
                    ),
                ],
            )
            return SpeechEvalResult(
                source=self.engine_name,
                mode_label=self.mode_label,
                audio_quality="usable",
                unusable_reason_zh=None,
                score=score,
                evidence=evidence,
                decision="practice_target",
                target_word=target_word,
                pad_highlight_word=target_word,
                next_recommended_rate=0.75,
                next_scaffold_active=True,
                independent_verified=False,
                robot_feedback_zh=feedback,
                robot_plan=plan,
                update_mastery=False,
            )

        if req.round == 2:
            evidence = [
                SpeechWordEvidence(
                    word=w,
                    wordIndex=i,
                    indexBase=1,
                    status="corrected" if i == target_index else "ok",
                    dp_message=0,
                )
                for i, w in enumerate(words, start=1)
            ]
            score = SpeechScoreDetail(total=86, accuracy=87, fluency=85, integrity=92, scale=100)
            prev = int(req.previousTotalScore) if req.previousTotalScore is not None else 82
            feedback = (
                f"太棒了！这次把「{target_word}」成功补读上了（{prev} → 86 分）。"
                "现在我撤掉高亮提示、恢复 1.0x 原速，请你独立完整读一遍验证！"
            )
            plan = build_robot_plan(
                step_id=step_id,
                intent="praise_correction_and_fade",
                intent_label_zh=f"补读成功 ({prev}→86) · 撤支架独立验证",
                steps=[
                    RobotPlanStep(
                        stepIndex=1,
                        mode="parallel",
                        labelZh="点头肯定补读进步 + 眼屏微笑",
                        durationMs=950,
                        ops=[
                            op("head", "nod", "轻点头肯定进步"),
                            op("eye", "happy", "眼屏显示笑眼正反馈"),
                            op("arm", "cheer", "轻抬手点赞"),
                        ],
                    ),
                    RobotPlanStep(
                        stepIndex=2,
                        mode="sequential",
                        labelZh="音箱播报前后分数对比与撤提示引导",
                        durationMs=1100,
                        ops=[op("speaker", "speak", "播报补读成功反馈", value=feedback)],
                    ),
                    RobotPlanStep(
                        stepIndex=3,
                        mode="parallel",
                        labelZh="Pad 撤去高亮 + 交棒邀请第 3 遍独立验证",
                        durationMs=850,
                        ops=[
                            op("pad", "clear_highlight", "Pad 撤去重点词高亮"),
                            op("head", "look_at_student", "转头面向学生"),
                            op("arm", "invite_speak", "抬手交棒邀请独立跟读"),
                            op("eye", "listen", "眼屏切换倾听态"),
                        ],
                    ),
                ],
            )
            return SpeechEvalResult(
                source=self.engine_name,
                mode_label=self.mode_label,
                audio_quality="usable",
                unusable_reason_zh=None,
                score=score,
                evidence=evidence,
                decision="verify_independent",
                target_word=target_word,
                pad_highlight_word=None,
                next_recommended_rate=1.0,
                next_scaffold_active=False,
                independent_verified=False,
                robot_feedback_zh=feedback,
                robot_plan=plan,
                update_mastery=False,
            )

        # Round >= 3: Independent verification without scaffold
        evidence = [
            SpeechWordEvidence(
                word=w,
                wordIndex=i,
                indexBase=1,
                status="ok",
                dp_message=0,
            )
            for i, w in enumerate(words, start=1)
        ]
        score = SpeechScoreDetail(total=84, accuracy=85, fluency=84, integrity=96, scale=100)
        feedback = (
            f"独立跟读 84 分！无提示状态下你自己把「{chunk_label}」里的「{target_word}」完整读出来了，本句顺利达标！"
        )
        plan = build_robot_plan(
            step_id=step_id,
            intent="completed_independent",
            intent_label_zh="独立验证达标 · 结项鼓励",
            steps=[
                RobotPlanStep(
                    stepIndex=1,
                    mode="parallel",
                    labelZh="面向学生欢呼点头 + 眼屏星光正反馈",
                    durationMs=1050,
                    ops=[
                        op("head", "nod", "开心点头确认达标"),
                        op("arm", "cheer", "双臂微抬庆祝达标"),
                        op("eye", "happy", "眼屏显示达标星光笑眼"),
                    ],
                ),
                RobotPlanStep(
                    stepIndex=2,
                    mode="sequential",
                    labelZh="音箱总结独立表现并写入学习记忆",
                    durationMs=1100,
                    ops=[op("speaker", "speak", "播报独立达标总结", value=feedback)],
                ),
            ],
        )
        return SpeechEvalResult(
            source=self.engine_name,
            mode_label=self.mode_label,
            audio_quality="usable",
            unusable_reason_zh=None,
            score=score,
            evidence=evidence,
            decision="completed_independent",
            target_word=target_word,
            pad_highlight_word=None,
            next_recommended_rate=1.0,
            next_scaffold_active=False,
            independent_verified=True,
            robot_feedback_zh=feedback,
            robot_plan=plan,
            update_mastery=True,
        )


class XunfeiIseSpeechEvaluator(SpeechEvaluator):
    """Reserved adapter for real Xunfei ISE English read_sentence API.

    Configure XFYUN_APP_ID, XFYUN_API_KEY, XFYUN_API_SECRET and SPEECH_EVALUATOR=xunfei_ise when ready.
    """

    engine_name = "xunfei_ise"
    mode_label = "[讯飞英文朗读评测]"
    is_mock = False

    def __init__(self, app_id: str, api_key: str, api_secret: str) -> None:
        self.app_id = app_id
        self.api_key = api_key
        self.api_secret = api_secret

    async def evaluate(
        self,
        req: SpeechAttemptRequest,
        chunk: dict[str, Any],
        audio_bytes: bytes | None,
    ) -> SpeechEvalResult:
        raise NotImplementedError(
            "XunfeiIseSpeechEvaluator is reserved for online API integration; set SPEECH_EVALUATOR=local_mock."
        )


def decode_audio_base64(audio_base64: str | None) -> bytes | None:
    if not audio_base64:
        return None
    raw = audio_base64.split(",", 1)[-1].strip()
    if not raw:
        return None
    return base64.b64decode(raw)


def get_speech_evaluator() -> SpeechEvaluator:
    provider = os.getenv("SPEECH_EVALUATOR", "local_mock").strip().lower()
    if provider == "xunfei_ise":
        app_id = os.getenv("XFYUN_APP_ID", "").strip()
        api_key = os.getenv("XFYUN_API_KEY", "").strip()
        api_secret = os.getenv("XFYUN_API_SECRET", "").strip()
        if app_id and api_key and api_secret:
            return XunfeiIseSpeechEvaluator(app_id, api_key, api_secret)
    return LocalMockSpeechEvaluator()
