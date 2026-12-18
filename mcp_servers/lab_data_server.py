"""계측 데이터 → 테스트 리포트 MCP 서버 (명세서 v0.6 5.4, HTTP 포트 8008, v0.61).

- generate_test_report_from_csv(project_id, csv_path, test_name, target_spec, image_paths=[])
  오실로스코프 파형 · 열화상 온도 로그 · 배터리 방전 CSV 를 읽어 평균/최대/최소/표준편차/리플을 Python 으로 계산하고
  목표 사양(target_spec)과 비교해 Pass/Fail 판정 → Matplotlib 그래프 PNG + 표준 세부 테스트 리포트(.md) 생성 →
  artifact_curator 로 과제 산출물에 자동 등록. (LLM 호출 없음, 비용 0)

target_spec 예시 (열 이름 → 조건, 모두 선택):
  {"temp_c": {"max": 42, "mean_max": 40, "unit": "°C"},
   "voltage_v": {"min": 3.3, "ripple_pct_max": 5, "std_max": 0.05}}
  조건 키: min / max (모든 샘플), mean_min / mean_max (평균), std_max (표준편차), ripple_pct_max ((최대-최소)/평균 %),
  unit (기준 단위, 열 제목 단위와 차원이 다르면 INDETERMINATE), required (기본 true).
  "*" 키는 모든 숫자 열에 적용. 열 이름은 정확 일치(대소문자/공백/단위 괄호 무시) → 승인 채널 사전 순으로만 찾는다.
  판정은 Kleene 3가(PASS / FAIL / INDETERMINATE)이며, 명시 항목 누락 · 기준 없음은 PASS 로 표시하지 않는다.
"""
from __future__ import annotations

import csv
import io
import math
import re
import statistics
import sys
from datetime import datetime
from pathlib import Path
from typing import Any, Optional

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from core.blackboard import safe_name  # noqa: E402
from core.config import PROJECT_ROOT, Settings, load_settings  # noqa: E402
from core.lab_judge import combine, judge_item, missing_item  # noqa: E402
from core.units import unit_in_header  # noqa: E402

TIME_NAMES = re.compile(r"^(time|t|sec|second|seconds|ms|us|timestamp|시간|시각|경과)", re.I)
COND_KEYS = ("min", "max", "mean_min", "mean_max", "std_max", "ripple_pct_max")
COND_LABELS = {"min": "최소값 ≥", "max": "최대값 ≤", "mean_min": "평균 ≥", "mean_max": "평균 ≤",
               "std_max": "표준편차 ≤", "ripple_pct_max": "리플(%) ≤"}
MAX_PLOT_POINTS = 5000


def _norm(name: str) -> str:
    return re.sub(r"[\s_\-]+|\(.*?\)|\[.*?\]", "", str(name)).lower()


def _to_float(value: str) -> Optional[float]:
    v = (value or "").strip().replace(",", "")
    if not v:
        return None
    try:
        f = float(v)
    except ValueError:
        m = re.match(r"^([-+]?\d*\.?\d+(?:[eE][-+]?\d+)?)", v)
        if not m:
            return None
        f = float(m.group(1))
    return f if math.isfinite(f) else None


