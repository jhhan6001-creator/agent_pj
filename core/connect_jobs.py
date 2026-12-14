"""One short-lived personal request per device. Single API process, SQLite recovery."""
from collections import defaultdict
from contextlib import closing
from dataclasses import dataclass, asdict
import asyncio
import secrets
from threading import RLock
import time
from typing import Literal

from fastapi import Depends, HTTPException, Request, Response
from pydantic import BaseModel, Field

from .db_utils import connect
from .llm_clients import LLMError
from .versions import CONNECT


class Question(BaseModel):
    retry_id: str = ""
    provider: Literal["codex", "claude"] = "codex"
    prompt: str = Field(min_length=1, max_length=1000)


class ClientInfo(BaseModel):
    version: str = ""


class Decision(BaseModel):
    action: Literal["start", "decline", "complete", "failed", "withheld", "quota", "truncated_response"]
    answer: str = Field(default="", max_length=64000)


@dataclass
class Job:
    id: str
    prompt: str
    expires: int
    provider: str = "codex"
    ax: bool = False
    state: str = "pending"
    answer: str = ""


class Jobs:
    def __init__(self, db):
        self.db = db
        self.waiting = defaultdict(int)
        self.lock = RLock()
        self.items: dict[str, Job] = {}

        self.cooldown: dict[str, float] = {}

        with closing(connect(db)) as conn, conn:
            conn.executescript("""
                CREATE TABLE IF NOT EXISTS connect_jobs(
                    job_id TEXT PRIMARY KEY, user_email TEXT, device_id TEXT UNIQUE, project_id TEXT,
                    provider TEXT, status TEXT, prompt_text TEXT, response_text TEXT,
                    created_at INTEGER, expires_at INTEGER, updated_at INTEGER, cooldown REAL);
                CREATE TRIGGER IF NOT EXISTS clear_device_jobs AFTER DELETE ON connect_devices
                BEGIN DELETE FROM connect_jobs WHERE device_id=OLD.id; END;
            """)
            conn.execute("UPDATE connect_jobs SET status='expired', prompt_text='', response_text='' WHERE expires_at<=?", (time.time(),))
            for r in conn.execute("SELECT device_id,cooldown FROM connect_jobs WHERE cooldown>?", (time.time(),)):
                self.cooldown[r["device_id"]] = r["cooldown"]
            for r in conn.execute("SELECT * FROM connect_jobs WHERE expires_at>?", (time.time(),)):
                device = r["device_id"]
                self.items[device] = Job(r["job_id"], r["prompt_text"], r["expires_at"],
                                         r["provider"], False, r["status"], r["response_text"])
                self.cooldown[device] = r["cooldown"]

    def save(self, device, job):
        from .worker_hub import _PROJECT
        now = int(time.time())
        with closing(connect(self.db)) as conn, conn:
            conn.execute("""INSERT INTO connect_jobs SELECT ?,email,id,?,?,?,?,?,?,?,?,?
                FROM connect_devices WHERE id=?
                ON CONFLICT(device_id) DO UPDATE SET job_id=excluded.job_id, provider=excluded.provider,
                prompt_text=excluded.prompt_text, project_id=CASE WHEN connect_jobs.status='expired' THEN excluded.project_id ELSE COALESCE(excluded.project_id,connect_jobs.project_id) END,
                created_at=CASE WHEN connect_jobs.status='expired' THEN excluded.created_at ELSE connect_jobs.created_at END,
                status=excluded.status, response_text=excluded.response_text, expires_at=excluded.expires_at,
                updated_at=excluded.updated_at, cooldown=excluded.cooldown""",
                (job.id, _PROJECT.get(), job.provider, job.state, job.prompt, job.answer,
                 now, job.expires, now, self.cooldown.get(device, 0), device))

    def preferred(self, device, prefs, email):
        if not prefs.allowed(email, "codex") or self.cooldown.get(device, 0) > time.time():
            if prefs.allowed(email, "claude"):
                return "claude"
            raise LLMError("사용 가능한 개인 구독이 없습니다.")
        return "codex"

    def current(self, device):
        now = time.time()
        for key in [k for k, v in self.items.items() if v.expires <= now]:
            with closing(connect(self.db)) as conn, conn:
                conn.execute("UPDATE connect_jobs SET status='expired',prompt_text='',response_text='' WHERE device_id=?", (key,))
            del self.items[key]
        return self.items.get(device)

    def status(self, device):
        with self.lock:
            job = self.current(device)
            return {k: v for k, v in asdict(job).items() if k != "expires"} if job else None

    def forget(self, device):
        with self.lock:
            with closing(connect(self.db)) as conn, conn:
                if self.cooldown.get(device, 0) > time.time():
                    conn.execute("""UPDATE connect_jobs SET status='expired', expires_at=0,
                        prompt_text='', response_text='' WHERE device_id=?""", (device,))
                else:
                    conn.execute("DELETE FROM connect_jobs WHERE device_id=?", (device,))
            self.items.pop(device, None)
            if self.cooldown.get(device, 0) <= time.time():
                self.cooldown.pop(device, None)


