"""템플릿 기반 PPT 빌더 & Visual QA MCP 서버 (명세서 v0.2 5장).

    python mcp_servers/ppt_builder_server.py   # stdio MCP 서버로 실행 (보통 core/mcp_client.py 가 자동 실행)

1. SlideDeckSpec JSON → matplotlib 차트(300dpi) → python-pptx 로 템플릿 슬롯 주입 (+발표자 노트)
2. Visual QA: 슬라이드 PNG (Windows PowerPoint COM → LibreOffice) → Vision 모델이 넘침/겹침/여백 검수
   PNG 를 만들 수 없으면 0토큰 텍스트 넘침 휴리스틱만 사용
3. 문제 슬라이드는 폰트 1.5pt 축소 → 불릿 축약 순으로 최대 2회 자동 수정 후 재렌더링
"""
from __future__ import annotations

import asyncio
import hashlib
import json
import logging
import re
import sys
from datetime import datetime
from pathlib import Path
from typing import Any, Literal, Optional

from pydantic import BaseModel, Field

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from core.blackboard import safe_name  # noqa: E402
from core.config import Settings, load_settings  # noqa: E402
from core.llm_clients import LLMClientProtocol  # noqa: E402
from core.schemas import SlideDeckSpec  # noqa: E402
from mcp_servers.ppt_render import export_slides_png, render_deck, shorten  # noqa: E402

log = logging.getLogger("rdax.ppt_server")

FONT_STEP = 1.5
QA_CONCURRENCY = 4

QA_PROMPT = """\
너는 경영진 보고용 슬라이드의 시각 품질 검수자다. 이미지는 16:9 슬라이드 한 장이다.
아래 4가지만 검사하라. 사소한 취향 문제는 무시한다.
1. overflow: 텍스트가 도형/표 칸/슬라이드 밖으로 넘치거나 잘림
2. overlap: 텍스트와 표/차트/도형이 겹침
3. whitespace: 한쪽이 거의 비어 있는 등 심각한 여백 불균형
4. label: 차트 축 이름·단위·범례가 세로로 쪼개지거나 글자가 깨져 읽기 어려움
description 에는 어느 위치(제목/표/차트/좌측 본문 등)의 무엇이 문제인지 한 문장으로 쓴다.
문제가 없으면 passed=true, issues=[] 로 답한다."""


class SlideQAIssue(BaseModel):
    type: Literal["overflow", "overlap", "whitespace", "label"]
    description: str


class SlideQALLM(BaseModel):
    passed: bool
    issues: list[SlideQAIssue] = Field(default_factory=list)


QA_STAGES = ("storyboard", "pptx_built", "ooxml_geometry", "numeric_grounded", "png_rendered", "vision_qa",
             "external_sanitized")
QA_STATE_VALUES = ("pass", "fail", "not_run", "error", "not_applicable")


# 글자 크기 축소로 고칠 수 없는 문제 (자동 수정 대상 제외)
NOT_FONT_FIXABLE = ("overlap:", "off_slide:", "unbound_pass_claim", "verdict_mismatch", "number_mismatch",
                    "vision_error", "render:", "storyboard:")


def overall_qa(states: dict[str, str]) -> str:
    """7단계 독립 검수 상태 → passed / failed / unverified. 오류 · 미실행은 통과가 아니다 (P01)."""
    vals = [states.get(k, "not_run") for k in QA_STAGES if states.get(k) != "not_applicable"]
    if any(v == "fail" for v in vals):
        return "failed"  # 확인된 결함
    # 오류 · 미실행은 결함도 통과도 아니다 → 미검수
    if any(v != "pass" for v in vals):
        return "unverified"
    return "passed"


# 근거가 없을 뿐 규칙 위반은 아닌 스토리보드 사유 → 미검수 (나머지 사유는 미통과)
MISSING_EVIDENCE = ("figure_missing", "figure_file_missing", "figure_registry_unavailable")


