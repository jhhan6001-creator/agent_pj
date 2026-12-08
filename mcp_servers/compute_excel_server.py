"""엔지니어링 계산 & 프로토타입 WBS 엑셀 MCP 서버 (명세서 v0.3 5장).

    python mcp_servers/compute_excel_server.py   # stdio MCP 서버 (보통 core/mcp_client.py 가 자동 실행)

도구
- run_engineering_calc: BOM 합산, 배터리 사용시간, 소비전력, 예산 초과율 등을 제한된 계산기로 정확히 계산
- generate_wbs_excel : PrototypeWBS JSON → 간트차트 + 예산/KPI 요약 2개 시트 .xlsx
"""
from __future__ import annotations

import json
import logging
import sys
from pathlib import Path
from typing import Any, Optional

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from core.blackboard import safe_name  # noqa: E402
from core.config import Settings, load_settings  # noqa: E402
from core.safe_calc import safe_calculate  # noqa: E402
from core.schemas import PoCCharter, PrototypeWBS  # noqa: E402

log = logging.getLogger("rdax.compute")

FONT = "Malgun Gothic"
NAVY = "1B2A4A"
HEADER_FONT = "FFFFFF"
DISCIPLINE_COLORS = {  # 직군별 파스텔
    "HW": "BFDBFE",       # 파랑
    "FW": "BBF7D0",       # 초록
    "ME": "FED7AA",       # 주황
    "Planner": "DDD6FE",  # 보라
    "Common": "E2E8F0",   # 회색
}
PHASE_LABELS = {
    "Benchtop_PoC": "Benchtop PoC",
    "Working_Mockup": "Working Mockup",
    "Validation_Demo": "검증·시연",
}
BASE_COLUMNS = ["ID", "단계(Phase)", "담당직군", "작업명", "핵심 산출물", "예상비용(원)", "선행작업"]
MAX_WEEKS = 104


