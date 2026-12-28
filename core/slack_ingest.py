"""Engine 2.7.0 · 대형/정식 과제(`ACTIVE` · `IDEA`) Slack 자료 공유 → 근거 DB(`research_evidences`) · RAG · 현황 자동 흡수 파이프라인.

팀원이 Slack 과제 채널이나 스레드에서 봇 멘션 없이 논문 PDF, 데이터시트, 실험 파형 이미지, PPT, 또는 기술 URL을 공유해도:
1. `inputs/` 보관 및 `uploaded_files(source='slack')` 기록
2. Qdrant 지식창고(RAG) 자동 색인 및 멀티모달 요약(`ProjectMemory`) 반영
3. 핵심 주장·정량 수치를 추출해 대시보드 「리서치 · 근거 DB」(`research_evidences`, `sub_agent='slack_shared'`)에 자동 등록
4. 실시간 WebSocket 브로드캐스트로 대시보드 현황 즉시 갱신
"""
from __future__ import annotations

import hashlib
import logging
import re
from pathlib import Path
from typing import Any, Optional
from urllib.parse import urlparse

from .change_log import INDEXED, derived

log = logging.getLogger("rdax.slack_ingest")

_URL_RE = re.compile(r"https?://[^\s<>\"'|]+", re.I)
_QUANT_RE = re.compile(
    r"(?:±\s*)?\d+(?:[.,]\d+)?\s*(?:~|-|–)?\s*\d*(?:[.,]\d+)?\s*"
    r"(?:MHz|kHz|GHz|Hz|mW|kW|W|mV|kV|V|uA|mA|A|°C|℃|K|mAh|Wh|mm|cm|um|μm|nm|kg|mg|g|dBm|dB|%|Ω|ohm|mH|uH|nH|uF|nF|pF|ms|us|μs|ns|초|분|시간|주|만원|억원|USD|\$)",
    re.I,
)
_IGNORE_HOSTS = ("slack.com", "files.slack.com", "app.slack.com", "slack-edge.com")

_PAPER_PAT = re.compile(r"(pubmed|ncbi\.nlm\.nih\.gov|arxiv\.org|doi\.org|nature\.com|sciencedirect|ieee\.org|springer|wiley|mdpi|논문|journal|paper)", re.I)
_PATENT_PAT = re.compile(r"(patents\.google|kipris|uspto|espacenet|patent|특허|\b(?:KR|US|EP|WO|JP)\s*\d{5,})", re.I)
_DATASHEET_PAT = re.compile(r"(datasheet|데이터시트|ti\.com|analog\.com|infineon|st\.com|epc-co\.com|nordicsemi|murata|digikey|mouser|\b(?:EPC|STM32|nRF|TPS|LTC|LMG)\d+)", re.I)


def extract_technical_urls(text: str) -> list[str]:
    """Slack 메시지에서 내부 Slack 링크를 제외한 외부 기술·문헌·특허 URL을 추출한다."""
    out: list[str] = []
    seen: set[str] = set()
    for raw in _URL_RE.findall(text or ""):
        url = raw.rstrip(".,;:)>]")
        try:
            host = (urlparse(url).hostname or "").lower()
        except ValueError:
            continue
        if not host or any(host == h or host.endswith("." + h) for h in _IGNORE_HOSTS):
            continue
        if url not in seen:
            seen.add(url)
            out.append(url)
    return out


def infer_evidence_source_type(name_or_url: str, context_text: str = "") -> tuple[str, str]:
    """(source_type, default_grade) 추론. source_type in ('paper','patent','datasheet','internal_rag','web')."""
    combined = f"{name_or_url} {context_text}"
    if _PAPER_PAT.search(combined):
        return "paper", "B"
    if _PATENT_PAT.search(combined):
        return "patent", "B"
    if _DATASHEET_PAT.search(combined):
        return "datasheet", "B"
    low = (name_or_url or "").lower()
    if low.endswith((".pdf", ".pptx", ".xlsx", ".csv", ".png", ".jpg", ".jpeg")):
        return "internal_rag", "B"
    return "web", "C"


def extract_quantitative_snippets(text: str, limit: int = 5) -> str:
    hits: list[str] = []
    for m in _QUANT_RE.finditer(text or ""):
        val = re.sub(r"\s+", " ", m.group(0)).strip()
        if val and val not in hits:
            hits.append(val)
        if len(hits) >= limit:
            break
    return ", ".join(hits)


