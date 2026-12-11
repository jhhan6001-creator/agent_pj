"""v0.8 팀원용 원격 HTTP MCP 게이트웨이 (명세서 v0.8 4.2 Track B).

팀원이 개인 구독 앱(Claude Desktop/Code, Gemini CLI, Antigravity, Codex CLI)에서 본인 구독 토큰으로 일하면서
이지템 AX Core(Slack · 대시보드 · Blackboard)와 결과를 합친다.

    https://mcp.ziaco.dev/mcp   ← Cloudflare Tunnel → http://127.0.0.1:8000/mcp (대시보드와 같은 프로세스)

- 인증: 팀원별 개인 MCP 토큰 `X-User-Token` (또는 `Authorization: Bearer`). DB 에는 SHA-256 해시만 저장한다.
  토큰 원문은 발급 순간 한 번만 보여 준다 (잃어버리면 재발급).
- 권한: 토큰 주인의 역할(lead/member)과 세부 권한(config/permissions.json) 범위 안에서만 도구가 동작한다.
  비공개 과제·팀장 전용 산출물은 권한이 없으면 보이지 않는다.
- 도구: rd_list_projects · rd_get_project · rd_rag_search · rd_list_artifacts · rd_read_artifact ·
  rd_context_pack · commit_external_work
- commit_external_work 로 올린 결과는 Blackboard 산출물 + 대시보드 + Slack 스레드에 자동 반영된다.
"""
from __future__ import annotations

import contextvars
import hashlib
import hmac
import json
import logging
import re
import secrets
import threading
import uuid
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Awaitable, Callable, Iterable, Optional

from .db_utils import connect as db_connect, retry_locked
from .db_v085_migration import migrate

log = logging.getLogger("rdax.mcp_gateway")

TOKEN_PREFIX = "ezt_"
TOKEN_HEADER = b"x-user-token"
MCP_PATH = "/mcp"
SERVER_NAME = "ezitem-ax"
# commit_external_work 의 stage → 산출물 종류 (Blackboard artifact_type)
STAGE_TYPES = {"research": "research", "리서치": "research", "business": "business", "사업": "business",
               "prd": "prd", "기획": "prd", "hw": "hw", "회로": "hw", "fw": "fw", "펌웨어": "fw", "me": "me", "기구": "me",
               "wbs": "wbs", "일정": "wbs"}


def now_iso() -> str:
    return datetime.now(timezone.utc).isoformat()


def hash_token(token: str) -> str:
    return hashlib.sha256(token.strip().encode("utf-8")).hexdigest()


