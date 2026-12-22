"""v0.7 재귀적 파이프라인 개선 (명세서 v0.7 4장, 팀장 전용 '파이프라인 개선' 탭).

리뷰어 반려(major/critical) 또는 Slack 의 사람 교정이 생길 때마다 경량 LLM 이 원인을 4대 버킷으로 분류해
improvement_proposals 에 '제안' 으로 등록한다. 팀장이 [승인 및 파이프라인 반영] 을 누르면 버킷별로 자동 반영된다.

- RETRIEVAL   → 쿼리 확장 동의어 사전(data/pipeline_tuning.json 의 synonyms, config/query_synonyms.json 과 합쳐 사용)
- RESEARCH    → Lead Researcher 필수 검색 기준(research_hints[트랙])
- PLANNING    → AI Intake 개요서의 트랙별 WBS 주의점(wbs_notes) · 일정 보정 계수(schedule_factor)
- ENGINEERING → learned_rules 에 직군별 영구 규칙(approved) → 에이전트·리뷰어 프롬프트 자동 주입

모범 과제(Golden Case) 등록과 개선 추세 KPI 도 여기서 계산한다. 실패는 본 작업을 막지 않는다.
"""
from __future__ import annotations

import json
import logging
import re
import threading
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any, Optional

from .change_log import by_ai, derived
from .config import PROJECT_ROOT
from .rule_learning import LEARN_SEVERITIES, SKIP_CATEGORIES, looks_like_correction
from .schemas_v07 import ImprovementLLM
from .tracks import TRACK_TYPES

log = logging.getLogger("rdax.improver")

BASE_SYNONYMS = PROJECT_ROOT / "config" / "query_synonyms.json"
_tuning_lock = threading.Lock()

IMPROVER_PROMPT = """\
너는 뷰티디바이스 선행연구팀 AX 파이프라인의 품질 개선 담당이다. 아래 피드백(리뷰어 반려 사유 또는 팀장·팀원의 교정)을 읽고
원인을 4개 버킷 중 하나로 분류하고, 다음 과제부터 같은 실수가 반복되지 않게 할 구체적 개선안을 낸다.

- RETRIEVAL: 사내 지식창고(RAG)에 관련 문서가 있는데 못 찾았거나, 잘못된/구버전 청크가 검색됨
  → synonyms 에 검색어 확장 동의어·약어 (예: GaN → 질화갈륨, gallium nitride)
- RESEARCH: C등급 출처 남발, 핵심 논문·데이터시트 누락, 최신성 부족
  → research_query_hint 에 Lead Researcher 가 반드시 찾아야 할 자료/검증 기준 한 문장
- PLANNING: 불필요한 작업(예: 회로 과제에 기구 작업), 작업 누락, 부품 수급·실험 일정 과소/과대 추정
  → wbs_note 에 트랙 표준 작업분해 주의점 한 문장, 일정이 문제면 schedule_factor (1.0 = 그대로)
- ENGINEERING: 기생 인덕턴스, 표피 온도 한계처럼 설계·물리 조건 누락
  → rule_text 에 직군별 영구 체크리스트 규칙 (명령형 한 문장), rule_domain

특정 과제명·사람 이름·날짜는 빼고 재사용 가능한 내용만 쓴다. 한국어로 짧게."""


# ================================================================ 튜닝 파일 (승인된 개선값)
def tuning_path(settings: Any) -> Path:
    return Path(settings.data_dir) / "pipeline_tuning.json"


def load_tuning(settings: Any) -> dict[str, Any]:
    p = tuning_path(settings)
    try:
        data = json.loads(p.read_text(encoding="utf-8")) if p.exists() else {}
    except (OSError, ValueError):
        log.warning("pipeline_tuning.json 을 읽지 못해 빈 값으로 시작합니다: %s", p)
        data = {}
    for k in ("synonyms", "research_hints", "wbs_notes", "schedule_factor"):
        data.setdefault(k, {})
    return data


def save_tuning(settings: Any, data: dict[str, Any]) -> None:
    p = tuning_path(settings)
    p.parent.mkdir(parents=True, exist_ok=True)
    tmp = p.with_suffix(".tmp")
    tmp.write_text(json.dumps(data, ensure_ascii=False, indent=1), encoding="utf-8")
    tmp.replace(p)


def load_synonyms(settings: Any) -> dict[str, list[str]]:
    out: dict[str, list[str]] = {}
    try:
        base = json.loads(BASE_SYNONYMS.read_text(encoding="utf-8"))
        for k, v in (base.get("synonyms") or base).items():
            if isinstance(v, list) and not k.startswith("_"):
                out[k] = [str(x) for x in v]
    except (OSError, ValueError):
        pass
    for k, v in load_tuning(settings).get("synonyms", {}).items():
        out[k] = list(dict.fromkeys(out.get(k, []) + [str(x) for x in v]))
    return out


