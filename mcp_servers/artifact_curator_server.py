"""세부 산출물 분류 & 부분 공유 MCP 서버 (명세서 v0.6 5.1, HTTP 포트 8006).

- classify_and_register_artifact(...)   : 테스트 리포트·회로도·지그 설계 같은 세부 산출물을 분류해 artifacts 에 등록
- create_partial_share_package(...)     : 고른 산출물 1~2건만 뽑아 민감 정보(예산·사업성)를 뺀 공유용 HTML/MD 패키지와
                                          읽기 전용 링크 토큰(/share/<토큰>) 생성
- list_detail_artifacts(project_id)     : 등록된 세부 산출물 목록

SQLite(data/blackboard.db) 와 workspace/ 를 직접 쓴다. 공유 패키지: workspace/_shares/<토큰>/index.html
"""
from __future__ import annotations

import base64
import html
import mimetypes
import re
import secrets
import shutil
import sys
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any, Optional

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from core.versions import CURRENT  # noqa: E402
from core.blackboard import Blackboard, safe_name  # noqa: E402
from core.change_log import derived  # noqa: E402
from core.mcp_response import guarded_sync  # noqa: E402
from core.config import PROJECT_ROOT, Settings, load_settings  # noqa: E402
from core.ops_store import VISIBILITIES, OpsStore, library_group  # noqa: E402
from core.schemas import Actor, Artifact, SummaryCard  # noqa: E402

CURATOR = Actor(id="agent_artifact_curator", name="Artifact Curator", role="ai_agent", is_human=False)

_SUB_RULES: list[tuple[str, re.Pattern[str]]] = [
    ("meeting_note", re.compile(r"meeting|minutes|회의|미팅", re.I)),
    ("thermal_test", re.compile(r"thermal|열화상|온도|temp", re.I)),
    ("rf_waveform", re.compile(r"waveform|파형|오실로|scope|\brf\b|rf[_ -]", re.I)),
    ("battery_test", re.compile(r"battery|배터리|방전|discharge|충전", re.I)),
    ("bom_draft", re.compile(r"\bbom\b|bom[_ -]|부품표", re.I)),
    ("jig_design", re.compile(r"jig|지그|fixture", re.I)),
    ("schematic", re.compile(r"schematic|회로도|circuit|pcb", re.I)),
    ("firmware_note", re.compile(r"firmware|펌웨어|\bfw\b|\.hex$|\.c$", re.I)),
    ("mechanical_design", re.compile(r"enclosure|기구|cad|\.step$|\.stp$", re.I)),
    ("test_report", re.compile(r"test|report|시험|측정|검증", re.I)),
]

# 공유 패키지에서 뺄 민감 정보 (예산 · 원가 · 사업성 · 매출 · 단가 · 금액)
SENSITIVE = re.compile(
    r"(예산|원가|사업성|매출|수익|이익|마진|단가|견적|투자|비용|가격|금액|ROI|NPV|BEP|손익|"
    r"budget|cost|price|pricing|revenue|profit|margin|invest|\bKRW\b|₩|\$\s?\d|"
    r"\d[\d,.]*\s*(원|만\s*원|억|천만|백만)(?![가-힣]))", re.I)
_HEADING = re.compile(r"^(#{1,6})\s+(.*)$")


def infer_sub_category(*texts: str) -> str:
    joined = " ".join(t for t in texts if t)
    for sub, pat in _SUB_RULES:
        if pat.search(joined):
            return sub
    return "misc"


def strip_sensitive(markdown: str) -> tuple[str, int]:
    """민감 정보가 든 줄과, 제목이 민감한 절(섹션) 전체를 뺀다. (정리된 본문, 뺀 줄 수)"""
    out: list[str] = []
    removed = 0
    skip_level = 0
    for line in (markdown or "").splitlines():
        h = _HEADING.match(line)
        if h:
            level = len(h.group(1))
            if skip_level and level > skip_level:
                removed += 1
                continue
            skip_level = 0
            if SENSITIVE.search(h.group(2)):
                skip_level = level
                removed += 1
                continue
        elif skip_level:
            if line.strip():
                removed += 1
            continue
        if SENSITIVE.search(line):
            removed += 1
            continue
        out.append(line)
    text = re.sub(r"\n{3,}", "\n\n", "\n".join(out)).strip()
    return text, removed


