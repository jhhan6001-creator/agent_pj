"""Platform 4.79.0 · 공통 요청 번호 (RD-AX 5.0 설계안 작업 단위 04 · 13장 3절 「중복 제어」, ADR 079).

화면이 조작 한 번마다 요청 번호를 하나 만든다. 응답을 못 받아 다시 보내도, 두 번 눌러도,
새로 고친 뒤 같은 내용을 다시 보내도 같은 번호면 서버는 처음 접수한 결과를 돌려준다.

- 번호 위치: 헤더 `X-Request-Id` 가 먼저, 없으면 본문 `request_id` · `client_request_id`(1.22.0 사진 업로드 호환).
- 범위: 종류 · 요청자 · 대상(과제) · 번호가 모두 같아야 같은 요청이다. 다른 사람의 번호와 섞이지 않는다.
- 내용 지문: 같은 번호로 다른 내용이 오면 거절한다(409 `request_id_reused`). 고정 문구만 같은 별도 요청은
  번호가 다르므로 그대로 접수한다(내용만으로 중복을 판단하지 않는다).
- 보관: OpsStore 의 `client_requests` 표를 그대로 쓴다(사진 업로드와 같은 표, `body_hash` 열만 추가).
- 번호가 없는 옛 화면의 요청은 지금처럼 매번 새로 접수한다(호환).
"""
from __future__ import annotations

import hashlib
import json
import re
from dataclasses import dataclass, field
from typing import Any, Mapping, Optional

HEADER = "X-Request-Id"
BODY_KEYS = ("request_id", "client_request_id")
_VALID = re.compile(r"^[A-Za-z0-9][A-Za-z0-9_.:-]{7,79}$")

REUSED = "request_id_reused"
IN_PROGRESS = "request_in_progress"

REUSED_MESSAGE = "같은 요청 번호로 다른 내용이 왔습니다. 화면을 새로 고친 뒤 다시 보내 주세요."
IN_PROGRESS_MESSAGE = "같은 요청을 접수하는 중입니다. 잠시 뒤 작업함에서 확인해 주세요."


def clean(value: Any) -> str:
    """형식에 맞는 번호만 남긴다(8–80자, 영문 · 숫자 · _ . : -). 맞지 않으면 빈 값 = 번호 없음."""
    s = str(value or "").strip()
    return s if _VALID.match(s) else ""


def pick(headers: Mapping[str, str] | None, body: Mapping[str, Any] | None = None) -> str:
    """헤더 → 본문 순서로 요청 번호를 찾는다. 형식이 틀린 값은 없는 것으로 본다."""
    if headers is not None:
        rid = clean(headers.get(HEADER) or headers.get(HEADER.lower()) or "")
        if rid:
            return rid
    if body:
        for k in BODY_KEYS:
            rid = clean(body.get(k))
            if rid:
                return rid
    return ""


def fingerprint(content: Any) -> str:
    """요청 내용의 지문. 키 순서 · 앞뒤 공백과 무관하게 같은 내용이면 같은 값이다."""
    def norm(v: Any) -> Any:
        if isinstance(v, str):
            return v.strip()
        if isinstance(v, Mapping):
            return {str(k): norm(x) for k, x in v.items() if x not in (None, "")}
        if isinstance(v, (list, tuple)):
            return [norm(x) for x in v]
        return v
    raw = json.dumps(norm(content), ensure_ascii=False, sort_keys=True, separators=(",", ":"))
    return hashlib.sha256(raw.encode("utf-8")).hexdigest()[:32]


@dataclass
class Claim:
    """한 번의 접수 시도. state: new(처음) · done(이미 끝남, response 있음) · pending(다른 시도가 처리 중) · reused(다른 내용)"""
    state: str
    key: str = ""
    response: dict[str, Any] = field(default_factory=dict)

    @property
    def fresh(self) -> bool:
        return self.state == "new"


class RequestGate:
    """요청 번호로 한 번만 접수한다. OpsStore(client_requests 표)를 보관소로 쓴다."""

    def __init__(self, ops: Any):
        self.ops = ops

    def claim(self, kind: str, actor: str, scope: str, request_id: str, content: Any = None) -> Optional[Claim]:
        """번호가 없으면 None(중복 제어 없이 접수). 있으면 Claim."""
        rid = clean(request_id)
        if not rid:
            return None
        key = self.ops.client_request_key(kind, actor, scope, rid)
        body_hash = fingerprint(content) if content is not None else ""
        prev = self.ops.claim_client_request(key, kind=kind, project_id=scope, actor=(actor or "").lower(),
                                             body_hash=body_hash)
        if prev is None:
            return Claim("new", key)
        if body_hash and prev.get("body_hash") and prev["body_hash"] != body_hash:
            return Claim("reused", key)
        if prev.get("status") == "done":
            return Claim("done", key, dict(prev.get("response") or {}))
        return Claim("pending", key)

    def finish(self, claim: Optional[Claim], response: dict[str, Any]) -> None:
        if claim is not None and claim.fresh:
            self.ops.finish_client_request(claim.key, response)

    def release(self, claim: Optional[Claim]) -> None:
        """처리 실패: 같은 번호로 다시 보내면 처음부터 접수한다."""
        if claim is not None and claim.fresh:
            self.ops.release_client_request(claim.key)


def conflict_detail(claim: Claim) -> dict[str, Any]:
    """409 detail — 화면이 사유 코드로 분기한다."""
    if claim.state == "reused":
        return {"code": REUSED, "message": REUSED_MESSAGE}
    return {"code": IN_PROGRESS, "message": IN_PROGRESS_MESSAGE}
