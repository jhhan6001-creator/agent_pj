"""Engine 2.3.0 프로젝트 통합 기억 · Slack 대화/멀티모달 `.md` 축약기 · 온톨로지 자동 추출기.

핵심 원칙:
1. **원본 + `.md` 축약 이중 구조**:
   - `workspace/{project_id}/memory/slack_raw.md`        : Slack 대화 원문 시간순 로그
   - `workspace/{project_id}/memory/context_digest.md`   : 대화 맥락·결정·핵심 수치·반론·미해결 쟁점 축약본
   - `workspace/{project_id}/memory/multimodal_digest.md`: 첨부된 PDF/PPT/이미지/CSV 핵심 요약
   - `workspace/{project_id}/memory/ontology.md`         : 공학 온톨로지(부품·토폴로지·파라미터·충돌) 스냅샷
2. **팀원 개인 구독 토큰 우선 소비**:
   - Slack 대화·멀티모달 컨텍스트 파악 및 온톨로지 추출은 `system_scope()`를 강제하지 않고,
     현재 `requester_scope`(요청한 팀원 본인의 Connect PC / 개인 구독 모델) 그대로 실행한다.
   - 따라서 팀원이 Slack에서 대화를 분석·요약·설계로 넘길 때 회사 공용 API가 아니라 **팀원 개인 구독 토큰**이 소모된다.
3. **모드 선택 (`CONTEXT_MODE = auto | raw | digest`)**:
   - `raw`   : Slack 대화 원본 + 멀티모달 요약을 그대로 주입
   - `digest`: 축약된 `context_digest.md` + 최근 대화 10건 + `multimodal_digest.md` 주입
   - `auto`  : 원본 길이가 `raw_threshold_chars`(기본 6,000자) 이하이면 원본 그대로, 초과하면 `.md` 축약본 + 최근 원문 10건
"""
from __future__ import annotations

import json
import logging
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Optional

from pydantic import BaseModel, Field

from .blackboard import Blackboard, safe_name
from .config import Settings
from .engineering_graph import EngineeringGraphStore, OntologyPatchLLM
from .llm_clients import LLMClientProtocol, current_requester

log = logging.getLogger("rdax.memory")

RAW_THRESHOLD_CHARS = 6000
MAX_INJECT_CHARS = 7000
IMAGE_SUFFIXES = {".png", ".jpg", ".jpeg"}

MEMORY_DISTILL_PROMPT = """\
너는 뷰티디바이스 선행연구팀의 프로젝트 컨텍스트 정리기다.
Slack 프로젝트 대화(원문)와 기존 축약 메모리를 읽고, 후속 공학 에이전트(HW/ME/FW/리서처/PPT)와 리뷰어가
팀의 최신 의도와 결정 사항을 놓치지 않도록 구조화해 정리하라.
- 확정된 설계 결정(소자·토폴로지·재질·목표 수치)을 최우선으로 뽑는다.
- 팀원 간 반론·우려·미해결 쟁점을 빠뜨리지 않는다.
- 소자/토폴로지/파라미터/소재/제약 간의 물리·공학적 관계(DRIVES, REQUIRES, CONSTRAINS, REPLACES, IMPACTS, CONFLICTS_WITH)를
  ontology 패치에 함께 추출한다. (예: GaN Half-Bridge --REPLACES--> Class-E)
- 원문에 없는 수치는 지어내지 마라. 한국어로 간결하게 작성한다."""

IMAGE_DIGEST_PROMPT = """\
너는 뷰티디바이스 선행연구팀의 멀티모달 엔지니어다.
팀원이 Slack에 올린 이미지(회로도, 파형 오실로스코프, 열화상, 기구 스케치, 논문 그림, 표 등)를 보고
후속 공학 설계에 바로 쓸 수 있는 핵심 수치·구성요소·결론을 한국어 Markdown 5~10줄로 요약하라.
읽을 수 없는 부분은 추측하지 말고 [판독 불가]로 표기한다."""