# ---------------------------------------------------------------- 아주 작은 Markdown → HTML (모든 텍스트 escape)
_IMG = re.compile(r"!\[([^\]]*)\]\(([^)\s]+)\)")
_BOLD = re.compile(r"\*\*(.+?)\*\*")
_CODE = re.compile(r"`([^`]+)`")


def _fmt(escaped: str) -> str:
    return _CODE.sub(r"<code>\1</code>", _BOLD.sub(r"<strong>\1</strong>", escaped))


def _inline(text: str, images: dict[str, str]) -> str:
    out: list[str] = []
    pos = 0
    for m in _IMG.finditer(text):
        out.append(_fmt(html.escape(text[pos:m.start()])))
        src = images.get(m.group(2))
        out.append(f'<img alt="{html.escape(m.group(1))}" src="{src}">' if src
                   else f"<em>[그림: {html.escape(m.group(1) or m.group(2))}]</em>")
        pos = m.end()
    out.append(_fmt(html.escape(text[pos:])))
    return "".join(out)


def markdown_to_html(md: str, images: Optional[dict[str, str]] = None) -> str:
    images = images or {}
    lines = (md or "").splitlines()
    out: list[str] = []
    i = 0
    while i < len(lines):
        line = lines[i]
        h = _HEADING.match(line)
        if h:
            lvl = min(len(h.group(1)) + 1, 6)
            out.append(f"<h{lvl}>{_inline(h.group(2), images)}</h{lvl}>")
            i += 1
        elif line.strip().startswith("|"):
            rows = []
            while i < len(lines) and lines[i].strip().startswith("|"):
                cells = [c.strip() for c in lines[i].strip().strip("|").split("|")]
                if not all(re.fullmatch(r":?-{2,}:?", c) for c in cells if c):
                    rows.append(cells)
                i += 1
            if rows:
                head = "".join(f"<th>{_inline(c, images)}</th>" for c in rows[0])
                body = "".join("<tr>" + "".join(f"<td>{_inline(c, images)}</td>" for c in r) + "</tr>" for r in rows[1:])
                out.append(f"<table><thead><tr>{head}</tr></thead><tbody>{body}</tbody></table>")
        elif re.match(r"^\s*[-*•]\s+", line):
            items = []
            while i < len(lines) and re.match(r"^\s*[-*•]\s+", lines[i]):
                items.append(f"<li>{_inline(re.sub(r'^\s*[-*•]\s+', '', lines[i]), images)}</li>")
                i += 1
            out.append(f"<ul>{''.join(items)}</ul>")
        elif not line.strip():
            i += 1
        else:
            para = []
            while i < len(lines) and lines[i].strip() and not _HEADING.match(lines[i]) \
                    and not lines[i].strip().startswith("|") and not re.match(r"^\s*[-*•]\s+", lines[i]):
                para.append(_inline(lines[i], images))
                i += 1
            out.append(f"<p>{'<br>'.join(para)}</p>")
    return "\n".join(out)


SHARE_CSS = """body{font-family:'Malgun Gothic','Apple SD Gothic Neo',sans-serif;max-width:900px;margin:32px auto;padding:0 20px;
color:#1e293b;line-height:1.6}h1{font-size:24px;border-bottom:2px solid #0ea5e9;padding-bottom:8px}
h2{font-size:20px;margin-top:36px;color:#0369a1}h3{font-size:17px}table{border-collapse:collapse;margin:12px 0;width:100%}
th,td{border:1px solid #cbd5e1;padding:6px 10px;font-size:14px;text-align:left}th{background:#f1f5f9}
img{max-width:100%;border:1px solid #e2e8f0;border-radius:6px;margin:8px 0}.meta{color:#64748b;font-size:13px}
.box{background:#f8fafc;border:1px solid #e2e8f0;border-radius:8px;padding:12px 16px;margin:12px 0}
.notice{background:#fff7ed;border:1px solid #fdba74;color:#9a3412;border-radius:8px;padding:8px 12px;font-size:13px}
code{background:#f1f5f9;padding:1px 4px;border-radius:4px}"""