# ================================================================ 토큰 저장소
class MCPTokenStore:
    """user_mcp_tokens 표. 팀원 1명이 여러 개(클라이언트별) 발급할 수 있다."""

    def __init__(self, db_path: Path):
        self.db_path = Path(db_path)
        migrate(self.db_path)
        self._lock = threading.RLock()
        self._conn = db_connect(self.db_path)
        self._touched: dict[str, float] = {}

    def close(self) -> None:
        self._conn.close()

    def _rows(self, sql: str, args: Iterable[Any] = ()) -> list[dict[str, Any]]:
        with self._lock:
            return [dict(r) for r in self._conn.execute(sql, tuple(args)).fetchall()]

    @retry_locked
    def _exec(self, sql: str, args: Iterable[Any] = ()) -> int:
        with self._lock, self._conn:
            return self._conn.execute(sql, tuple(args)).rowcount

    @staticmethod
    def _out(r: dict[str, Any]) -> dict[str, Any]:
        return {"token_id": r["token_id"], "user_email": r["user_email"], "label": r["label"],
                "token_hint": f"{r['token_prefix']}…", "created_at": r["created_at"],
                "last_used_at": r["last_used_at"] or "", "revoked": bool(r["revoked_at"])}

    def issue(self, email: str, label: str = "") -> dict[str, Any]:
        """새 토큰 발급. 반환값의 token 은 원문 (이 응답에서 한 번만 보여 준다)."""
        email = (email or "").strip().lower()
        if not email:
            raise ValueError("로그인한 사용자만 MCP 토큰을 발급할 수 있습니다.")
        token = TOKEN_PREFIX + secrets.token_urlsafe(32)
        tid = f"mt_{uuid.uuid4().hex[:10]}"
        self._exec("INSERT INTO user_mcp_tokens(token_id, user_email, token_hash, token_prefix, label, created_at) "
                   "VALUES (?, ?, ?, ?, ?, ?)", (tid, email, hash_token(token), token[:10], label.strip()[:40], now_iso()))
        return {**self._out(self._rows("SELECT * FROM user_mcp_tokens WHERE token_id = ?", (tid,))[0]), "token": token}

    def list_for(self, email: str, include_revoked: bool = False) -> list[dict[str, Any]]:
        sql = "SELECT * FROM user_mcp_tokens WHERE lower(user_email) = lower(?)"
        if not include_revoked:
            sql += " AND revoked_at = ''"
        return [self._out(r) for r in self._rows(sql + " ORDER BY created_at DESC", (email,))]

    def revoke(self, email: str, token_id: str) -> bool:
        return self._exec("UPDATE user_mcp_tokens SET revoked_at = ? WHERE token_id = ? AND lower(user_email) = lower(?) "
                          "AND revoked_at = ''", (now_iso(), token_id, email)) > 0

    def revoke_all(self, email: str) -> int:
        return self._exec("UPDATE user_mcp_tokens SET revoked_at = ? WHERE lower(user_email) = lower(?) AND revoked_at = ''",
                          (now_iso(), email))

    def verify(self, token: str) -> Optional[str]:
        """유효하면 토큰 주인 이메일. 마지막 사용 시각은 1분에 한 번만 갱신."""
        token = (token or "").strip()
        if not token.startswith(TOKEN_PREFIX):
            return None
        h = hash_token(token)
        rows = self._rows("SELECT token_id, user_email, token_hash FROM user_mcp_tokens WHERE token_hash = ? "
                          "AND revoked_at = ''", (h,))
        if not rows or not hmac.compare_digest(rows[0]["token_hash"], h):
            return None
        import time

        now = time.monotonic()
        if now - self._touched.get(rows[0]["token_id"], 0) > 60:
            self._touched[rows[0]["token_id"]] = now
            try:
                self._exec("UPDATE user_mcp_tokens SET last_used_at = ? WHERE token_id = ?", (now_iso(), rows[0]["token_id"]))
            except Exception:  # noqa: BLE001
                pass
        return rows[0]["user_email"]

    def usage_summary(self) -> dict[str, str]:
        """팀원 이메일 → 가장 최근 MCP 사용 시각 (팀원 활동 매트릭스 표시용)."""
        out: dict[str, str] = {}
        for r in self._rows("SELECT user_email, MAX(last_used_at) AS used, COUNT(*) AS n FROM user_mcp_tokens "
                            "WHERE revoked_at = '' GROUP BY user_email"):
            out[r["user_email"].lower()] = r["used"] or "issued"
        return out


# ================================================================ 요청자 (MCP 호출한 팀원)
_MCP_USER: contextvars.ContextVar[Optional[dict[str, Any]]] = contextvars.ContextVar("rdax_mcp_user", default=None)


def current_mcp_user() -> Optional[dict[str, Any]]:
    return _MCP_USER.get()


class UserTokenMiddleware:
    """순수 ASGI: /mcp 요청의 X-User-Token(또는 Bearer) 검증 → 팀원 컨텍스트 설정. 실패면 401."""

    def __init__(self, app: Any, store: MCPTokenStore, resolve_user: Callable[[str], dict[str, Any]]):
        self.app = app
        self.store = store
        self.resolve_user = resolve_user

    async def __call__(self, scope: dict, receive: Any, send: Any) -> None:
        if scope.get("type") != "http":
            await self.app(scope, receive, send)
            return
        headers = dict(scope.get("headers") or [])
        token = headers.get(TOKEN_HEADER, b"").decode("latin-1")
        auth = headers.get(b"authorization", b"").decode("latin-1")
        if not token and auth.lower().startswith("bearer "):
            token = auth[7:]
        email = self.store.verify(token) if token else None
        user = self.resolve_user(email) if email else None
        if not user or not user.get("active", True):
            detail = ("X-User-Token 헤더가 없거나 올바르지 않습니다. 대시보드 [내 모델 설정] 에서 토큰을 발급받으세요."
                      if not user else "비활성화된 계정입니다. 팀장에게 문의하세요.")
            body = json.dumps({"error": "unauthorized", "detail": detail}, ensure_ascii=False).encode("utf-8")
            await send({"type": "http.response.start", "status": 401,
                        "headers": [(b"content-type", b"application/json; charset=utf-8"),
                                    (b"content-length", str(len(body)).encode()),
                                    (b"www-authenticate", b'Bearer realm="ezitem-ax"')]})
            await send({"type": "http.response.body", "body": body})
            return
        tok = _MCP_USER.set(user)
        try:
            await self.app(scope, receive, send)
        finally:
            _MCP_USER.reset(tok)


