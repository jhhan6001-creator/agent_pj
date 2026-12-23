"""v0.7 아이디어방 AI Intake & Brief 재구성 엔진 (명세서 v0.7 2.1).

아이디어방(IDEA) 채널에 올라온 PPT/PDF 초안과 스레드 대화를 읽어
「프로젝트 개요서(ProjectBrief)」 4대 항목을 만들고 갱신한다.

1. 과제 필요성 · 배경 · 1차 문헌적 근거 (최우선)
2. 필요 핵심 기술 · 재료/부품/계측장비
3. 세부 수행 작업(Work Packages) & 개략 일정(주 단위)
4. 추천 과제 트랙 + 생략 가능한 직군/단계

비슷한 모범 과제(Golden Case) 1~2건과 팀장이 승인한 일정 보정(PLANNING 버킷)을 기준선으로 참고한다.
"""
from __future__ import annotations

import json
import logging
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Optional

from .change_log import by_ai
from .schemas_v07 import ProjectBriefLLM
from .tracks import TRACKS, get_track

log = logging.getLogger("rdax.intake")

BRIEF_PROMPT = """\
너는 뷰티디바이스 선행연구팀의 과제 기획 리드다. 팀이 아이디어방에서 올린 초안 자료(PDF/PPT/이미지)와 대화를 읽고
「프로젝트 개요」를 재구성한다.
핵심 4요소인 **프로젝트 설명(배경) · 필요성 · 목적(purpose) · 최종 산출물(final_deliverable)**을 명확히 정리해,
후속 공학 에이전트들이 구체적인 HW/ME/FW 구현 청사진을 바로 제안할 수 있게 만든다.

규칙
- 근거(evidence)는 첨부 자료·대화·지식창고에 실제로 있는 내용만 쓰고 source 에 [파일명 p.페이지] 처럼 밝힌다.
  자료에 없는 일반 상식은 source 를 비우고 point 끝에 [추정] 을 붙인다.
- 작업(work_packages)은 주 단위로 현실적으로 잡는다. 프로토타입이 꼭 필요하지 않으면 넣지 않는다.
- recommended_track 은 아래 5개 중 하나. 과제 성격에 맞지 않는 직군·단계는 skippable 에 적는다.
{tracks}
- 배터리·출력·형태·목적 등 핵심 전제가 빠져 있으면 지어내지 말고 open_questions 에 날카로운 역질문으로 남긴다.
- 모든 문장은 한국어. 군더더기 없이 짧게."""

_MAX_DOC_CHARS = 6000
_MAX_DOCS = 4


def tracks_block() -> str:
    return "\n".join(f"  - {t.track_type}: {t.name} (예: {t.example}; 단계 {' → '.join(s.label for s in t.stages)}; "
                     f"제외 {t.excluded_label})" for t in TRACKS.values())


def brief_markdown(brief: dict[str, Any], *, title_prefix: str = "") -> str:
    """Slack/보고서용 개요서 Markdown."""
    if not brief:
        return "(개요서 없음)"
    track = get_track(brief.get("recommended_track"))
    lines = [f"*{title_prefix}{brief.get('title', '')}*", "",
             "*1. 프로젝트 개요 (설명 · 필요성 · 목적 · 최종 산출물)*",
             f"• 필요성: {brief.get('necessity', '')}", f"• 설명/배경: {brief.get('background', '')}"]
    if brief.get("purpose"):
        lines.append(f"• 목적: {brief['purpose']}")
    if brief.get("final_deliverable"):
        lines.append(f"• 최종 산출물: {brief['final_deliverable']}")
    for ev in brief.get("evidence", [])[:6]:
        src = f" ({ev.get('source')})" if ev.get("source") else ""
        lines.append(f"  - {ev.get('point', '')}{src}")
    lines += ["", "*2. 핵심 기술 · 재료/부품 · 계측장비*"]
    for label, key in (("기술", "core_technologies"), ("재료/부품", "materials_parts"), ("계측장비", "equipment")):
        if brief.get(key):
            lines.append(f"• {label}: {', '.join(brief[key][:8])}")
    lines += ["", f"*3. 세부 작업 & 개략 일정 (총 {brief.get('total_weeks', '?')}주)*"]
    for wp in brief.get("work_packages", [])[:10]:
        end = int(wp.get("start_week", 1)) + max(1, int(wp.get("duration_weeks", 1))) - 1
        lines.append(f"• W{wp.get('start_week')}–{end} {wp.get('name')}"
                     + (f" [{wp.get('discipline')}]" if wp.get("discipline") else "")
                     + (f" → {wp.get('deliverable')}" if wp.get("deliverable") else ""))
    lines += ["", f"*4. 추천 트랙: {track.name}*", f"• 단계: {' → '.join(s.label for s in track.stages)}"]
    if brief.get("track_reason"):
        lines.append(f"• 이유: {brief['track_reason']}")
    if brief.get("skippable"):
        lines.append(f"• 생략 가능: {', '.join(brief['skippable'])}")
    if brief.get("open_questions"):
        lines += ["", "*팀이 더 정할 것*"] + [f"• {q}" for q in brief["open_questions"][:5]]
    return "\n".join(lines)


