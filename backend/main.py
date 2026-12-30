"""Single-origin FastAPI service. The browser holds only a random session token."""
import hashlib
import os
import re
import secrets
import time
from collections import defaultdict, deque
from contextlib import asynccontextmanager
from typing import Literal

from dotenv import load_dotenv
from fastapi import FastAPI, HTTPException, Request
from fastapi.responses import JSONResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, ConfigDict, Field
from starlette.concurrency import run_in_threadpool

from . import agent, gateway, jobs, knowledge, store
from .resume import MAX_UPLOAD

load_dotenv(store.ROOT / ".env")


@asynccontextmanager
async def lifespan(app):
    store.initialize()
    yield


app = FastAPI(title="Alumnx Assistant", lifespan=lifespan, docs_url=None, redoc_url=None, openapi_url=None)
requests_by_ip = defaultdict(deque)


@app.middleware("http")
async def protect(request, call_next):
    if request.url.path.startswith("/api/"):
        if request.method not in {"GET", "HEAD"}:
            if request.headers.get("x-alumnx") != "chat" or request.headers.get("sec-fetch-site") == "cross-site":
                return JSONResponse({"detail": "Refresh this page to continue."}, 403)
            if request.url.path in ("/api/chat", "/api/resume"):
                ip = request.client.host if request.client else "local"
                now = time.monotonic()
                window = requests_by_ip[ip]
                while window and window[0] < now - 60:
                    window.popleft()
                if len(window) >= 35:
                    return JSONResponse({"detail": "Please wait a minute and try again."}, 429)
                window.append(now)
            # A bodyless DELETE may omit Content-Length in both browsers and httpx.
            size = request.headers.get("content-length", "0" if request.method == "DELETE" else "")
            limit = MAX_UPLOAD if request.url.path == "/api/resume" else 32_768
            if not size.isdigit() or len(size) > 10 or int(size) > limit:
                return JSONResponse({"detail": "This request is too large or missing its size."}, 413)
        token = request.cookies.get("alumnx", "")
        is_new = not re.fullmatch(r"[a-f0-9]{64}", token)
        if is_new:
            token = secrets.token_hex(32)
        request.state.owner = hashlib.sha256(token.encode()).hexdigest()
    response = await call_next(request)
    if request.url.path.startswith("/api/"):
        response.headers["Cache-Control"] = "no-store"
        if is_new:
            response.set_cookie("alumnx", token, httponly=True, samesite="lax",
                                secure=request.url.scheme == "https" or os.getenv("COOKIE_SECURE") == "1",
                                max_age=180 * 86400)
    response.headers.update({
        "X-Content-Type-Options": "nosniff", "Referrer-Policy": "no-referrer",
        "Content-Security-Policy": "default-src 'self'; img-src 'self' data:; style-src 'self' 'unsafe-inline'; object-src 'none'; frame-ancestors 'none'; base-uri 'none'; form-action 'self'",
    })
    return response


class Chat(BaseModel):
    model_config = ConfigDict(str_strip_whitespace=True, extra="forbid")
    text: str = Field(min_length=1, max_length=3000)
    threadId: str | None = Field(None, pattern="^[a-f0-9]{32}$")
    mode: Literal["chat", "keyword", "match"] = "chat"
    query: str = Field("", max_length=110)
    location: str = Field("", max_length=48)


class Feedback(BaseModel):
    feedback: Literal["happy", "neutral", "unhappy"] | None


class Save(BaseModel):
    saved: bool


def services():
    quota = gateway.status()
    return dict(knowledge=knowledge.kb_available(), gateway=quota,
                gemini=bool(quota or os.getenv("GEMINI_API_KEY", "").strip()),
                jobs=bool(os.getenv("ALUMNX_MCP_URL", "").strip()))


@app.get("/api/state")
def state(request: Request):
    return dict(threads=store.threads(request.state.owner), services=services())


@app.post("/api/gateway/refresh")
def refresh_gateway():
    return gateway.refresh()


def turn(owner, item, profile=None):
    thread = store.threads(owner, item.threadId)[0] if item.threadId else None
    history = thread["messages"] if thread else []
    question = dict(role="user", text=item.text, attachment=bool(profile))
    reply = agent.respond(item.text, history, mode=item.mode, query=item.query,
                          location=item.location, profile=profile)
    title = "Résumé and job matches" if profile and item.mode == "match" else "Résumé review" if profile else " ".join(item.text.split())[:72]
    result = store.append(owner, thread, question, reply, title)
    return dict(result, services=services())


@app.post("/api/chat")
def chat(request: Request, item: Chat):
    return turn(request.state.owner, item)


@app.post("/api/resume")
async def upload(request: Request, extension: Literal["docx", "pdf"], thread_id: str | None = None,
                 match: bool = False):
    if thread_id and not re.fullmatch("[a-f0-9]{32}", thread_id):
        raise HTTPException(400, "Choose a conversation.")
    data = bytearray()
    async for part in request.stream():
        if len(data) + len(part) > MAX_UPLOAD:
            raise HTTPException(413, "Choose a file up to 5 MB.")
        data.extend(part)
    try:
        profile = await run_in_threadpool(jobs.parse_resume, bytes(data), "resume." + extension)
    except ValueError as error:
        raise HTTPException(400, str(error)) from None
    finally:
        data.clear()
    item = Chat(text="Review my résumé and find matching jobs." if match else "Review my résumé.",
                threadId=thread_id or None, mode="match" if match else "chat")
    return await run_in_threadpool(turn, request.state.owner, item, profile)


@app.put("/api/threads/{tid}/messages/{mid}/feedback", status_code=204)
def feedback(request: Request, tid: str, mid: str, item: Feedback):
    store.change(request.state.owner, tid, mid, "feedback", item.feedback)


@app.put("/api/threads/{tid}/messages/{mid}/saved", status_code=204)
def save(request: Request, tid: str, mid: str, item: Save):
    store.change(request.state.owner, tid, mid, "saved", int(item.saved))


@app.delete("/api/threads/{tid}", status_code=204)
def delete(request: Request, tid: str):
    store.change(request.state.owner, tid)


app.mount("/", StaticFiles(directory=store.ROOT / "dist", html=True), name="frontend")
