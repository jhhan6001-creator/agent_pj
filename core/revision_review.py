"""Platform 4.20.0: 두 판본의 변경점 비교 (읽기 전용).

- 비교하는 것은 구조가 있는 자료뿐이다: 회로 부품표 · 연결(ecad.ir), 원문과 묶인 근거 문장(pdf_claims), 핵심 수치.
- 도면 위 위치는 그 도면을 만든 자료에서 읽힌 것만 준다. KiCad 도면은 같은 폴더의 board.kicad_sch 좌표를,
  초안 그림은 그림 안의 부품 상자를 읽는다. 읽지 못하면 위치 없이 자료 이름과 쪽만 알린다(추정해서 찍지 않는다).
- 「확인」은 그 사람의 읽음 표시일 뿐이고 승인이 아니다. 내용이 달라지면 열쇠(key)가 바뀌어 다시 미확인이 된다.
"""
from __future__ import annotations

import hashlib
import json
import re
from contextlib import closing
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Callable, Iterable, Optional

from fastapi import HTTPException, Request

from .db_utils import connect, retry_locked
from .schemas import Artifact

PART_FIELDS = (("value", "값"), ("mpn", "품번"), ("manufacturer", "제조사"), ("footprint", "풋프린트"), ("symbol", "기호"),
               ("pins", "핀 수"), ("nets", "연결"))
CLAIM_FIELDS = (("text", "문장"), ("value", "값"), ("condition", "조건"), ("source_doc", "문서"), ("page", "쪽"),
                ("quote", "인용문"), ("status", "원문 대조"))
CLAIM_STATUS = {"match": "수치 일치", "mismatch": "수치 불일치", "quote_not_found": "원문 확인 필요",
                "unit_incompatible": "단위 불일치", "no_source": "출처 미확인"}
PAPER_MM = {"A5": (210, 148), "A4": (297, 210), "A3": (420, 297), "A2": (594, 420), "A1": (841, 594), "A0": (1189, 841)}
_NUM = r"(-?\d+(?:\.\d+)?)"

DDL = """CREATE TABLE IF NOT EXISTS revision_reads (
    user_email TEXT NOT NULL, artifact_id TEXT NOT NULL, base_id TEXT NOT NULL, change_key TEXT NOT NULL,
    read_at TEXT NOT NULL, PRIMARY KEY (user_email, artifact_id, base_id, change_key))"""


def _natural(ref: str) -> list[Any]:
    return [(0, int(p), "") if p.isdigit() else (1, 0, p) for p in re.split(r"(\d+)", ref) if p]


def _show(v: Any) -> str:
    return "" if v is None else str(v)


# ---------------------------------------------------------------- 비교할 값
def _parts(ecad: dict[str, Any]) -> dict[str, dict[str, str]]:
    ir = ecad.get("ir") or {}
    nets: dict[str, list[str]] = {}
    for net in ir.get("nets") or []:
        for pin in net.get("pins") or []:
            ref, _, no = str(pin).partition(".")
            nets.setdefault(ref, []).append(f"{no}번 {net.get('net_id', '')}")
    pins: dict[str, int] = {}
    for p in ir.get("pins") or []:
        pins[p.get("comp_id", "")] = pins.get(p.get("comp_id", ""), 0) + 1
    out = {}
    for c in ir.get("components") or ecad.get("bom") or []:
        ref = c.get("refdes") or ""
        if ref:
            out[ref] = {"value": " ".join(_show(c.get(k)) for k in ("value", "unit") if c.get(k)),
                        **{k: _show(c.get(k)) for k in ("mpn", "manufacturer", "footprint", "symbol")},
                        "pins": f"{pins[ref]}핀" if pins.get(ref) else "",
                        "nets": ", ".join(sorted(nets.get(ref, []), key=_natural))}
    return out


def _claims(rows: Iterable[dict[str, Any]]) -> tuple[dict[str, dict[str, Any]], int]:
    """(열쇠 → 근거, 열람할 수 없어 비교에서 뺀 수). 매개변수 · 조건 · 열이 같으면 같은 근거로 본다."""
    out: dict[str, dict[str, Any]] = {}
    hidden = 0
    for r in rows:
        if "source_doc" not in r:
            hidden += 1
            continue
        key = "|".join(str(r.get(k) or "") for k in ("param", "condition", "column")) if r.get("param") else str(r.get("text") or "")
        n = 2
        while key in out:
            key, n = f"{key.split('#')[0]}#{n}", n + 1
        out[key] = r
    return out, hidden