class IntakeBriefEngine:
    def __init__(self, settings: Any, llm: Any, bb: Any, store: Any, ops: Any = None, tuning_fn: Any = None):
        self.settings = settings
        self.llm = llm
        self.bb = bb
        self.store = store
        self.ops = ops
        self.tuning_fn = tuning_fn  # () -> dict (pipeline_improver.load_tuning)

    # ------------------------------------------------------------ 입력 모으기
    def _documents(self, project_id: str, extra: Optional[list[str]] = None) -> list[str]:
        from agents.registry import _document_text

        paths: list[Path] = [Path(p) for p in (extra or [])]
        try:
            inputs = sorted(self.bb.inputs_dir(project_id).glob("*"), key=lambda p: p.stat().st_mtime, reverse=True)
            paths += [p for p in inputs if p not in paths]
        except OSError:
            pass
        out = []
        for p in paths:
            if len(out) >= _MAX_DOCS or not p.is_file():
                continue
            suffix = p.suffix.lower()
            if suffix in (".pdf", ".pptx"):
                text = _document_text(p, _MAX_DOC_CHARS)
            elif suffix in (".txt", ".md", ".csv"):
                text = p.read_text(encoding="utf-8", errors="replace")[:_MAX_DOC_CHARS]
            else:
                continue
            name = p.name
            if self.ops is not None:
                try:
                    name = self.ops.original_name(p.name) or p.name
                except Exception:  # noqa: BLE001
                    pass
            if text.strip():
                out.append(f"<document name=\"{name}\">\n{text}\n</document>")
        return out

    def _conversation(self, project_id: str) -> list[str]:
        lines: list[str] = []
        try:
            for e in self.bb.recent_events(project_id, limit=20):
                actor = json.loads(e["actor_json"]).get("name", "?")
                lines.append(f"- {actor}: {e['message'][:400]}")
        except Exception:  # noqa: BLE001
            pass
        if self.ops is not None:
            try:
                acts = self.ops.list_activity(project_ids={project_id}, limit=30)
                for a in reversed(acts):
                    if a.get("action_type") in ("message", "mention"):
                        lines.append(f"- {a.get('user_name') or '팀원'}: {str(a.get('summary', ''))[:300]}")
            except Exception:  # noqa: BLE001
                pass
        return list(dict.fromkeys(lines))[-30:]

    def _golden_block(self, hint: str, track: str = "") -> str:
        cases = self.store.similar_golden_cases(hint, track, k=2)
        if not cases:
            return ""
        parts = []
        for g in cases:
            b = g.get("brief", {})
            wps = "; ".join(f"{w.get('name')} {w.get('duration_weeks')}주" for w in b.get("work_packages", [])[:8])
            parts.append(f"- [{get_track(g['track_type']).name}] {g['title']}: 실제 {g['actual_duration_days']}일 소요. "
                         f"작업: {wps}. 교훈: {g.get('key_lessons', '')[:400]}")
        return ("<golden_cases>\n팀이 완료한 모범 과제다. 작업 분해와 일정의 기준선으로 참고하라 (그대로 베끼지 말 것).\n"
                + "\n".join(parts) + "\n</golden_cases>")

    def _tuning_block(self) -> str:
        if self.tuning_fn is None:
            return ""
        try:
            t = self.tuning_fn() or {}
        except Exception:  # noqa: BLE001
            return ""
        lines = []
        for track, notes in (t.get("wbs_notes") or {}).items():
            for n in notes[-5:]:
                lines.append(f"- [{get_track(track).name}] {n}")
        for track, f in (t.get("schedule_factor") or {}).items():
            lines.append(f"- [{get_track(track).name}] 일정 보정 계수 {f} (과거 과제에서 일정을 이만큼 과소/과대 추정함)")
        if not lines:
            return ""
        return "<planning_rules>\n팀장이 승인한 기획·일정 보정 규칙이다. 반드시 반영하라.\n" + "\n".join(lines) + "\n</planning_rules>"

    def build_prompt(self, project: Any, attachments: Optional[list[str]] = None, message: str = "",
                     instruction: str = "") -> str:
        meta = self.store.project_meta(project.project_id)
        prev = meta.get("brief") or {}
        title_hint = prev.get("title") or (project.project_name if project.project_name != project.project_id else "")
        parts = [f"<title_hint>{title_hint}</title_hint>"]
        if instruction:  # 3.5.0: 개요서 수정 지시 — 대화 · 자료보다 우선한다
            parts.append("<revision_instruction>\n팀원이 개요서를 이렇게 고치라고 직접 지시했다. 이 지시를 가장 먼저, "
                         "빠짐없이 반영하라. 지시가 가리키지 않은 항목은 이전 개요서 값을 그대로 유지하라.\n"
                         + instruction[:3000] + "\n</revision_instruction>")
        docs = self._documents(project.project_id, attachments)
        if docs:
            parts.append("<uploaded_documents>\n" + "\n".join(docs) + "\n</uploaded_documents>")
        conv = self._conversation(project.project_id)
        if conv:
            parts.append("<thread_conversation>\n" + "\n".join(conv) + "\n</thread_conversation>")
        if message and message != instruction:
            parts.append(f"<latest_message>\n{message}\n</latest_message>")
        if prev:
            parts.append("<previous_brief>\n이전 개요서다. 새 자료·대화로 바뀐 부분만 고치고 나머지는 유지하라.\n"
                         + json.dumps(prev, ensure_ascii=False)[:6000] + "\n</previous_brief>")
        g = self._golden_block(" ".join([title_hint, message] + conv[-5:]), prev.get("recommended_track", ""))
        if g:
            parts.append(g)
        t = self._tuning_block()
        if t:
            parts.append(t)
        return "\n\n".join(parts)

    async def generate(self, project_id: str, *, attachments: Optional[list[str]] = None,
                       message: str = "", instruction: str = "") -> tuple[dict[str, Any], dict[str, Any]]:
        """개요서를 만들어 projects.brief_json 에 저장한다. (brief, usage)"""
        project = self.bb.get_project(project_id)
        provider = self.settings.resolve_provider("claude")
        model = self.settings.model_for(provider)
        out, usage = await self.llm.generate_structured(
            provider, model, BRIEF_PROMPT.format(tracks=tracks_block()),
            self.build_prompt(project, attachments, message, instruction), ProjectBriefLLM)
        brief = out.model_dump()
        brief["updated_at"] = datetime.now(timezone.utc).isoformat()
        with by_ai():
            self.store.save_brief(project_id, brief, summary=instruction or message)
            meta = self.store.project_meta(project_id)
            if meta["lifecycle_stage"] == "IDEA":  # 발의 전에는 추천 트랙을 따라간다
                self.store.set_track(project_id, brief.get("recommended_track", ""))
            if brief.get("title") and project.project_name in ("", project.project_id):
                project.project_name = brief["title"][:80]
                self.bb.save_project(project)
        return brief, usage