def read_csv_columns(path: Path) -> tuple[list[str], dict[str, list[Optional[float]]], int]:
    """CSV → (헤더, 열별 숫자 리스트, 건너뛴 머리 줄 수). 계측기 CSV 앞쪽의 설정값 줄은 건너뛴다."""
    raw = path.read_bytes()
    text = None
    for enc in ("utf-8-sig", "cp949", "latin-1"):  # 한국어 Windows 계측 SW 는 CP949 가 많다
        try:
            text = raw.decode(enc)
            break
        except UnicodeDecodeError:
            continue
    assert text is not None
    sample = text[:4096]
    try:
        dialect = csv.Sniffer().sniff(sample, delimiters=",;\t")
    except csv.Error:
        dialect = csv.excel
    rows = [r for r in csv.reader(io.StringIO(text), dialect) if any(c.strip() for c in r)]
    if not rows:
        raise ValueError("CSV 가 비어 있습니다.")
    width = max(len(r) for r in rows)
    # 헤더: 숫자 행이 이어지기 직전의 '문자 위주' 행
    header_idx = 0
    # 앞쪽 설정값 줄(열 수가 적음)은 건너뛰고, 데이터 열 수와 같은 첫 줄부터 본다
    first_full = next((i for i, r in enumerate(rows) if len(r) == width), 0)
    header_idx = first_full
    for i, r in enumerate(rows[:200]):
        nums = sum(1 for c in r if _to_float(c) is not None)
        nxt = rows[i + 1] if i + 1 < len(rows) else []
        if len(r) == width and nums < len(r) / 2 and len(nxt) == width and \
                sum(1 for c in nxt if _to_float(c) is not None) > len(nxt) / 2:
            header_idx = i
            break
    header = [h.strip() or f"col{j + 1}" for j, h in enumerate(rows[header_idx])]
    if all(_to_float(h) is not None for h in header):  # 헤더가 없는 순수 숫자 CSV
        header = [f"col{j + 1}" for j in range(len(header))]
        data_rows = rows[header_idx:]
    else:
        data_rows = rows[header_idx + 1:]
    cols: dict[str, list[Optional[float]]] = {h: [] for h in header}
    for r in data_rows:
        for j, h in enumerate(header):
            cols[h].append(_to_float(r[j]) if j < len(r) else None)
    numeric = {h: v for h, v in cols.items() if sum(1 for x in v if x is not None) >= max(2, len(v) * 0.5)}
    if not numeric:
        raise ValueError("숫자 데이터 열을 찾지 못했습니다.")
    return [h for h in header if h in numeric], numeric, header_idx


def column_stats(values: list[Optional[float]]) -> dict[str, float]:
    xs = [v for v in values if v is not None]
    mean = statistics.fmean(xs)
    std = statistics.pstdev(xs) if len(xs) > 1 else 0.0
    lo, hi = min(xs), max(xs)
    ripple = (hi - lo) / abs(mean) * 100 if mean else float("inf")
    return {"n": len(xs), "mean": mean, "min": lo, "max": hi, "std": std, "ripple_pct": ripple}


def evaluate(stats: dict[str, float], cond: dict[str, Any]) -> list[dict[str, Any]]:
    checks = []
    for key in COND_KEYS:
        if key not in cond or cond[key] is None:
            continue
        limit = float(cond[key])
        actual = {"min": stats["min"], "max": stats["max"], "mean_min": stats["mean"], "mean_max": stats["mean"],
                  "std_max": stats["std"], "ripple_pct_max": stats["ripple_pct"]}[key]
        ok = actual >= limit if key in ("min", "mean_min") else actual <= limit
        checks.append({"rule": key, "label": COND_LABELS[key], "limit": limit, "actual": actual, "pass": ok})
    return checks


def _fmt(x: float) -> str:
    if x == float("inf"):
        return "∞"
    if abs(x) >= 1000 or (abs(x) < 0.01 and x != 0):
        return f"{x:.4g}"
    return f"{x:.3f}".rstrip("0").rstrip(".")


def _match_spec(columns: list[str], target_spec: dict[str, Any],
                channel_aliases: Optional[dict[str, list[str]]] = None) -> dict[str, dict[str, Any]]:
    """엄격 3단계 채널 매핑 (T02): (1) 정확 일치(대소문자 · 공백 · 단위 괄호 무시) → (2) 승인 채널 사전 → (3) 없음.
    부분 문자열 매칭은 하지 않는다 (V_IN ↔ V_IN_MAX 오인 방지)."""
    out: dict[str, dict[str, Any]] = {}
    for key, cond in (target_spec or {}).items():
        if not isinstance(cond, dict):
            continue
        if key == "*":
            for c in columns:
                out.setdefault(c, {}).update(cond)
            continue
        col = resolve_channel(key, columns, channel_aliases)
        if col is not None:
            out.setdefault(col, {}).update({**cond, "_spec_key": key})
    return out


def resolve_channel(key: str, columns: list[str], channel_aliases: Optional[dict[str, list[str]]] = None) -> Optional[str]:
    if key in columns:
        return key
    norm = {}
    for c in columns:
        norm.setdefault(_norm(c), []).append(c)
    hit = norm.get(_norm(key), [])
    if len(hit) == 1:
        return hit[0]
    if len(hit) > 1:
        return None  # 같은 이름이 둘이면 고르지 않는다
    for alias in (channel_aliases or {}).get(key, []):
        if alias in columns:
            return alias
        h = norm.get(_norm(alias), [])
        if len(h) == 1:
            return h[0]
    return None