def expand_query(query: str, synonyms: dict[str, list[str]], limit: int = 6) -> str:
    """질의에 들어 있는 용어의 동의어·약어를 덧붙인다 (대소문자 무시, 최대 limit 개)."""
    q = query or ""
    low = q.lower()
    extra: list[str] = []
    for term, exps in synonyms.items():
        if term and term.lower() in low:
            extra += [e for e in exps if e and e.lower() not in low]
    extra = list(dict.fromkeys(extra))[:limit]
    return (q + " " + " ".join(extra)).strip() if extra else q


# ================================================================ 개선기
class PipelineImprover:
    def __init__(self, settings: Any, llm: Any, store: Any, telemetry: Any):
        self.settings = settings
        self.llm = llm
        self.store = store
        self.telemetry = telemetry

    async def classify(self, feedback: str, *, project_id: str = "", run_id: str = "", source: str = "",
                       context: str = "") -> Optional[dict[str, Any]]:
        if not (feedback or "").strip() or not self.settings.pipeline_improver:
            return None
        provider, model = self.settings.resolve_vision()  # 경량 모델 (Flash 계열)
        track = self.store.project_meta(project_id).get("track_type", "") if project_id else ""
        prompt = (f"<feedback>\n{feedback.strip()[:2000]}\n</feedback>\n"
                  + (f"<track>{track}</track>\n" if track else "")
                  + (f"<context>{context}</context>" if context else ""))
        try:
            from .llm_clients import system_scope

            with system_scope():  # v0.8: 시스템 작업 → 팀 공용 키 · 경량 모델
                out, _usage = await self.llm.generate_structured(provider, model, IMPROVER_PROMPT, prompt, ImprovementLLM)
        except Exception as exc:  # noqa: BLE001
            log.warning("개선 버킷 분류 실패: %s", exc)
            return None
        action: dict[str, Any] = {"track_type": track}
        if out.bucket == "RETRIEVAL":
            action["synonyms"] = {s.term: s.expansions for s in out.synonyms if s.term.strip() and s.expansions}
        elif out.bucket == "RESEARCH":
            action["research_query_hint"] = out.research_query_hint
        elif out.bucket == "PLANNING":
            action["wbs_note"] = out.wbs_note
            if out.schedule_factor and 0.3 <= out.schedule_factor <= 3.0 and abs(out.schedule_factor - 1.0) > 0.01:
                action["schedule_factor"] = round(out.schedule_factor, 2)
        else:
            action.update(rule_domain=out.rule_domain, rule_text=out.rule_text)
        try:
            with by_ai(), derived("AI 학습 제안"):
                row = self.store.add_proposal(bucket=out.bucket, symptom=out.symptom, action=action,
                                              project_id=project_id, run_id=run_id, source=source)
        except Exception:  # noqa: BLE001
            log.warning("개선 제안 저장 실패", exc_info=True)
            return None
        if row:
            log.info("파이프라인 개선 제안 [%s] %s", row["bucket"], row["symptom"])
        return row

    async def from_review(self, issues: list[Any], *, project_id: str, run_id: str = "",
                          agent_id: str = "") -> Optional[dict[str, Any]]:
        picked = []
        for i in issues:
            d = i.model_dump() if hasattr(i, "model_dump") else dict(i)
            if d.get("severity") in LEARN_SEVERITIES and d.get("category") not in SKIP_CATEGORIES:
                picked.append(d)
        if not picked:
            return None
        fb = "\n".join(f"- [{d.get('severity')}/{d.get('category')}] {d.get('description', '')} → "
                       f"{d.get('fix_instruction', '')}" for d in picked[:3])
        return await self.classify(fb, project_id=project_id, run_id=run_id, source=f"review:{agent_id}",
                                   context=f"리뷰어가 {agent_id} 산출물을 반려")

    async def from_human(self, text: str, *, project_id: str, run_id: str = "", force: bool = False) -> Optional[dict[str, Any]]:
        if not force and not looks_like_correction(text):
            return None
        return await self.classify(text, project_id=project_id, run_id=run_id, source="human",
                                   context="팀장·팀원의 교정 피드백")

    # ------------------------------------------------------------ 승인 → 반영
    def approve(self, pid: str, edits: Optional[dict[str, Any]] = None) -> dict[str, Any]:
        prop = self.store.get_proposal(pid)
        if prop is None:
            raise KeyError(pid)
        if prop["status"] != "proposed":
            return {"proposal": prop, "applied": [], "message": "이미 처리된 제안입니다."}
        action = {**prop["proposed_action"], **{k: v for k, v in (edits or {}).items() if v not in (None, "")}}
        track = action.get("track_type") or "*"
        applied: list[str] = []
        bucket = prop["bucket"]
        with _tuning_lock:
            t = load_tuning(self.settings)
            if bucket == "RETRIEVAL":
                for term, exps in (action.get("synonyms") or {}).items():
                    cur = t["synonyms"].get(term, [])
                    t["synonyms"][term] = list(dict.fromkeys(cur + [str(e) for e in exps]))
                    applied.append(f"동의어 {term} → {', '.join(exps)}")
            elif bucket == "RESEARCH" and action.get("research_query_hint"):
                lst = t["research_hints"].setdefault(track, [])
                if action["research_query_hint"] not in lst:
                    lst.append(action["research_query_hint"])
                applied.append(f"리서치 필수 기준 추가: {action['research_query_hint']}")
            elif bucket == "PLANNING":
                if action.get("wbs_note"):
                    lst = t["wbs_notes"].setdefault(track, [])
                    if action["wbs_note"] not in lst:
                        lst.append(action["wbs_note"])
                    applied.append(f"WBS 주의점 추가: {action['wbs_note']}")
                if action.get("schedule_factor"):
                    t["schedule_factor"][track] = float(action["schedule_factor"])
                    applied.append(f"일정 보정 계수 {action['schedule_factor']}")
            save_tuning(self.settings, t)
        if bucket == "ENGINEERING" and (action.get("rule_text") or "").strip():
            with derived("개선 제안 승인"):
                rule = self.telemetry.propose_rule(action.get("rule_domain") or "general", action["rule_text"],
                                                   prop.get("project_id", ""), prop.get("run_id", ""))
                self.telemetry.set_rule_status(rule["rule_id"], "approved")
            applied.append(f"경험 규칙 승인: {action['rule_text']}")
        out = self.store.set_proposal_status(pid, "approved", action)
        return {"proposal": out, "applied": applied,
                "message": "파이프라인에 반영했습니다." if applied else "반영할 내용이 비어 있어 승인만 기록했습니다."}

    def dismiss(self, pid: str) -> Optional[dict[str, Any]]:
        return self.store.set_proposal_status(pid, "dismissed")

    # ------------------------------------------------------------ KPI
    def kpis(self, days: int = 30) -> dict[str, Any]:
        since = (datetime.now(timezone.utc) - timedelta(days=days)).isoformat()
        conn = self.telemetry._conn  # 같은 DB, 읽기 전용 집계
        with self.telemetry._lock:
            rows = conn.execute(
                "SELECT run_id, task_id, status, agent_id, data_json FROM execution_events WHERE created_at >= ? "
                "AND is_test = 0 AND task_id != ''", (since,)).fetchall()
        first: dict[tuple[str, str], str] = {}
        rag_tasks: set[tuple[str, str]] = set()
        all_tasks: set[tuple[str, str]] = set()
        for r in rows:
            key = (r["run_id"], r["task_id"])
            if r["agent_id"] == "reviewer" and r["status"] in ("passed", "rejected", "escalated"):
                first.setdefault(key, r["status"])
            if r["agent_id"] not in ("reviewer", "router", "human_gate") and r["status"] == "reviewing":
                all_tasks.add(key)
                try:
                    d = json.loads(r["data_json"] or "{}")
                except (ValueError, TypeError):
                    d = {}
                if d.get("knowledge_hits") or d.get("rag_hits"):
                    rag_tasks.add(key)
        reviewed = len(first)
        passed = sum(1 for s in first.values() if s == "passed")
        ev = self.store.evidence_stats(days)
        try:
            rules = [r for r in self.telemetry.list_rules(status="approved") if (r.get("created_at") or "") >= since]
        except Exception:  # noqa: BLE001
            rules = []
        return {
            "days": days,
            "first_pass_rate": round(passed / reviewed, 3) if reviewed else None, "reviewed_tasks": reviewed,
            "evidence": ev,
            "rag_citation_rate": round(len(rag_tasks) / len(all_tasks), 3) if all_tasks else None,
            "agent_tasks": len(all_tasks),
            "approved_improvements": self.store.approved_count(days), "approved_rules": len(rules),
            "pending": self.store.proposal_counts(),
        }


def project_duration_days(telemetry: Any, project_id: str) -> int:
    runs = telemetry.list_runs(project_id, 1000)
    stamps = [x for r in runs for x in (r.get("started_at"), r.get("finished_at")) if x]
    if not stamps:
        return 0
    try:
        a = min(datetime.fromisoformat(s) for s in stamps)
        b = max(datetime.fromisoformat(s) for s in stamps)
    except ValueError:
        return 0
    return max(1, (b - a).days + 1)


def valid_track(track: str) -> bool:
    return track in TRACK_TYPES


_word = re.compile(r"\s+")
