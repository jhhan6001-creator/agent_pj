"""Engine 4.18.0 · 주간보고 양식 대조와 금요일 취합 화면 (통합 실행계획안 10장 · 13장 WR-01, ADR 071).

4.42 ~ 4.44 와 4.13 이 만든 과제 · 담당 · 개인 초안 · 제출 · PPT 초안 위에, 팀장이 웹에서 한 화면으로 보는 자료를 만든다.

양식 대조 (10장 1절 2 · 3)
  등록한 양식의 과제 머리 줄과 보고 과제 이름을 맞춰 본다. 같은 이름 · 비슷한 이름 · 양식에 없음 · 등록 안 됨으로 나눈다.
  비슷한 이름은 자동으로 잇거나 새로 등록하지 않고 후보로만 보인다(중복 등록 방지). 「기타」는 대상에서 뺀다.

시험 출력 (10장 1절 2)
  원본은 그대로 두고 복사본에 과제 하나만 넣어 자리와 줄 모양을 본다. 시험 줄은 고정 문구이며 팀 초안 판본으로 남기지 않는다.

금요일 취합 화면 (10장 2 · 5절)
  입력은 제출 기록(weekly_entries)뿐이다. 개인 초안 · 질문 · 근거 ID · AI 설정은 이 화면과 PPT 에 들어가지 않는다.
  제출 수 · 미제출 · 담당 미지정 · 수치가 다른 줄 · 양식 넘침(넘치기 시작하는 과제)을 보이고,
  초안을 만든 뒤 다시 낸 입력은 과제별로 더한 줄 · 뺀 줄 수를 세어 [새 판본 만들기] 를 권한다. 기존 판은 지우지 않는다.
"""
from __future__ import annotations

import difflib
import json
from datetime import date, datetime
from pathlib import Path
from typing import Any, Optional

from .weekly_deck import MAX_LINES
from .work_calendar import KST

SAME, SIMILAR, MISSING, UNREGISTERED = "same", "similar", "missing", "unregistered"
SIMILAR_AT = 0.6
TRIAL_LINES = {"result_lines": ["(시험 출력) 실적 세부 줄", "  (시험 출력) 한 단계 더 들여 쓴 줄"],
               "plan_lines": ["(시험 출력) 다음 주 계획 세부 줄"]}


def norm(text: str) -> str:
    return "".join(ch for ch in (text or "").lower() if ch.isalnum())


def likeness(a: str, b: str) -> float:
    x, y = norm(a), norm(b)
    if not x or not y:
        return 0.0
    if x == y:
        return 1.0
    score = difflib.SequenceMatcher(None, x, y).ratio()
    return max(score, 0.8) if (x in y or y in x) else score


def rank(a: str, b: str) -> int:
    """3 같은 이름(띄어쓰기 · 기호 무시) · 2 한쪽이 다른 쪽을 포함 · 1 글자가 비슷함 · 0 다름."""
    x, y = norm(a), norm(b)
    if not x or not y:
        return 0
    if x == y:
        return 3
    if x in y or y in x:
        return 2
    return 1 if difflib.SequenceMatcher(None, x, y).ratio() >= SIMILAR_AT else 0


def _assign(titles: list[tuple[str, str]], heads: list[str]) -> dict[str, tuple[str, int, float]]:
    """과제 하나에 머리 줄 하나. 같은 이름 → 포함 → 비슷함 순으로 먼저 짝을 짓는다(같은 머리 줄을 두 과제에 주지 않음)."""
    pairs = []
    for iid, title in titles:
        for h in heads:
            r = rank(title, h)
            if r:
                pairs.append((r, likeness(title, h), iid, h))
    pairs.sort(key=lambda p: (-p[0], -p[1]))
    out: dict[str, tuple[str, int, float]] = {}
    used: set[str] = set()
    for r, score, iid, h in pairs:
        if iid in out or h in used:
            continue
        out[iid] = (h, r, score)
        used.add(h)
    return out


