def create_runtime():
    from .runtime import AgentRuntime
    from .skills import build_skills
    from .tools import Engine,build_registry
    from .models import DeepSeek
    from .legacy import Classroom
    runtime=AgentRuntime(build_skills(),Engine(build_registry()),DeepSeek)
    runtime.classroom=Classroom(runtime.engine)
    return runtime