# ================================================================ 공통 동작 (MCP 도구 + 대시보드 폴백이 같이 쓴다)
def summary_from_markdown(title: str, content_md: str) -> dict[str, Any]:
    bullets = [re.sub(r"^\s*([-*•]|\d+[.)])\s+", "", ln).strip()
               for ln in content_md.splitlines() if re.match(r"^\s*([-*•]|\d+[.)])\s+\S", ln)]
    if not bullets:
        bullets = [ln.strip() for ln in content_md.splitlines() if ln.strip() and not ln.lstrip().startswith("#")]
    return {"headline": title[:120], "key_findings": [b[:200] for b in bullets[:5]] or [title[:120]],
            "key_metrics": {}, "open_risks": []}


def commit_external(engine: Any, *, project_id: str, stage: str, title: str, content_md: str,
                    author_email: str, author_name: str = "", client: str = "") -> dict[str, Any]:
    """팀원이 외부(개인 구독 AI)에서 만든 결과를 Blackboard 산출물로 등록한다."""
    from .schemas import Actor, Artifact, SummaryCard

    title = (title or "").strip() or "외부 작업 결과"
    content_md = (content_md or "").strip()
    if not content_md:
        raise ValueError("content_md(본문)가 비어 있습니다.")
    if len(content_md) > 200_000:
        raise ValueError("본문이 너무 깁니다 (20만 자 이하).")
    atype = STAGE_TYPES.get((stage or "").strip().lower(), "detail")
    version = engine.bb.next_version(project_id, atype)
    aid = engine.bb.new_artifact_id(project_id, atype, version)
    path = engine.bb.artifacts_dir(project_id) / f"{aid}.md"
    who = author_name or author_email
    src = f"external:{client or 'mcp'}"
    header = (f"# {title}\n\n> 외부 작업 결과 · 작성 {who} · 도구 {client or '개인 AI'} · 단계 {stage or '-'} · "
              f"{datetime.now().astimezone().strftime('%Y-%m-%d %H:%M')}\n\n")
    art = Artifact(artifact_id=aid, project_id=project_id, artifact_type=atype, version=version,  # type: ignore[arg-type]
                   author=Actor(id=f"user_{author_email}", name=who, role="planner"), author_model=src,
                   status="verified", summary=SummaryCard(**summary_from_markdown(title, content_md)),
                   content_path=str(path))
    engine.bb.save_artifact(art, header + content_md)
    try:
        engine.ops.log_activity(slack_user_id=(engine.ops.get_user(author_email) or {}).get("slack_user_id", ""),
                                action_type="file_upload", summary=f"외부 작업 커밋: {title}"[:200],
                                project_id=project_id, channel_name="MCP" if client else "대시보드", user_name=who)
    except Exception:  # noqa: BLE001
        log.debug("활동 기록 실패", exc_info=True)
    engine.events.broadcast({"type": "project", "project_id": project_id, "message": f"외부 작업 커밋: {title}"})
    return {"artifact_id": aid, "artifact_type": atype, "version": version, "title": title, "status": "verified"}