def build_wbs_workbook(wbs: PrototypeWBS, out_path: Path, charter: Optional[PoCCharter] = None) -> dict[str, Any]:
    from openpyxl import Workbook
    from openpyxl.styles import Alignment, Border, Font, PatternFill, Side
    from openpyxl.utils import get_column_letter

    thin = Side(style="thin", color="CBD5E1")
    border = Border(left=thin, right=thin, top=thin, bottom=thin)
    head_fill = PatternFill("solid", fgColor=NAVY)
    head_font = Font(name=FONT, bold=True, color=HEADER_FONT)
    body_font = Font(name=FONT, size=10)
    bold = Font(name=FONT, size=10, bold=True)
    center = Alignment(horizontal="center", vertical="center", wrap_text=True)
    wrap = Alignment(vertical="center", wrap_text=True)

    tasks = sorted(wbs.tasks, key=lambda t: (t.start_week, t.task_id))
    last_week = max([t.start_week + max(t.duration_weeks, 1) - 1 for t in tasks] + [wbs.total_weeks, 1])
    weeks = min(last_week, MAX_WEEKS)

    wb = Workbook()
    ws = wb.active
    ws.title = "WBS_간트차트"
    ws["A1"] = f"{wbs.project_name} — 프로토타입 WBS"
    ws["A1"].font = Font(name=FONT, size=14, bold=True, color=NAVY)
    ws["A2"] = f"총 {weeks}주 · 계획 예산 {wbs.total_budget_krw:,}원 · 색상: HW 파랑 / FW 초록 / ME 주황 / Planner 보라"
    ws["A2"].font = Font(name=FONT, size=10, color="475569")

    header_row = 4
    headers = BASE_COLUMNS + [f"W{i}" for i in range(1, weeks + 1)]
    for c, h in enumerate(headers, start=1):
        cell = ws.cell(row=header_row, column=c, value=h)
        cell.fill, cell.font, cell.alignment, cell.border = head_fill, head_font, center, border

    first = header_row + 1
    for r, t in enumerate(tasks, start=first):
        values = [t.task_id, PHASE_LABELS.get(t.phase, t.phase), t.discipline, t.task_name, t.deliverable,
                  int(t.est_cost_krw), t.dependency]
        for c, v in enumerate(values, start=1):
            cell = ws.cell(row=r, column=c, value=v)
            cell.font, cell.border = body_font, border
            cell.alignment = wrap if c in (4, 5) else center
        ws.cell(row=r, column=6).number_format = "#,##0"
        fill = PatternFill("solid", fgColor=DISCIPLINE_COLORS.get(t.discipline, "E2E8F0"))
        start = max(1, t.start_week)
        end = min(weeks, start + max(t.duration_weeks, 1) - 1)
        for w in range(1, weeks + 1):
            cell = ws.cell(row=r, column=len(BASE_COLUMNS) + w)
            cell.border = border
            if start <= w <= end:
                cell.fill = fill
    last = first + len(tasks) - 1
    total_row = last + 1
    ws.cell(row=total_row, column=5, value="총 시제품 예산").font = bold
    total = ws.cell(row=total_row, column=6, value=f"=SUM(F{first}:F{max(last, first)})")
    total.font, total.number_format, total.border = bold, "#,##0", border

    widths = {1: 8, 2: 16, 3: 10, 4: 30, 5: 34, 6: 14, 7: 10}
    for c, w in widths.items():
        ws.column_dimensions[get_column_letter(c)].width = w
    for w in range(1, weeks + 1):
        ws.column_dimensions[get_column_letter(len(BASE_COLUMNS) + w)].width = 4.5
    ws.freeze_panes = ws.cell(row=first, column=len(BASE_COLUMNS) + 1)
    for r in range(first, total_row):
        ws.row_dimensions[r].height = 30

    # ---- 시트 2: 예산 및 KPI 요약
    ss = wb.create_sheet("예산_및_KPI요약")
    ss["A1"] = "직군별 예산 합계"
    ss["A1"].font = Font(name=FONT, size=13, bold=True, color=NAVY)
    for c, h in enumerate(["담당직군", "작업 수", "예산 합계(원)", "비중"], start=1):
        cell = ss.cell(row=3, column=c, value=h)
        cell.fill, cell.font, cell.alignment, cell.border = head_fill, head_font, center, border
    rng_c = f"'WBS_간트차트'!$C${first}:$C${max(last, first)}"
    rng_f = f"'WBS_간트차트'!$F${first}:$F${max(last, first)}"
    disciplines = ["Planner", "HW", "FW", "ME", "Common"]
    for i, d in enumerate(disciplines, start=4):
        row = [d, f'=COUNTIF({rng_c},"{d}")', f'=SUMIF({rng_c},"{d}",{rng_f})', f"=IFERROR(C{i}/$C${4 + len(disciplines)},0)"]
        for c, v in enumerate(row, start=1):
            cell = ss.cell(row=i, column=c, value=v)
            cell.font, cell.border, cell.alignment = body_font, border, center
            cell.fill = PatternFill("solid", fgColor=DISCIPLINE_COLORS[d]) if c == 1 else PatternFill()
        ss.cell(row=i, column=3).number_format = "#,##0"
        ss.cell(row=i, column=4).number_format = "0.0%"
    tr = 4 + len(disciplines)
    for c, v in enumerate(["합계", f"=SUM(B4:B{tr - 1})", f"=SUM(C4:C{tr - 1})", f"=IFERROR(C{tr}/C{tr},0)"], start=1):
        cell = ss.cell(row=tr, column=c, value=v)
        cell.font, cell.border, cell.alignment = bold, border, center
    ss.cell(row=tr, column=3).number_format = "#,##0"
    ss.cell(row=tr, column=4).number_format = "0.0%"

    budget = (charter.proto_budget_krw if charter and charter.proto_budget_krw else None) or wbs.total_budget_krw
    info = tr + 2
    ss.cell(row=info, column=1, value="예산 한도(원)").font = bold
    ss.cell(row=info, column=3, value=budget).number_format = "#,##0"
    ss.cell(row=info + 1, column=1, value="예산 사용률").font = bold
    use = ss.cell(row=info + 1, column=3, value=f"=IFERROR(C{tr}/C{info},0)")
    use.number_format = "0.0%"
    if charter:
        ss.cell(row=info + 2, column=1, value="목표 시연 주차").font = bold
        ss.cell(row=info + 2, column=3, value=charter.target_demo_weeks or wbs.total_weeks)
        ss.cell(row=info + 3, column=1, value="핵심 가설").font = bold
        ss.cell(row=info + 3, column=3, value=charter.core_hypothesis or "-").alignment = wrap
        ss.cell(row=info + 4, column=1, value="규제 경계").font = bold
        ss.cell(row=info + 4, column=3, value=charter.regulatory_boundary)

    kpi_row = info + 6
    ss.cell(row=kpi_row, column=1, value="Go/No-Go KPI 체크리스트").font = Font(name=FONT, size=13, bold=True, color=NAVY)
    for c, h in enumerate(["KPI", "목표 기준", "측정 결과", "판정(Go/No-Go)"], start=1):
        cell = ss.cell(row=kpi_row + 1, column=c, value=h)
        cell.fill, cell.font, cell.alignment, cell.border = head_fill, head_font, center, border
    kpis = list((charter.success_kpis if charter else {}).items()) or [("(헌장에 KPI 없음)", "-")]
    for i, (k, v) in enumerate(kpis, start=kpi_row + 2):
        for c, val in enumerate([k, str(v), "", ""], start=1):
            cell = ss.cell(row=i, column=c, value=val)
            cell.font, cell.border, cell.alignment = body_font, border, wrap
    for c, w in {1: 26, 2: 22, 3: 22, 4: 16}.items():
        ss.column_dimensions[get_column_letter(c)].width = w

    out_path.parent.mkdir(parents=True, exist_ok=True)
    wb.save(str(out_path))
    computed_total = sum(int(t.est_cost_krw) for t in tasks)
    return {
        "xlsx_path": str(out_path),
        "task_count": len(tasks),
        "weeks": weeks,
        "total_cost_krw": computed_total,
        "budget_krw": budget,
        "over_budget": bool(budget and computed_total > budget),
    }


