"""One short-lived personal request per device. Single API process, no prompt persistence."""
from collections import defaultdict
from contextlib import closing
from dataclasses import dataclass, asdict
import asyncio
import secrets
from threading import Lock
import time
from typing import Literal

from fastapi import Depends, HTTPException, Request, Response
from pydantic import BaseModel, Field

from .db_utils import connect
from .llm_clients import LLMError
from .versions import CONNECT
from .connect_preferences import allowed_model


class Question(BaseModel):
    provider: Literal["codex", "claude"] = "codex"
    prompt: str = Field(min_length=1, max_length=1000)


class ClientInfo(BaseModel):
    version: str = ""


class ConnectAiUpdate(BaseModel):
    gpt_model: str | None = None
    gpt_effort: Literal["low", "medium", "high"] | None = None
    claude_model: str | None = None
    claude_effort: Literal["low", "medium", "high"] | None = None


class Decision(BaseModel):
    action: Literal["start", "decline", "complete", "failed", "withheld", "quota"]
    answer: str = Field(default="", max_length=8000)


@dataclass
class Job:
    id: str
    prompt: str
    expires: int
    provider: str = "codex"
    model: str = "gpt-5.5"
    effort: str = "medium"
    ax: bool = False
    state: str = "pending"
    answer: str = ""


class Jobs:
    def __init__(self):
        self.lock = Lock()
        self.items: dict[str, Job] = {}

        self.cooldown: dict[str, float] = {}

    def preferred(self, device, prefs, email):
        if not prefs.allowed(email, "codex") or self.cooldown.get(device, 0) > time.monotonic():
            if prefs.allowed(email, "claude"):
                return "claude"
            raise LLMError("사용 가능한 개인 구독이 없습니다.")
        return "codex"

    def current(self, device):
        now = time.monotonic()
        for key in [k for k, v in self.items.items() if v.expires <= now]:
            del self.items[key]
        return self.items.get(device)

    def status(self, device):
        with self.lock:
            job = self.current(device)
            return {k: v for k, v in asdict(job).items() if k != "expires"} if job else None

    def forget(self, device):
        with self.lock:
            self.items.pop(device, None)
            self.cooldown.pop(device, None)