def build_context_pack(engine: Any, project_id: str, *, include_lead_only: bool = False,
                       max_chars: int = 24000) -> str:
    """[내 AI용 컨텍스트 복사]: 개인 AI(웹 ChatGPT 등)에 붙여 넣을 과제 요약 묶음 (마크다운)."""
    from .intake_brief import brief_markdown
    from .tracks import get_track

    project = engine.bb.get_project(project_id)
    meta = engine.ax.project_meta(project_id)
    t = get_track(meta["track_type"])
    lead_only = set() if include_lead_only else {
        aid for aid, m in engine.ops.artifact_meta(project_id).items() if m.get("visibility") == "lead_only"}
    stage = {"IDEA": "아이디어방", "ACTIVE": "정식 과제", "ARCHIVED": "보관"}.get(meta["lifecycle_stage"], "")
    c = project.charter
    parts = [f"# 이지템 선행연구팀 과제 컨텍스트: {project.project_name}",
             f"- 과제 코드: {meta['project_code'] or '-'} · 단계: {stage} · 트랙: {t.name}",
             f"- 핵심 가설: {c.core_hypothesis or '-'}",
             f"- 예산: {c.proto_budget_krw or '-'} 원 · 목표 시연: {c.target_demo_weeks or '-'} 주 · 규제 경계: {c.regulatory_boundary or '-'}"]
    if c.success_kpis:
        parts.append("- KPI: " + ", ".join(f"{k}={v}" for k, v in c.success_kpis.items()))
    if meta["brief"]:
        parts += ["", "## 프로젝트 개요서", brief_markdown(meta["brief"])]
    arts = [a for a in engine.bb.list_artifacts(project_id) if a.artifact_id not in lead_only]
    latest: dict[str, Any] = {}
    for a in arts:
        latest[a.artifact_type] = a
    if latest:
        parts += ["", "## 지금까지의 산출물 요약"]
        for a in latest.values():
            s = a.summary
            parts.append(f"### [{a.artifact_type} v{a.version}] {s.headline}")
            parts += [f"- {f}" for f in s.key_findings]
            if s.open_risks:
                parts.append("- 리스크: " + "; ".join(s.open_risks))
    try:
        ev = engine.ax.list_evidences(project_id=project_id, grade="A,B", limit=15)
    except Exception:  # noqa: BLE001
        ev = []
    if ev:
        parts += ["", "## 검증된 근거 (A/B 등급)"]
        parts += [f"- [{e['evidence_grade']}] {e['claim_summary']} ({e['source_ref']})" for e in ev]
    parts += ["", "## 요청", "위 맥락을 바탕으로 작업한 뒤, 결과를 마크다운으로 정리해 주세요. "
              "근거는 출처(논문·특허·데이터시트·URL)를 함께 적어 주세요. 결과는 대시보드 [외부 작업 결과 붙여넣기 & 커밋] 으로 올립니다."]
    text = "\n".join(parts)
    return text if len(text) <= max_chars else text[:max_chars] + "\n\n…(길어서 잘림)"


def mcp_snippets(url: str, token: str = "<여기에_토큰>") -> list[dict[str, str]]:
    """클라이언트별 복붙용 설정 스니펫."""
    hdr = {"X-User-Token": token}
    return [
        {"client": "claude_code", "label": "Claude Code (Claude Pro/Max)", "format": "shell",
         "where": "터미널에서 한 번 실행",
         "snippet": f'claude mcp add --transport http {SERVER_NAME} {url} --header "X-User-Token: {token}"'},
        {"client": "claude_desktop", "label": "Claude Desktop (Claude Pro)", "format": "json",
         "where": "설정 → 개발자 → 구성 편집 (claude_desktop_config.json). Node.js 필요",
         "snippet": json.dumps({"mcpServers": {SERVER_NAME: {
             "command": "npx", "args": ["-y", "mcp-remote", url, "--header", f"X-User-Token:{token}"]}}},
             ensure_ascii=False, indent=2)},
        {"client": "gemini_cli", "label": "Gemini CLI (Google AI Pro)", "format": "json",
         "where": "~/.gemini/settings.json",
         "snippet": json.dumps({"mcpServers": {SERVER_NAME: {"httpUrl": url, "headers": hdr, "timeout": 60000}}},
                               ensure_ascii=False, indent=2)},
        {"client": "antigravity", "label": "Antigravity (Google AI Pro)", "format": "json",
         "where": "Agent 패널 … → MCP Servers → Manage → View raw config (mcp_config.json)",
         "snippet": json.dumps({"mcpServers": {SERVER_NAME: {"serverUrl": url, "headers": hdr}}},
                               ensure_ascii=False, indent=2)},
        {"client": "codex", "label": "Codex CLI (ChatGPT Plus)", "format": "toml",
         "where": "~/.codex/config.toml",
         "snippet": f'[mcp_servers.{SERVER_NAME.replace("-", "_")}]\nurl = "{url}"\n'
                    f'http_headers = {{ "X-User-Token" = "{token}" }}'},
    ]


