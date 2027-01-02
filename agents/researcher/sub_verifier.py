"""근거 검증 서브에이전트 (필수 후처리, LLM 없이 결정적으로 수행).

1. 실존 점검: 서브에이전트가 인용한 DOI/URL/PMID/특허번호/RAG 파일이 실제로 수집한 자료 목록에 있는지 확인.
   목록에 없으면(환각 의심) verified=0, Grade C, '[근거 부족 — 추가 조사 필요]' 플래그.
2. 수치 대조: 요약 수치(quantitative_data)의 숫자가 원문 발췌에 실제로 있는지 확인. 없으면 등급 한 단계 강등.
3. 등급 태깅:
   - A: 동료심사 논문(PMID/DOI/학술 도메인), 제조사 공식 데이터시트, 공식 규제 문서
   - B: 심사 전 논문(arXiv 등), 초록 없이 제목만 확인한 논문, FDA 이상사례 신고 건수, 등록/공개 특허, 제조사 App Note, 사내 검증 리포트(지식창고)
   - C: 일반 웹기사, 2차 인용, 추정치 (리뷰어 주의)
"""
from __future__ import annotations

import re
from typing import Any

from .common import Source, norm_ref

NAME = "sub_verifier"
FLAG = "[근거 부족 — 추가 조사 필요]"
_NUM = re.compile(r"\d+(?:[.,]\d+)?")
_GRADES = ("A", "B", "C")


def _numbers(text: str) -> set[str]:
    return {n.replace(",", "") for n in _NUM.findall(text or "")}


def base_grade(src: Source) -> str:
    title = (src.title + " " + src.ref).lower()
    if src.capped:
        return "B"
    if src.source_type == "paper":
        return "A"
    if src.source_type == "datasheet":
        if src.official and not any(k in title for k in ("app note", "application note", "appnote", "an-")):
            return "A"
        return "B"
    if src.source_type in ("patent", "internal_rag"):
        return "B"
    return "A" if src.official else "C"


def downgrade(grade: str) -> str:
    i = _GRADES.index(grade) if grade in _GRADES else 2
    return _GRADES[min(2, i + 1)]


def find_source(ref: str, pool: list[Source]) -> Source | None:
    key = norm_ref(ref)
    if not key:
        return None
    for s in pool:
        if norm_ref(s.ref) == key or (s.url and norm_ref(s.url) == key):
            return s
    for s in pool:  # 'PMID:123 (Journal…)' 처럼 꾸밈이 붙은 경우
        k2 = norm_ref(s.ref)
        if len(k2) >= 6 and (k2 in key or key in k2):
            return s
    return None


def verify(claims: list[tuple[str, Any]], pool: list[Source]) -> list[dict[str, Any]]:
    """claims: [(sub_agent, ClaimLLM)] → research_evidences 행 목록."""
    rows: list[dict[str, Any]] = []
    seen: set[tuple[str, str]] = set()
    for sub, c in claims:
        summary = " ".join((c.claim_summary or "").split())
        if not summary:
            continue
        dedup = (norm_ref(c.source_ref), summary[:80])
        if dedup in seen:
            continue
        seen.add(dedup)
        src = find_source(c.source_ref, pool)
        row = {"rq_topic": c.rq_topic, "claim_summary": summary, "quantitative_data": c.quantitative_data or "",
               "source_ref": c.source_ref, "sub_agent": sub}
        if src is None:
            row.update(source_type=c.source_type, evidence_grade="C", verified_by_sub_verifier=0,
                       claim_summary=f"{FLAG} {summary}", verifier_note="출처 미확인: 수집한 자료 목록에 없는 인용 (환각 의심)")
            rows.append(row)
            continue
        grade = base_grade(src)
        notes = [src.note] if src.note else []
        nums = _numbers(c.quantitative_data)
        if nums:
            have = _numbers((c.source_excerpt or "") + " " + src.excerpt + " " + src.title)
            missing = sorted(n for n in nums if n not in have)
            if missing:
                grade = downgrade(grade)
                notes.append(f"요약 수치 {', '.join(missing[:4])} 가 원문 발췌에서 확인되지 않음 (등급 강등)")
        row.update(source_type=src.source_type, source_ref=src.ref, source_title=src.title[:300],
                   evidence_grade=grade, verified_by_sub_verifier=1, verifier_note="; ".join(notes))
        rows.append(row)
    return rows


def matrix_markdown(rows: list[dict[str, Any]], gaps: list[str] | None = None) -> str:
    """보고서 끝에 붙는 Evidence Matrix."""
    ok = [r for r in rows if r.get("verified_by_sub_verifier")]
    bad = [r for r in rows if not r.get("verified_by_sub_verifier")]
    order = {"A": 0, "B": 1, "C": 2}
    ok.sort(key=lambda r: (order.get(r["evidence_grade"], 3), r["rq_topic"]))
    out = ["", "## Evidence Matrix (근거 검증 결과)", "",
           "sub_verifier 가 출처 실존과 수치 일치를 점검한 결과다. C등급은 리뷰어 주의 대상이다.", "",
           "| # | 등급 | RQ | 주장 | 정량 값 | 출처 유형 | 출처 |", "|---|---|---|---|---|---|---|"]

    def cell(v: Any) -> str:
        return " ".join(str(v or "").split()).replace("|", "\\|")[:220]

    for i, r in enumerate(ok, 1):
        out.append(f"| E{i} | {r['evidence_grade']} | {cell(r['rq_topic'])} | {cell(r['claim_summary'])} | "
                   f"{cell(r['quantitative_data']) or '-'} | {r['source_type']} | {cell(r['source_ref'])} |")
    if not ok:
        out.append("| - | - | - | 검증을 통과한 근거가 없습니다 | - | - | - |")
    a = sum(1 for r in ok if r["evidence_grade"] == "A")
    b = sum(1 for r in ok if r["evidence_grade"] == "B")
    c = sum(1 for r in ok if r["evidence_grade"] == "C")
    out += ["", f"검증 통과 {len(ok)}건 (A {a} · B {b} · C {c}) · 제외 {len(bad)}건"]
    if bad:
        out += ["", "### 제외된 주장 (출처 미확인)", ""] + [f"- {cell(r['claim_summary'])} — 인용: {cell(r['source_ref'])}"
                                                    for r in bad[:10]]
    if gaps:
        out += ["", "### 추가 조사 필요", ""] + [f"- {g}" for g in list(dict.fromkeys(gaps))[:10]]
    return "\n".join(out) + "\n"