class ComputeExcelService:
    def __init__(self, settings: Settings):
        self.settings = settings

    def run_engineering_calc(self, expression_or_script: str, variables: Optional[dict[str, float]] = None) -> dict[str, Any]:
        return safe_calculate(expression_or_script, variables or {})

    def generate_wbs_excel(self, wbs_json: str, project_id: str, output_filename: str = "proto_wbs_v1.xlsx",
                           charter_json: str = "") -> dict[str, Any]:
        wbs = PrototypeWBS.model_validate_json(wbs_json) if isinstance(wbs_json, str) else PrototypeWBS.model_validate(wbs_json)
        charter = PoCCharter.model_validate_json(charter_json) if charter_json else None
        name = safe_name(Path(output_filename).name)
        if not name.lower().endswith(".xlsx"):
            name += ".xlsx"
        out = self.settings.workspace_dir / safe_name(project_id) / "outputs" / name
        return build_wbs_workbook(wbs, out, charter)


_service: Optional[ComputeExcelService] = None


def get_service() -> ComputeExcelService:
    global _service
    if _service is None:
        settings = load_settings()
        settings.ensure_dirs()
        _service = ComputeExcelService(settings)
    return _service


def set_service(service: Optional[ComputeExcelService]) -> None:
    global _service
    _service = service


def build_server() -> Any:
    from fastmcp import FastMCP

    mcp = FastMCP("rd-ax-compute-excel")

    @mcp.tool
    def run_engineering_calc(expression_or_script: str, variables: dict[str, float] | None = None) -> dict:
        """BOM 합산, 배터리(mAh/Wh) 사용시간, 소비전력, 방열 면적/무게, 예산 초과율 등을 정확히 계산한다.
        math/statistics 와 기본 함수만 허용되는 제한 계산기(3초 제한). 여러 줄이면 result 변수 또는 마지막 식이 결과."""
        return get_service().run_engineering_calc(expression_or_script, variables)

    @mcp.tool
    def generate_wbs_excel(wbs_json: str, project_id: str, output_filename: str = "proto_wbs_v1.xlsx",
                           charter_json: str = "") -> dict:
        """PrototypeWBS JSON 으로 간트차트(WBS_간트차트)와 예산/KPI 요약 시트가 있는 .xlsx 를 만든다."""
        return get_service().generate_wbs_excel(wbs_json, project_id, output_filename, charter_json)

    return mcp


mcp = build_server()


if __name__ == "__main__":
    try:
        sys.stderr.reconfigure(encoding="utf-8", errors="replace")  # type: ignore[attr-defined]
    except (AttributeError, ValueError):
        pass
    logging.basicConfig(level=logging.INFO, stream=sys.stderr, format="%(asctime)s %(levelname)s %(name)s: %(message)s")
    mcp.run(show_banner=False)
