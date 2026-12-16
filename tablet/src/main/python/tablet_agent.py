import sys, os, secrets, threading, socket, time, zipfile
from pathlib import Path

def start(directory, archive):
    import uvicorn
    from fastapi import Request
    from fastapi.responses import Response
    from fastapi.staticfiles import StaticFiles
    root=Path(directory)
    with zipfile.ZipFile(archive) as z:
        z.extractall(root)
    sys.path.insert(0,str(root/"backend"))
    os.environ["DB_PATH"]=str(root/"classroom.db")
    os.environ["WK_TABLET_DIR"]=str(root)
    os.environ["PYTHON_DOTENV_DISABLED"]="1"
    from app.main import app
    from app import wifi_robot, audio_output
    wifi_robot.pair_file=root/"classroom-robot.pairing"
    from java import jclass
    from fastapi import HTTPException
    import tempfile
    audio=jclass("com.wukong.classroom.TabletAudio")
    def output():
        device=audio.deviceId()
        return {"name":"平板蓝牙耳机","uid":device} if device>=0 else None
    def play(data,volume,uid):
        with tempfile.NamedTemporaryFile(dir=root,suffix=".wav") as wav:
            wav.write(data)
            wav.flush()
            try:
                if audio.play(wav.name,uid,volume):return
            except Exception:
                pass
            raise HTTPException(409,"蓝牙输出不可用，已停播")
    audio_output.output=output
    audio_output.bluetooth=play
    audio_output.teacher_voice=lambda *a,**kw:None
    token=secrets.token_hex(32)
    @app.middleware("http")
    async def private(request:Request, call_next):
        if (request.headers.get("host")!="127.0.0.1:8000" or
            request.headers.get("origin") not in (None,"http://127.0.0.1:8000") or
            not secrets.compare_digest(request.cookies.get("wk","").encode(),token.encode())):
            return Response(status_code=403)
        response=await call_next(request)
        response.headers["Cache-Control"]="no-store"
        response.headers["X-Frame-Options"]="DENY"
        return response
    app.mount("/",StaticFiles(directory=str(root/"frontend/public"),html=True))
    sock=socket.socket()
    sock.setsockopt(socket.SOL_SOCKET,socket.SO_REUSEADDR,1)
    sock.bind(("127.0.0.1",8000))
    sock.listen(64)
    server=uvicorn.Server(uvicorn.Config(app,log_level="error",access_log=False,loop="asyncio",http="h11",ws="none"))
    thread=threading.Thread(target=server.run,kwargs={"sockets":[sock]},daemon=True)
    thread.start()
    for _ in range(250):
        if server.started:return token
        if not thread.is_alive():break
        time.sleep(.04)
    raise RuntimeError("本机课堂启动失败")
