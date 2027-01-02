"""Engine 4.29.0 · 질문 대상 해석 · 선택 문단 전달 · 범위 고정 (RD-AX 5.0 작업 단위 10, ADR 090).

통합개발기준 2.2(대상 해석 순서: 명시 번호 → 선택한 행 · 문단 → 현재 과제)와 2.3(선택 객체 전달)을 구현한다.

- 화면은 선택한 대상의 종류 · 번호와 화면에 보이던 글을 보낸다. 서버는 현재 권한으로 원본을 다시 읽는다.
  화면의 글과 지금 원본이 다르면 changed=True 로 표시한다(고른 뒤 원본이 바뀜 → 역할 규칙 1).
- 서버가 다시 읽을 수 없는 종류는 verified=False 로 두고 「화면에서 고른 글(원본 미확인)」로 표시한다.
- 탭을 옮기면 이전 행을 끌고 가지 않는다: 선택의 탭 · 과제가 질문 대상과 다르면 버린다. 고정(pinned)했을 때만 함께 간다.
- 볼 수 없는 과제 · 탭의 선택은 내용 없이 버린다(있었다는 사실도 알리지 않는다).
- 고정하면 「현재 P23 화면 · 질문 대상 P17」 한 줄을 돌려준다. 쓰기 · 공유 단추에는 진짜 대상 이름을 붙인다.
"""
from __future__ import annotations

import hashlib
import logging
import re
from typing import Any, Optional

from . import copilot_surfaces as surfaces

log = logging.getLogger("rdax.copilot.target")

MAX_TEXT = 600
_BRIEF_FIELDS = {"purpose": "목적", "final_deliverable": "최종 산출물", "necessity": "필요성", "background": "배경",
                 "track_reason": "트랙 추천 이유"}
_BRIEF_LISTS = {"open_questions": "팀이 더 정할 것", "evidence": "문헌 근거"}


def _norm(text: Any) -> str:
    return re.sub(r"\s+", " ", str(text or "")).strip()


def rev_of(text: str) -> str:
    return hashlib.sha1(_norm(text).encode("utf-8")).hexdigest()[:10]


def _brief_item(brief: dict[str, Any], path: str) -> Optional[tuple[str, str]]:
    """(라벨, 글). 없는 항목이면 None."""
    if path in _BRIEF_FIELDS:
        text = _norm(brief.get(path))
        return (_BRIEF_FIELDS[path], text) if text else None
    m = re.fullmatch(r"(open_questions|evidence)\.(\d{1,3})", path or "")
    if not m:
        return None
    items = brief.get(m.group(1)) or []
    i = int(m.group(2))
    if not isinstance(items, list) or i >= len(items):
        return None
    it = items[i]
    text = _norm(it.get("point") if isinstance(it, dict) else it)
    return (f"{_BRIEF_LISTS[m.group(1)]} {i + 1}", text) if text else None


def _read(engine: Any, pid: str, kind: str, oid: str, ctx: Any = None) -> Optional[dict[str, Any]]:
    """원본 다시 읽기. 읽을 수 없는 종류는 None, 없어진 대상은 {"gone": True}."""
    if kind == "brief":
        ax = getattr(engine, "ax", None)
        if ax is None:
            return None
        brief = (ax.project_meta(pid) or {}).get("brief") or {}
        hit = _brief_item(brief, oid)
        if not hit:
            return {"gone": True}
        return {"label": hit[0], "text": hit[1][:MAX_TEXT], "rev": rev_of(hit[1])}
    if kind == "plan_stage":
        plans = getattr(getattr(engine, "plans", None), "store", None)
        if plans is None:
            return None
        try:
            st = plans.stage(pid, oid)
        except Exception:  # noqa: BLE001 — PlanNotFound
            return {"gone": True}
        body = " · ".join(x for x in (_norm(st.get("goal")), _norm(st.get("stage_deliverable")),
                                      _norm(st.get("handoff_criteria"))) if x)
        text = f"{st.get('seq')}단계 {_norm(st.get('title'))}" + (f": {body}" if body else "")
        return {"label": f"{st.get('seq')}단계 {_norm(st.get('title'))}"[:60], "text": text[:MAX_TEXT],
                "rev": str(st.get("updated_at") or rev_of(text)), "screen_text": _norm(st.get("title"))}
    if kind == "planar":  # Platform 4.92.0 · 평면 검토 기록(5.0 단위 13): 지금 판과 견준 상태까지 다시 읽는다
        svc = getattr(engine, "planar", None)
        lead_ok = bool(ctx is not None and ctx.can("view_lead_only_artifacts"))
        return svc.target_text(pid, oid, lead_ok=lead_ok) if svc is not None else None
    if kind == "solid_check":  # Platform 4.97.0 · 정밀 검사 기록(5.0 단위 17): 지금 솔리드와 견준 상태까지 다시 읽는다
        svc = getattr(engine, "solids", None)
        return svc.target_text(pid, oid) if svc is not None else None
    if kind == "fw_hex":  # Engine 4.34.0 (단위 18): 펌웨어 근거 사슬을 다시 읽는다. 팀장 전용 시험은 볼 수 있는 사람만
        reader = getattr(engine, "fw_chain", None)
        if reader is None:
            return None
        c = reader.one(pid, oid, lead=bool(ctx is not None and ctx.can("view_lead_only_artifacts")))
        if not c:
            return {"gone": True}
        parts = " · ".join(f"{s['name']} {s['label']}" for s in c["stages"])
        text = f"{c['board']} {c['rev']} · {c['hex_name']}: {c['headline']} ({parts})"
        return {"label": f"{c['board']} {c['rev']} · {c['hex_name']}"[:60], "text": text[:MAX_TEXT], "rev": c["print"],
                "screen_text": c["hex_name"]}
    return None


