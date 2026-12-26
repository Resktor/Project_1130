def create_runtime(
    *, courses=(), backend=None, device_factory=None, model_factory=None, store=None
):
    from .legacy import Classroom
    from .models import DeepSeek
    from .runtime import AgentRuntime
    from .skills import build_skills
    from .store import Store
    from .tools import Engine, build_registry

    store = Store() if store is None else store
    runtime = AgentRuntime(
        build_skills(courses=courses, store=store),
        Engine(build_registry(backend)),
        model_factory or DeepSeek,
        store=store,
        device_factory=device_factory,
    )
    runtime.classroom = Classroom(runtime.engine, model_factory=model_factory)
    return runtime
