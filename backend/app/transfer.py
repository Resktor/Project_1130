"""One paired Mac and one tablet. Only classroom snapshots cross this TLS link."""
import hashlib
import hmac
import http.client
import ipaddress
import json
import os
from pathlib import Path
import re
import secrets
import socket
import ssl
import subprocess
import sys
import threading
import time
import uuid
from contextlib import closing

import uvicorn
from fastapi import APIRouter, FastAPI, HTTPException, Request
from . import db, kb_service

router = APIRouter(prefix="/api/social/transfer")
PORT = 8768
LIMIT = 256 * 1024
_env_transfer_dir = os.getenv("WUKONG_TRANSFER_DIR", "").strip()
_env_data_dir = os.getenv("WUKONG_DATA_DIR", "").strip()
folder = (
    Path(_env_transfer_dir)
    if _env_transfer_dir
    else (
        Path(_env_data_dir) / "transfer"
        if _env_data_dir
        else Path.home() / "Library/Application Support/com.miaoqian.wukongwriting.mac/transfer"
    )
)
tablet = bool(os.getenv("WK_TABLET_DIR"))
config = (Path(os.environ["WK_TABLET_DIR"]) if tablet else folder)/"peer.json"
last_seen = 0.0
guard = threading.Lock()
service = None
pair = None
origin = {"http://127.0.0.1:5173", "http://localhost:5173", "http://127.0.0.1:8000"}


def require(ok):
    if not ok:
        raise HTTPException(422, "课堂数据格式不正确")


def clean(d):
    require(isinstance(d, dict) and type(d.get("step")) is int and 0 <= d["step"] <= 12)
    def string(value, size):
        require(isinstance(value, str) and len(value) <= size)
        return value
    result = {"step":d["step"],"stance":d.get("stance")}
    require(result["stance"] in (None,"positive","negative","both"))
    for key, size in (("story",600), ("effect",600), ("sentence",800), ("original",800)):
        result[key] = string(d.get(key,""), size)
    texts, reading, marks = d.get("texts",{}), d.get("reading",{}), d.get("marks",[])
    require(isinstance(texts,dict) and isinstance(reading,dict) and isinstance(marks,list))
    result["texts"] = {k:string(v,12000) for k,v in texts.items() if k in map(str,range(3,12))}
    result["reading"] = {k:string(reading.get(k,""),160) for k in ("topic","people","scope","length")}
    require(len(marks)<=32 and all(type(i) is int and 0<=i<=100 for i in marks))
    result["marks"] = marks
    result["reviewed"] = d.get("reviewed") is True
    return result


def progress(data):
    require(isinstance(data,dict))
    out = {}
    for item in kb_service.load_kb("unit-3")["knowledgeGraph"]:
        k = item["id"]
        if k not in data:
            continue
        row = data[k]
        require(isinstance(row,dict) and row.get("status") in ("unseen","improving","mastered","needs_work"))
        require(all(type(row.get(n)) is int and row[n]>=0 for n in ("attempts","missCount")))
        require(type(row.get("mastery")) in (int,float) and 0<=row["mastery"]<=1)
        out[k] = {n:row[n] for n in ("status","attempts","missCount","mastery")}
    return out


def snapshot(data):
    require(isinstance(data,dict) and re.fullmatch("[0-9a-f]{32}",str(data.get("id",""))))
    require(type(data.get("time")) is int and 0<data["time"]<10**13)
    return dict(id=data["id"],time=data["time"],draft=clean(data.get("draft")),progress=progress(data.get("progress",{})))


def init():
    with closing(db.get_connection()) as conn, conn:
        conn.execute("CREATE TABLE IF NOT EXISTS classroom_transfer(slot TEXT PRIMARY KEY, payload TEXT NOT NULL)")


def read(conn, slot):
    row = conn.execute("SELECT payload FROM classroom_transfer WHERE slot=?", (slot,)).fetchone()
    return json.loads(row[0]) if row else None


def store(conn, slot, data):
    conn.execute("INSERT OR REPLACE INTO classroom_transfer VALUES(?,?)",(slot,json.dumps(data,ensure_ascii=False)))


def make_packet(conn):
    sent, received = read(conn,"out"),read(conn,"in")
    return {"draft":sent if sent and sent["id"]!=read(conn,"ack") else None,
            "ack":received["id"] if received else None}


def accept(conn, packet):
    require(isinstance(packet,dict) and set(packet)=={"draft","ack"})
    if packet["draft"] is not None:
        incoming = snapshot(packet["draft"])
        if (read(conn,"in") or {}).get("id") != incoming["id"]:
            store(conn,"in",incoming)
    sent = read(conn,"out")
    if sent and sent["id"]==packet["ack"] and read(conn,"ack")!=sent["id"]:
        store(conn,"ack",sent["id"])


