"""Engine 2.7.0 · 대형/정식 과제(`ACTIVE` · `IDEA`) Slack 자료 공유 → 근거 DB(`research_evidences`) · RAG · 현황 자동 흡수 파이프라인.

팀원이 Slack 과제 채널이나 스레드에서 봇 멘션 없이 논문 PDF, 데이터시트, 실험 파형 이미지, PPT, 또는 기술 URL을 공유해도:
1. `inputs/` 보관 및 `uploaded_files(source='slack')` 기록
2. Qdrant 지식창고(RAG) 자동 색인 및 멀티모달 요약(`ProjectMemory`) 반영
3. 핵심 주장·정량 수치를 추출해 대시보드 「리서치 · 근거 DB」(`research_evidences`, `sub_agent='slack_shared'`)에 자동 등록
4. 실시간 WebSocket 브로드캐스트로 대시보드 현황 즉시 갱신
"""
from __future__ import annotations

import logging
import re
from pathlib import Path
from typing import Any, Optional
from urllib.parse import urlparse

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


class SlackIngestService:
    """Slack 채널/스레드에서 공유된 파일·이미지·URL을 과제 지식창고(RAG)와 근거 DB에 자동 흡수한다."""

    def __init__(self, engine: Any):
        self.engine = engine

    def _already_recorded(self, project_id: str, source_ref: str) -> bool:
        existing = self.engine.ax.list_evidences(project_id=project_id, limit=300, dedupe=False)
        return any((r.get("source_ref") or "").strip() == source_ref.strip() for r in existing)

    async def ingest_files_and_urls(
        self,
        project_id: str,
        *,
        file_paths: Optional[list[Path]] = None,
        original_names: Optional[dict[str, str]] = None,
        message_text: str = "",
        speaker: str = "",
    ) -> dict[str, Any]:
        """공유된 파일 목록 및 메시지 내 URL을 RAG + ProjectMemory + `research_evidences`에 자동 반영한다."""
        if not project_id:
            return {"evidences_added": 0, "rag_indexed": 0}
        self.engine.bb.get_project(project_id)
        original_names = original_names or {}
        cleaned_msg = " ".join((message_text or "").splitlines()).strip()

        rag_count = 0
        new_evidences: list[dict[str, Any]] = []

        # 1. 첨부 파일 처리 (PDF, PPTX, 이미지, CSV, 텍스트 등)
        for path in file_paths or []:
            p = Path(path)
            if not p.is_file():
                continue
            orig_name = original_names.get(p.name) or p.name
            suffix = p.suffix.lower()
            excerpt = ""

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

            # (b) RAG 색인
            if self.engine.mcp is not None:
                try:
                    target_for_rag = p
                    if suffix not in {".md", ".txt", ".pdf", ".pptx"}:
                        md_mirror = p.with_name(f"{p.name}.md")
                        body = excerpt or cleaned_msg or "Slack 공유 엔지니어링 자료"
                        md_mirror.write_text(f"# {orig_name}\n\n- 공유자: {speaker or '팀원'}\n\n{body}\n", encoding="utf-8")
                        target_for_rag = md_mirror
                    await self.engine.mcp.ingest_document(str(target_for_rag), "project", project_id)
                    rag_count += 1
                except Exception:  # noqa: BLE001
                    log.debug("Slack 자료 RAG 색인 실패 (%s)", orig_name, exc_info=True)

            # (c) 근거 DB (research_evidences) 자동 등록
            source_ref = f"slack://{orig_name}"
            if not self._already_recorded(project_id, source_ref):
                src_type, grade = infer_evidence_source_type(orig_name, f"{cleaned_msg} {excerpt[:600]}")
                quant = extract_quantitative_snippets(f"{cleaned_msg} {excerpt}")
                summary_base = excerpt.splitlines()[0].strip("#* ") if excerpt else ""
                claim = (
                    cleaned_msg[:260]
                    or summary_base[:260]
                    or f"Slack 공유 자료 '{orig_name}' ({speaker or '팀원'} 업로드)"
                )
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
                    "verifier_note": f"Slack 자동 수집 ({speaker or '팀원'})",
                })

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
        if new_evidences:
            added_rows = self.engine.ax.add_evidences(project_id, new_evidences)
            self.engine.events.broadcast({
                "type": "rag",
                "kind": "slack_evidence",
                "project_id": project_id,
                "count": len(added_rows),
                "message": f"Slack 공유 자료 {len(added_rows)}건이 근거 DB에 자동 반영되었습니다.",
            })

        return {
            "evidences_added": len(added_rows),
            "rag_indexed": rag_count,
            "items": added_rows,
        }