def template_map(items: list[dict[str, Any]], headings: dict[str, list[str]], skip: tuple[str, ...] = ("기타",)) -> dict[str, Any]:
    """양식 머리 줄 ↔ 보고 과제. 판단만 하고 아무것도 바꾸지 않는다."""
    heads = {role: [" ".join(h.split()) for h in headings.get(role) or []] for role in ("result", "plan")}
    titles = [(it["id"], it["title"]) for it in items]
    pick = {role: _assign(titles, [h for h in heads[role] if not any(h.startswith(w) for w in skip)]) for role in heads}
    rows = []
    taken: set[str] = set()
    for it in items:
        row: dict[str, Any] = {"id": it["id"], "title": it["title"]}
        for role in ("result", "plan"):
            got = pick[role].get(it["id"])
            if got is None:
                row[role] = None
                continue
            h, r, score = got
            row[role] = {"heading": h, "status": SAME} if r == 3 else {"heading": h, "status": SIMILAR, "score": round(score, 2)}
            taken.add(h)
        found = [row[r]["status"] for r in ("result", "plan") if row[r]]
        boxes = [r for r in ("result", "plan") if heads[r]]
        row["status"] = MISSING if not found else SAME if len(found) == len(boxes) and all(f == SAME for f in found) else SIMILAR
        rows.append(row)
    loose = []
    for role in ("plan", "result"):
        for h in heads[role]:
            if h in taken or any(x["heading"] == h for x in loose):
                continue
            loose.append({"heading": h, "box": role, "status": UNREGISTERED,
                          "skip": any(h.startswith(w) for w in skip)})
    count = {k: sum(1 for r in rows if r["status"] == k) for k in (SAME, SIMILAR, MISSING)}
    count[UNREGISTERED] = sum(1 for x in loose if not x["skip"])
    return {"items": rows, "headings": loose, "count": count}


def import_plan(headings: list[str], items: list[dict[str, Any]], skip: tuple[str, ...] = ("기타",)) -> dict[str, list[Any]]:
    """[양식의 과제 가져오기]: 새 이름만 넣고, 이미 있는 과제와 비슷한 이름은 후보로만 돌려준다."""
    new: list[str] = []
    similar: list[dict[str, Any]] = []
    for raw in headings:
        h = " ".join((raw or "").split())
        if not h or h in new or any(h.startswith(w) for w in skip):
            continue
        scored = sorted(((rank(h, it["title"]), likeness(h, it["title"]), it) for it in items), key=lambda x: (-x[0], -x[1]))
        best = scored[0] if scored else (0, 0.0, None)
        if best[0] == 3:
            continue
        if best[0] == 2 or best[1] >= 0.9:   # 포함 관계이거나 거의 같은 이름: 새로 넣지 않고 후보로
            similar.append({"heading": h, "item_id": best[2]["id"], "title": best[2]["title"], "score": round(best[1], 2)})
        else:
            new.append(h)
    return {"new": new, "similar": similar}


def box_lines(items: list[dict[str, Any]], key: str) -> tuple[int, Optional[str]]:
    """fill_box 와 같은 셈: 과제 머리 줄 1 + 세부 줄(없으면 「입력 없음」 1). 넘치기 시작하는 과제 이름도 돌려준다."""
    total, first = 0, None
    for it in items:
        total += 1 + max(1, len(it.get(key) or []))
        if first is None and total > MAX_LINES:
            first = it["title"]
    return total, first