class ArtifactCuratorService:
    def __init__(self, settings: Settings, bb: Optional[Blackboard] = None, ops: Optional[OpsStore] = None):
        self.settings = settings
        settings.ensure_dirs()
        self.bb = bb or Blackboard(settings.db_path, settings.workspace_dir)
        self.ops = ops or OpsStore(settings.db_path)

    # -------------------------------------------------------------- 등록
    def _resolve(self, file_path: str) -> Path:
        path = Path(file_path)
        if not path.is_absolute():
            cand = self.settings.workspace_dir / path
            path = cand if cand.exists() else (PROJECT_ROOT / path)
        path = path.resolve()
        if not path.is_file():
            raise FileNotFoundError(f"파일이 없습니다: {file_path}")
        return path

    def classify_and_register_artifact(self, project_id: str, file_path: str, title: str = "",
                                       sub_category: str = "", visibility: str = "team", *, summary: str = "",
                                       key_findings: Optional[list[str]] = None,
                                       key_metrics: Optional[dict[str, Any]] = None,
                                       open_risks: Optional[list[str]] = None,
                                       author: Optional[Actor] = None) -> dict[str, Any]:
        if not project_id:
            raise ValueError("project_id 가 필요합니다.")
        if visibility not in VISIBILITIES:
            raise ValueError(f"visibility 는 {VISIBILITIES} 중 하나입니다.")
        src = self._resolve(file_path)
        ws = self.settings.workspace_dir.resolve()
        try:
            src.relative_to(ws)
            dest = src
        except ValueError:  # workspace 밖 파일은 과제 폴더로 복사 (대시보드에서 열 수 있도록)
            dest_dir = self.bb.artifacts_dir(project_id) / "detail"
            dest_dir.mkdir(parents=True, exist_ok=True)
            dest = dest_dir / safe_name(src.name)
            if dest.exists() and dest.resolve() != src:
                dest = dest_dir / f"{dest.stem}_{datetime.now().strftime('%H%M%S')}{dest.suffix}"
            shutil.copy2(src, dest)
        title = (title or src.stem).strip()
        sub = (sub_category or infer_sub_category(title, src.name)).strip().lower()
        self.bb.get_project(project_id)  # 과제가 없으면 만든다
        version = self.bb.next_version(project_id, "detail")
        artifact = Artifact(
            release=CURRENT,
            artifact_id=f"art_{safe_name(project_id)}_detail_v{version}", project_id=project_id,
            artifact_type="detail", version=version, author=author or CURATOR, author_model="python:artifact_curator",
            status="verified",
            summary=SummaryCard(headline=title[:200], key_findings=(key_findings or ([summary] if summary else []))[:5],
                                key_metrics=key_metrics or {}, open_risks=open_risks or []),
            content_path=str(dest),
        )
        self.bb.save_artifact(artifact)
        self.ops.set_artifact_meta(artifact.artifact_id, sub_category=sub, visibility=visibility)
        return {"artifact_id": artifact.artifact_id, "project_id": project_id, "title": title, "sub_category": sub,
                "group": library_group(sub), "visibility": visibility, "file": dest.name, "path": str(dest)}

    def list_detail_artifacts(self, project_id: str) -> list[dict[str, Any]]:
        meta = self.ops.artifact_meta(project_id)
        out = []
        for a in self.bb.list_artifacts(project_id):
            if a.artifact_type != "detail":
                continue
            m = meta.get(a.artifact_id, {})
            out.append({"artifact_id": a.artifact_id, "title": a.summary.headline, "sub_category": m.get("sub_category"),
                        "visibility": m.get("visibility"), "file": Path(a.content_path).name,
                        "created_at": a.created_at.isoformat()})
        return out

    # -------------------------------------------------------------- 부분 공유
    def _artifact_markdown(self, art: Artifact, include_summary: bool) -> tuple[str, dict[str, Path]]:
        """산출물 → 공유용 Markdown + 포함할 이미지 파일들."""
        path = Path(art.content_path)
        parts: list[str] = [f"## {art.summary.headline}"]
        meta = self.ops.artifact_meta(art.project_id).get(art.artifact_id, {})
        parts.append(f"<!--meta-->분류: {meta.get('sub_category', '')} · 작성: {art.author.name} · "
                     f"{art.created_at.astimezone().strftime('%Y-%m-%d %H:%M')}")
        if include_summary and art.summary.key_findings:
            parts.append("### 요약")
            parts += [f"- {f}" for f in art.summary.key_findings]
        if include_summary and art.summary.key_metrics:
            parts.append("### 핵심 수치")
            parts.append("| 항목 | 값 |")
            parts.append("|---|---|")
            parts += [f"| {k} | {v} |" for k, v in art.summary.key_metrics.items()]
        images: dict[str, Path] = {}
        suffix = path.suffix.lower()
        if suffix in (".png", ".jpg", ".jpeg", ".gif"):
            images[path.name] = path
            parts.append(f"![{art.summary.headline}]({path.name})")
        elif suffix in (".md", ".txt", ""):
            body = self.bb.read_content(art)
            body = re.sub(r"^#\s+.*\n", "", body, count=1)  # 첫 제목은 위에서 이미 출력
            for m in _IMG.finditer(body):
                ref = m.group(2)
                cand = (path.parent / ref).resolve()
                if cand.is_file() and cand.suffix.lower() in (".png", ".jpg", ".jpeg", ".gif"):
                    images[ref] = cand
            parts.append(re.sub(r"^(#{1,5})\s", r"#\1 ", body, flags=re.M))  # 한 단계씩 내림
        else:
            parts.append(f"(첨부 파일 `{path.name}` 은 공유 패키지에 포함되지 않습니다. 원본은 팀 지휘통제실에서 확인)")
        return "\n\n".join(parts), images

    def create_partial_share_package(self, artifact_ids: list[str], share_title: str, include_summary: bool = True,
                                     expire_days: int = 7, created_by: str = "") -> dict[str, Any]:
        ids = [a for a in dict.fromkeys(artifact_ids or []) if a]
        if not ids:
            raise ValueError("공유할 산출물을 1건 이상 고르세요.")
        if len(ids) > 5:
            raise ValueError("부분 공유는 한 번에 5건까지만 묶을 수 있습니다.")
        arts = []
        for aid in ids:
            art = self.bb.get_artifact(aid)
            if art is None:
                raise ValueError(f"산출물을 찾을 수 없습니다: {aid}")
            arts.append(art)
        expire_days = max(1, min(int(expire_days or 7), 90))
        token = secrets.token_urlsafe(18)
        share_dir = self.settings.workspace_dir / "_shares" / token
        share_dir.mkdir(parents=True, exist_ok=True)
        title = (share_title or "부분 공유 패키지").strip()[:120]
        md_parts = [f"# {title}"]
        images: dict[str, Path] = {}
        for art in arts:
            md, imgs = self._artifact_markdown(art, include_summary)
            md_parts.append(md)
            images.update(imgs)
        raw = "\n\n".join(md_parts)
        clean, removed = strip_sensitive(raw)
        expires = datetime.now(timezone.utc) + timedelta(days=expire_days)
        # 이미지를 data URI 로 넣어 HTML 하나만으로 열리게
        data_uris: dict[str, str] = {}
        for ref, p in images.items():
            mime = mimetypes.guess_type(p.name)[0] or "image/png"
            data_uris[ref] = f"data:{mime};base64,{base64.b64encode(p.read_bytes()).decode('ascii')}"
            shutil.copy2(p, share_dir / safe_name(p.name))
        body_md = re.sub(r"^#\s+.*\n?", "", clean, count=1)
        body_html = markdown_to_html(body_md, data_uris).replace("&lt;!--meta--&gt;", "")
        body_html = re.sub(r"<p>(분류: [^<]*)</p>", r'<p class="meta">\1</p>', body_html)
        notice = ("이 문서는 공유용으로 재무·사업 관련 민감 정보를 자동으로 뺀 요약본입니다"
                  + (f" ({removed}줄 제외)" if removed else "") + ".")
        doc = (f"<!DOCTYPE html><html lang='ko'><head><meta charset='utf-8'>"
               f"<meta name='viewport' content='width=device-width,initial-scale=1'>"
               f"<meta name='robots' content='noindex'><title>{html.escape(title)}</title><style>{SHARE_CSS}</style></head>"
               f"<body><h1>{html.escape(title)}</h1><p class='meta'>뷰티디바이스 선행연구팀 · 읽기 전용 · "
               f"{expires.astimezone().strftime('%Y-%m-%d')} 까지 열람 가능</p><p class='notice'>{html.escape(notice)}</p>"
               f"{body_html}</body></html>")
        html_path = share_dir / "index.html"
        md_path = share_dir / "share.md"
        html_path.write_text(doc, encoding="utf-8")
        md_path.write_text(clean.replace("<!--meta-->", ""), encoding="utf-8")
        for art in arts:  # 공유된 산출물은 표시만 바꾼다 (팀장 전용이던 것은 그대로 유지)
            cur = self.ops.artifact_meta(art.project_id).get(art.artifact_id, {})
            if cur.get("visibility") == "team":
                with derived("공유 링크를 만듦"):
                    self.ops.set_artifact_meta(art.artifact_id, visibility="shared_link")
        row = self.ops.create_share({"token": token, "title": title, "artifact_ids": ids,
                                     "project_id": arts[0].project_id, "html_path": str(html_path),
                                     "md_path": str(md_path), "created_by": created_by, "removed_lines": removed,
                                     "expires_at": expires.isoformat()})
        base = (self.settings.public_url or "").rstrip("/")
        return {"token": token, "url": f"/share/{token}", "public_url": f"{base}/share/{token}" if base else "",
                "title": title, "expires_at": row["expires_at"],
                "artifact_ids": ids, "removed_sensitive_lines": removed, "html_path": str(html_path),
                "md_path": str(md_path)}