def _claim_view(r: dict[str, Any]) -> dict[str, str]:
    return {"text": _show(r.get("text")), "value": " ".join(_show(r.get(k)) for k in ("value", "unit") if r.get(k)),
            "condition": _show(r.get("condition")), "source_doc": _show(r.get("source_doc")),
            "page": _show(r.get("page") or r.get("source_page")), "quote": _show(r.get("quote")),
            "status": CLAIM_STATUS.get(r.get("status") or "", "")}


def _claim_evidence(r: Optional[dict[str, Any]]) -> Optional[dict[str, Any]]:
    if not r:
        return None
    ev = {"doc_id": r.get("source_doc") or "", "page": r.get("page") or r.get("source_page") or 0, "sha": r.get("sha") or "",
          "bbox": r.get("bbox"), "original": " ".join(_show(r.get(k)) for k in ("original", "original_unit") if r.get(k))}
    ev["located"] = bool(ev["doc_id"] and ev["sha"] and ev["bbox"] and r.get("page"))
    return ev if ev["doc_id"] else None


def _metrics(a: Artifact) -> dict[str, str]:
    return {k: str(v) for k, v in a.summary.key_metrics.items() if not k.endswith("_path") and not isinstance(v, (dict, list))}


# ---------------------------------------------------------------- 도면 위치
def kicad_positions(sch: str, svg: str) -> dict[str, tuple[float, float]]:
    """KiCad 회로도의 부품 위치 → 같은 파일에서 내보낸 SVG 안의 비율(0~1). 하위 시트나 용지가 맞지 않으면 빈 값."""
    if re.search(r"\(sheet\s*\(", sch):
        return {}
    paper = re.search(r'\(paper\s+"([^"]+)"(?:\s+' + _NUM + r"\s+" + _NUM + r")?(\s+portrait)?", sch)
    box = re.search(r'viewBox="' + _NUM + r"\s+" + _NUM + r"\s+" + _NUM + r"\s+" + _NUM + '"', svg)
    if not paper or not box:
        return {}
    size = (float(paper[2]), float(paper[3])) if paper[2] else PAPER_MM.get(paper[1])
    if not size:
        return {}
    size = size[::-1] if paper[4] else size
    x0, y0, w, h = (float(v) for v in box.groups())
    if abs(x0) > .1 or abs(y0) > .1 or abs(w - size[0]) > .5 or abs(h - size[1]) > .5:
        return {}
    out: dict[str, tuple[float, float]] = {}
    seen: set[str] = set()
    blocks = re.split(r'\(symbol\s+(?=\((?:lib_name\s+"[^"]*"\)\s*\()?lib_id\s)', sch)[1:]
    for b in blocks:
        at = re.search(r"\(at\s+" + _NUM + r"\s+" + _NUM, b)
        ref = re.search(r'\(property\s+"Reference"\s+"([^"]+)"', b)
        if not at or not ref:
            continue
        x, y = float(at[1]) / w, float(at[2]) / h
        if ref[1] in seen or not (0 <= x <= 1 and 0 <= y <= 1):  # 여러 조각으로 나뉜 부품은 한 곳을 고르지 않는다
            out.pop(ref[1], None)
        else:
            out[ref[1]] = (x, y)
        seen.add(ref[1])
    return out


def draft_positions(svg: str) -> dict[str, tuple[float, float, float, float]]:
    """초안 그림(core.circuit_erc.render_svg)의 부품 상자 → 비율 (x, y, w, h)."""
    from html import unescape
    size = re.search(r'<svg[^>]* width="' + _NUM + r'" height="' + _NUM + '"', svg)
    if not size:
        return {}
    W, H = float(size[1]), float(size[2])
    pat = (r'<rect x="' + _NUM + r'" y="' + _NUM + r'" width="' + _NUM + r'" height="' + _NUM
           + r'"[^>]*/>\s*<text [^>]*font-weight="bold">([^<]+)</text>')
    return {unescape(m[5]): (float(m[1]) / W, float(m[2]) / H, float(m[3]) / W, float(m[4]) / H) for m in re.finditer(pat, svg)}


