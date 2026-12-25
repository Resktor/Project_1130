"""Built-in course composition. Core code depends on agent.skill only."""

from ..skill import LessonState, Skill, SkillRegistry
from .speaking import Speaking, SpeakingPlan
from .writing import Writing

__all__ = [
    "LessonState",
    "Skill",
    "SkillRegistry",
    "Speaking",
    "SpeakingPlan",
    "Writing",
    "build_skills",
]


def build_skills():
    skills = SkillRegistry()
    for skill in (Speaking(), Writing()):
        skills.register(skill)
    return skills