_service: Optional[ArtifactCuratorService] = None


def get_service() -> ArtifactCuratorService:
    global _service
    if _service is None:
        _service = ArtifactCuratorService(load_settings())
    return _service


def set_service(service: Optional[ArtifactCuratorService]) -> None:
    global _service
    _service = service


def build_inprocess_service(settings: Settings, llm: Any = None) -> ArtifactCuratorService:
    return ArtifactCuratorService(settings)


def build_server() -> Any:
    from fastmcp import FastMCP

    mcp = FastMCP("rd-ax-artifact-curator")

    @mcp.tool
    def classify_and_register_artifact(project_id: str, file_path: str, title: str = "", sub_category: str = "",
                                       visibility: str = "team") -> dict:
        """세부 산출물(테스트 리포트·회로도·지그 설계·회의록 등)을 분류해 과제 산출물로 등록한다.
        sub_category 예: thermal_test, rf_waveform, battery_test, bom_draft, jig_design, schematic, meeting_note
        (비우면 파일명/제목으로 자동 분류). visibility: team | lead_only | shared_link"""
        return get_service().classify_and_register_artifact(project_id, file_path, title, sub_category, visibility)

    @mcp.tool
    def create_partial_share_package(artifact_ids: list[str], share_title: str, include_summary: bool = True,
                                     expire_days: int = 7) -> dict:
        """선택한 산출물 1~2건만 뽑아 예산·사업성 같은 민감 정보를 뺀 공유용 HTML/Markdown 패키지와
        읽기 전용 링크(/share/<토큰>)를 만든다. expire_days 일 뒤 만료."""
        return get_service().create_partial_share_package(artifact_ids, share_title, include_summary, expire_days,
                                                          created_by="antigravity")

    @mcp.tool
    def list_detail_artifacts(project_id: str) -> dict:
        """과제에 등록된 세부 산출물 목록 (분류 · 공개 범위). v0.62 Envelope {"ok","count","items",...}."""
        return guarded_sync("ARTIFACT_STORE_UNAVAILABLE", {"project_id": project_id},
                            lambda: get_service().list_detail_artifacts(project_id))

    return mcp


mcp = build_server()


if __name__ == "__main__":
    from mcp_servers.http_runner import serve

    serve(mcp, default_port=8006)
