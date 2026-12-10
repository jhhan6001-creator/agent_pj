"""v0.7 Researcher 5-Subagent 패키지 (명세서 v0.7 3장).

Lead Researcher(lead.py) 가 개요서·트랙을 보고 RQ 를 만든 뒤, 트랙에 필요한 서브에이전트만 asyncio.gather 로 병렬 실행하고
sub_verifier 로 출처 실존·수치 일치를 점검해 근거 등급(Grade A/B/C)을 붙인 Evidence Matrix 와 리포트를 만든다.

- sub_literature  : 학술·문헌 (PubMed, IEEE/arXiv/Scholar 성격 웹 검색)
- sub_patent_reg  : 특허·규제 (특허 검색, 식약처/FDA 경계)
- sub_market_need : 배경·필요성·경쟁사
- sub_tech_part   : 부품·데이터시트·App Note·소재 물성 + 사내 RAG
- sub_verifier    : 출처 실존 · 수치 대조 · 등급 태깅 (LLM 없이 결정적으로 수행)
"""
from .lead import LeadResearcher

__all__ = ["LeadResearcher"]