def minmax_envelope(xs: list[float], ys: list[float], buckets: int) -> tuple[list[float], list[float]]:
    """픽셀 버킷별 Min-Max Envelope 다운샘플링 (T04). 각 버킷의 최소 · 최대 표본을 시간 순서대로 남겨
    스파이크 · 오버슈트를 잃지 않는다."""
    n = len(xs)
    if n <= buckets * 2 or buckets <= 0:
        return list(xs), list(ys)
    size = n / buckets
    ox: list[float] = []
    oy: list[float] = []
    for b in range(buckets):
        lo, hi = int(b * size), max(int((b + 1) * size), int(b * size) + 1)
        seg = range(lo, min(hi, n))
        i_min = min(seg, key=lambda i: ys[i])
        i_max = max(seg, key=lambda i: ys[i])
        for i in sorted({i_min, i_max}):
            ox.append(xs[i])
            oy.append(ys[i])
    return ox, oy


def schmitt_edges(ts: list[float], ys: list[Optional[float]], vih: float, vil: float,
                  hold: float = 0.0) -> list[dict[str, Any]]:
    """슈미트 트리거 히스테리시스 에지 검출. V ≥ VIH 가 hold 이상 유지되면 상승, V ≤ VIL 이 hold 이상 유지되면 하강.
    None(결측)은 상태를 바꾸지 않는다 (0.0 과 구분)."""
    edges: list[dict[str, Any]] = []
    state: Optional[bool] = None
    cand: Optional[tuple[bool, float]] = None
    for t, v in zip(ts, ys):
        if v is None or t is None:
            continue
        want = True if v >= vih else (False if v <= vil else None)
        if want is None or want == state:
            cand = None
            continue
        if cand is None or cand[0] != want:
            cand = (want, t)
        if t - cand[1] >= hold:
            if state is not None:
                edges.append({"edge": "rise" if want else "fall", "t": cand[1]})
            state = want
            cand = None
    return edges


def _initial_state(ys: list[Optional[float]], vih: float, vil: float) -> Optional[bool]:
    for v in ys:
        if v is None:
            continue
        if v >= vih:
            return True
        if v <= vil:
            return False
    return None


def clipping_ratio(ys: list[Optional[float]], rail_lo: float, rail_hi: float) -> float:
    """ADC 클리핑 · 포화 비율. 레일 값에 고정된 표본 비율이 5% 이상이면 파형 판정을 믿지 않는다."""
    vals = [v for v in ys if v is not None]
    if not vals:
        return 0.0
    return sum(1 for v in vals if v <= rail_lo or v >= rail_hi) / len(vals)