def drawing(a: Artifact, folder: Path) -> dict[str, Any]:
    """{images, positions: {부품: {image, x, y, w, h}}}. 파일은 산출물이 등록한 이름만 읽는다."""
    ecad = a.verification.get("ecad") or {}
    names = [n for n in ecad.get("images") or [] if Path(n).name == n and n in (ecad.get("files") or [])]
    pos: dict[str, dict[str, Any]] = {}
    for name in names:
        try:
            svg = (folder / name).read_text(encoding="utf-8")
            if name == "board.svg":
                found = {r: (*p, 0.0, 0.0) for r, p in kicad_positions((folder / "board.kicad_sch").read_text(encoding="utf-8"), svg).items()}
            else:
                found = draft_positions(svg)
        except (OSError, UnicodeDecodeError):
            continue
        pos.update({r: dict(zip(("image", "x", "y", "w", "h"), (name, *(round(v, 5) for v in p)))) for r, p in found.items()})
    return {"images": names, "positions": pos}


# ---------------------------------------------------------------- 비교
def compare(base: Artifact, cur: Artifact, base_claims: list[dict[str, Any]], cur_claims: list[dict[str, Any]],
            base_draw: dict[str, Any], cur_draw: dict[str, Any]) -> dict[str, Any]:
    changes: list[dict[str, Any]] = []

    def add(kind: str, ident: str, title: str, old: Optional[dict[str, str]], new: Optional[dict[str, str]],
            labels: tuple[tuple[str, str], ...], **extra: Any) -> None:
        rows = [{"label": label, "before": (old or {}).get(k, ""), "after": (new or {}).get(k, ""),
                 "changed": (old or {}).get(k, "") != (new or {}).get(k, "")} for k, label in labels]
        rows = [r for r in rows if r["before"] or r["after"]]
        diff = [r for r in rows if r["changed"]]
        if old is not None and new is not None and not diff:
            return
        change = "added" if old is None else "removed" if new is None else "changed"
        key = hashlib.sha256(json.dumps([kind, ident, old, new, extra], ensure_ascii=False, sort_keys=True).encode()).hexdigest()[:24]
        first = diff[0] if diff else None
        changes.append({"key": key, "no": len(changes) + 1, "kind": kind, "title": title, "change": change, "rows": rows,
                        "headline": f"{first['label']} {first['before'] or '없음'} → {first['after'] or '없음'}"
                        if change == "changed" and first else {"added": "새로 들어감", "removed": "빠짐"}.get(change, ""), **extra})

    b_ecad, c_ecad = base.verification.get("ecad") or {}, cur.verification.get("ecad") or {}
    old_parts, new_parts = _parts(b_ecad), _parts(c_ecad)
    comparable = {"parts": bool(old_parts and new_parts)}
    if comparable["parts"]:  # 한쪽에 부품 자료가 없으면 전부 새 부품처럼 보이므로 비교하지 않는다
        for ref in sorted({*old_parts, *new_parts}, key=_natural):
            add("part", ref, ref, old_parts.get(ref), new_parts.get(ref), PART_FIELDS,
                before_pos=base_draw["positions"].get(ref), after_pos=cur_draw["positions"].get(ref))
    old_claims, h1 = _claims(base_claims)
    new_claims, h2 = _claims(cur_claims)
    comparable["claims"] = bool(old_claims or new_claims) and not (bool(base_claims) != bool(cur_claims))
    if comparable["claims"]:
        for k in [*new_claims, *(k for k in old_claims if k not in new_claims)]:
            o, n = old_claims.get(k), new_claims.get(k)
            r = n or o or {}
            add("claim", k, r.get("param") or r.get("text") or "근거 문장", _claim_view(o) if o else None, _claim_view(n) if n else None,
                CLAIM_FIELDS, before_evidence=_claim_evidence(o), after_evidence=_claim_evidence(n))
    old_m, new_m = _metrics(base), _metrics(cur)
    comparable["metrics"] = bool(old_m and new_m)
    if comparable["metrics"]:
        for k in [*new_m, *(k for k in old_m if k not in new_m)]:
            add("metric", k, k, {"v": old_m[k]} if k in old_m else None, {"v": new_m[k]} if k in new_m else None, (("v", "값"),))
    return {"changes": changes, "comparable": comparable, "hidden_claims": h1 + h2,
            "drawing": {"before": base_draw["images"], "after": cur_draw["images"]} if comparable["parts"] else None}


