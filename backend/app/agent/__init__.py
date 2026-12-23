def create_runtime():
    from .runtime import AgentRuntime
    from .skills import build_skills
    from .tools import Engine,build_registry
    from .models import DeepSeek
    return AgentRuntime(build_skills(),Engine(build_registry()),DeepSeek)
