def create_runtime(
    *, courses=(), backend=None, device_factory=None, model_factory=None, store=None
):
    from .legacy import Classroom
    from .models import DeepSeek
    from .runtime import AgentRuntime
    from .skills import build_skills
    from .tools import Engine, build_registry

    runtime = AgentRuntime(
        build_skills(courses=courses),
        Engine(build_registry(backend)),
        model_factory or DeepSeek,
        store=store,
        device_factory=device_factory,
    )
    runtime.classroom = Classroom(runtime.engine)
    return runtime