class RevisionReads:
    def __init__(self, db_path: Path):
        self._db = db_path
        with closing(connect(db_path)) as conn, conn:
            conn.execute(DDL)

    def get(self, email: str, artifact_id: str, base_id: str) -> set[str]:
        with closing(connect(self._db)) as conn:
            return {r[0] for r in conn.execute("SELECT change_key FROM revision_reads WHERE user_email=? AND artifact_id=? AND base_id=?",
                                               (email.lower(), artifact_id, base_id))}

    @retry_locked
    def mark(self, email: str, artifact_id: str, base_id: str, key: str, read: bool) -> None:
        args = (email.lower(), artifact_id, base_id, key)
        with closing(connect(self._db)) as conn, conn:
            if read:
                conn.execute("INSERT OR IGNORE INTO revision_reads VALUES (?,?,?,?,?)", (*args, datetime.now(timezone.utc).isoformat()))
            else:
                conn.execute("DELETE FROM revision_reads WHERE user_email=? AND artifact_id=? AND base_id=? AND change_key=?", args)


def install(app: Any, engine: Any, *, detail: Callable[[str, str, Request], Any], hidden: Callable[[Request, str], set[str]],
            claims: Callable[[Request, str, str], list[dict[str, Any]]], who: Callable[[Request], str], folder: Callable[[str, str], Path]) -> None:
    """detail 은 같은 과제 · 열람 권한 · 팀장 전용 여부를 확인하는 기존 산출물 조회다. 두 판본 모두 이 검사를 거친다."""
    reads = RevisionReads(engine.settings.db_path)

    def meta(a: Artifact) -> dict[str, Any]:
        return {"artifact_id": a.artifact_id, "version": a.version, "status": a.status, "author": a.author.name,
                "created_at": a.created_at.isoformat(), "headline": a.summary.headline}

    async def build(project_id: str, artifact_id: str, base_id: str, request: Request) -> dict[str, Any]:
        await detail(project_id, artifact_id, request)
        cur = engine.bb.get_artifact(artifact_id)
        hide = hidden(request, project_id)
        older = [] if cur.artifact_type == "detail" else [  # detail 은 서로 다른 문서가 한 번호를 나눠 쓴다
            a for a in engine.bb.list_artifacts(project_id)
            if a.artifact_type == cur.artifact_type and a.version < cur.version and a.artifact_id not in hide]
        older.sort(key=lambda a: a.version, reverse=True)
        out: dict[str, Any] = {"current": meta(cur), "bases": [meta(a) for a in older], "base": None, "changes": [], "read_keys": []}
        base = next((a for a in older if a.artifact_id == base_id), None)
        if base_id and base is None:
            raise HTTPException(404, "비교할 이전 판본을 찾을 수 없습니다.")
        base = base or next((a for a in older if a.status in ("verified", "approved")), older[0] if older else None)
        if base is None:
            return out
        result = compare(base, cur, claims(request, project_id, base.artifact_id), claims(request, project_id, artifact_id),
                         drawing(base, folder(project_id, base.artifact_id)), drawing(cur, folder(project_id, artifact_id)))
        keys = {c["key"] for c in result["changes"]}
        return {**out, **result, "base": meta(base), "read_keys": sorted(keys & reads.get(who(request), artifact_id, base.artifact_id))}

    @app.get("/api/projects/{project_id}/artifacts/{artifact_id}/changes")
    async def artifact_changes(project_id: str, artifact_id: str, request: Request, base: str = "") -> dict[str, Any]:
        return await build(project_id, artifact_id, base, request)

    @app.put("/api/projects/{project_id}/artifacts/{artifact_id}/changes/{key}/read")
    async def mark_change_read(project_id: str, artifact_id: str, key: str, body: dict[str, Any], request: Request) -> dict[str, Any]:
        """내 읽음 표시. 산출물의 상태 · 승인에는 영향을 주지 않는다."""
        data = await build(project_id, artifact_id, str(body.get("base") or ""), request)
        if not data["base"] or key not in {c["key"] for c in data["changes"]}:
            raise HTTPException(409, "변경 내용이 달라졌습니다. 새로 불러온 뒤 확인해 주세요.")
        reads.mark(who(request), artifact_id, data["base"]["artifact_id"], key, bool(body.get("read", True)))
        return {"read_keys": sorted(reads.get(who(request), artifact_id, data["base"]["artifact_id"]) & {c["key"] for c in data["changes"]})}
