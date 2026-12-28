"""Signed-in account photos. Only the authenticated owner can read or change a photo."""
from __future__ import annotations

import asyncio
import hashlib
import os
import uuid
from pathlib import Path
from typing import Any, Callable

from fastapi import File, HTTPException, Request, UploadFile
from fastapi.responses import Response

from .project_thumbs import MAX_BYTES, ThumbError, render


def install(app: Any, directory: Path, *, ctx_of: Callable, identity: Callable) -> Callable[[str], str]:
    def path(email: str) -> Path:
        return directory / (hashlib.sha256(email.encode()).hexdigest() + ".webp")

    def read(email: str) -> bytes:
        try:
            return path(email).read_bytes()
        except FileNotFoundError:
            return b""

    def version(email: str) -> str:
        data = read(email) if email else b""
        return hashlib.sha256(data).hexdigest()[:32] if data else ""

    def owner(request: Request, *, write: bool = False) -> str:
        ctx = ctx_of(request)
        email = identity(ctx)
        if not ctx.active or not email or (write and ctx.preview):
            raise HTTPException(403, "내 계정으로 로그인한 뒤 프로필 사진을 변경하세요.")
        return email

    def save(email: str, raw: bytes) -> str:
        _, small = render(raw)
        target = path(email)
        directory.mkdir(parents=True, exist_ok=True)
        temporary = directory / (uuid.uuid4().hex + ".part")
        try:
            temporary.write_bytes(small)
            os.replace(temporary, target)
        finally:
            temporary.unlink(missing_ok=True)
        return hashlib.sha256(small).hexdigest()[:32]

    @app.get("/api/me/avatar")
    async def avatar(request: Request) -> Response:
        data = read(owner(request))
        if not data:
            raise HTTPException(404, "등록한 프로필 사진이 없습니다.")
        return Response(data, media_type="image/webp", headers={"Cache-Control": "private, no-store"})

    @app.post("/api/me/avatar")
    async def upload_avatar(request: Request, file: UploadFile = File(...)) -> dict[str, str]:
        email = owner(request, write=True)
        raw = await file.read(MAX_BYTES + 1)
        if len(raw) > MAX_BYTES:
            raise HTTPException(413, "사진을 8MB 이하로 줄여 주세요.")
        try:
            sha = await asyncio.to_thread(save, email, raw)
        except ThumbError as exc:
            raise HTTPException(400, str(exc)) from None
        return {"sha": sha}

    @app.delete("/api/me/avatar")
    async def delete_avatar(request: Request) -> dict[str, str]:
        path(owner(request, write=True)).unlink(missing_ok=True)
        return {"sha": ""}

    return version
