def create_runtime(*, backend=None):
    from .legacy import Classroom
    from .models import DeepSeek
    from .runtime import AgentRuntime
    from .skills import build_skills
    from .tools import Engine, build_registry

    runtime = AgentRuntime(build_skills(), Engine(build_registry(backend)), DeepSeek)
    runtime.classroom = Classroom(runtime.engine)
    return runtime