class ProjectContextDigestLLM(BaseModel):
    summary_markdown: str = Field(description="확정 결정·핵심 수치·반론/미결·팀원 의도를 담은 간결한 한국어 Markdown 요약")
    decisions: list[str] = Field(default_factory=list, description="확정된 설계/기획 결정 사항")
    open_questions: list[str] = Field(default_factory=list, description="아직 합의되지 않은 쟁점·질문")
    ontology: OntologyPatchLLM = Field(default_factory=OntologyPatchLLM)


class ProjectMemory:
    """프로젝트별 Slack 원본·`.md` 축약 메모리·멀티모달 요약·공학 온톨로지 통합 관리자."""

    def __init__(
        self,
        settings: Settings,
        llm: LLMClientProtocol,
        bb: Blackboard,
        ax_store: Any,
        graph: EngineeringGraphStore,
    ) -> None:
        self.settings = settings
        self.llm = llm
        self.bb = bb
        self.ax = ax_store
        self.graph = graph

    def memory_dir(self, project_id: str) -> Path:
        d = self.bb.project_dir(project_id) / "memory"
        d.mkdir(parents=True, exist_ok=True)
        return d

    def raw_path(self, project_id: str) -> Path:
        return self.memory_dir(project_id) / "slack_raw.md"

    def digest_path(self, project_id: str) -> Path:
        return self.memory_dir(project_id) / "context_digest.md"

    def multimodal_path(self, project_id: str) -> Path:
        return self.memory_dir(project_id) / "multimodal_digest.md"

    def idea_room_path(self, project_id: str) -> Path:
        return self.memory_dir(project_id) / "idea_room.md"

    def ontology_path(self, project_id: str) -> Path:
        return self.memory_dir(project_id) / "ontology.md"

    def _meta_path(self, project_id: str) -> Path:
        return self.memory_dir(project_id) / ".memory_state.json"

    def _load_state(self, project_id: str) -> dict[str, Any]:
        p = self._meta_path(project_id)
        if not p.is_file():
            return {}
        try:
            return json.loads(p.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            return {}

    def _save_state(self, project_id: str, state: dict[str, Any]) -> None:
        try:
            self._meta_path(project_id).write_text(json.dumps(state, ensure_ascii=False, indent=2), encoding="utf-8")
        except OSError:
            pass

    # ------------------------------------------------------------------ 1. 원본 수집
    def append_slack_raw(self, project_id: str, *, speaker: str, text: str, ts: str = "") -> Path:
        """Slack 대화 1건을 `workspace/{pid}/memory/slack_raw.md`에 시간순 누적 기록한다."""
        path = self.raw_path(project_id)
        clean = " ".join((text or "").splitlines()).strip()[:2000]
        if not clean:
            return path
        stamp = ts or datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M")
        line = f"- [{stamp}] **{speaker or '팀원'}**: {clean}\n"
        if not path.exists():
            path.write_text("# Slack 프로젝트 대화 원본 로그\n\n" + line, encoding="utf-8")
        else:
            with path.open("a", encoding="utf-8") as fp:
                fp.write(line)
        return path

    def collect_raw_messages(self, project_id: str) -> list[dict[str, str]]:
        """SQLite(`slack_thread_messages` + `events_log`)에서 프로젝트 대화 원본을 시간순으로 모은다."""
        rows: list[dict[str, str]] = []
        seen: set[str] = set()

        # 1) slack_thread_messages (main 채널 `C...:ts` 및 일반 채널 `C...`)
        try:
            if ":" in project_id:
                ch, tts = project_id.split(":", 1)
                msgs = self.ax.slack_messages(ch, tts)
            else:
                msgs = self.ax._rows(
                    "SELECT * FROM slack_thread_messages WHERE channel = ? ORDER BY ts",
                    (project_id,),
                )
            for m in msgs:
                txt = (m.get("text") or "").strip()
                if not txt:
                    continue
                key = f"{m.get('ts')}:{txt[:80]}"
                if key in seen:
                    continue
                seen.add(key)
                uid = str(m.get("user_id") or "")
                speaker = self.ax.cached_name(uid) or uid or "팀원"
                rows.append({"ts": str(m.get("ts") or ""), "speaker": speaker, "text": txt})
        except Exception:  # noqa: BLE001
            log.debug("slack_thread_messages 조회 실패(%s)", project_id, exc_info=True)

        # 2) Blackboard events_log (대시보드/CLI/Slack 멘션 기록 보충)
        try:
            for e in self.bb.recent_events(project_id, limit=40):
                txt = (e.get("message") or "").strip()
                if not txt:
                    continue
                key = f"ev:{txt[:80]}"
                if key in seen:
                    continue
                seen.add(key)
                try:
                    actor = json.loads(e.get("actor_json") or "{}").get("name") or "팀원"
                except ValueError:
                    actor = "팀원"
                rows.append({"ts": str(e.get("created_at") or "")[:16], "speaker": str(actor), "text": txt})
        except Exception:  # noqa: BLE001
            pass

        return rows

    def sync_raw_markdown(self, project_id: str) -> tuple[str, int]:
        """DB의 Slack/이벤트 대화를 `slack_raw.md`와 동기화하고 (원문 텍스트, 메시지 수)를 반환한다."""
        rows = self.collect_raw_messages(project_id)
        if not rows:
            p = self.raw_path(project_id)
            if p.is_file():
                txt = p.read_text(encoding="utf-8", errors="replace")
                return txt, max(1, txt.count("\n- ["))
            return "", 0
        lines = ["# Slack 프로젝트 대화 원본 로그", ""]
        for r in rows[-120:]:
            clean = " ".join(r["text"].splitlines()).strip()[:1500]
            lines.append(f"- [{r['ts']}] **{r['speaker']}**: {clean}")
        full = "\n".join(lines) + "\n"
        self.raw_path(project_id).write_text(full, encoding="utf-8")
        return full, len(rows)

    # ------------------------------------------------------------------ 2. 멀티모달 입력 `.md` 축약
    async def record_multimodal_file(self, project_id: str, file_path: Path, *, original_name: str = "") -> str:
        """Slack/웹에서 들어온 멀티모달 파일(이미지/PDF/PPT/CSV)을 요약해 `multimodal_digest.md`에 누적한다.
        이미지 분석 시 현재 요청자 컨텍스트를 유지한다."""
        p = Path(file_path)
        if not p.is_file():
            return ""
        name = original_name or p.name
        suffix = p.suffix.lower()
        summary = ""
        if suffix in IMAGE_SUFFIXES:
            try:
                provider, model = self.settings.resolve_vision()
                text, _ = await self.llm.generate_vision(
                    provider, model, IMAGE_DIGEST_PROMPT,
                    f"첨부 이미지 파일명: {name}\n공학 설계에 참고할 핵심 내용을 요약하라.",
                    [p.read_bytes()],
                )
                summary = str(text).strip()[:1600]
            except Exception as exc:  # noqa: BLE001
                log.debug("이미지 멀티모달 요약 생략(%s): %s", name, exc)
                summary = f"(이미지 파일 첨부됨: `{p}` — Vision 요약 생략)"
        elif suffix in (".pdf", ".pptx"):
            from agents.registry import _document_text
            excerpt = _document_text(p, limit=1800)
            summary = excerpt[:1200] if excerpt else f"(문서 파일 첨부됨: `{p}`)"
        elif suffix in (".csv", ".md", ".txt", ".json"):
            summary = p.read_text(encoding="utf-8", errors="replace")[:1200].strip()
        else:
            return ""

        md_path = self.multimodal_path(project_id)
        stamp = datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M")
        entry = f"\n## [{stamp}] {name}\n- 경로: `{p}`\n\n{summary}\n"
        if not md_path.exists():
            md_path.write_text("# 멀티모달 첨부 자료 요약\n" + entry, encoding="utf-8")
        else:
            existing = md_path.read_text(encoding="utf-8", errors="replace")
            if f"] {name}\n" not in existing:
                with md_path.open("a", encoding="utf-8") as fp:
                    fp.write(entry)
        return summary

    # ------------------------------------------------------------------ 3. 팀원 개인 구독 기반 컨텍스트 증류 + 온톨로지 갱신
    async def refresh_context(
        self,
        project_id: str,
        *,
        latest_request: str = "",
        force_distill: bool = False,
    ) -> dict[str, Any]:
        """Slack 대화 원본을 동기화하고, 필요 시 **요청한 팀원의 개인 구독 모델**로 `.md` 축약 및 온톨로지를 갱신한다.
        (`system_scope()`를 호출하지 않으므로 Connect PC / 개인 구독 토큰이 1순위로 소모된다.)"""
        raw_text, msg_count = self.sync_raw_markdown(project_id)
        mode = getattr(self.settings, "context_mode", "auto").lower()
        threshold = int(getattr(self.settings, "context_raw_threshold_chars", RAW_THRESHOLD_CHARS))
        state = self._load_state(project_id)
        prev_count = int(state.get("distilled_msg_count") or 0)

        need_distill = (
            msg_count > 0
            and (
                force_distill
                or (mode == "digest" and msg_count != prev_count)
                or (mode == "auto" and len(raw_text) > threshold and msg_count != prev_count)
                or (msg_count - prev_count >= 3)
            )
        )

        distilled_now = False
        usage: dict[str, Any] = {}
        if need_distill and not self.settings.mock_llm:
            distilled_now, usage = await self._distill_with_personal_llm(project_id, raw_text, latest_request)
            if distilled_now:
                state["distilled_msg_count"] = msg_count
                state["distilled_at"] = datetime.now(timezone.utc).isoformat()
                req = current_requester()
                state["distilled_by"] = req.email if req and not req.system else "system"
                self._save_state(project_id, state)

        # 온톨로지 스냅샷 .md 갱신
        ont_md = self.graph.render_markdown(project_id, latest_request)
        if ont_md:
            self.ontology_path(project_id).write_text(ont_md, encoding="utf-8")

        return {
            "raw_chars": len(raw_text),
            "msg_count": msg_count,
            "distilled": distilled_now,
            "usage": usage,
            "has_digest": self.digest_path(project_id).is_file(),
            "has_multimodal": self.multimodal_path(project_id).is_file(),
            "has_ontology": bool(ont_md),
        }

    async def _distill_with_personal_llm(
        self, project_id: str, raw_text: str, latest_request: str
    ) -> tuple[bool, dict[str, Any]]:
        """주의: 의도적으로 `system_scope()`를 감싸지 않는다.
        요청자(`requester_scope`)가 바인딩되어 있으면 LLMClient._via_worker()가 팀원 개인 구독(Connect PC)을 1순위로 사용한다."""
        prev_digest = ""
        if self.digest_path(project_id).is_file():
            prev_digest = self.digest_path(project_id).read_text(encoding="utf-8", errors="replace")[:3500]
        mm_text = ""
        if self.multimodal_path(project_id).is_file():
            mm_text = self.multimodal_path(project_id).read_text(encoding="utf-8", errors="replace")[-2500:]

        user_prompt = (
            (f"<previous_digest>\n{prev_digest}\n</previous_digest>\n\n" if prev_digest else "")
            + f"<slack_conversation>\n{raw_text[-12000:]}\n</slack_conversation>\n\n"
            + (f"<multimodal_digest>\n{mm_text}\n</multimodal_digest>\n\n" if mm_text else "")
            + (f"<latest_request>\n{latest_request[:800]}\n</latest_request>" if latest_request else "")
        )
        try:
            provider = self.settings.resolve_provider("openai")
            model = self.settings.model_for(provider)
            out, usage = await self.llm.generate_structured(
                provider, model, MEMORY_DISTILL_PROMPT, user_prompt, ProjectContextDigestLLM
            )
        except Exception as exc:  # noqa: BLE001
            log.warning("프로젝트 컨텍스트 증류 실패(%s), 원본 유지: %s", project_id, exc)
            return False, {}

        md_lines = ["# 프로젝트 Slack 대화 맥락 요약 (context_digest)", "", out.summary_markdown.strip()]
        if out.decisions:
            md_lines += ["", "## 확정된 결정 사항"] + [f"- {d}" for d in out.decisions[:12]]
        if out.open_questions:
            md_lines += ["", "## 미해결 쟁점 · 확인 필요"] + [f"- {q}" for q in out.open_questions[:8]]
        self.digest_path(project_id).write_text("\n".join(md_lines).strip() + "\n", encoding="utf-8")

        if out.ontology and (out.ontology.entities or out.ontology.relations):
            self.graph.apply_patch(project_id, out.ontology, default_source="Slack 대화")
        return True, usage

    # ------------------------------------------------------------------ 4. 에이전트·라우터·리뷰어 주입 블록
    def build_context_block(self, project_id: str, query_text: str = "") -> tuple[str, str]:
        """(project_memory_xml, engineering_ontology_xml) 쌍을 반환한다.
        - `raw` 모드 또는 짧은 대화 → `slack_raw.md` 원본 그대로 주입
        - `digest` 모드 또는 긴 대화 → `context_digest.md` + 최근 원문 10줄 주입
        - `multimodal_digest.md`가 있으면 함께 주입"""
        raw_text, _ = self.sync_raw_markdown(project_id)
        mode = getattr(self.settings, "context_mode", "auto").lower()
        threshold = int(getattr(self.settings, "context_raw_threshold_chars", RAW_THRESHOLD_CHARS))

        mem_parts: list[str] = []
        dp = self.digest_path(project_id)
        use_digest = dp.is_file() and (mode == "digest" or (mode == "auto" and len(raw_text) > threshold))
        if use_digest:
            digest = dp.read_text(encoding="utf-8", errors="replace").strip()
            mem_parts.append(digest[:3500])
            recent_lines = [ln for ln in raw_text.splitlines() if ln.startswith("- [")][-10:]
            if recent_lines:
                mem_parts.append("### 최근 Slack 원문 (최신 10건)\n" + "\n".join(recent_lines))
        elif raw_text.strip():
            mem_parts.append(raw_text.strip()[-4500:])

        ip = self.idea_room_path(project_id)  # 1.11.0 / Engine 2.4.1: 아이디어방 제안서 · 팀원 자유의견(개인 AI 정리)
        if ip.is_file():
            idea = ip.read_text(encoding="utf-8", errors="replace").strip()
            if idea:
                mem_parts.append(idea[:2500])

        mp = self.multimodal_path(project_id)
        if mp.is_file():
            mm = mp.read_text(encoding="utf-8", errors="replace").strip()
            if mm:
                mem_parts.append(mm[-2200:])

        memory_xml = ""
        if mem_parts:
            body = "\n\n".join(mem_parts)[:MAX_INJECT_CHARS]
            memory_xml = (
                "<project_memory>\n"
                "팀원들이 Slack에서 나눈 프로젝트 대화(원본 또는 .md 축약본), 아이디어방 제안서 · 자유의견, 멀티모달 자료 요약이다.\n"
                "이미 합의된 소자·파라미터·제약·방향성을 반드시 반영하고, 결정된 내용을 무시하지 마라.\n"
                + body
                + "\n</project_memory>"
            )

        ont_md = self.graph.render_markdown(project_id, query_text)
        if ont_md:
            try:
                self.ontology_path(project_id).write_text(ont_md, encoding="utf-8")
            except OSError:
                pass
        ontology_xml = (
            "<engineering_ontology>\n"
            "이 프로젝트의 부품·토폴로지·파라미터·소재·제약 간 의존 관계와 변경 시 연쇄 영향 그래프다.\n"
            "소자나 토폴로지를 바꿀 때 아래 연결된 하위 노드(HW/ME/FW/열/제어)에 미치는 영향을 반드시 함께 검토하라.\n"
            + ont_md[:3500]
            + "\n</engineering_ontology>"
        ) if ont_md else ""

        return memory_xml, ontology_xml
