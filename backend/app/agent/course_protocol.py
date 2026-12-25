"""Public chapter evidence shared by the authenticated student and teacher APIs."""

from typing import Literal

from pydantic import Field

from .protocol import Id, Strict

ExclusionReason = Literal["grading", "recognition", "device", "accidental"]


class EvidenceExclusion(Strict):
    sid: Id
    instance: Id
    revision: int = Field(
        ge=1, description="Expected learner revision from the current evidence page"
    )
    reason: ExclusionReason


class AssessmentRecord(Strict):
    seq: int
    number: int | None
    required_id: str | None
    sid: Id
    instance: Id
    outcome: Literal["independent", "revised", "assisted", "failed", "miss"]
    label: str
    target: str
    issue: str
    revision: str = Field(
        description="Pinned textbook revision, not the learner revision"
    )
    created: int
    excluded_at: int | None
    reason: ExclusionReason | None
    actor: Literal["learner", "teacher"] | None


class ReviewDate(Strict):
    label: str
    at: int


class LearningSummary(Strict):
    attempts: int
    independent: int
    due: list[str]
    upcoming: list[ReviewDate]
    priorities: list[str]
    mastered: list[str]


class TransferReview(Strict):
    """First graded change of task after difficulty, by concept within 90 days."""

    targets: int
    reviewed: int
    independent: int
    relapses: int
    help_requests: int


class Invitations(Strict):
    offered: int
    dismissed: int


class EvidencePage(Strict):
    revision: int
    learning: LearningSummary
    review: TransferReview
    invitations: Invitations
    records: list[AssessmentRecord]
    next: int | None


class EvidenceChange(Strict):
    revision: int
    learning: LearningSummary
    target: str


class ErasureResult(Strict):
    cleared: bool
    works_removed: bool