_CORRECTION_CUE = re.compile(r"(정정|수정본|수정\s*결과|오기|잘못|대체|다시\s*측정한\s*값으로|correct(?:ed|ion)?)", re.I)
_SEPARATE_CUE = re.compile(r"(별도\s*측정|추가\s*측정|시료\s*\d|\d+\s*차\s*측정|반복\s*측정|another\s+sample|separate)", re.I)


def file_sha256(path: Path) -> str:
    h = hashlib.sha256()
    with Path(path).open("rb") as f:
        for chunk in iter(lambda: f.read(1 << 16), b""):
            h.update(chunk)
    return h.hexdigest()


def _join_value_units(cells: list[str]) -> list[str]:
    """값과 단위가 다른 칸에 있으면(42 | °C) 한 칸으로 합쳐 수치로 인식되게 한다."""
    out: list[str] = []
    i = 0
    while i < len(cells):
        cur = cells[i]
        nxt = cells[i + 1] if i + 1 < len(cells) else ""
        if cur and nxt and len(nxt) <= 6 and re.fullmatch(r"-?\d+(?:\.\d+)?", cur.strip()) \
                and extract_quantitative_snippets(f"{cur.strip()} {nxt.strip()}"):
            out.append(f"{cur.strip()} {nxt.strip()}")
            i += 2
            continue
        out.append(cur)
        i += 1
    return out


def xlsx_excerpt(path: Path, limit: int = 4000, max_sheets: int = 5, max_rows: int = 200,
                 max_cols: int = 20) -> tuple[str, str]:
    """엑셀에서 값을 읽고, 실제로 읽은 시트와 범위(예: 측정!A1:C12)를 함께 돌려준다."""
    from openpyxl import load_workbook
    from openpyxl.utils import get_column_letter

    wb = load_workbook(path, read_only=True, data_only=True)
    lines: list[str] = []
    ranges: list[str] = []
    try:
        for ws in wb.worksheets[:max_sheets]:
            last_row = last_col = 0
            sheet_lines = [f"[시트 {ws.title}]"]
            for r_idx, row in enumerate(ws.iter_rows(max_row=max_rows, values_only=True), 1):
                cells = ["" if v is None else str(v) for v in row[:max_cols]]
                if any(cells):
                    last_row = r_idx
                    last_col = max(last_col, max(i for i, c in enumerate(cells, 1) if c))
                    sheet_lines.append(" | ".join(_join_value_units(cells)))
            if last_row:
                ranges.append(f"{ws.title}!A1:{get_column_letter(last_col)}{last_row}")
                lines += sheet_lines
            if sum(len(x) for x in lines) > limit:
                break
    finally:
        wb.close()
    return "\n".join(lines)[:limit], ", ".join(ranges)


def classify_revision(message_text: str) -> str:
    """같은 이름의 새 파일이 이전 결과의 정정인지 별도 측정인지. 문장에 단서가 없으면 'pending'(사람이 선택)."""
    text = message_text or ""
    sep, cor = bool(_SEPARATE_CUE.search(text)), bool(_CORRECTION_CUE.search(text))
    if cor and not sep:
        return "correction"
    if sep and not cor:
        return "separate"
    return "pending"


