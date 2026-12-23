"""Isolated v1 host. No legacy endpoints, pairing listener or hardware dispatcher."""

from contextlib import asynccontextmanager

from fastapi import FastAPI

from . import create_runtime
from .api import router


@asynccontextmanager
async def lifespan(app):
    runtime = create_runtime()
    runtime.initialize()
    app.state.runtime = runtime
    try:
        yield
    finally:
        await runtime.shutdown()


app = FastAPI(title="悟空 Agent Runtime", version="1.0", lifespan=lifespan)
app.include_router(router)