def exchange_once(peer, packet):
    # No automatic reconnects or redirects. Pin the paired Mac before sending data.
    context = ssl.SSLContext(ssl.PROTOCOL_TLS_CLIENT)
    context.check_hostname = False
    context.verify_mode = ssl.CERT_NONE
    host = ipaddress.IPv4Address(peer["host"])
    if not host.is_private or host.is_loopback:
        raise ValueError()
    conn = http.client.HTTPSConnection(str(host), PORT, timeout=3, context=context)
    conn.auto_open = False
    with closing(conn):
        conn.connect()
        fingerprint = hashlib.sha256(conn.sock.getpeercert(binary_form=True)).hexdigest()
        if not hmac.compare_digest(peer["pin"], fingerprint):
            raise ValueError()
        conn.request("POST","/exchange",json.dumps(packet,ensure_ascii=False).encode(),
                     {"Authorization":"Bearer "+peer["token"],"Content-Type":"application/json"})
        reply = conn.getresponse()
        if reply.status!=200:
            raise ValueError()
        return json.loads(reply.read(LIMIT+1))


def tick():
    global last_seen
    if not tablet or not config.is_file() or not guard.acquire(False):
        return
    try:
        peer=json.loads(config.read_text())
        with closing(db.get_connection()) as conn:
            packet=make_packet(conn)
        response=exchange_once(peer,packet)
        with closing(db.get_connection()) as conn, conn:
            accept(conn,response)
        last_seen=time.monotonic()
    except (OSError, ValueError, KeyError, http.client.HTTPException, HTTPException):
        last_seen=0
    finally:
        guard.release()


def lan_app(token):
    lan = FastAPI(openapi_url=None,docs_url=None,redoc_url=None)
    @lan.post("/exchange")
    async def receive(request:Request):
        global last_seen
        if not hmac.compare_digest(request.headers.get("authorization","").encode(),("Bearer "+token).encode()):
            raise HTTPException(403)
        raw=bytearray()
        async for chunk in request.stream():
            if len(raw)+len(chunk)>LIMIT:
                raise HTTPException(413)
            raw.extend(chunk)
        try:
            message=json.loads(raw)
        except ValueError:
            raise HTTPException(422)
        with closing(db.get_connection()) as conn,conn:
            conn.execute("BEGIN IMMEDIATE")
            accept(conn,message)
            response=make_packet(conn)
        last_seen=time.monotonic()
        return response
    return lan


def start():
    global service,pair
    init()
    if tablet or sys.platform!="darwin" or not config.is_file():
        return
    try:
        pair=json.loads(config.read_text())
        host=ipaddress.IPv4Address(pair["host"])
        if not host.is_private or host.is_loopback or not re.fullmatch("[0-9a-f]{64}",pair["token"]):
            return
        options=uvicorn.Config(lan_app(pair["token"]),host=str(host),port=PORT,
            ssl_keyfile=str(folder/"key.pem"),ssl_certfile=str(folder/"cert.pem"),
            access_log=False,proxy_headers=False,log_level="error",lifespan="off",ws="none",limit_concurrency=8)
        service=uvicorn.Server(options)
        threading.Thread(target=service.run,daemon=True).start()
    except (OSError,ValueError,KeyError):
        service=None


def stop():
    if service:
        service.should_exit=True


def local(request):
    if request.headers.get("origin") not in origin or request.headers.get("x-classroom")!="social":
        raise HTTPException(403)


@router.post("/status")
def status(request: Request):
    local(request)
    tick()
    with closing(db.get_connection()) as conn:
        incoming=read(conn,"in")
        outgoing=read(conn,"out")
        delivered=bool(outgoing and read(conn,"ack")==outgoing["id"])
    return dict(online=last_seen>0 and time.monotonic()-last_seen<20,
                configured=config.is_file() if tablet else bool(service and service.started),
                pending=bool(outgoing and not delivered),delivered=delivered,
                incoming={k:incoming[k] for k in ("id","time")} if incoming else None)


@router.post("/send")
def send(request:Request, body:dict):
    local(request)
    require(re.fullmatch(r"[a-zA-Z0-9_-]{1,96}",str(body.get("attempt",""))))
    with closing(db.get_connection()) as conn,conn:
        row=conn.execute("SELECT kp_mastery_json FROM student_memory WHERE student_id=?",
                         ("unit-3:"+body["attempt"],)).fetchone()
        item=dict(id=uuid.uuid4().hex,time=int(time.time()*1000),draft=clean(body.get("draft")),
                  progress=progress(json.loads(row[0]) if row else {}))
        require(len(json.dumps(item,ensure_ascii=False).encode())<LIMIT-1024)
        store(conn,"out",item)
    return status(request)


@router.post("/preview")
def preview(request:Request):
    local(request)
    with closing(db.get_connection()) as conn:
        return read(conn,"in")


@router.post("/resume")
def resume(request:Request, body:dict):
    local(request)
    with closing(db.get_connection()) as conn:
        item=read(conn,"in")
    if not item or item["id"]!=body.get("id"):
        raise HTTPException(409,"收到更新的草稿，请重新预览")
    from .agent_engine import writing_memory
    attempt=str(uuid.uuid4())
    memory=writing_memory(attempt)
    memory["kpMastery"].update(progress(item["progress"]))
    db.save_student_memory(memory["studentId"],memory["sharedContext"],memory["individualNotes"],memory["kpMastery"])
    return dict(attemptId=attempt,draft=clean(item["draft"]))