class SlackIngestService:
    """Slack 채널/스레드에서 공유된 파일·이미지·URL을 과제 지식창고(RAG)와 근거 DB에 자동 흡수한다."""

    def __init__(self, engine: Any):
        self.engine = engine

    def _already_recorded(self, project_id: str, source_ref: str) -> bool:
        existing = self.engine.ax.list_evidences(project_id=project_id, limit=300, dedupe=False)
        return any((r.get("source_ref") or "").strip() == source_ref.strip() for r in existing)

    def _source_file_id(self, path: Path, file_ids: dict[str, str]) -> str:
        if path.name in file_ids:
            return file_ids[path.name] or ""
        ops = getattr(self.engine, "ops", None)
        try:
            return ops.upload_source_id(path.name) if ops is not None else ""
        except Exception:  # noqa: BLE001
            return ""

    async def ingest_files_and_urls(
        self,
        project_id: str,
        *,
        file_paths: Optional[list[Path]] = None,
        original_names: Optional[dict[str, str]] = None,
        message_text: str = "",
        speaker: str = "",
        file_ids: Optional[dict[str, str]] = None,
    ) -> dict[str, Any]:
        """공유된 파일 목록 및 메시지 내 URL을 RAG + ProjectMemory + `research_evidences`에 자동 반영한다."""
        if not project_id:
            return {"evidences_added": 0, "rag_indexed": 0}
        self.engine.bb.get_project(project_id)
        original_names = original_names or {}
        file_ids = file_ids or {}
        cleaned_msg = " ".join((message_text or "").splitlines()).strip()

        rag_count = 0
        new_evidences: list[dict[str, Any]] = []
        file_meta: list[dict[str, Any]] = []  # new_evidences 중 파일 근거의 식별 정보 (같은 순서)
        skipped: list[dict[str, str]] = []

        # 1. 첨부 파일 처리 (PDF, PPTX, 이미지, CSV, 텍스트 등)
        for path in file_paths or []:
            p = Path(path)
            if not p.is_file():
                continue
            orig_name = original_names.get(p.name) or p.name
            suffix = p.suffix.lower()
            excerpt = ""
            read_ranges = ""
            # (0) 재전송 판별: 같은 Slack 파일 ID 또는 같은 내용이면 새 근거를 만들지 않는다.
            #     이름이 같아도 내용이 다르면 두 자료를 모두 보존한다 (Platform 1.21).
            try:
                sha = file_sha256(p)
            except OSError:
                sha = ""
            source_file_id = self._source_file_id(p, file_ids)
            dup = (self.engine.ax.evidence_file_by_source_id(project_id, source_file_id)
                   or self.engine.ax.evidence_file_by_sha(project_id, sha))
            if dup:
                skipped.append({"name": orig_name, "reason": "same_file" if source_file_id and
                                dup.get("source_file_id") == source_file_id else "same_content",
                                "evidence_id": dup["evidence_id"]})
                continue

            # (a) 이미지면 멀티모달 요약 추출 (개인 구독 우선 스코프 유지)
            if suffix in {".png", ".jpg", ".jpeg"}:
                try:
                    excerpt = await self.engine.memory.record_multimodal_file(project_id, p, original_name=orig_name)
                except Exception:  # noqa: BLE001
                    log.debug("Slack 이미지 멀티모달 요약 생략 (%s)", orig_name, exc_info=True)
            elif suffix in {".md", ".txt", ".csv", ".json", ".log"}:
                try:
                    excerpt = p.read_text(encoding="utf-8-sig", errors="replace")[:4000]
                except OSError:
                    excerpt = ""
            elif suffix == ".xlsx":
                try:
                    excerpt, read_ranges = xlsx_excerpt(p)
                except Exception:  # noqa: BLE001
                    log.debug("Slack 엑셀 값 추출 실패 (%s)", orig_name, exc_info=True)
            elif suffix in {".pdf", ".pptx", ".docx"}:
                try:
                    from .idea_room import extract_text

                    excerpt = extract_text(p, 4000)
                except Exception:  # noqa: BLE001
                    excerpt = ""

            if sha and getattr(self.engine, "collab", None):
                try:
                    from .materials import describe
                    self.engine.collab.save_material(project_id, "slack:" + sha,
                        describe(p, orig_name, excerpt if "Vision 요약 생략" not in excerpt else "", read_ranges, sha))
                except Exception:
                    log.warning("Slack 자료 비교용 메타데이터 생략", exc_info=True)

            # (b) RAG 색인
            if self.engine.mcp is not None:
                try:
                    target_for_rag = p
                    if suffix not in {".md", ".txt", ".pdf", ".pptx"}:
                        md_mirror = p.with_name(f"{p.name}.md")
                        body = excerpt or cleaned_msg or "Slack 공유 엔지니어링 자료"
                        md_mirror.write_text(f"# {orig_name}\n\n- 공유자: {speaker or '팀원'}\n\n{body}\n", encoding="utf-8")
                        target_for_rag = md_mirror
                    with derived(INDEXED):
                        await self.engine.mcp.ingest_document(str(target_for_rag), "project", project_id)
                    rag_count += 1
                except Exception:  # noqa: BLE001
                    log.debug("Slack 자료 RAG 색인 실패 (%s)", orig_name, exc_info=True)

            # (c) 근거 DB (research_evidences) 자동 등록
            # 1.21: 내용 지문을 붙여 같은 이름의 다른 파일이 서로를 가리지 않게 한다.
            source_ref = f"slack://{orig_name}" + (f"#sha256:{sha[:12]}" if sha else "")
            src_type, grade = infer_evidence_source_type(orig_name, f"{cleaned_msg} {excerpt[:600]}")
            # 정량 값은 파일 내용을 먼저 본다 (메시지에 적힌 이전 값이 섞이지 않게).
            quant = extract_quantitative_snippets(excerpt) or extract_quantitative_snippets(cleaned_msg)
            summary_base = excerpt.splitlines()[0].strip("#* ") if excerpt else ""
            claim = (
                cleaned_msg[:260]
                or summary_base[:260]
                or f"Slack 공유 자료 '{orig_name}' ({speaker or '팀원'} 업로드)"
            )
            note = f"Slack 자동 수집 ({speaker or '팀원'})"
            if read_ranges:
                note += f" · 읽은 범위: {read_ranges}"
            elif suffix == ".xlsx":
                note += " · 엑셀 값을 읽지 못함"
            new_evidences.append({
                "rq_topic": "Slack 공유 자료",
                "claim_summary": claim,
                "quantitative_data": quant,
                "source_type": src_type,
                "source_ref": source_ref,
                "source_title": orig_name[:200],
                "evidence_grade": grade,
                "verified_by_sub_verifier": 0,
                "sub_agent": "slack_shared",
                "verifier_note": note,
            })
            file_meta.append({"index": len(new_evidences) - 1, "name": orig_name, "sha": sha,
                              "source_file_id": source_file_id, "read_ranges": read_ranges,
                              "prev": self.engine.ax.latest_evidence_for_name(project_id, orig_name)})

        # 2. 메시지 내 외부 논문·특허·데이터시트·기술 URL 자동 근거 등록
        for url in extract_technical_urls(cleaned_msg):
            if self._already_recorded(project_id, url):
                continue
            src_type, grade = infer_evidence_source_type(url, cleaned_msg)
            quant = extract_quantitative_snippets(cleaned_msg)
            host = urlparse(url).hostname or "웹 링크"
            claim = _URL_RE.sub("", cleaned_msg).strip(" -—:：")[:260] or f"Slack 공유 기술 링크 ({host})"
            new_evidences.append({
                "rq_topic": "Slack 공유 링크",
                "claim_summary": claim,
                "quantitative_data": quant,
                "source_type": src_type,
                "source_ref": url,
                "source_title": f"{host} ({src_type})",
                "evidence_grade": grade,
                "verified_by_sub_verifier": 0,
                "sub_agent": "slack_shared",
                "verifier_note": f"Slack 링크 자동 수집 ({speaker or '팀원'})",
            })

        added_rows: list[dict[str, Any]] = []
        revisions: list[dict[str, Any]] = []
        if new_evidences:
            added_rows = self.engine.ax.add_evidences(project_id, new_evidences)
            decision = classify_revision(cleaned_msg)
            for meta in file_meta:
                row = added_rows[meta["index"]]
                self.engine.ax.record_evidence_file(row["id"], project_id, original_name=meta["name"], sha=meta["sha"],
                                                    source_file_id=meta["source_file_id"],
                                                    read_ranges=meta["read_ranges"])
                prev = meta["prev"]
                if prev and prev["id"] != row["id"]:
                    revisions.append(self.engine.ax.add_evidence_revision(
                        project_id, prev, row, status=decision, decided_by=f"메시지 단서 ({speaker})" if decision != "pending" else ""))
            self.engine.events.broadcast({
                "type": "rag",
                "kind": "slack_evidence",
                "project_id": project_id,
                "count": len(added_rows),
                "message": f"Slack 공유 자료 {len(added_rows)}건이 근거 DB에 자동 반영되었습니다.",
            })

        if revisions:
            pending = [r for r in revisions if r["status"] == "pending"]
            self.engine.events.broadcast({
                "type": "rag", "kind": "evidence_revision", "project_id": project_id, "count": len(revisions),
                "message": (f"같은 이름의 자료 {len(pending)}건: 이전 결과 정정인지 별도 측정인지 선택이 필요합니다."
                            if pending else f"같은 이름의 자료 {len(revisions)}건을 메시지 내용에 따라 구분했습니다."),
            })

        return {
            "evidences_added": len(added_rows),
            "rag_indexed": rag_count,
            "items": added_rows,
            "skipped": skipped,
            "revisions": revisions,
        }
