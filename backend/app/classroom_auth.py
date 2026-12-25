"""Student login for the local classroom. Operator and teacher credentials stay separate."""

import hashlib
import re
import secrets
import sqlite3
import threading
import time
from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException, Request, Response
from fastapi.exceptions import RequestValidationError
from fastapi.routing import APIRoute
from pydantic import BaseModel, ConfigDict, Field, SecretStr

PREFIX = "/api/classroom"
COOKIE = "wk_learning"
REMEMBER = 30 * 86400
LOCAL = ("localhost", "127.0.0.1", "::1")
PASSWORD_SLOTS = threading.BoundedSemaphore(2)


def initialize(store):
    with store.transaction() as c:
        c.executescript("""
        CREATE TABLE IF NOT EXISTS course_account(
          owner TEXT PRIMARY KEY, login TEXT UNIQUE NOT NULL, alias TEXT NOT NULL,
          salt BLOB NOT NULL, digest BLOB NOT NULL, created INTEGER NOT NULL
        );
        CREATE TABLE IF NOT EXISTS course_login(
          token BLOB PRIMARY KEY, owner TEXT NOT NULL, expires INTEGER NOT NULL
        );
        CREATE INDEX IF NOT EXISTS course_login_owner ON course_login(owner);
        CREATE TABLE IF NOT EXISTS course_throttle(
          bucket BLOB PRIMARY KEY, attempts INTEGER NOT NULL, until INTEGER NOT NULL
        );
        """)
        c.execute("DELETE FROM course_login WHERE expires<=?", (time.time(),))
        c.execute("DELETE FROM course_throttle WHERE until<=?", (time.time(),))


class ClassroomRoute(APIRoute):
    """Do not reflect malformed bodies containing passwords or LLM credentials."""

    def get_route_handler(self):
        handler = super().get_route_handler()

        async def invoke(request):
            origin = request.headers.get("origin")
            host = request.url.hostname
            origins = {str(request.base_url).rstrip("/")}
            if host in ("localhost", "127.0.0.1") and request.url.port == 8000:
                origins.add(f"http://{host}:5173")  # Vite's same-origin API proxy
            if (
                request.headers.get("x-classroom")
                != (
                    "speaking"
                    if request.url.path.endswith(("/robot", "/microphone"))
                    else "learning"
                )
                or request.headers.get("sec-fetch-site", "same-origin") != "same-origin"
                or (origin is not None and origin not in origins)
                or (request.url.scheme != "https" and host not in LOCAL)
            ):
                raise HTTPException(
                    403,
                    "请从本机或 HTTPS 课堂页面访问",
                    headers={"Cache-Control": "no-store"},
                )
            try:
                response = await handler(request)
            except RequestValidationError:
                raise HTTPException(
                    422, "请检查输入的内容", headers={"Cache-Control": "no-store"}
                ) from None
            except HTTPException as exc:
                exc.headers = {**(exc.headers or {}), "Cache-Control": "no-store"}
                raise
            response.headers["Cache-Control"] = "no-store"
            return response

        return invoke


router = APIRouter(prefix=PREFIX, tags=["Student login"], route_class=ClassroomRoute)


class Credentials(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)
    alias: str = Field(pattern=r"^[a-zA-Z0-9_\-\u4e00-\u9fff]{2,24}$")
    password: SecretStr = Field(min_length=8, max_length=128)
    remember: bool = True


def key(value):
    return hashlib.sha256(value.encode()).digest()


def token(request):
    raw = request.cookies.get(COOKIE, "")
    if not re.fullmatch(r"[a-f0-9]{64}", raw):
        return None
    return key(raw)


def current(request: Request):
    with request.app.state.runtime.store.transaction() as c:
        return c.execute(
            """SELECT owner,alias FROM course_account JOIN course_login USING(owner)
               WHERE token=? AND expires>?""",
            (token(request), time.time()),
        ).fetchone()


def namespace(request: Request):
    user = current(request)
    if not user:
        raise HTTPException(401, "请先登录")
    return user["owner"]


Owner = Annotated[str, Depends(namespace)]


