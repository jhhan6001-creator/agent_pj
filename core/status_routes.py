"""Platform 4.80.0: 공통 과제 현황 주소 (5.0 단위 02, ADR 080). 계산은 core/project_status.py 가 한다.

- GET /api/projects/{project_id}/status : 한 과제 현황. 볼 수 없거나 없는 과제는 같은 404 한 문장(있는지 드러내지 않음).
- GET /api/project-status?scope=visible|mine : 나에게 보이는 진행 과제 · 내 담당 과제의 건수와 주의 순서.
  (/api/projects/status 는 /api/projects/{project_id} 와 겹치므로 쓰지 않는다.)
둘 다 읽기만 한다. 모델을 부르지 않는다. 응답은 01 의 개인 응답 캐시 금지 헤더(/api/ 전체)를 그대로 받는다.
"""
from __future__ import annotations

import asyncio
from typing import Any, Callable, Optional

from fastapi import HTTPException, Request

from . import data_scope
from .project_status import SCOPES, status_for, status_list, viewer_of


def install(app: Any, engine: Any, *, ctx_of: Callable[..., Any], identity: Callable[..., str],
            with_test: Callable[[Optional[bool]], bool]) -> None:
    def viewer(request: Request) -> Any:
        ctx = ctx_of(request)
        if not ctx.active:
            raise HTTPException(403, "비활성화된 계정입니다. 팀장에게 문의하세요.")
        return viewer_of(engine, ctx, via="web", email=identity(ctx) or "")

    @app.get("/api/projects/{project_id}/status")
    async def project_status(project_id: str, request: Request) -> dict[str, Any]:
        v = viewer(request)
        st = await asyncio.to_thread(status_for, engine, project_id, v)
        if st is None:
            raise HTTPException(404, data_scope.NOT_FOUND)
        return st

    @app.get("/api/project-status")
    async def project_status_list(request: Request, scope: str = "visible", include_test: Optional[bool] = None,
                                  include_archived: bool = False) -> dict[str, Any]:
        if scope not in SCOPES:
            raise HTTPException(400, f"scope 는 {', '.join(SCOPES)} 중 하나입니다.")
        v = viewer(request)
        return await asyncio.to_thread(status_list, engine, v, scope=scope, include_test=with_test(include_test),
                                       include_archived=include_archived)
