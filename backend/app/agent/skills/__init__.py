"""Built-in course composition. Core code depends on agent.skill only."""

from ..skill import LessonState, Skill, SkillRegistry

__all__ = [
    "LessonState",
    "Skill",
    "SkillRegistry",
    "Speaking",
    "SpeakingPlan",
    "Writing",
    "build_skills",
]


def __getattr__(name):
    # Retain the original package imports without eagerly loading both courses.
    if name in ("Speaking", "SpeakingPlan"):
        from . import speaking

        return getattr(speaking, name)
    if name == "Writing":
        from .writing import Writing

        return Writing
    raise AttributeError(name)


def build_skills(*, courses=(), store=None):
    from .adaptive import Textbook
    from .speaking import Speaking
    from .writing import Writing

    skills = SkillRegistry()
    for skill in (Speaking(store=store), Writing(), Textbook(courses, store=store)):
        skills.register(skill)
    return skills