def throttle(request, name):
    peer = request.client.host if request.client else "local"
    now = int(time.time())
    buckets = ((key("client/" + peer), 30), (key("alias/" + name), 8))
    with request.app.state.runtime.store.transaction() as c:
        c.execute("DELETE FROM course_throttle WHERE until<=?", (now,))
        for bucket, limit in buckets:
            c.execute(
                """INSERT INTO course_throttle VALUES(?,1,?)
                        ON CONFLICT(bucket) DO UPDATE SET attempts=attempts+1""",
                (bucket, now + 300),
            )
            if (
                c.execute(
                    "SELECT attempts FROM course_throttle WHERE bucket=?", (bucket,)
                ).fetchone()[0]
                > limit
            ):
                raise HTTPException(429, "请稍后再试")
    return buckets[1][0]


def password_digest(password, salt):
    if not PASSWORD_SLOTS.acquire(blocking=False):
        raise HTTPException(429, "请稍后再试")
    try:
        return hashlib.scrypt(
            password.encode(),
            salt=salt,
            n=2**15,
            r=8,
            p=3,
            dklen=32,
            maxmem=64 * 1024 * 1024,
        )
    finally:
        PASSWORD_SLOTS.release()


def confirm_password(request, owner, password):
    with request.app.state.runtime.store.transaction() as c:
        row = c.execute(
            "SELECT login,salt,digest FROM course_account WHERE owner=?", (owner,)
        ).fetchone()
    if not row:
        raise HTTPException(401, "请重新登录")
    bucket = throttle(request, row["login"])
    candidate = password_digest(password.get_secret_value(), row["salt"])
    if not secrets.compare_digest(candidate, row["digest"]):
        raise HTTPException(403, "密码不正确，学习记录已保留。")
    with request.app.state.runtime.store.transaction() as c:
        c.execute("DELETE FROM course_throttle WHERE bucket=?", (bucket,))


def sign_in(body, request, response, *, register):
    login = body.alias.casefold()
    password = body.password.get_secret_value()
    if not password.strip():
        raise HTTPException(422, "密码不能为空")
    bucket = throttle(request, login)
    with request.app.state.runtime.store.transaction() as c:
        row = c.execute(
            "SELECT * FROM course_account WHERE login=?", (login,)
        ).fetchone()
    salt = row["salt"] if row else secrets.token_bytes(16)
    digest = password_digest(password, salt)
    now = int(time.time())
    raw = secrets.token_hex(32)
    with request.app.state.runtime.store.transaction() as c:
        if register:
            owner = "learner_" + secrets.token_hex(16)
            alias = body.alias
            try:
                c.execute(
                    "INSERT INTO course_account VALUES(?,?,?,?,?,?)",
                    (owner, login, alias, salt, digest, now),
                )
            except sqlite3.IntegrityError:
                raise HTTPException(409, "学习名已被使用") from None
        elif row and secrets.compare_digest(digest, row["digest"]):
            owner, alias = row["owner"], row["alias"]
        else:
            raise HTTPException(401, "学习名或密码有误")
        # One dedicated device per learner. Reauthentication replaces earlier sessions.
        c.execute(
            "DELETE FROM course_login WHERE owner=? OR token=? OR expires<=?",
            (owner, token(request), now),
        )
        c.execute(
            "INSERT INTO course_login VALUES(?,?,?)",
            (key(raw), owner, now + (REMEMBER if body.remember else 12 * 3600)),
        )
        c.execute("DELETE FROM course_throttle WHERE bucket=?", (bucket,))
    response.set_cookie(
        COOKIE,
        raw,
        httponly=True,
        secure=request.url.scheme == "https",
        samesite="strict",
        path=PREFIX,
        max_age=REMEMBER if body.remember else None,
    )
    return {"alias": alias}


@router.get("/me")
def me(request: Request):
    user = current(request)
    return {"alias": user["alias"] if user else None}


@router.post("/register")
def register(body: Credentials, request: Request, response: Response):
    return sign_in(body, request, response, register=True)


@router.post("/login")
def login(body: Credentials, request: Request, response: Response):
    return sign_in(body, request, response, register=False)


@router.post("/logout")
def logout(request: Request, response: Response):
    with request.app.state.runtime.store.transaction() as c:
        c.execute("DELETE FROM course_login WHERE token=?", (token(request),))
    response.delete_cookie(
        COOKIE,
        path=PREFIX,
        httponly=True,
        samesite="strict",
        secure=request.url.scheme == "https",
    )
    return {"alias": None}