def install_jobs(app, db, owner, identify, rate_limited, offline_after, prefs, eligible):
    jobs = Jobs()
    me = "/api/me/connect/devices/{device_id}/jobs"
    pc = "/api/worker/connect/jobs"

    def require_provider(email, provider):
        if not prefs.allowed(email, provider):
            raise HTTPException(403, "관리자가 해당 개인 구독 사용을 제한했습니다.")

    def owned(conn, email, device_id):
        row = conn.execute("SELECT version, seen FROM connect_devices WHERE id=? AND email=? AND expires>?",
                           (device_id, email, int(time.time()))).fetchone()
        if not row:
            raise HTTPException(404, "기기 등록을 확인하세요.")
        return row

    def selected_model(email: str, provider: str) -> tuple[str, str]:
        settings = prefs.connect_ai_settings(email)
        prefix = "gpt" if provider == "codex" else "claude"
        return settings[f"{prefix}_model"], settings[f"{prefix}_effort"]

    @app.put("/api/me/connect/route")
    def route(request: Request, device: str | None = None, body: ConnectAiUpdate | None = None):
        email = owner(request)
        if device is None and body is None:
            device = ""  # Preserve the legacy no-body request that clears the selected PC.
        with closing(connect(db)) as conn, jobs.lock, conn:
            if device:
                row = owned(conn, email, device)
                if row["version"] != CONNECT or time.time() - row["seen"] >= offline_after:
                    raise HTTPException(409, "최신 Connect를 실행하세요.")
            updates = {}
            if body:
                for field in body.model_fields_set:
                    value = getattr(body, field)
                    if value is None:
                        continue
                    if field.endswith("_model"):
                        provider = "gpt" if field.startswith("gpt_") else "claude"
                        if not allowed_model(provider, value):
                            raise HTTPException(422, "서버에서 허용한 모델을 선택하세요.")
                    updates[field] = value
            if updates:
                prefs.save_connect_ai_settings(email, updates)
            if device is not None and device:
                conn.execute("INSERT OR REPLACE INTO connect_route VALUES (?,?)", (email, device))
            elif device is not None:
                conn.execute("DELETE FROM connect_route WHERE email=?", (email,))
            if device is not None:
                for key, job in list(jobs.items.items()):
                    if job.ax and key != device and conn.execute(
                            "SELECT 1 FROM connect_devices WHERE email=? AND id=?", (email, key)).fetchone():
                        jobs.forget(key)
        return {"ok": True, **prefs.connect_ai_settings(email)}

    queues = defaultdict(asyncio.Lock)

    async def run(email, prompt):
        device = prefs.selected_pc(email)
        if not device:
            return None
        # A research task may request several specialist responses concurrently.
        # Approve one at a time and never redirect queued work to a different PC.
        async with queues[device]:
            return await execute(email, device, prompt)

    async def execute(email, device, prompt):
        with closing(connect(db)) as conn, jobs.lock:
            if prefs.selected_pc(email) != device:
                raise LLMError("사용할 PC가 변경되었습니다. 작업을 다시 요청하세요.")
            if not eligible(email) or len(prompt) > 32000 or "\0" in prompt:
                raise LLMError("개인 PC 권한 또는 입력 길이(32,000자)를 확인하세요.")
            row = conn.execute("SELECT version, seen FROM connect_devices WHERE id=? AND email=? AND expires>?",
                               (device, email, int(time.time()))).fetchone()
            if not row or row["version"] != CONNECT or time.time() - row["seen"] >= offline_after:
                raise LLMError("내 AI 연결에서 선택한 PC의 등록 및 온라인 상태를 확인하세요.")
            if jobs.current(device):
                raise LLMError("이전 PC 요청을 먼저 마치거나 정리하세요.")
            provider = jobs.preferred(device, prefs, email)
            model, effort = selected_model(email, provider)
            job = Job(secrets.token_hex(16), prompt, int(time.monotonic()) + 300,
                      provider=provider, model=model, effort=effort, ax=True)
            jobs.items[device] = job
        try:
            while True:
                await asyncio.sleep(0.3)
                with jobs.lock:
                    if jobs.current(device) is not job:
                        raise LLMError("PC 요청이 취소되거나 만료되었습니다.")
                    if job.state == "complete":
                        if not eligible(email) or not prefs.allowed(email, job.provider):
                            raise LLMError("개인 구독 권한이 해제되었습니다.")
                        return job.answer, job.provider
                    if job.state not in ("pending", "running"):
                        raise LLMError("PC에서 답변을 공유하지 않았습니다. 내 AI 연결을 확인하세요.")
        finally:
            with jobs.lock:
                if jobs.items.get(device) is job:
                    del jobs.items[device]

    @app.post(me, dependencies=[Depends(rate_limited)])
    def submit(device_id: str, data: Question, request: Request):
        email = owner(request)
        require_provider(email, data.provider)
        prompt = data.prompt.strip()
        if not prompt or any(not c.isprintable() and c not in "\n\r\t" for c in prompt):
            raise HTTPException(422, "일반 텍스트로 질문을 입력하세요.")
        with closing(connect(db)) as conn, jobs.lock:
            row = owned(conn, email, device_id)
            versions = ("0.5.0", "0.5.1", CONNECT) if data.provider == "codex" else (CONNECT,)
            if row["version"] not in versions or time.time() - row["seen"] >= offline_after:
                raise HTTPException(409, "최신 Connect를 실행한 뒤 다시 시도하세요.")
            if jobs.current(device_id):
                raise HTTPException(409, "이전 요청을 먼저 정리하세요.")
            model, effort = selected_model(email, data.provider)
            job = Job(secrets.token_hex(16), prompt, int(time.monotonic()) + 300,
                      provider=data.provider, model=model, effort=effort)
            jobs.items[device_id] = job
            return {"id": job.id}

    @app.delete(me + "/{job_id}")
    def remove(device_id: str, job_id: str, request: Request):
        email = owner(request)
        with closing(connect(db)) as conn, jobs.lock:
            owned(conn, email, device_id)
            job = jobs.current(device_id)
            if not job or job.id != job_id or job.state == "running":
                raise HTTPException(409, "이미 실행 중이거나 만료되었습니다.")
            del jobs.items[device_id]
        return {"ok": True}

    def check_client(row, job):
        require_provider(row["email"], job.provider)
        if (job.ax or job.provider == "claude") and row["version"] != CONNECT:
            raise HTTPException(409, "최신 Connect를 실행하세요.")

    @app.post(pc)
    def pending(request: Request, response: Response, info: ClientInfo | None = None):
        response.headers["Cache-Control"] = "no-store"
        with closing(connect(db)) as conn, jobs.lock:
            row = identify(conn, request)
            job = jobs.current(row["id"])
            if job and job.state == "pending":
                if (job.ax or job.provider == "claude") and getattr(info, "version", "") != CONNECT:
                    raise HTTPException(409, "최신 Connect를 실행하세요.")
                check_client(row, job)
            return {"email": row["email"], "job": job.id, "prompt": job.prompt, "provider": job.provider,
                    "model": job.model, "effort": job.effort} if job and job.state == "pending" else {"email": row["email"]}

    @app.post(pc + "/{job_id}")
    def decide(job_id: str, data: Decision, request: Request):
        with closing(connect(db)) as conn, jobs.lock:
            row = identify(conn, request)
            job = jobs.current(row["id"])
            expected = "pending" if data.action in ("start", "decline") else "running"
            if not job or job.id != job_id or job.state != expected:
                raise HTTPException(409, "만료되었거나 이미 처리했습니다.")
            if data.action in ("start", "complete"):
                check_client(row, job)
            if (data.action == "complete") != bool(data.answer.strip()):
                raise HTTPException(422, "응답 본문을 확인하세요.")
            if data.action == "quota":
                if job.provider != "codex" or owned(conn, row["email"], row["id"])["version"] != CONNECT:
                    raise HTTPException(409, "GPT 요청만 전환할 수 있습니다.")
                jobs.cooldown[row["id"]] = time.monotonic() + 300
                if prefs.allowed(row["email"], "claude"):
                    job.id = secrets.token_hex(16)
                    job.provider = "claude"
                    job.model, job.effort = selected_model(row["email"], "claude")
                    job.state = "pending"
                    job.expires = int(time.monotonic()) + 300
                    return {"ok": True, "job": job.id}
            if data.action in ("complete", "withheld"):
                with conn:
                    conn.execute("UPDATE connect_devices SET seen=? WHERE id=?", (int(time.time()), row["id"]))
                    conn.execute("INSERT OR REPLACE INTO device_success SELECT id,? FROM connect_devices WHERE id=?",
                                 (int(time.time()), row["id"]))
            job.state = "running" if data.action == "start" else data.action
            job.answer = data.answer if data.action == "complete" else ""
            job.expires = int(time.monotonic()) + 300
        return {"ok": True}

    return jobs, run