def analyze_cutoff_events(ts: list[float], channels: dict[str, Optional[list[Optional[float]]]], *,
                          vih: float, vil: float, hold: float = 0.0, scope_dt: float = 0.0,
                          fw_tick: float = 0.0) -> dict[str, Any]:
    """REQ-07 동기 파형 판정 (T04). channels: tp_a(외부 전원 감지), tp_b(FW 구동 허가), tp_c(실제 부하 출력).
    TP-C 가 없으면 FW 논리만 확인하고 출력 차단 실증은 INDETERMINATE 로 분리한다."""
    out: dict[str, Any] = {"fw_logic_verified": "INDETERMINATE", "output_cutoff_verified": "INDETERMINATE",
                           "reasons": [], "sync_error_s": scope_dt + fw_tick}
    mono = all(b > a for a, b in zip(ts, ts[1:]))
    if not mono:
        out["reasons"].append("TIME_NOT_MONOTONIC")
        return out
    a, b, c = channels.get("tp_a"), channels.get("tp_b"), channels.get("tp_c")
    if a is None:
        out["reasons"].append("MISSING_REQUIRED_CHANNEL:TP-A")
        return out
    ea = [e for e in schmitt_edges(ts, a, vih, vil, hold) if e["edge"] == "rise"]
    if not ea:
        out["reasons"].append("NO_TP_A_RISE")
        return out
    t0 = ea[0]["t"]
    out["t_charge_detect"] = t0

    def _cut(ys: Optional[list[Optional[float]]], label: str) -> tuple[str, Optional[float], bool]:
        if ys is None:
            out["reasons"].append(f"MISSING_REQUIRED_CHANNEL:{label}")
            return "INDETERMINATE", None, False
        init = _initial_state(ys, vih, vil)
        edges = schmitt_edges(ts, ys, vih, vil, hold)
        falls = [e["t"] for e in edges if e["edge"] == "fall" and e["t"] >= t0]
        if init is False and not falls:
            out["reasons"].append(f"{label}_ALREADY_LOW")
            return "INDETERMINATE", None, False
        if not falls:
            return "FAIL", None, False
        tf = falls[0]
        a_fall = [e["t"] for e in schmitt_edges(ts, a, vih, vil, hold) if e["edge"] == "fall" and e["t"] > t0]
        t_end = a_fall[0] if a_fall else ts[-1]
        leak = any(e["edge"] == "rise" and tf < e["t"] <= t_end for e in edges)
        return ("FAIL" if leak else "PASS"), tf - t0, leak

    fw, dt_fw, leak_b = _cut(b, "TP-B")
    out["fw_logic_verified"] = True if fw == "PASS" else (False if fw == "FAIL" else "INDETERMINATE")
    out["dt_fw_s"], out["fw_reenable_leak"] = dt_fw, leak_b
    co, dt_c, leak_c = _cut(c, "TP-C")
    out["output_cutoff_verified"] = True if co == "PASS" else (False if co == "FAIL" else "INDETERMINATE")
    out["dt_cutoff_s"], out["output_reenable_leak"] = dt_c, leak_c
    return out


def _setup_fonts() -> None:
    import matplotlib

    matplotlib.use("Agg")
    from matplotlib import font_manager, rcParams

    available = {f.name for f in font_manager.fontManager.ttflist}
    for name in ("Malgun Gothic", "AppleGothic", "NanumGothic", "Noto Sans CJK KR", "Noto Sans KR"):
        if name in available:
            rcParams["font.family"] = name
            break
    rcParams["axes.unicode_minus"] = False