def install_jobs(app, db, owner, identify, rate_limited, offline_after, prefs, eligible):
    jobs = Jobs(db)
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

    @app.put("/api/me/connect/route")
    def route(request: Request, device: str = ""):
        email = owner(request)
        with closing(connect(db)) as conn, jobs.lock, conn:
            if device:
                row = owned(conn, email, device)
                if row["version"] != CONNECT or time.time() - row["seen"] >= offline_after:
                    raise HTTPException(409, "최신 Connect를 실행하세요.")
                conn.execute("INSERT OR REPLACE INTO connect_route VALUES (?,?)", (email, device))
            else:
                conn.execute("DELETE FROM connect_route WHERE email=?", (email,))
            for key, job in list(jobs.items.items()):
                if job.ax and key != device and conn.execute(
                        "SELECT 1 FROM connect_devices WHERE email=? AND id=?", (email, key)).fetchone():
                    conn.execute("DELETE FROM connect_jobs WHERE device_id=?", (key,))
                    jobs.items.pop(key, None)
        return {"ok": True}

    queues = defaultdict(asyncio.Lock)

    async def run(email, prompt, *, quick=False, on_wait=None):
        device = prefs.selected_pc(email)
        if not device:
            return None
        # A research task may request several specialist responses concurrently.
        # Approve one at a time and never redirect queued work to a different PC.
        queue = queues[device]
        jobs.waiting[device] += 1
        notice = None
        try:
            if queue.locked() and on_wait:
                notice = asyncio.create_task(on_wait(jobs.waiting[device]))
            async with asyncio.timeout(60 if quick else 900):
                await queue.acquire()
        except TimeoutError:
            raise LLMError("PC 대기 시간이 초과되었습니다. 다시 시도하세요.") from None
        finally:
            jobs.waiting[device] -= 1
            if notice and not notice.done():
                notice.cancel()
        try:
            return await execute(email, device, prompt)
        finally:
            queue.release()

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
            job = Job(secrets.token_hex(16), prompt, int(time.time()) + 300,
                      provider=jobs.preferred(device, prefs, email), ax=True)
            jobs.save(device, job)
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
                        if job.state == "expired":
                            raise LLMError("Claude 요청이 만료되었습니다. PC 연결, 로그인과 한도를 확인한 후 다시 시도하세요.")
                        if job.state == "truncated_response":
                            raise LLMError("8,000자 초과로 답변이 잘렸습니다. 요청을 나눠 주세요.")
                        raise LLMError("PC에서 답변을 공유하지 않았습니다. 내 AI 연결을 확인하세요.")
        finally:
            with jobs.lock:
                if jobs.items.get(device) is job:
                    jobs.forget(device)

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
            previous = jobs.current(device_id)
            if data.retry_id:
                if (not previous or previous.id != data.retry_id or previous.ax
                        or previous.state not in ("failed", "truncated_response", "quota", "expired")
                        or previous.prompt != prompt or previous.provider != data.provider):
                    raise HTTPException(409, "다시 요청할 수 없는 작업입니다.")
            elif previous:
                raise HTTPException(409, "이전 요청을 먼저 정리하세요.")
            job = Job(secrets.token_hex(16), prompt, int(time.time()) + 300, provider=data.provider)
            jobs.save(device_id, job)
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
            jobs.forget(device_id)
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
            return {"email": row["email"], "job": job.id, "prompt": job.prompt, "provider": job.provider} if job and job.state == "pending" else {"email": row["email"]}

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
            if data.action == "complete" and len(data.answer) > 8000:
                data.action, data.answer = "truncated_response", ""
            if (data.action == "complete") != bool(data.answer.strip()):
                raise HTTPException(422, "응답 본문을 확인하세요.")
            if data.action == "quota":
                if job.provider != "codex" or owned(conn, row["email"], row["id"])["version"] != CONNECT:
                    raise HTTPException(409, "GPT 요청만 전환할 수 있습니다.")
                jobs.cooldown[row["id"]] = time.time() + 300
                if prefs.allowed(row["email"], "claude"):
                    job.id = secrets.token_hex(16)
                    job.provider = "claude"
                    job.state = "pending"
                    job.expires = int(time.time()) + 300
                    jobs.save(row["id"], job)
                    return {"ok": True, "job": job.id}
            if data.action in ("complete", "withheld"):
                with conn:
                    conn.execute("UPDATE connect_devices SET seen=? WHERE id=?", (int(time.time()), row["id"]))
                    conn.execute("INSERT OR REPLACE INTO device_success SELECT id,? FROM connect_devices WHERE id=?",
                                 (int(time.time()), row["id"]))
            job.state = "running" if data.action == "start" else data.action
            if job.provider == "claude" and data.action == "failed":
                job.state = "expired"
            job.answer = data.answer if data.action == "complete" else ""
            job.expires = int(time.time()) + 300
            jobs.save(row["id"], job)
        return {"ok": True}

    return jobs, run