def storyboard_state(issues: dict[int, list[str]]) -> str:
    flat = [i for iss in issues.values() for i in iss]
    if not flat:
        return "pass"
    if any(not i.startswith(MISSING_EVIDENCE) for i in flat):
        return "fail"
    return "not_run"


def _spec_path(pptx_path: Path) -> Path:
    return pptx_path.with_name(pptx_path.stem + ".spec.json")


class PptBuilderService:
    def __init__(self, settings: Settings, llm: Optional[LLMClientProtocol] = None):
        self.settings = settings
        if llm is None:
            from core.engine import build_llm
            llm = build_llm(settings)
        self.llm = llm
        self._figures: Any = None

    @property
    def figures(self) -> Any:
        """그림 등록부 (엔진 · 실험 판정기 · RAG 와 같은 DB). 열 수 없으면 None → 그림 참조는 모두 거절된다."""
        if self._figures is None:
            try:
                from core.figure_registry import FigureRegistry

                self._figures = FigureRegistry(self.settings.db_path)
            except Exception:  # noqa: BLE001
                log.warning("그림 등록부를 열 수 없습니다", exc_info=True)
                self._figures = False
        return self._figures or None

    async def _vision_qa(self, pngs: dict[int, Path]) -> tuple[dict[int, list[str]], list[dict[str, Any]], str]:
        """(슬라이드 번호 → 문제 목록, 사용량, 상태). 상태: pass · fail · not_run · error.
        코어 PR 4: Vision 예외를 통과로 처리하지 않는다."""
        if not pngs:
            return {}, [], "not_run"
        try:
            provider, model = self.settings.resolve_vision()
        except RuntimeError:
            return {}, [], "not_run"
        sem = asyncio.Semaphore(QA_CONCURRENCY)
        usages: list[dict[str, Any]] = []
        errors: list[int] = []

        async def check(no: int, png: Path) -> tuple[int, list[str]]:
            async with sem:
                try:
                    res, usage = await self.llm.generate_vision(
                        provider, model, QA_PROMPT, f"{no}번 슬라이드를 검수하라.", [png.read_bytes()], SlideQALLM)
                    usages.append(usage)
                except Exception as exc:  # noqa: BLE001
                    log.warning("슬라이드 %d Vision QA 오류(미검수로 유지): %s", no, exc)
                    errors.append(no)
                    return no, [f"vision_error: {type(exc).__name__}"]
            if res.passed and not res.issues:
                return no, []
            return no, [f"{i.type}: {i.description}" for i in res.issues] or ["vision: 품질 문제"]

        results = await asyncio.gather(*[check(no, p) for no, p in pngs.items()])
        issues = {no: iss for no, iss in results if iss}
        state = "error" if errors else ("fail" if issues else "pass")
        return issues, usages, state

    # ------------------------------------------------------------------ 그림 화이트리스트
    def _prepare_deck(self, deck: SlideDeckSpec, project_id: str, roots: list[Path]
                      ) -> tuple[dict[int, list[str]], dict[int, list[str]], dict[int, list[dict[str, Any]]], set[str]]:
        """등록 그림 ID 만 슬라이드에 들어가게 덱을 고친다 (제자리 수정).
        반환: (스토리보드 문제, 장별 그림 ID, 장별 측정값, 대외 허용 그림 해시)."""
        from mcp_servers.ppt_render import _resolve_safe_image_path

        reg = self.figures
        issues: dict[int, list[str]] = {}
        bindings: dict[int, list[str]] = {}
        metrics: dict[int, list[dict[str, Any]]] = {}
        external_ok: set[str] = set()

        def drop(item: Any, reason: str) -> None:
            issues.setdefault(item.slide_no, []).append(reason)
            item.image_path = ""
            if item.layout_type == "visual_figure":
                item.chart_spec = None  # 그림이 없을 때 LLM 수치로 대신 그리지 않는다
                item.image_caption = f"결과 그림 미확보 ({reason}) · 시험 계획 단계"

        for item in deck.slides:
            fig: Optional[dict[str, Any]] = None
            if item.figure_id:
                if reg is None:
                    drop(item, "figure_registry_unavailable")
                    continue
                path, reason = reg.resolve(item.figure_id, project_id)
                if path is None:
                    succ = reg.successor(item.figure_id) if reason == "figure_superseded" else None
                    drop(item, f"{reason}:{item.figure_id}" + (f"→{succ}" if succ else ""))
                    continue
                fig = reg.get(item.figure_id)
                item.image_path = str(path)
            elif item.image_path.strip():
                resolved = _resolve_safe_image_path(item.image_path, roots)
                fig = reg.find_by_path(project_id, resolved) if (reg is not None and resolved is not None) else None
                if fig is None:
                    drop(item, f"unregistered_image:{Path(item.image_path).name}")
                    continue
                item.figure_id = fig["figure_id"]
                item.image_path = str(resolved)
            elif item.layout_type == "visual_figure" and item.chart_spec is None:
                issues.setdefault(item.slide_no, []).append("figure_missing: 결과 그림 없음 (시험 계획 단계로 표시)")
            if fig is not None:
                bindings[item.slide_no] = [fig["figure_id"]]
                if fig.get("metrics"):
                    metrics[item.slide_no] = [fig["metrics"]]
                if fig.get("disclosure_scope") == "external_ok":
                    external_ok.add(fig["sha256"])
        return issues, bindings, metrics, external_ok

    def _paths(self, project_id: str, output_filename: str) -> tuple[Path, Path, Path, Path, list[Path]]:
        name = safe_name(Path(output_filename).name)
        if not name.lower().endswith(".pptx"):
            name += ".pptx"
        proj_dir = self.settings.workspace_dir / safe_name(project_id)
        roots = [proj_dir, self.settings.workspace_dir / "GLOBAL"]
        return proj_dir, proj_dir / "outputs" / name, proj_dir / "charts", proj_dir / "qa" / Path(name).stem, roots

    async def _render_checks(self, out_path: Path, qa_dir: Path, slide_order: list[int],
                             slide_metrics: dict[int, list[dict[str, Any]]], do_qa: bool,
                             skip_vision: set[int], only: Optional[set[int]] = None
                             ) -> tuple[dict[str, Any], dict[int, list[str]], str, str, str, list[dict[str, Any]]]:
        """결정적 감사 → PNG → Vision. 반환: (감사 결과, Vision 문제, png 상태, vision 상태, 렌더 방식, 사용량)."""
        from mcp_servers.ppt_audit import audit_pptx, blank_pngs

        by_pos = {pos: slide_metrics.get(no, []) for pos, no in enumerate(slide_order, start=1)}
        audit = await asyncio.to_thread(audit_pptx, out_path, by_pos)
        if not do_qa:
            return audit, {}, "not_run", "not_run", "disabled", []
        pngs, method = await asyncio.to_thread(export_slides_png, out_path, qa_dir)
        if not pngs:
            return audit, {}, ("not_run" if method == "none" else "error"), "not_run", method, []
        png_state = "pass"
        if len(pngs) != len(slide_order):
            png_state = "fail"
            audit.setdefault("render", {})["count"] = f"PNG {len(pngs)}장 / 슬라이드 {len(slide_order)}장"
        blanks = blank_pngs(pngs)
        if blanks:
            png_state = "fail"
            audit.setdefault("render", {})["blank"] = [slide_order[i] for i in blanks if i < len(slide_order)]
        numbered = {no: png for no, png in zip(slide_order, pngs)}
        skip_vision = set(skip_vision) | set(self._audit_issues(audit, slide_order))
        targets = {no: p for no, p in numbered.items() if no not in skip_vision and (only is None or no in only)}
        v_issues, usages, v_state = await self._vision_qa(targets)
        if v_state == "pass" and any(no in skip_vision for no in numbered if only is None or no in only):
            v_state = "not_run"  # 결정적 감사에서 걸린 장은 Vision 을 부르지 않았다 → 전 장 통과로 볼 수 없다
        return audit, v_issues, png_state, v_state, method, usages

    @staticmethod
    def _audit_issues(audit: dict[str, Any], slide_order: list[int]) -> dict[int, list[str]]:
        out: dict[int, list[str]] = {}
        for key in ("geometry", "overflow", "grounding"):
            for pos, iss in (audit.get(key) or {}).items():
                if 0 < int(pos) <= len(slide_order):
                    out.setdefault(slide_order[int(pos) - 1], []).extend(iss)
        for no in (audit.get("render") or {}).get("blank", []):
            out.setdefault(no, []).append("render: 빈 장(표준편차 ≤ 5)")
        return out

    def _external_copy(self, out_path: Path, allowed: set[str]) -> tuple[str, dict[str, Any]]:
        from mcp_servers.ppt_merge import sanitize_external

        ext = out_path.with_name(out_path.stem + "_external.pptx")
        try:
            rep = sanitize_external(out_path, ext, lambda sha: sha in allowed)
        except Exception as exc:  # noqa: BLE001
            log.exception("대외 공유본 정화 실패")
            return "error", {"error": str(exc)}
        return ("pass" if not rep["violations"] else "fail"), rep

    async def build_presentation(self, deck_spec_json: str, project_id: str,
                                 output_filename: str = "exec_pitch_v1.pptx",
                                 enable_visual_qa: bool = True, *, visibility: str = "internal",
                                 stage_id: str = "", stage_title: str = "") -> dict[str, Any]:
        from mcp_servers.ppt_merge import manifest_entries

        deck = SlideDeckSpec.model_validate_json(deck_spec_json) if isinstance(deck_spec_json, str) \
            else SlideDeckSpec.model_validate(deck_spec_json)
        if not deck.slides:
            raise ValueError("slides 가 비어 있습니다.")
        if visibility not in ("internal", "external"):
            raise ValueError("visibility 는 internal 또는 external 입니다.")
        proj_dir, out_path, chart_dir, qa_dir, roots = self._paths(project_id, output_filename)
        template = self.settings.template_path if self.settings.template_path.exists() else None
        if template is None:
            log.warning("템플릿이 없어 기본 빈 프레젠테이션을 사용합니다: %s", self.settings.template_path)

        story_issues, bindings, slide_metrics, external_ok = self._prepare_deck(deck, project_id, roots)
        slide_order = [s.slide_no for s in sorted(deck.slides, key=lambda s: s.slide_no)]
        states: dict[str, str] = {k: "not_run" for k in QA_STAGES}
        states["storyboard"] = storyboard_state(story_issues)
        states["external_sanitized"] = "not_applicable" if visibility == "internal" else "not_run"

        font_deltas: dict[int, float] = {}
        fix_log: list[dict[str, Any]] = []
        usages: list[dict[str, Any]] = []
        render_method = "none"
        problems: dict[int, list[str]] = {}
        do_qa = enable_visual_qa and self.settings.ppt_visual_qa
        max_fix = self.settings.ppt_qa_max_fix
        recheck: Optional[set[int]] = None  # None 이면 전체 검수
        audit: dict[str, Any] = {}
        infos: list[Any] = []

        for attempt in range(max_fix + 1):
            try:
                infos = await asyncio.to_thread(
                    render_deck, deck, out_path, template, chart_dir, font_deltas, project_id, roots
                )
            except Exception as exc:  # noqa: BLE001
                log.exception("PPTX 생성 실패")
                states["pptx_built"] = "error"
                return {"pptx_path": "", "qa_passed": False, "qa_status": "failed", "qa_states": states,
                        "error": str(exc), "slide_count": len(deck.slides), "qa_fix_log": fix_log,
                        "remaining_issues": {}, "render_method": render_method, "llm_tokens": 0}
            states["pptx_built"] = "pass"
            # 1) 0토큰 결정적 감사 (기하 · TrueType 넘침 · 수치 근거) → 문제 없는 장만 Vision
            heur = {i.slide_no: [f"overflow(추정): {', '.join(i.overflow)}"] for i in infos if i.overflow}
            audit, v_issues, png_state, v_state, render_method, u = await self._render_checks(
                out_path, qa_dir / f"try{attempt}", slide_order, slide_metrics, do_qa,
                skip_vision=set(heur), only=recheck)
            usages.extend(u)
            det = self._audit_issues(audit, slide_order)
            problems = {}
            for src in (heur, det, v_issues):
                for no, iss in src.items():
                    problems.setdefault(no, []).extend(iss)
            states["ooxml_geometry"] = "fail" if (audit.get("geometry") or audit.get("overflow")) else "pass"
            states["numeric_grounded"] = "fail" if audit.get("grounding") else "pass"
            states["png_rendered"], states["vision_qa"] = png_state, v_state
            fixable = {no: iss for no, iss in problems.items() if any(not i.startswith(NOT_FONT_FIXABLE) for i in iss)}
            if not fixable or attempt == max_fix:
                break
            # 2) 자동 수정: 1회차 폰트 축소, 2회차부터 불릿 축약 + 추가 축소
            for no, issues in fixable.items():
                font_deltas[no] = font_deltas.get(no, 0.0) - FONT_STEP
                action = f"본문 폰트 {FONT_STEP}pt 축소 (누적 {font_deltas[no]}pt)"
                if attempt >= 1:
                    for item in deck.slides:
                        if item.slide_no == no:
                            item.bullets = [shorten(b, 30) for b in item.bullets]
                    action += " + 불릿 핵심어 축약"
                fix_log.append({"attempt": attempt + 1, "slide_no": no, "issues": issues, "action": action})
            recheck = set(fixable)

        for no, iss in story_issues.items():
            problems.setdefault(no, [])[:0] = [f"storyboard: {i}" for i in iss]
        ext_path, ext_report = "", {}
        if visibility == "external":
            allowed = set(external_ok)
            from core.figure_registry import file_sha256

            allowed |= {file_sha256(Path(i.chart_png)) for i in infos if i.chart_png and Path(i.chart_png).is_file()}
            states["external_sanitized"], ext_report = await asyncio.to_thread(self._external_copy, out_path, allowed)
            ext_path = ext_report.get("path", "")
        status = overall_qa(states)
        deck_id = ""
        _spec_path(out_path).write_text(deck.model_dump_json(indent=1), encoding="utf-8")
        reg = self.figures
        if reg is not None:
            try:
                keys = [str(n) for n in slide_order]
                rows = await asyncio.to_thread(manifest_entries, out_path, keys, slide_order,
                                               {str(k): v for k, v in bindings.items()})
                spec_sha = hashlib.sha256(deck.model_dump_json().encode()).hexdigest()
                deck_id = reg.save_deck(project_id, out_path, rows, spec_sha256=spec_sha, stage_id=stage_id,
                                        stage_title=stage_title, visibility=visibility,
                                        qa={"status": status, "states": states})
            except Exception:  # noqa: BLE001
                log.warning("슬라이드 매니페스트 저장 실패", exc_info=True)

        return {
            "pptx_path": str(out_path),
            "qa_passed": status == "passed",
            "qa_status": status,
            "qa_states": states,
            "qa_fix_log": fix_log,
            "remaining_issues": {str(k): v for k, v in sorted(problems.items())},
            "slide_count": len(deck.slides),
            "render_method": render_method if do_qa else "disabled",
            "text_metric": audit.get("text_metric", ""),
            "qa_dir": str(qa_dir) if do_qa and qa_dir.exists() else "",
            "template": str(template) if template else "",
            "deck_id": deck_id,
            "figure_bindings": {str(k): v for k, v in bindings.items()},
            "stage_id": stage_id,
            "external_pptx_path": ext_path,
            "external_report": ext_report,
            "llm_tokens": sum(u.get("input_tokens", 0) + u.get("output_tokens", 0) for u in usages),
        }

    # ------------------------------------------------------------------ 3-Way 부분 정정 (P02)
    async def update_presentation_slides(self, project_id: str, deck_spec_json: str, slide_nos: list[int],
                                         deck_id: str = "", base_pptx_path: str = "", output_filename: str = "",
                                         enable_visual_qa: bool = True) -> dict[str, Any]:
        """지정한 장만 다시 그린다. 손대지 않은 장은 그대로 두고, 수동 편집된 대상 장은 보존 + `Nb (AX 정정안)` 을 덧붙인다."""
        from mcp_servers.ppt_merge import partial_update
        from mcp_servers.ppt_render import render_slide

        reg = self.figures
        if reg is None:
            raise RuntimeError("그림 등록부를 열 수 없어 부분 정정을 할 수 없습니다.")
        deck = SlideDeckSpec.model_validate_json(deck_spec_json) if isinstance(deck_spec_json, str) \
            else SlideDeckSpec.model_validate(deck_spec_json)
        manifest = reg.get_deck(deck_id) if deck_id else reg.latest_deck(project_id)
        if manifest is None or manifest["project_id"] != project_id:
            raise ValueError("이 과제의 슬라이드 매니페스트가 없습니다. 전체 생성을 먼저 하십시오.")
        proj_dir = (self.settings.workspace_dir / safe_name(project_id)).resolve()
        base = Path(base_pptx_path or manifest["pptx_path"]).resolve()
        if not base.is_file() or not base.is_relative_to(proj_dir) or base.suffix.lower() != ".pptx":
            raise ValueError("기준 PPTX 는 이 과제 작업 폴더 안의 .pptx 파일이어야 합니다.")
        stem = re.sub(r"_r\d{8}_\d{6}(_\d+)?$", "", Path(manifest["pptx_path"]).stem)
        name = output_filename or f"{stem}_r{datetime.now().strftime('%Y%m%d_%H%M%S')}.pptx"
        _, out_path, chart_dir, qa_dir, roots = self._paths(project_id, name)
        n = 2
        while out_path.exists() and not output_filename:  # 같은 초에 두 번 정정해도 이전 결과를 덮지 않는다
            _, out_path, chart_dir, qa_dir, roots = self._paths(project_id, f"{Path(name).stem}_{n}.pptx")
            n += 1
        if out_path.resolve() == base:
            raise ValueError("기준 PPTX 를 덮어쓰지 않습니다. 다른 파일 이름을 쓰십시오.")

        story_issues, bindings, slide_metrics, _ = self._prepare_deck(deck, project_id, roots)
        targets = sorted(set(int(n) for n in slide_nos))

        def render_one(prs: Any, item: Any, page: int) -> Any:
            return render_slide(prs, item, deck, chart_dir, page, 0.0, project_id, allowed_image_roots=roots)

        result = await asyncio.to_thread(partial_update, base, out_path, manifest, deck, targets, render_one, bindings)
        reg_rows = result["manifest"]
        keys_order = [r["slide_key"] for r in reg_rows]
        touched = {str(t) for t in result["replaced"]} | set(result["inserted"])
        pseudo_order = list(range(1, len(reg_rows) + 1))
        # 수치 근거 · Vision 은 새로 그린 장만, 기하 · 넘침 감사는 결과 파일 전체
        by_pos = {i: (slide_metrics.get(r["slide_no"], []) if r["slide_key"] in touched else [])
                  for i, r in enumerate(reg_rows, start=1)}
        touched_pos = {i for i, r in enumerate(reg_rows, start=1) if r["slide_key"] in touched}
        do_qa = enable_visual_qa and self.settings.ppt_visual_qa
        audit, v_issues, png_state, v_state, method, usages = await self._render_checks(
            out_path, qa_dir / "partial", pseudo_order, by_pos, do_qa, skip_vision=set(), only=touched_pos)
        for k in ("geometry", "overflow", "grounding"):  # 보존한 수동 편집 장은 사용자 책임 영역
            audit[k] = {p: v for p, v in (audit.get(k) or {}).items() if int(p) in touched_pos}
        det = self._audit_issues(audit, pseudo_order)
        states = {k: "not_run" for k in QA_STAGES}
        target_story = {n: i for n, i in story_issues.items() if n in targets}
        states["storyboard"] = storyboard_state(target_story)
        if result["skipped"] and states["storyboard"] == "pass":
            states["storyboard"] = "not_run"  # 지정 장 일부를 갱신하지 못함 (사용자 삭제 등) → 미검수
        states["pptx_built"] = "pass"
        states["ooxml_geometry"] = "fail" if (audit.get("geometry") or audit.get("overflow")) else "pass"
        states["numeric_grounded"] = "fail" if audit.get("grounding") else "pass"
        states["png_rendered"], states["vision_qa"] = png_state, v_state
        states["external_sanitized"] = "not_applicable"
        status = overall_qa(states)
        remaining: dict[str, list[str]] = {}
        for pos, iss in list(det.items()) + list(v_issues.items()):
            remaining.setdefault(keys_order[pos - 1], []).extend(iss)
        for n, iss in target_story.items():
            remaining.setdefault(str(n), []).extend(f"storyboard: {i}" for i in iss)
        new_deck = reg.save_deck(project_id, out_path, reg_rows, parent_deck=manifest["deck_id"],
                                 stage_id=manifest.get("stage_id", ""), stage_title=manifest.get("stage_title", ""),
                                 qa={"status": status, "states": states})
        _spec_path(out_path).write_text(deck.model_dump_json(indent=1), encoding="utf-8")
        report_path = out_path.with_name(out_path.stem + "_diff.md")
        lines = [f"# 부분 정정 보고 — {out_path.name}", "", f"- 기준: {base.name}",
                 f"- 교체한 장: {', '.join(f'#{n}' for n in result['replaced']) or '없음'}",
                 f"- 수동 편집 보존 + 정정안 삽입: {', '.join(result['inserted']) or '없음'}",
                 f"- 그대로 둔 장: {len(result['preserved'])}장"]
        for sk in result["skipped"]:
            lines.append(f"- 건너뜀: #{sk['slide_no']} ({sk['reason']})")
        for key, diff in result["diffs"].items():
            lines += ["", f"## {key} (AX 정정안) 과 현재본의 차이", "", "```diff", *diff, "```"]
        report_path.write_text("\n".join(lines) + "\n", encoding="utf-8")
        return {
            "pptx_path": str(out_path), "base_pptx_path": str(base), "deck_id": new_deck,
            "parent_deck_id": manifest["deck_id"], "replaced": result["replaced"], "inserted": result["inserted"],
            "preserved": result["preserved"], "skipped": result["skipped"], "diffs": result["diffs"],
            "diff_report_path": str(report_path), "qa_passed": status == "passed", "qa_status": status,
            "qa_states": states, "remaining_issues": remaining, "qa_fix_log": [],
            "slide_count": len(reg_rows), "render_method": method if do_qa else "disabled",
            "text_metric": audit.get("text_metric", ""),
            "llm_tokens": sum(u.get("input_tokens", 0) + u.get("output_tokens", 0) for u in usages),
        }

    async def refresh_presentation_figures(self, project_id: str, deck_id: str = "",
                                           enable_visual_qa: bool = True) -> dict[str, Any]:
        """측정값 정정 등으로 새 판이 생긴 그림에 묶인 장만 새 그림으로 다시 그린다."""
        reg = self.figures
        if reg is None:
            raise RuntimeError("그림 등록부를 열 수 없습니다.")
        manifest = reg.get_deck(deck_id) if deck_id else reg.latest_deck(project_id)
        if manifest is None or manifest["project_id"] != project_id:
            raise ValueError("이 과제의 슬라이드 매니페스트가 없습니다.")
        stale = reg.stale_slides(manifest["deck_id"])
        spec_file = _spec_path(Path(manifest["pptx_path"]))
        if not stale:
            return {"updated": False, "stale": {}, "deck_id": manifest["deck_id"], "pptx_path": manifest["pptx_path"]}
        if not spec_file.is_file():
            raise ValueError("덱 스펙 파일이 없어 그림을 갱신할 수 없습니다.")
        deck = SlideDeckSpec.model_validate_json(spec_file.read_text(encoding="utf-8"))
        targets: list[int] = []
        for key, mapping in stale.items():
            row = next(r for r in manifest["slides"] if r["slide_key"] == key)
            for item in deck.slides:
                if item.slide_no == row["slide_no"] and item.figure_id in mapping and mapping[item.figure_id]:
                    item.figure_id = mapping[item.figure_id]
                    item.image_path = ""
                    targets.append(item.slide_no)
        if not targets:
            return {"updated": False, "stale": stale, "deck_id": manifest["deck_id"], "pptx_path": manifest["pptx_path"],
                    "reason": "새 판 그림이 없습니다 (원천 삭제 또는 철회)"}
        res = await self.update_presentation_slides(project_id, deck.model_dump_json(), targets,
                                                    deck_id=manifest["deck_id"], enable_visual_qa=enable_visual_qa)
        return {"updated": True, "stale": stale, **res}