def line_changes(before: dict[str, Any], items: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """지난 초안의 과제별 줄과 지금 제출본 줄의 차이. 순서만 바뀐 줄은 세지 않는다."""
    out = []
    for it in items:
        old = before.get(it["id"]) or before.get(it["title"]) or {"result": [], "plan": []}
        added = removed = 0
        for key, field in (("result_lines", "result"), ("plan_lines", "plan")):
            a, b = set(old.get(field) or []), set(it.get(key) or [])
            added += len(b - a)
            removed += len(a - b)
        if added or removed:
            out.append({"id": it["id"], "title": it["title"], "added": added, "removed": removed})
    return out


def snapshot(items: list[dict[str, Any]]) -> dict[str, dict[str, list[str]]]:
    """초안에 들어간 과제별 줄 (팀장이 보는 제출본 글뿐)."""
    return {it["id"]: {"result": list(it.get("result_lines") or []), "plan": list(it.get("plan_lines") or [])} for it in items}


def _name(users: dict[str, dict[str, Any]], email: str) -> str:
    return (users.get(email) or {}).get("display_name") or email.split("@")[0]


def board(flow: Any, week: date) -> dict[str, Any]:
    """팀장 웹 「주간보고 취합」 한 화면. 제출 기록만 읽는다."""
    store = flow.store
    users = flow._users_by_email()
    setup = flow.setup_check()
    items = flow.draft_items(week)
    entries = store.entries(week)
    st = store.status(week)
    rows = []
    for it in items:
        mine = {e["email"]: e for e in entries if e["item_id"] == it["id"]}
        owners = [{"email": em, "name": _name(users, em), "submitted_at": (mine.get(em) or {}).get("submitted_at", "")}
                  for em in it["owners"]]
        rows.append({"id": it["id"], "title": it["title"], "owners": owners, "co_owned": len(owners) > 1,
                     "submitted": sum(1 for o in owners if o["submitted_at"]), "result_lines": it["result_lines"],
                     "plan_lines": it["plan_lines"], "conflicts": it["conflicts"]})
    lines: dict[str, Any] = {"max": MAX_LINES}
    for role, key in (("result", "result_lines"), ("plan", "plan_lines")):
        n, first = box_lines(items, key)
        lines[role] = {"count": n, "overflow_from": first}
    draft = store.draft(week)
    changes: list[dict[str, Any]] = []
    draft_out = None
    if draft:
        r = draft["result"]
        before = r.get("lines_by_item")
        changes = line_changes(before, items) if isinstance(before, dict) else []
        draft_out = {"version": draft["version"], "filename": draft["filename"], "created_at": draft["created_at"],
                     "submitted": r.get("submitted", 0), "total": r.get("total", 0), "warnings": r.get("warnings") or [],
                     "compared": isinstance(before, dict)}
    people = [{"name": _name(users, p["email"]), "items": p["items"], "submitted": p["submitted"], "done": p["done"]}
              for p in st["people"]]
    return {"week": week.isoformat(), "due": flow.deadline_text(week), "locked": st["locked"], "setup": setup,
            "status": {"submitted": st["submitted"], "total": st["total"], "people": people, "unassigned": st["unassigned"],
                       "missing": [p["name"] for p in people if not p["done"]]},
            "items": rows, "lines": lines, "draft": draft_out,
            "after_draft": {"resubmitted": flow.draft_stale(week), "items": changes,
                            "changed_lines": sum(c["added"] + c["removed"] for c in changes)},
            "trial": trial_info(flow)}


# ---------------------------------------------------------------- 시험 출력
def _trial_dir(flow: Any) -> Path:
    return flow.weekly_dir / "trials"


def trial_info(flow: Any) -> Optional[dict[str, Any]]:
    meta = _trial_dir(flow) / "latest.json"
    if not meta.exists():
        return None
    try:
        info = json.loads(meta.read_text(encoding="utf-8"))
    except ValueError:
        return None
    tpl = flow.store.template()
    info["current"] = bool(tpl) and info.get("template_id") == tpl["id"]
    return info


def trial(flow: Any, item_id: str, by: str = "") -> dict[str, Any]:
    """원본 양식의 복사본에 과제 하나만 고정 시험 줄로 넣는다. 원본 해시가 바뀌면 실패로 본다."""
    import hashlib

    from .weekly_deck import box_styles, build

    tpl = flow.store.template()
    if tpl is None or not Path(tpl["stored_path"]).exists():
        raise LookupError("주간보고 양식이 아직 없습니다. 양식을 먼저 올려 주세요.")
    item = flow.store.get_item(item_id)
    if item is None:
        raise KeyError(item_id)
    source = Path(tpl["stored_path"])
    before = hashlib.sha256(source.read_bytes()).hexdigest()
    folder = _trial_dir(flow)
    folder.mkdir(parents=True, exist_ok=True)
    out = folder / "latest.pptx"
    from .weekly_report import report_week

    result = build(source, out, report_week(datetime.now(KST).date()),
                   [{"title": item["title"], **TRIAL_LINES, "this_plan_lines": []}])
    if hashlib.sha256(source.read_bytes()).hexdigest() != before:
        out.unlink(missing_ok=True)
        raise RuntimeError("주간보고 양식 원본이 바뀌었습니다. 시험 출력을 버립니다.")
    info = {"template_id": tpl["id"], "template": tpl["filename"], "item": item["title"], "by": by,
            "at": datetime.now(KST).isoformat(timespec="seconds"), "mode": result.get("mode", "table"),
            "slide": result.get("slide"), "warnings": [w for w in result.get("warnings") or [] if "입력이 없어" not in w],
            "styles": box_styles(out), "original_kept": True, "filename": "시험출력_" + Path(tpl["filename"]).name}
    (folder / "latest.json").write_text(json.dumps(info, ensure_ascii=False), encoding="utf-8")
    return {**info, "current": True}


def trial_file(flow: Any) -> Optional[Path]:
    path = _trial_dir(flow) / "latest.pptx"
    return path if path.exists() else None