def plot_columns(x: Optional[list[Optional[float]]], x_label: str, series: dict[str, list[Optional[float]]],
                 conds: dict[str, dict[str, Any]], title: str, out_png: Path) -> Path:
    _setup_fonts()
    import matplotlib.pyplot as plt

    n = len(series)
    fig, axes = plt.subplots(n, 1, figsize=(10, max(2.6, 2.4 * n)), sharex=True, squeeze=False)
    for ax, (name, ys) in zip(axes[:, 0], series.items()):
        idx = [i for i, v in enumerate(ys) if v is not None and (x is None or x[i] is not None)]
        xs0 = [x[i] for i in idx] if x is not None else [float(i) for i in idx]
        xs, yv = minmax_envelope(xs0, [ys[i] for i in idx], MAX_PLOT_POINTS // 2)
        ax.plot(xs, yv, linewidth=1.0, color="#338ced")
        cond = conds.get(name, {})
        for key, color in (("max", "#e5484d"), ("min", "#e5484d"), ("mean_max", "#f5a524"), ("mean_min", "#f5a524")):
            if cond.get(key) is not None:
                ax.axhline(float(cond[key]), color=color, linestyle="--", linewidth=0.9, label=f"{COND_LABELS[key]} {cond[key]}")
        ax.set_ylabel(name)
        ax.grid(alpha=0.3)
        if ax.get_legend_handles_labels()[0]:
            ax.legend(loc="upper right", fontsize=8)
    axes[-1, 0].set_xlabel(x_label or "sample")
    fig.suptitle(title)
    out_png.parent.mkdir(parents=True, exist_ok=True)
    import warnings

    with warnings.catch_warnings():  # 한글 글꼴이 없는 PC 에서 글리프 경고가 쏟아지지 않도록
        warnings.simplefilter("ignore", UserWarning)
        fig.tight_layout()
        fig.savefig(out_png, dpi=120)
    plt.close(fig)
    return out_png


class LabDataService:
    def __init__(self, settings: Settings, curator: Any = None):
        self.settings = settings
        settings.ensure_dirs()
        self._curator = curator

    @property
    def curator(self) -> Any:
        if self._curator is None:
            from mcp_servers.artifact_curator_server import ArtifactCuratorService

            self._curator = ArtifactCuratorService(self.settings)
        return self._curator

    def _resolve(self, p: str) -> Path:
        path = Path(p)
        if not path.is_absolute():
            for base in (self.settings.workspace_dir, PROJECT_ROOT):
                if (base / path).exists():
                    return (base / path).resolve()
        if not path.is_file():
            raise FileNotFoundError(f"파일이 없습니다: {p}")
        return path.resolve()

    def generate_test_report_from_csv(self, project_id: str, csv_path: str, test_name: str,
                                      target_spec: Optional[dict[str, Any]] = None,
                                      image_paths: Optional[list[str]] = None, visibility: str = "team",
                                      register: bool = True, channel_aliases: Optional[dict[str, list[str]]] = None,
                                      limits_approved: bool = True,
                                      sync_channels: Optional[dict[str, Any]] = None) -> dict[str, Any]:
        if not project_id:
            raise ValueError("project_id 가 필요합니다.")
        src = self._resolve(csv_path)
        test_name = (test_name or src.stem).strip()
        columns, data, skipped = read_csv_columns(src)
        time_col = next((c for c in columns if TIME_NAMES.match(c.strip())), None)
        measure_cols = [c for c in columns if c != time_col]
        if not measure_cols:
            raise ValueError("측정값 열이 없습니다 (시간 열만 있음).")
        conds = _match_spec(measure_cols, target_spec or {}, channel_aliases)
        matched_keys = {c.get("_spec_key") for c in conds.values()}
        unknown = [k for k, v in (target_spec or {}).items() if k != "*" and isinstance(v, dict) and k not in matched_keys]
        stats = {c: column_stats(data[c]) for c in measure_cols}
        items: dict[str, Any] = {}
        for c in measure_cols:
            cond = conds.get(c, {})
            items[c] = judge_item(c, data[c], cond, sample_unit=unit_in_header(c), limits_approved=limits_approved)
        missing = [missing_item(k, bool((target_spec or {})[k].get("required", True))) for k in unknown]
        summary = combine(list(items.values()) + missing)
        verdict = summary["verdict"]
        results: dict[str, list[dict[str, Any]]] = {c: [{**ch, "label": COND_LABELS[ch["rule"]]} for ch in it.checks]
                                                    for c, it in items.items()}
        all_checks = [ch for c in results.values() for ch in c]
        sync: Optional[dict[str, Any]] = None
        if sync_channels and time_col:
            pick = {k: (data.get(resolve_channel(v, columns, channel_aliases) or "") if v else None)
                    for k, v in sync_channels.items() if k in ("tp_a", "tp_b", "tp_c")}
            sync = analyze_cutoff_events([t if t is not None else float("nan") for t in data[time_col]], pick,
                                         vih=float(sync_channels.get("vih", 2.0)), vil=float(sync_channels.get("vil", 0.8)),
                                         hold=float(sync_channels.get("hold_s", 0.0)),
                                         scope_dt=float(sync_channels.get("scope_dt_s", 0.0)),
                                         fw_tick=float(sync_channels.get("fw_tick_s", 0.0)))

        stamp = datetime.now().strftime("%Y%m%d_%H%M%S")
        out_dir = self.settings.workspace_dir / safe_name(project_id) / "reports"
        slug = safe_name(re.sub(r"\s+", "_", test_name))[:40]
        png = plot_columns(data[time_col] if time_col else None, time_col or "sample index",
                           {c: data[c] for c in measure_cols[:6]}, conds, test_name, out_dir / f"{slug}_{stamp}.png")
        extra_imgs: list[Path] = []
        for ip in image_paths or []:
            try:
                p = self._resolve(ip)
            except FileNotFoundError:
                continue
            if p.suffix.lower() in (".png", ".jpg", ".jpeg"):
                dest = out_dir / f"{slug}_{stamp}_{safe_name(p.name)}"
                dest.write_bytes(p.read_bytes())
                extra_imgs.append(dest)

        units = {c: str(conds.get(c, {}).get("unit", "")) for c in measure_cols}
        lines = [f"# {test_name} 테스트 리포트", "",
                 f"- 과제: `{project_id}`",
                 f"- 원본 데이터: `{src.name}` (샘플 {max(s['n'] for s in stats.values()):,}개"
                 + (f", 시간 열 `{time_col}`" if time_col else "") + ")",
                 f"- 생성: {datetime.now().strftime('%Y-%m-%d %H:%M')} · lab_data MCP (Python 계산, LLM 미사용)",
                 f"- **종합 판정: {verdict}**", "",
                 "## 1. 측정 통계", "",
                 "| 항목 | 평균 | 최소 | 최대 | 표준편차 | 리플(%) | 판정 |", "|---|---|---|---|---|---|---|"]
        for c in measure_cols:
            s = stats[c]
            u = f" {units[c]}" if units[c] else ""
            col_verdict = "-" if items[c].verdict == "INFO" else items[c].verdict
            lines.append(f"| {c} | {_fmt(s['mean'])}{u} | {_fmt(s['min'])}{u} | {_fmt(s['max'])}{u} | {_fmt(s['std'])} | "
                         f"{_fmt(s['ripple_pct'])} | {col_verdict} |")
        lines += ["", "## 2. 목표 사양 대비 판정", ""]
        if all_checks:
            lines += ["| 항목 | 조건 | 기준 | 실측 | 결과 |", "|---|---|---|---|---|"]
            for c in measure_cols:
                for ch in results[c]:
                    lines.append(f"| {c} | {ch['label']} | {_fmt(ch['limit'])} | {_fmt(ch['actual'])} | "
                                 f"{'✅ PASS' if ch['pass'] else '❌ FAIL'} |")
        else:
            lines.append("목표 사양(target_spec)이 주어지지 않아 통계만 기록했습니다. 종합 판정은 INDETERMINATE 이다.")
        if unknown:
            lines.append(f"\n> 누락: 사양 항목 {', '.join(unknown)} 에 해당하는 데이터 열이 없습니다 (MISSING_REQUIRED_CHANNEL). "
                         "누락 항목이 있으면 PASS 로 판정하지 않습니다.")
        undet = [f"{c}: {', '.join(it.reasons)}" for c, it in items.items() if it.verdict == "INDETERMINATE" and it.reasons]
        if undet:
            lines.append("\n> 미판정: " + " · ".join(undet))
        if sync is not None:
            lines += ["", "## 동기 파형 판정 (REQ-07)", "",
                      f"- FW 논리 확인: {sync['fw_logic_verified']}",
                      f"- 출력 차단 실증: {sync['output_cutoff_verified']}",
                      f"- 동기 오차: ±{sync['sync_error_s']} s"]
        lines += ["", "## 3. 그래프", "", f"![{test_name}]({png.name})"]
        for img in extra_imgs:
            lines += ["", f"![첨부 사진 {img.name}]({img.name})"]
        fails = [f"{c} {ch['label']} {_fmt(ch['limit'])} (실측 {_fmt(ch['actual'])})"
                 for c in measure_cols for ch in results[c] if not ch["pass"]]
        lines += ["", "## 4. 비고", ""]
        lines += [f"- 불합격 항목: {f}" for f in fails] or (["- 모든 판정 항목 합격"] if verdict == "PASS" else
                                                         [f"- 종합 판정 {verdict}: 합격으로 볼 수 없습니다."])
        if skipped:
            lines.append(f"- CSV 앞부분 설정값 {skipped}줄은 건너뛰었습니다.")
        md_path = out_dir / f"{slug}_{stamp}.md"
        md_path.write_text("\n".join(lines) + "\n", encoding="utf-8")

        key_metrics: dict[str, Any] = {"판정": verdict}
        for c in measure_cols[:4]:
            key_metrics[f"{c} 최대"] = _fmt(stats[c]["max"])
            key_metrics[f"{c} 평균"] = _fmt(stats[c]["mean"])
        result: dict[str, Any] = {
            "project_id": project_id, "test_name": test_name, "verdict": verdict,
            "report_path": str(md_path), "plot_path": str(png), "columns": measure_cols, "time_column": time_col,
            "stats": {c: {k: (round(v, 6) if isinstance(v, float) and math.isfinite(v) else v) for k, v in s.items()}
                      for c, s in stats.items()},
            "checks": {c: r for c, r in results.items() if r}, "unmatched_spec_keys": unknown,
            "items": {**{c: it.as_dict() for c, it in items.items()}, **{m.metric: m.as_dict() for m in missing}},
            "missing_required": summary["missing"], "indeterminate": summary["indeterminate"],
        }
        if sync is not None:
            result["sync"] = sync
        if register:
            from mcp_servers.artifact_curator_server import infer_sub_category

            sub = infer_sub_category(test_name, src.name, " ".join(measure_cols))
            if sub in ("misc", "meeting_note"):
                sub = "test_report"
            reg = self.curator.classify_and_register_artifact(
                project_id, str(md_path), f"{test_name} 테스트 리포트 ({verdict})", sub, visibility,
                key_findings=[f"종합 판정 {verdict}"] + [f"불합격: {f}" for f in fails[:3]],
                key_metrics=key_metrics)
            result["artifact"] = reg
        # 코어 PR 4: 측정 그래프를 그림 등록부에 올린다 (원천 CSV 해시 = 판본, 측정값 · 판정 = 수치 근거)
        try:
            from core.figure_registry import FigureRegistry, file_sha256

            values = [{"metric": c, "unit": units[c],
                       "stats": {k: v for k, v in result["stats"][c].items() if k in ("mean", "min", "max", "ripple_pct")},
                       "limits": [ch["limit"] for ch in results[c] if isinstance(ch.get("limit"), (int, float))]}
                      for c in measure_cols]
            fig = FigureRegistry(self.settings.db_path).register(
                project_id, png, "measurement_plot", f"lab:{slug}", source_rev=file_sha256(src), test_id=slug,
                caption=f"{test_name} 측정 그래프 (판정 {verdict})", units=units,
                axis_meta={"x": time_col or "sample index", "y": measure_cols[:6]},
                metrics={"verdict": verdict, "values": values})
            result["figure_id"] = fig["figure_id"]
            if fig.get("superseded"):
                result["superseded_figures"] = fig["superseded"]
        except Exception:  # noqa: BLE001
            import logging

            logging.getLogger("rdax.lab_data").warning("측정 그래프 그림 등록 실패", exc_info=True)
        return result


_service: Optional[LabDataService] = None


def get_service() -> LabDataService:
    global _service
    if _service is None:
        _service = LabDataService(load_settings())
    return _service


def set_service(service: Optional[LabDataService]) -> None:
    global _service
    _service = service


def build_inprocess_service(settings: Settings, llm: Any = None) -> LabDataService:
    return LabDataService(settings)


def build_server() -> Any:
    from fastmcp import FastMCP

    mcp = FastMCP("rd-ax-lab-data")

    @mcp.tool
    def generate_test_report_from_csv(project_id: str, csv_path: str, test_name: str,
                                      target_spec: dict | None = None, image_paths: list[str] | None = None,
                                      channel_aliases: dict | None = None) -> dict:
        """오실로스코프 파형 · 열화상 온도 로그 · 배터리 방전 CSV 를 읽어 평균/최대/최소/안정성 Pass·Fail 을
        Python 으로 계산하고 Matplotlib 그래프와 함께 세부 테스트 리포트(.md + PNG)를 만들어 과제 산출물로 등록한다.
        target_spec 예: {"temp_c": {"max": 42, "mean_max": 40, "unit": "°C"}, "voltage_v": {"ripple_pct_max": 5}}
        조건 키: min, max, mean_min, mean_max, std_max, ripple_pct_max, unit, required(기본 true).
        명시한 사양 항목의 열이 없으면 PASS 로 판정하지 않는다(INDETERMINATE). channel_aliases: 승인된 열 이름 사전.
        image_paths: 함께 넣을 사진(PNG/JPG)."""
        return get_service().generate_test_report_from_csv(project_id, csv_path, test_name, target_spec or {},
                                                           image_paths or [], channel_aliases=channel_aliases)

    return mcp


mcp = build_server()


if __name__ == "__main__":
    from mcp_servers.http_runner import serve

    serve(mcp, default_port=8008)