def _mentioned_other(message: str, ctx: Any, pid: str) -> str:
    """질문에 이름이 나온 다른 과제(볼 수 있는 과제 안에서만)."""
    m = message or ""
    for p in getattr(ctx, "projects", []) or []:
        other = str(p.get("project_id") or "")
        name = str(p.get("project_name") or "").strip()
        if other and other != pid and len(name) >= 2 and name in m and ctx.visible(other):
            return other
    return ""


def resolve(engine: Any, ctx: Any, view: dict[str, Any], message: str = "") -> dict[str, Any]:
    """질문 대상 · 선택 대상 · 고정 표시 · 역할 규칙 1 의 관측을 정한다. 모델을 부르지 않는다."""
    route = str(view.get("route") or "home")
    pid = str(view.get("project_id") or "")
    if pid and not ctx.visible(pid):
        pid = ""
    tab = str(view.get("project_tab") or "") if pid else ""
    if pid:
        route = "project"
    pinned = bool(view.get("pinned")) and bool(pid)
    out: dict[str, Any] = {"route": route, "project_id": pid, "tab": tab, "screen": surfaces.label(route, tab),
                           "pinned": pinned, "scope_line": "", "target": {}, "stop": "", "ask": None}
    here = view.get("here") if isinstance(view.get("here"), dict) else {}
    if pinned and here:
        h_pid = str(here.get("project_id") or "")
        h_route = str(here.get("route") or ("project" if h_pid else "home"))
        if h_pid != pid or h_route != "project":
            where = (ctx.project_name(h_pid) if h_pid and ctx.visible(h_pid) else surfaces.label(h_route, str(here.get("tab") or "")))
            out["scope_line"] = f"현재 {where} 화면 · 질문 대상 {ctx.project_name(pid)}"

    sel = view.get("selection") if isinstance(view.get("selection"), dict) else {}
    kind, oid = str(sel.get("kind") or "")[:24], str(sel.get("id") or "")[:120]
    if pid and kind and oid:
        s_pid, s_tab = str(sel.get("project_id") or pid), str(sel.get("tab") or tab)
        # 다른 과제 · 다른 탭의 선택은 끌고 가지 않는다(고정했을 때만 함께 간다)
        same = s_pid == pid and (pinned or s_tab == tab or not s_tab)
        sf = surfaces.surface("project", s_tab)
        allowed = sf is not None and surfaces.can_open(sf, ctx.can)
        if same and allowed:
            shown = _norm(sel.get("text"))[:MAX_TEXT]
            tgt: dict[str, Any] = {"kind": kind, "id": oid, "tab": s_tab, "screen": sf.label if sf else "",
                                   "label": _norm(sel.get("label"))[:60] or shown[:40], "verified": False,
                                   "text": shown, "changed": False}
            try:
                got = _read(engine, pid, kind, oid, ctx)
            except Exception:  # noqa: BLE001 — 원본 읽기 실패가 답을 막지 않는다
                log.debug("선택 대상 다시 읽기 실패", exc_info=True)
                got = None
            if got and got.get("gone"):
                tgt.update(verified=True, changed=True, text="", gone=True,
                           note="고른 항목이 원본에서 없어졌습니다.")
            elif got:
                cur = got["text"]
                compare = _norm(got.get("screen_text") or cur)
                changed = bool(shown) and shown not in compare and compare not in shown
                tgt.update(verified=True, label=got["label"], text=cur, rev=got["rev"], changed=changed)
                if changed:
                    tgt["note"] = "고른 뒤 원본이 바뀌었습니다. 지금 원본으로 답합니다."
            else:
                tgt["note"] = "화면에서 고른 글(원본 미확인)"
            out["target"] = tgt
    # 2.2 대상 해석 순서: 명시 번호(과제 이름)와 선택이 어긋나면 먼저 묻는다
    other = _mentioned_other(message, ctx, pid) if (pid and out["target"]) else ""
    if other:
        a, b = ctx.project_name(pid), ctx.project_name(other)
        out["stop"] = "mismatch"
        out["ask"] = {"question": f"질문에 나온 {b} 과제와 고른 {a} › {out['target']['label']} 중 어느 쪽을 볼까요?",
                      "options": [{"label": f"{a} › {out['target']['label']}", "prompt": f"{a} 과제의 고른 항목 기준으로: {message}"},
                                  {"label": f"{b} 과제", "prompt": f"{b} 과제 기준으로: {message}"}]}
    return out


def prompt_block(res: dict[str, Any]) -> dict[str, Any]:
    """모델에 넘길 질문 대상(짧게). 근거 묶음의 필수 부분."""
    t = res.get("target") or {}
    block: dict[str, Any] = {"screen": res.get("screen", "")}
    if res.get("project_id"):
        block["project_id"] = res["project_id"]
    if res.get("pinned"):
        block["pinned"] = True
    if t:
        block["selected"] = {k: t[k] for k in ("kind", "id", "label", "text", "rev", "verified", "changed", "note") if t.get(k) not in (None, "")}
    return block
