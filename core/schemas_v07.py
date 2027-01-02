"""v0.7 LLM Structured Output 스키마 (개요서 · 리서치 계획 · 서브에이전트 근거 · 개선 버킷 분류)."""
from __future__ import annotations

from typing import Literal, Optional

from pydantic import BaseModel, Field

TrackType = Literal["circuit_device", "fw_algorithm", "material_me", "integrated_poc", "tech_patent_study"]
SourceType = Literal["paper", "patent", "datasheet", "internal_rag", "web"]
Bucket = Literal["RETRIEVAL", "RESEARCH", "PLANNING", "ENGINEERING"]


# ---------------------------------------------------------------- 아이디어방 AI Intake → 프로젝트 개요서
class BriefEvidenceLLM(BaseModel):
    point: str = Field(description="필요성·배경을 뒷받침하는 1차 근거 한 줄")
    source: str = Field(default="", description="첨부 파일명 p.페이지 / URL / 논문 등. 없으면 빈 문자열(추정)")


class WorkPackageLLM(BaseModel):
    name: str
    discipline: str = Field(default="", description="HW / FW / ME / 기획 / 공통 등")
    start_week: int = 1
    duration_weeks: int = 1
    deliverable: str = ""


class ProjectBriefLLM(BaseModel):
    title: str = Field(description="과제명 (예: GaN FET 발진회로 설계 및 검증)")
    purpose: str = Field(default="", description="프로젝트 목적 (무엇을 달성하려는지 1~2문장)")
    final_deliverable: str = Field(default="", description="최종 산출물 (예: Benchtop 보드 + 파형 검증 리포트 + 임원 보고 PPT)")
    necessity: str = Field(description="1. 과제 필요성 (Why Now). 3~6문장")
    background: str = Field(description="1. 배경 · 기존 기술의 한계")
    evidence: list[BriefEvidenceLLM] = Field(default_factory=list, description="1. 1차 문헌적 근거 (3~6개)")
    core_technologies: list[str] = Field(default_factory=list, description="2. 필요 핵심 기술")
    materials_parts: list[str] = Field(default_factory=list, description="2. 재료·부품 목록")
    equipment: list[str] = Field(default_factory=list, description="2. 계측장비 목록")
    work_packages: list[WorkPackageLLM] = Field(default_factory=list, description="3. 세부 수행 작업 (주 단위)")
    total_weeks: int = Field(default=8, description="3. 개략 전체 기간 (주)")
    recommended_track: TrackType = "integrated_poc"
    track_reason: str = Field(default="", description="4. 이 트랙을 추천한 이유")
    skippable: list[str] = Field(default_factory=list, description="4. 생략 가능한 직군/단계 (예: 기구(ME), 워킹목업)")
    open_questions: list[str] = Field(default_factory=list, description="팀이 아이디어방에서 더 정해야 할 것")


# ---------------------------------------------------------------- Lead Researcher
class ResearchPlanLLM(BaseModel):
    questions: list[str] = Field(description="핵심 리서치 질문(RQ) 3~5개. 한국어")
    pubmed_query: str = Field(default="", description="PubMed 영어 검색어 (기전·효능·안전성 키워드 3~6개)")
    literature_query: str = Field(default="", description="공학 논문(IEEE/arXiv 등) 검색어. 영어 핵심 낱말 3~5개, 중요한 것부터")
    patent_query: str = Field(default="", description="선행 특허 검색어 (장치 구성 중심, 영어)")
    regulatory_query: str = Field(default="", description="식약처/FDA 규제 경계 검색어")
    fda_query: str = Field(default="", description="미국 FDA 제품 분류에서 찾을 일반 기기 명칭. 영어 1~4낱말, 상표명 금지 "
                                                   "(예: light based skin). FDA 와 무관한 과제면 빈 문자열")
    market_query: str = Field(default="", description="경쟁 제품 스펙·시장·미충족 수요 웹 검색어")
    part_query: str = Field(default="", description="핵심 IC·소자·소재 데이터시트/App Note 검색어 (부품명 포함, 영어)")


class ClaimLLM(BaseModel):
    rq_topic: str = Field(description="이 주장이 답하는 RQ (짧게)")
    claim_summary: str = Field(description="주장 한두 문장")
    quantitative_data: str = Field(default="", description="정량 값 (예: 13.56 MHz, 42 °C, 효율 92 %). 없으면 빈 문자열")
    source_type: SourceType
    source_ref: str = Field(description="반드시 <sources> 의 ref 값을 그대로 (PMID:…, DOI, 특허번호, URL, 파일명)")
    source_excerpt: str = Field(default="", description="근거가 된 원문 구절을 그대로 짧게 발췌")


class SubAgentFindingsLLM(BaseModel):
    claims: list[ClaimLLM] = Field(default_factory=list)
    gaps: list[str] = Field(default_factory=list, description="자료가 부족해 추가 조사가 필요한 점")


# ---------------------------------------------------------------- 파이프라인 개선 (4대 오류 버킷)
class SynonymLLM(BaseModel):
    term: str
    expansions: list[str] = Field(default_factory=list)


class ImprovementLLM(BaseModel):
    bucket: Bucket
    symptom: str = Field(description="무엇이 잘못됐는지 한 문장")
    synonyms: list[SynonymLLM] = Field(default_factory=list, description="RETRIEVAL: 쿼리 확장 동의어/약어")
    research_query_hint: str = Field(default="", description="RESEARCH: Lead Researcher 필수 검색 쿼리 또는 검증 기준")
    wbs_note: str = Field(default="", description="PLANNING: 트랙 표준 WBS 에 넣거나 뺄 작업/주의점")
    schedule_factor: Optional[float] = Field(default=None, description="PLANNING: 일정 보정 계수 (예: 1.3 = 30% 늘림)")
    rule_domain: Literal["general", "hw", "fw", "me", "regulatory"] = "general"
    rule_text: str = Field(default="", description="ENGINEERING: 직군별 영구 체크리스트 규칙 (명령형 한 문장)")