# ================================================================ FastMCP 서버
def build_member_mcp(engine: Any, *, can_see_project: Callable[[dict[str, Any], str], bool],
                     notify: Optional[Callable[[str, str], Awaitable[None]]] = None) -> Any:
    """팀원용 FastMCP 서버. can_see_project(user, project_id) 로 과제 가시성을 판단한다."""
    from fastmcp import FastMCP

    mcp = FastMCP(SERVER_NAME, instructions=(
        "이지템 선행연구팀 AX Core. 과제 목록·개요서·산출물·지식창고를 읽고, 개인 AI 로 작업한 결과를 "
        "commit_external_work 로 커밋하면 팀 대시보드와 Slack 에 반영된다."))

    def me() -> dict[str, Any]:
        user = current_mcp_user()
        if not user:
            raise PermissionError("인증되지 않은 요청입니다.")
        return user

    def need(user: dict[str, Any], perm: str) -> None:
        if not user.get("permissions", {}).get(perm):
            raise PermissionError(f"권한이 없습니다: {perm} (팀장에게 문의)")

    def visible(user: dict[str, Any], project_id: str) -> None:
        if not engine.bb.project_exists(project_id):
            raise ValueError(f"과제를 찾을 수 없습니다: {project_id}")
        if not can_see_project(user, project_id):
            raise PermissionError("이 과제를 볼 권한이 없습니다.")

    @mcp.tool
    def rd_list_projects(include_ideas: bool = True) -> dict:
        """[rd_blackboard] 내가 볼 수 있는 과제 목록 (정식 과제 + 아이디어방). project_id 를 다른 도구에 넘긴다."""
        user = me()
        metas = engine.ax.all_project_meta()
        names = engine.ax.names("channel")
        items = []
        for r in engine.bb.list_project_rows(False):
            pid = r["project_id"]
            m = metas.get(pid, {})
            if not can_see_project(user, pid):
                continue
            if m.get("lifecycle_stage") == "IDEA" and not include_ideas:
                continue
            items.append({"project_id": pid, "name": m.get("brief_title") or r.get("project_name") or names.get(pid, pid),
                          "code": m.get("project_code", ""), "stage": m.get("lifecycle_stage", "ACTIVE"),
                          "track": m.get("track_type", ""), "channel": names.get(pid, "")})
        return {"ok": True, "count": len(items), "items": items}

    @mcp.tool
    def rd_get_project(project_id: str) -> dict:
        """[rd_blackboard] 과제 헌장 · 개요서 · 최신 산출물 요약을 한 번에 (마크다운 context 포함)."""
        user = me()
        visible(user, project_id)
        return {"ok": True, "project_id": project_id,
                "context_markdown": build_context_pack(engine, project_id,
                                                       include_lead_only=bool(user["permissions"].get("view_lead_only_artifacts")))}

    @mcp.tool
    def rd_context_pack(project_id: str) -> dict:
        """[rd_blackboard] 개인 AI 에 줄 과제 컨텍스트 묶음 (대시보드 [내 AI용 컨텍스트 복사] 와 같음)."""
        return rd_get_project(project_id)

    @mcp.tool
    async def rd_rag_search(query: str, project_id: str = "", top_k: int = 5) -> dict:
        """[rd_rag] 사내·과제·도메인 지식창고 검색. project_id 를 주면 그 과제 문서까지 포함."""
        user = me()
        if project_id:
            visible(user, project_id)
        if engine.mcp is None:
            return {"ok": False, "error_code": "MCP_DISABLED", "items": [], "message": "지식창고가 꺼져 있습니다."}
        res = await engine.mcp.call("rag", "search_knowledge", {"query": query, "project_id": project_id or "GLOBAL",
                                                                "top_k": max(1, min(int(top_k), 20))})
        return res if isinstance(res, dict) else {"ok": True, "result": res}

    @mcp.tool
    def rd_list_artifacts(project_id: str) -> dict:
        """[rd_artifact] 과제 산출물 목록 (최신순, 요약 포함)."""
        user = me()
        visible(user, project_id)
        need(user, "view_artifacts")
        hidden = set() if user["permissions"].get("view_lead_only_artifacts") else {
            aid for aid, m in engine.ops.artifact_meta(project_id).items() if m.get("visibility") == "lead_only"}
        items = [{"artifact_id": a.artifact_id, "type": a.artifact_type, "version": a.version, "status": a.status,
                  "headline": a.summary.headline, "author": a.author.name, "created_at": a.created_at.isoformat()}
                 for a in reversed(engine.bb.list_artifacts(project_id)) if a.artifact_id not in hidden]
        return {"ok": True, "count": len(items), "items": items}

    @mcp.tool
    def rd_read_artifact(artifact_id: str, max_chars: int = 20000) -> dict:
        """[rd_artifact] 산출물 본문(마크다운) 읽기."""
        user = me()
        need(user, "view_artifacts")
        art = engine.bb.get_artifact(artifact_id)
        if art is None:
            return {"ok": False, "error_code": "NOT_FOUND", "message": "산출물을 찾을 수 없습니다."}
        visible(user, art.project_id)
        meta = engine.ops.artifact_meta(art.project_id).get(artifact_id, {})
        if meta.get("visibility") == "lead_only" and not user["permissions"].get("view_lead_only_artifacts"):
            raise PermissionError("팀장 전용 산출물입니다.")
        text = engine.bb.read_content(art)
        return {"ok": True, "artifact_id": artifact_id, "headline": art.summary.headline,
                "content_markdown": text[: max(1000, min(int(max_chars), 200000))], "truncated": len(text) > max_chars}

    @mcp.tool
    async def commit_external_work(project_id: str, stage: str, title: str, content_md: str,
                                   post_to_slack: bool = True, client: str = "") -> dict:
        """개인 구독 AI 로 작성한 리서치·설계 결과를 이지템 AX Core 에 커밋한다.
        stage: research | business | prd | hw | fw | me | wbs (그 외는 detail). content_md: 마크다운 본문.
        커밋하면 Blackboard 산출물 + 대시보드 + (post_to_slack=true 면) Slack 과제 채널에 반영된다."""
        user = me()
        visible(user, project_id)
        need(user, "commit_external_work")
        res = commit_external(engine, project_id=project_id, stage=stage, title=title, content_md=content_md,
                              author_email=user["email"], author_name=user.get("display_name", ""),
                              client=client or "mcp")
        res["slack"] = False
        if post_to_slack and notify is not None:
            try:
                await notify(project_id, f"📥 *외부 작업 커밋* · {user.get('display_name') or user['email']} "
                                         f"({client or '개인 AI'})\n*{res['title']}* · {res['artifact_type']} v{res['version']}")
                res["slack"] = True
            except Exception:  # noqa: BLE001
                log.warning("외부 작업 Slack 알림 실패", exc_info=True)
        return {"ok": True, **res}

    return mcp