# ======================================================================= MCP 서버
_service: Optional[PptBuilderService] = None


def get_service() -> PptBuilderService:
    global _service
    if _service is None:
        settings = load_settings()
        settings.ensure_dirs()
        _service = PptBuilderService(settings)
    return _service


def set_service(service: Optional[PptBuilderService]) -> None:
    global _service
    _service = service


def build_server() -> Any:
    from fastmcp import FastMCP

    mcp = FastMCP("rd-ax-ppt-builder")

    @mcp.tool
    async def build_presentation(deck_spec_json: str, project_id: str, output_filename: str = "exec_pitch_v1.pptx",
                                 enable_visual_qa: bool = True, visibility: str = "internal", stage_id: str = "",
                                 stage_title: str = "") -> dict:
        """SlideDeckSpec JSON 으로 템플릿 기반 .pptx 를 만들고 Visual QA(최대 2회 자동 수정)를 수행한다."""
        return await get_service().build_presentation(deck_spec_json, project_id, output_filename, enable_visual_qa,
                                                      visibility=visibility, stage_id=stage_id, stage_title=stage_title)

    @mcp.tool
    async def update_presentation_slides(project_id: str, deck_spec_json: str, slide_nos: list[int],
                                         deck_id: str = "", base_pptx_path: str = "",
                                         enable_visual_qa: bool = True) -> dict:
        """3-Way 부분 정정: 지정 장만 다시 그리고, 수동 편집된 장은 보존 + `Nb (AX 정정안)` 을 덧붙인다."""
        return await get_service().update_presentation_slides(project_id, deck_spec_json, slide_nos, deck_id,
                                                              base_pptx_path, "", enable_visual_qa)

    @mcp.tool
    async def refresh_presentation_figures(project_id: str, deck_id: str = "", enable_visual_qa: bool = True) -> dict:
        """새 판이 생긴 그림(측정값 정정 등)에 묶인 장만 다시 그린다."""
        return await get_service().refresh_presentation_figures(project_id, deck_id, enable_visual_qa)

    return mcp


mcp = build_server()


if __name__ == "__main__":
    # stdio (기본) 또는 --http --port 8002 (v0.4 HTTP 상주 모드)
    from mcp_servers.http_runner import serve

    serve(mcp, default_port=8002)
