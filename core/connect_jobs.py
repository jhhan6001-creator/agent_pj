"""One short-lived Codex request per device. Single API process, no prompt persistence."""
from contextlib import closing
from dataclasses import dataclass, asdict
import secrets
from threading import Lock
import time
from typing import Literal

from fastapi import Depends, HTTPException, Request, Response
from pydantic import BaseModel, Field

from .db_utils import connect
from .versions import CONNECT


class Question(BaseModel):
    prompt: str = Field(min_length=1, max_length=1000)


class Decision(BaseModel):
    action: Literal["start", "decline", "complete", "failed", "withheld"]
    answer: str = Field(default="", max_length=8000)


@dataclass
class Job:
    id: str
    prompt: str
    expires: int
    state: str = "pending"
    answer: str = ""


class Jobs:
    def __init__(self):
        self.lock = Lock()
        self.items: dict[str, Job] = {}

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


def install_jobs(app, db, owner, identify, rate_limited, offline_after, prefs):
    jobs = Jobs()
    me = "/api/me/connect/devices/{device_id}/jobs"
    pc = "/api/worker/connect/jobs"

    def require_codex(email):
        if not prefs.allowed(email, "codex"):
            raise HTTPException(403, "관리자가 Codex 개인 구독 사용을 제한했습니다.")

    def owned(conn, email, device_id):
        row = conn.execute("SELECT version, seen FROM connect_devices WHERE id=? AND email=? AND expires>?",
                           (device_id, email, int(time.time()))).fetchone()
        if not row:
            raise HTTPException(404, "기기 등록을 확인하세요.")
        return row

    @app.post(me, dependencies=[Depends(rate_limited)])
    def submit(device_id: str, data: Question, request: Request):
        email = owner(request)
        require_codex(email)
        prompt = data.prompt.strip()
        if not prompt or any(not c.isprintable() and c not in "\n\r\t" for c in prompt):
            raise HTTPException(422, "일반 텍스트로 질문을 입력하세요.")
        with closing(connect(db)) as conn, jobs.lock:
            row = owned(conn, email, device_id)
            if row["version"] not in ("0.5.0", CONNECT) or time.time() - row["seen"] >= offline_after:
                raise HTTPException(409, "최신 Connect를 실행한 뒤 다시 시도하세요.")
            if jobs.current(device_id):
                raise HTTPException(409, "이전 요청을 먼저 정리하세요.")
            job = Job(secrets.token_hex(16), prompt, int(time.monotonic()) + 300)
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

    @app.post(pc)
    def pending(request: Request, response: Response):
        response.headers["Cache-Control"] = "no-store"
        with closing(connect(db)) as conn, jobs.lock:
            row = identify(conn, request)
            require_codex(row["email"])
            job = jobs.current(row["id"])
            return {"email": row["email"], "job": job.id, "prompt": job.prompt} if job and job.state == "pending" else {"email": row["email"]}

    @app.post(pc + "/{job_id}")
    def decide(job_id: str, data: Decision, request: Request):
        with closing(connect(db)) as conn, jobs.lock:
            row = identify(conn, request)
            job = jobs.current(row["id"])
            if data.action == "start":
                require_codex(row["email"])
            expected = "pending" if data.action in ("start", "decline") else "running"
            if not job or job.id != job_id or job.state != expected:
                raise HTTPException(409, "만료되었거나 이미 처리했습니다.")
            if (data.action == "complete") != bool(data.answer.strip()):
                raise HTTPException(422, "응답 본문을 확인하세요.")
            if data.action in ("complete", "withheld"):
                with conn:
                    conn.execute("INSERT OR REPLACE INTO device_success SELECT id,? FROM connect_devices WHERE id=?",
                                 (int(time.time()), row["id"]))
            job.state = "running" if data.action == "start" else data.action
            job.answer = data.answer if data.action == "complete" else ""
            job.expires = int(time.monotonic()) + 300
        return {"ok": True}

    return jobs
