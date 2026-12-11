"""v0.7 5대 유연 트랙 (Adaptive Track — 프로토타입 비필수화, 명세서 v0.7 2.2 / 3.2).

과제를 정식 발의할 때 고른 track_type 에 따라
- 대시보드 스테퍼 단계 (stages)
- 실행할 에이전트 (excluded_agents 는 Playbook 에서 빠진다)
- Lead Researcher 가 부를 서브에이전트 (sub_agents)
가 자동으로 정해진다.
"""
from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any

from .schemas import SubTask

DEFAULT_TRACK = "integrated_poc"
SUB_AGENTS_ALL = ("sub_literature", "sub_patent_reg", "sub_market_need", "sub_tech_part")


@dataclass(frozen=True)
class Stage:
    key: str
    label: str
    types: tuple[str, ...] = ()
    agents: tuple[str, ...] = ()


@dataclass(frozen=True)
class Track:
    track_type: str
    name: str
    example: str
    stages: tuple[Stage, ...]
    excluded_agents: frozenset[str] = field(default_factory=frozenset)
    excluded_label: str = "없음"
    sub_agents: tuple[str, ...] = SUB_AGENTS_ALL

    def to_dict(self) -> dict[str, Any]:
        return {"track_type": self.track_type, "name": self.name, "example": self.example,
                "stages": [{"key": s.key, "label": s.label} for s in self.stages],
                "excluded_agents": sorted(self.excluded_agents), "excluded_label": self.excluded_label,
                "sub_agents": list(self.sub_agents) + ["sub_verifier"]}


_BRIEF = Stage("brief", "개요·근거")
_PPT = Stage("result_ppt", "결과 PPT", ("ppt",), ("ppt_builder",))
_VERIFY_TYPES = ("wbs", "detail:test")

TRACKS: dict[str, Track] = {
    "circuit_device": Track(
        "circuit_device", "회로·소자 검증형", "GaN FET 발진회로 설계 및 검증",
        (_BRIEF,
         Stage("research", "심층리서치", ("research", "business"), ("researcher", "strategist")),
         Stage("design", "회로·시뮬레이션", ("prd", "hw", "fw"), ("planner", "hw_eng", "fw_eng")),
         Stage("verify", "보드·파형검증", _VERIFY_TYPES, ("pmo_wbs",)),
         _PPT),
        frozenset({"me_eng"}), "기구(ME), 워킹목업",
        ("sub_tech_part", "sub_literature", "sub_patent_reg")),
    "fw_algorithm": Track(
        "fw_algorithm", "펌웨어·알고리즘형", "임피던스 실시간 피드백 제어",
        (_BRIEF,
         Stage("research", "심층리서치", ("research", "business"), ("researcher", "strategist")),
         Stage("design", "제어 아키텍처", ("prd", "fw", "hw"), ("planner", "fw_eng", "hw_eng")),
         Stage("verify", "벤치로깅·검증", _VERIFY_TYPES, ("pmo_wbs",)),
         _PPT),
        frozenset({"me_eng"}), "기구(ME), PCB 신규설계",
        ("sub_literature", "sub_tech_part", "sub_patent_reg")),
    "material_me": Track(
        "material_me", "소재·기구/공정형", "실리콘 간 접착 검증, 방열 평가",
        (_BRIEF,
         Stage("research", "문헌·물성조사", ("research", "business"), ("researcher", "strategist")),
         Stage("design", "시편·지그설계", ("prd", "me"), ("planner", "me_eng")),
         Stage("verify", "물성·신뢰성시험", _VERIFY_TYPES, ("pmo_wbs",)),
         _PPT),
        frozenset({"fw_eng", "hw_eng"}), "펌웨어(FW), 회로(HW)",
        ("sub_literature", "sub_tech_part", "sub_patent_reg")),
    "integrated_poc": Track(
        "integrated_poc", "통합 프로토타입형", "복합 뷰티디바이스 워킹목업",
        (_BRIEF,
         Stage("research", "심층리서치", ("research", "business"), ("researcher", "strategist")),
         Stage("design", "HW/FW/ME 통합", ("prd", "hw", "fw", "me"), ("planner", "hw_eng", "fw_eng", "me_eng")),
         Stage("verify", "목업·성능검증", _VERIFY_TYPES, ("pmo_wbs",)),
         _PPT),
        frozenset(), "없음 (전 직군 참여)"),
    "tech_patent_study": Track(
        "tech_patent_study", "선행기술·특허 조사형", "신규 에너지원 타당성·특허 분석",
        (Stage("brief", "개요"),
         Stage("research", "문헌·특허·경쟁사 심층조사", ("research",), ("researcher",)),
         Stage("feasibility", "타당성·회피전략", ("business", "prd"), ("strategist", "planner")),
         _PPT),
        frozenset({"hw_eng", "fw_eng", "me_eng", "pmo_wbs"}), "HW/FW/ME 설계·제작"),
}

TRACK_TYPES = tuple(TRACKS)


def get_track(track_type: str | None) -> Track:
    return TRACKS.get(track_type or "", TRACKS[DEFAULT_TRACK])


def normalize_track(track_type: str | None) -> str:
    return track_type if track_type in TRACKS else DEFAULT_TRACK


def apply_track(subtasks: list[SubTask], track_type: str | None) -> tuple[list[SubTask], list[str]]:
    """트랙에서 제외되는 직군 태스크를 Playbook 에서 뺀다. 빠진 태스크에 걸린 의존성은 그 태스크의 선행으로 이어 붙인다.
    (남은 태스크, 빠진 agent_id 목록). 전부 빠지면 원래 목록을 그대로 돌려준다 (트랙이 요청을 막지 않게)."""
    track = get_track(track_type)
    if not track.excluded_agents:
        return subtasks, []
    removed = {t.task_id: t for t in subtasks if t.agent_id in track.excluded_agents}
    if not removed or len(removed) == len(subtasks):
        return subtasks, []

    def resolve(dep: str, seen: frozenset[str] = frozenset()) -> list[str]:
        if dep not in removed:
            return [dep]
        if dep in seen:
            return []
        out: list[str] = []
        for d in removed[dep].depends_on:
            out += resolve(d, seen | {dep})
        return out

    kept: list[SubTask] = []
    for t in subtasks:
        if t.task_id in removed:
            continue
        deps: list[str] = []
        for d in t.depends_on:
            deps += resolve(d)
        kept.append(t.model_copy(update={"depends_on": list(dict.fromkeys(deps))}))
    return kept, sorted({t.agent_id for t in removed.values()})
