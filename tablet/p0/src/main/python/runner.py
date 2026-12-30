"""P0 Android host. The only remote peer is the locally paired Wi-Fi bridge."""
import os
from pathlib import Path
import secrets
import socket
import sys
import threading
import time
import zipfile


def visibility(active):
    from course_link import foreground
    if active:
        foreground.set()
    else:
        foreground.clear()


def boot(folder, archive):
    root = Path(folder)
    with zipfile.ZipFile(archive) as bundle:
        bundle.extractall(root)
    sys.path.insert(0, str(root / "backend"))
    for name in ("WUKONG_PAIRING", "WUKONG_HOST", "WK_TABLET_DIR"):
        os.environ.pop(name, None)
    os.environ.update(
        PYTHON_DOTENV_DISABLED="1",
        DEEPSEEK_API_KEY="",
        WUKONG_SPEAKING_KEYCHAIN="0",
        DB_PATH=str(root / "p0.db"),
        WUKONG_PAIR_FILE=str(root / "classroom-robot.pairing"),
        WUKONG_TRANSFER_DIR=str(root / "no-transfer"),
        WUKONG_DATA_DIR=str(root / "data"),
        WUKONG_AVA_CACHE=str(root / "no-ava"),
        WUKONG_ADB_PATH=str(root / "no-adb"),
        PROACTIVE_ENABLED="1",
    )
    import uvicorn
    from fastapi import Request
    from fastapi.responses import Response
    from fastapi.staticfiles import StaticFiles
    from app.main import app
    from app.agent.skills.adaptive import tablet_output

    peer = tablet_output.paired_endpoint()

    def restrict(event, args):
        if peer and event == "socket.connect" and args[1] == peer:
            return
        if peer and event == "socket.getaddrinfo" and args[:2] == peer:
            return
        if event in ("socket.connect", "socket.getaddrinfo", "socket.sendto", "subprocess.Popen"):
            raise PermissionError("P0 classroom network restriction")

    sys.addaudithook(restrict)
    tablet_output.install(app, root / "voices")
    key = secrets.token_hex(32)
    from course_link import Link
    from writing_link import WritingLink
    app.state.tablet_output.link = Link(app.state.tablet_output, peer)
    writing = WritingLink(root / "voices", peer)

    @app.middleware("http")
    async def guard(request: Request, call_next):
        if (
            request.headers.get("host") != "127.0.0.1:5173"
            or request.headers.get("origin") not in (None, tablet_output.ORIGIN)
            or not secrets.compare_digest(request.cookies.get("p0_local", "").encode(), key.encode())
        ):
            return Response(status_code=403)
        path = request.url.path
        if path.startswith("/api/social/robot/"):
            return await writing.reply(request,call_next)
        if path.startswith("/api/") and path not in {
            "/api/units", "/api/health", "/api/agent/next-step", "/api/social", "/api/social/output",
            "/api/social/battery", "/api/events", "/api/events/stream", "/api/social/support",
            "/api/social/guidance", "/api/transfer/status",
            "/api/kb/unit1", "/api/quiz/grade", "/api/quiz/reveal", "/api/speaking/history",
            "/api/speaking/sessions", "/api/speaking/map", "/api/speaking/output"
        } and not path.startswith(("/api/memory/", "/api/social/virtual-plan/")) and (

            not path.startswith("/api/classroom/") or path.endswith(("/microphone", "/robot", "/prepare-voice"))
        ):
            return Response(status_code=403)
        if path=="/api/agent/next-step":
            await request.body()
        response = await call_next(request)
        if path == "/api/agent/next-step" and request.method=="POST" and response.status_code==200:
            response = await writing.observe(request,response)
        response.headers["Cache-Control"] = "no-store"
        response.headers["Content-Security-Policy"] = (
            "connect-src 'self'; media-src 'self' blob: data:; frame-src 'none'; object-src 'none'"
        )
        response.headers["X-Frame-Options"] = "DENY"
        return response

    app.mount("/", StaticFiles(directory=str(root / "web"), html=True))
    sock = socket.socket()
    sock.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
    sock.bind(("127.0.0.1", 5173))
    sock.listen(64)
    server = uvicorn.Server(uvicorn.Config(
        app, log_level="error", access_log=False, loop="asyncio", http="h11", ws="none"
    ))
    thread = threading.Thread(target=server.run, kwargs={"sockets": [sock]}, daemon=True)
    thread.start()
    for _ in range(450):
        if server.started:
            return key
        if not thread.is_alive():
            break
        time.sleep(0.04)
    raise RuntimeError("Local classroom startup failed")
