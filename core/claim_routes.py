"""Same-origin PDF evidence endpoints. Paths are never taken from HTTP input."""
import hashlib
import json
from pathlib import Path

from fastapi import HTTPException, Query, Request, Response
from fastapi.responses import JSONResponse

from .db_utils import is_test_env
from .fts_index import Viewer
from .pdf_anchors import enabled


def install_claim_routes(app, engine, vault, ensure_visible, ctx_of):
    fts = vault.fts
    private = {"Cache-Control": "private, no-store", "X-Content-Type-Options": "nosniff"}

    def source(request, doc_id, pid=None):
        ctx = ctx_of(request)
        viewer = Viewer.from_ctx(ctx)
        src = fts.pdf_source(doc_id, viewer, pid) if enabled() else None
        if not src or (src["is_test"] and not is_test_env()):
            return None
        if src["tier"] == "vault":
            path = vault.download_path(doc_id.removeprefix("vault:"), viewer)
            if not path or path.resolve() != Path(src["path"]):
                return None
        elif src["tier"] == "project":
            try:
                ensure_visible(request, src["project_id"])
            except HTTPException:
                return None
        elif src["tier"] not in ("company", "domain") or not ctx.can("view_rag_map"):
            return None
        return src

    def claims_of(request, project_id, artifact_id):
        """권한과 원문 판본이 맞는 근거만 온전히, 나머지는 문장과 쪽만. 산출물 열람 권한은 부르는 쪽이 확인한다."""
        with fts._lock:
            row = fts._conn.execute("SELECT data FROM pdf_claims WHERE project_id=? AND artifact_id=?",
                                    (project_id, artifact_id)).fetchone()
        result = []
        for claim in json.loads(row[0]) if row and enabled() else []:
            src = source(request, claim["source_doc"], project_id)
            if not src or src["content_sha256"] != claim.get("sha"):
                result.append({"text": claim["text"], "page": claim.get("page", claim["source_page"])})
            else:
                result.append(claim)
        return result

    @app.get("/api/projects/{project_id}/artifacts/{artifact_id}/claims")
    def artifact_claims(project_id: str, artifact_id: str, request: Request):
        ctx = ensure_visible(request, project_id)
        art = engine.bb.get_artifact(artifact_id)
        if not art or art.project_id != project_id:
            raise HTTPException(404, "산출물을 찾을 수 없습니다.")
        meta = engine.ops.artifact_meta(project_id).get(artifact_id, {})
        if not ctx.can("view_artifacts") or (meta.get("visibility") == "lead_only"
                                            and not ctx.can("view_lead_only_artifacts")):
            raise HTTPException(403, "산출물 열람 권한이 필요합니다.")
        return JSONResponse({"claims": claims_of(request, project_id, artifact_id)}, headers=private)

    @app.get("/api/projects/{project_id}/anchors")
    def anchors(project_id: str, request: Request, doc_id: str, page: int = Query(ge=1)):
        ensure_visible(request, project_id)
        src = source(request, doc_id, project_id)
        if not src:
            raise HTTPException(403, "원문을 열 수 없습니다.")
        return JSONResponse({"anchors": fts.pdf_page(src["source_id"], page)}, headers=private)

    @app.get("/api/docs/{doc_id}/pdf")
    def pdf(doc_id: str, request: Request, sha: str = ""):
        src = source(request, doc_id)
        if not src:
            raise HTTPException(403, "원문을 열 수 없습니다.")
        try:
            data = Path(src["path"]).read_bytes()
        except OSError as exc:
            raise HTTPException(404, "원문을 찾을 수 없습니다.") from exc
        digest = hashlib.sha256(data).hexdigest()
        if digest != src["content_sha256"] or (sha and digest != sha):
            raise HTTPException(409, "원문 버전이 달라졌습니다.")
        if not source(request, doc_id):
            raise HTTPException(403, "원문을 열 수 없습니다.")
        return Response(data, media_type="application/pdf", headers=private)

    return claims_of