class MCPDispatch:
    """순수 ASGI: /mcp 경로는 FastAPI 라우팅·Cloudflare Access 검사를 거치지 않고 바로 팀원 MCP 로 보낸다
    (인증은 X-User-Token). 나머지는 원래 앱으로."""

    def __init__(self, app: Any, mcp_app: Any, prefix: str = MCP_PATH):
        self.app = app
        self.mcp_app = mcp_app
        self.prefix = prefix

    async def __call__(self, scope: dict, receive: Any, send: Any) -> None:
        path = scope.get("path", "") if scope.get("type") == "http" else ""
        if path == self.prefix or path.startswith(self.prefix + "/"):
            if path == self.prefix + "/":
                scope = {**scope, "path": self.prefix, "raw_path": self.prefix.encode()}
            await self.mcp_app(scope, receive, send)
            return
        await self.app(scope, receive, send)


def build_mcp_asgi(mcp: Any, public_hosts: list[str], path: str = MCP_PATH) -> Any:
    """FastMCP → Streamable HTTP ASGI (경로 /mcp). 버전마다 다른 인자는 있는 것만 넘긴다."""
    import inspect

    params = inspect.signature(mcp.http_app).parameters
    kwargs: dict[str, Any] = {"path": path}
    if "stateless_http" in params:
        kwargs["stateless_http"] = True
    if "json_response" in params:
        kwargs["json_response"] = True
    if public_hosts and "allowed_hosts" in params:
        kwargs["allowed_hosts"] = ["127.0.0.1", "127.0.0.1:*", "localhost", "localhost:*", "testserver", *public_hosts]
    try:
        return mcp.http_app(**kwargs)
    except TypeError:
        return mcp.http_app(path=path)
