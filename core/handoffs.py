"""Platform 4.4.0 · 2단계: 선행 조건(타 팀 협조 · 샘플 조달 · 회로/펌웨어 인계) 추적.

지시서 6절 · 부록 A AX07~19. 한 과제에서 '내가 다음 일을 하려면 무엇이 먼저 와야 하는가'를 사건 원장으로 접는다.
- 원장은 4.3 의 work_events 를 함께 쓴다 (사건 유형은 dep_ 접두어). 4.3 약속 접기는 dep_ 사건을 건너뛴다.
- 규칙 추출은 명시 문장만 사건으로 만든다. 사진 속 숫자 · 흐린 라벨은 확정 재고로 보지 않는다 (AX12).
- 구조화된 협조 요청(collab_requests)은 같은 의존 건의 상태로 합친다. 요청이 하나라도 있으면 새 요청을 제안하지 않는다.
- 영업일 계산은 토 · 일만 제외한다 (공휴일 미반영, 미검증 경계로 기록).
결정 자체는 core/action_policy.decide_handoff (순수 함수)가 내린다.
"""
from __future__ import annotations

import hashlib
import re
from datetime import datetime, timedelta, timezone
from typing import Any, Iterable, Optional

from . import action_policy as ap

KST = ap.KST
KINDS = ("collab", "procure", "hwfw")
DEP_EVENT_TYPES = frozenset({
    "dep_need", "dep_review", "dep_role", "dep_requested", "dep_accepted", "dep_counter", "dep_delivered",
    "dep_stock", "dep_stock_unverified", "dep_lead", "dep_prep", "dep_eta", "dep_policy", "dep_contract_missing",
    "dep_contract_approved", "dep_contract_revised", "dep_baseline", "dep_conflict", "dep_owner", "dep_cancel",
    "dep_done",
})
# 사람이 버튼 · API 로 남길 수 있는 사건 (확인 질문 응답 · 정정)
USER_DEP_EVENT_TYPES = frozenset({"dep_stock", "dep_policy", "dep_delivered", "dep_cancel", "dep_done", "dep_owner"})
# 사건 유형 → 의존 종류 (대상이 명시되지 않은 사건을 어느 종류에 적용할지)
KIND_OF = {
    "dep_accepted": "collab", "dep_counter": "collab", "dep_delivered": "collab", "dep_review": "collab",
    "dep_stock": "procure", "dep_stock_unverified": "procure", "dep_lead": "procure", "dep_prep": "procure",
    "dep_eta": "procure", "dep_requested": "procure",
    "dep_policy": "hwfw", "dep_contract_missing": "hwfw", "dep_contract_approved": "hwfw",
    "dep_contract_revised": "hwfw", "dep_baseline": "hwfw", "dep_conflict": "hwfw",
}
ROLE_WORDS = (("팀장", "lead"), ("회로", "hw"), ("하드웨어", "hw"), ("HW", "hw"), ("펌웨어", "fw"), ("FW", "fw"),
              ("조달", "procure"), ("구매", "procure"))
LABEL = {"collab": "협조", "procure": "조달", "hwfw": "HW·FW 인계"}


# ================================================================ 영업일 (토 · 일 제외, 공휴일 미반영)
def add_business_days(d: datetime, n: int) -> datetime:
    cur = d
    step = 0
    while step < n:
        cur = cur + timedelta(days=1)
        if cur.weekday() < 5:
            step += 1
    return cur


business_days_between = ap.business_days_between


def dep_id(project_id: str, cp_key: str) -> str:
    return "hd_" + hashlib.sha1(f"{project_id}|{cp_key}".encode("utf-8")).hexdigest()[:12]


def dep_key(kind: str, item: str) -> str:
    norm = re.sub(r"\s+", "", item or "").lower()
    return "d" + hashlib.sha1(f"{kind}|{norm}".encode("utf-8")).hexdigest()[:12]


# ================================================================ 규칙 추출 (명시 문장만)
_TEAM = re.compile(r"([가-힣A-Za-z]{1,8}팀)")
_NEED = re.compile(r"([^,·]{2,40}?)(?:이|가)\s*필요")
_QTY = re.compile(r"(\d{1,4})\s*개")
_REV = re.compile(r"Rev\.?\s*([A-Z0-9])(?![A-Za-z0-9])")
_BD_TEST = re.compile(r"(\d{1,3})\s*영업일\s*(?:뒤|후)\s*(?:의\s*)?시험")
_BD_ETA = re.compile(r"(\d{1,3})\s*영업일\s*(?:뒤|후)\s*(?:에\s*)?(?:도착|입고|납품)")
_PREP = re.compile(r"준비(?:에|는|가)?\s*(\d{1,3})\s*영업일")
_LEAD = re.compile(r"(?:조달|리드\s*타임|납기)\s*(?:기간)?(?:은|는|이)?\s*(\d{1,3})\s*영업일")
_STOCK = re.compile(r"재고\s*(\d{1,4})\s*개")
_CONFIRMED = re.compile(r"(\d{1,4})\s*개(?:가|를)?\s*(?:확인됐|확인되었|확인했)")
_REQUESTED = re.compile(r"(?:이미\s*)?요청한\s*(\d{1,4})\s*개")
_ROLE = re.compile(r"나는\s*(팀장|회로|하드웨어|HW|펌웨어|FW|조달|구매)")
_OWNER_TO = re.compile(r"담당(?:이|자가|자는|은|는)?\s*([가-힣]{2,5})(?:님)?(?:으로|로)\s*(?:바뀌|변경)")
_UNDECIDED = re.compile(r"(결정되지\s*않|정해지지\s*않|미정|정하지\s*않|결정\s*전)")
_DECIDED = re.compile(r"정책(?:은|이)?\s*(?:확정|결정)(?:됐|되었|했)")
_MISSING_CONTRACT = re.compile(r"(?:(Rev\.?\s*[A-Z0-9])의\s*)?([^.]{2,60}?)(?:이|가)\s*(?:빠져|빠졌|누락)")
_ADJ = re.compile(r"^(?:승인된|최신|승인된\s*최신|필요한)\s*")


def _role_of(word: str) -> str:
    for w, r in ROLE_WORDS:
        if w == word:
            return r
    return ""


def _kind_hint(s: str) -> str:
    if any(w in s for w in ("핀맵", "펌웨어", "FW", "극성", "전압 도메인")):
        return "hwfw"
    if any(w in s for w in ("샘플", "재고", "공급사", "조달")):
        return "procure"
    if "협조" in s or _TEAM.search(s):
        return "collab"
    return ""


def _rev(s: str) -> str:
    m = _REV.search(s)
    return f"Rev.{m.group(1)}" if m else ""


def _clean_item(x: str) -> str:
    x = re.sub(r"^.*?(?:에|에는)\s+(?=\S)", "", x) if "시험에" in x else x
    x = _ADJ.sub("", x.strip())
    x = _ADJ.sub("", x)
    x = re.sub(r"\d+\s*개$", "", x).strip()
    return x[:30]


def extract_dep_rules(text: str, *, base: datetime, author_email: str = "") -> list[dict[str, Any]]:
    from .commitments import counterparty_of, parse_due, split_sentences, _quote
    out: list[dict[str, Any]] = []
    for s in split_sentences(text):
        q = _quote(s)

        def add(t: str, kind: str = "", cp: str = "", label: str = "", **payload: Any) -> None:
            out.append({"type": t, "counterparty": cp, "label": label, "purpose": kind or KIND_OF.get(t, ""),
                        "quote": q, "payload": payload})

        m = _ROLE.search(s)
        if m:
            add("dep_role", kind="role", role=_role_of(m.group(1)), author=author_email)
        # --- 필요(의존 생성) -------------------------------------------------------
        if "필요" in s and not re.search(r"준비(?:에|는|가)?\s*\d", s):
            m = _NEED.search(s)
            if m:
                bd = _BD_TEST.search(s)
                qty = _QTY.search(s)
                if bd or (qty and any(w in s for w in ("샘플", "부품"))):
                    item = _clean_item(m.group(1))
                    supplier = counterparty_of(s)[1]
                    test_at = add_business_days(base.astimezone(KST), int(bd.group(1))) if bd else None
                    add("dep_need", kind="procure", cp=dep_key("procure", item), label=supplier or "공급사",
                        item=item, qty=int(qty.group(1)) if qty else None, rev=_rev(s),
                        test_at=test_at.replace(hour=9, minute=0, second=0, microsecond=0).isoformat() if test_at else None)
                else:
                    teams = [t for t in _TEAM.findall(s)]
                    if teams:
                        item = _clean_item(m.group(1))
                        add("dep_need", kind="collab", cp=dep_key("collab", item), label=teams[-1], item=item)
        if re.search(r"(회로|HW)\s*담당(?:과|와)\s*(펌웨어|FW)\s*담당", s) and "다르" in s:
            add("dep_need", kind="hwfw", cp=dep_key("hwfw", "HW/FW 인계"), label="HW·FW", item="HW/FW 인계")
        # --- 협조 ---------------------------------------------------------------
        if "검토" in s and _TEAM.search(s) and re.search(r"[월화수목금토일]요일", s) and "역제안" not in s:
            due, prec = parse_due(s, base)
            if due and prec == "day":
                due = due[:11] + "09:00:00" + due[19:]  # 검토 당일 시작 전까지 와야 한다 (보수적)
            add("dep_review", kind="collab", review_at=due)
        if "수락" in s and not re.search(r"수락(?:하지|되지)", s):
            due, _p = parse_due(s, base)
            add("dep_accepted", due_at=due)
        if "역제안" in s:
            due, _p = parse_due(s, base)
            add("dep_counter", proposed_at=due)
        if re.search(r"(도착했|도착함|전달받았|받았다)", s) and any(w in s for w in ("도면", "외형도", "자료")):
            ok: Optional[bool] = None
            if re.search(r"(구버전|버전이\s*(?:다르|맞지\s*않|틀리)|이전\s*버전)", s):
                ok = False
            elif re.search(r"버전(?:이|도)?\s*맞", s):
                ok = True
            add("dep_delivered", version_ok=ok)
        if re.search(r"(외형도|도면)[^.]*(구버전|이전\s*버전)[^.]*(확인|정정)", s):
            add("dep_delivered", version_ok=False)
        # --- 조달 ---------------------------------------------------------------
        m = _PREP.search(s)
        if m:
            add("dep_prep", days=int(m.group(1)))
        m = _LEAD.search(s)
        if m:
            add("dep_lead", days=int(m.group(1)))
        if "사진" in s and _QTY.search(s):
            add("dep_stock_unverified", seen=int(_QTY.search(s).group(1)))
        else:
            m = _STOCK.search(s) or (_CONFIRMED.search(s) if ("배정" in s or "Rev" in s or "재고" in s) else None)
            if m:
                add("dep_stock", qty=int(m.group(1)), verified=True)
        m = _REQUESTED.search(s)
        if m:
            add("dep_requested", qty=int(m.group(1)))
            e = _BD_ETA.search(s)
            if e:
                eta = add_business_days(base.astimezone(KST), int(e.group(1)))
                add("dep_eta", qty=int(m.group(1)),
                    eta_at=eta.replace(hour=9, minute=0, second=0, microsecond=0).isoformat())
        # --- 회로 · 펌웨어 -------------------------------------------------------
        if "정책" in s and ("충전" in s or "동시" in s) and not ("서로 다르" in s):
            if _UNDECIDED.search(s):
                add("dep_policy", decided=False)
            elif _DECIDED.search(s):
                add("dep_policy", decided=True)
        m = _MISSING_CONTRACT.search(s)
        if m and any(w in s for w in ("극성", "전압", "핀", "초기 상태", "신호")):
            rev = (m.group(1) or _rev(s)).replace(" ", "")
            phrase = re.sub(r"^.*?의\s+", "", m.group(2).strip())
            phrase = re.sub(r"^[A-Z0-9]\s+", "", phrase)  # "Rev.B 충전 ..." 에서 남는 개정 문자
            items = [x.strip() for x in re.split(r"\s*(?:과|와|,|및)\s+|(?<=극성)과\s*", phrase) if x.strip()]
            add("dep_contract_missing", items=[i[:30] for i in items][:5], rev=rev, wip="보완 중" in s or "보완중" in s)
        if "핀맵" in s and re.search(r"승인(?:됐|되었|완료)", s) and "대기" not in s:
            add("dep_contract_approved", rev=_rev(s))
        if "핀맵" in s and "정정" in s:
            revs = _REV.findall(s)
            add("dep_contract_revised", rev=f"Rev.{revs[-1]}" if revs else "")
        m = re.search(r"기존\s*코드\s*기준(?:은|이)?\s*(Rev\.?\s*[A-Z0-9])", s)
        if m:
            add("dep_baseline", rev=m.group(1).replace(" ", ""))
        if "서로 다르" in s and re.search(r"(HW|회로)", s) and re.search(r"(FW|펌웨어)", s):
            add("dep_conflict", pending=bool(re.search(r"승인\s*대기", s)))
        # --- 담당 변경 ---------------------------------------------------------
        m = _OWNER_TO.search(s)
        if m:
            add("dep_owner", kind=_kind_hint(s), owner_name=m.group(1))
    return out


# ================================================================ 사건 접기 → 의존 건별 상태
def _fresh() -> dict[str, Any]:
    return {"state": "none", "accepted_due": None, "counter_at": None, "version_ok": None, "review_at": None,
            "stock_qty": None, "stock_verified": False, "stock_seen": None, "lead_days": None, "prep_days": None,
            "requested_qty": 0, "eta_at": None, "policy_decided": None, "contract_missing": [], "contract_wip": False,
            "contract_rev": "", "contract_approved_rev": "", "baseline_rev": "", "conflict": False,
            "conflict_pending": False, "status": "open", "owner_name": "", "owner_email": "", "structured_id": ""}


def _apply(d: dict[str, Any], t: str, p: dict[str, Any]) -> None:
    if t == "dep_review":
        d["review_at"] = p.get("review_at") or d["review_at"]
    elif t == "dep_requested":
        d["requested_qty"] = max(int(d["requested_qty"] or 0), int(p.get("qty") or 0))
        if d["state"] == "none":
            d["state"] = "requested"
    elif t == "dep_accepted":
        d["state"], d["accepted_due"] = "accepted", p.get("due_at") or d["accepted_due"]
    elif t == "dep_counter":
        d["state"], d["counter_at"] = "counter", p.get("proposed_at")
    elif t == "dep_delivered":
        d["state"], d["version_ok"] = "delivered", p.get("version_ok")
    elif t == "dep_stock":
        d["stock_qty"], d["stock_verified"], d["stock_seen"] = int(p.get("qty") or 0), bool(p.get("verified", True)), None
    elif t == "dep_stock_unverified":
        d["stock_seen"], d["stock_verified"], d["stock_qty"] = p.get("seen"), False, None
    elif t == "dep_lead":
        d["lead_days"] = p.get("days")
    elif t == "dep_prep":
        d["prep_days"] = p.get("days")
    elif t == "dep_eta":
        d["eta_at"] = p.get("eta_at")
        if d["state"] == "none":
            d["state"] = "requested"
    elif t == "dep_policy":
        d["policy_decided"] = bool(p.get("decided"))
    elif t == "dep_contract_missing":
        d["contract_missing"] = list(p.get("items") or [])[:5]
        d["contract_wip"] = bool(p.get("wip"))
        d["contract_rev"] = p.get("rev") or d["contract_rev"]
    elif t == "dep_contract_approved":
        d["contract_approved_rev"] = p.get("rev") or d["contract_rev"] or "승인본"
        d["contract_missing"], d["contract_wip"] = [], False
        d["policy_decided"] = True if d["policy_decided"] is None else d["policy_decided"]
    elif t == "dep_contract_revised":
        # 승인된 핀맵이 정정됨: 승인본은 무효, HW 담당이 보완 중으로 본다 (버전 정정)
        d["contract_rev"] = p.get("rev") or d["contract_rev"]
        d["contract_approved_rev"], d["contract_wip"] = "", True
        d["contract_missing"] = d["contract_missing"] or ["정정된 핀맵"]
    elif t == "dep_baseline":
        d["baseline_rev"] = p.get("rev") or ""
    elif t == "dep_conflict":
        d["conflict"], d["conflict_pending"] = True, bool(p.get("pending"))
    elif t == "dep_owner":
        d["owner_name"], d["owner_email"] = p.get("owner_name") or "", p.get("owner_email") or ""
    elif t == "dep_cancel":
        d["status"] = "cancelled"
    elif t == "dep_done":
        d["status"] = "done"


def fold_deps(events: list[dict[str, Any]]) -> tuple[dict[str, dict[str, Any]], dict[str, str]]:
    """(의존 건, 작성자별 역할). 대상 없는 사건은 같은 종류의 문맥과 그 시점의 의존 건 모두에 적용한다.
    의존 건이 나중에 생기면 그때까지 쌓인 종류별 문맥을 물려받는다 (같은 원문 안 문장 순서와 무관)."""
    deps: dict[str, dict[str, Any]] = {}
    ctx: dict[str, dict[str, Any]] = {k: _fresh() for k in KINDS}
    roles: dict[str, str] = {}
    for ev in events:
        t = ev["event_type"]
        if not t.startswith("dep_"):
            continue
        p = ev.get("payload") or {}
        if t == "dep_role":
            who = (p.get("author") or ev.get("author_email") or "").lower()
            if who and p.get("role"):
                roles[who] = p["role"]
            continue
        if t == "dep_need":
            kind = ev["purpose"] if ev["purpose"] in KINDS else "collab"
            did = dep_id(ev["project_id"], ev["cp_key"])
            d = deps.get(did)
            if d is None:
                d = {"id": did, "project_id": ev["project_id"], "cp_key": ev["cp_key"], "kind": kind,
                     "item": p.get("item") or LABEL[kind], "label": ev["cp_label"] or LABEL[kind],
                     "need_qty": p.get("qty"), "rev": p.get("rev") or "", "test_at": p.get("test_at"),
                     "author_email": ev["author_email"], "evidence": [], "events": 0, "cycle": 1,
                     **{k: (list(v) if isinstance(v, list) else v) for k, v in ctx[kind].items()}}
                deps[did] = d
            else:
                d["need_qty"] = p.get("qty") or d["need_qty"]
                d["test_at"] = p.get("test_at") or d["test_at"]
            d["evidence"].append(ev["event_id"])
            d["events"] += 1
            continue
        if ev["cp_key"]:
            targets = [d for d in deps.values() if d["cp_key"] == ev["cp_key"]]
        else:
            kind = ev["purpose"] if ev["purpose"] in KINDS else KIND_OF.get(t, "")
            if kind:
                _apply(ctx[kind], t, p)
            targets = [d for d in deps.values() if not kind or d["kind"] == kind]
        for d in targets:
            _apply(d, t, p)
            d["evidence"].append(ev["event_id"])
            d["events"] += 1
    return deps, roles


# ================================================================ 서비스 (CommitmentService 에 붙는다)
_COLLAB_STATE = {"pending": "requested", "discussing": "counter", "accepted": "accepted", "done": "delivered",
                 "declined": "declined", "cancelled": "none"}


class HandoffService:
    """의존 건 사실 조립 · 결정. 원장 · 권한 · 개인 PC 상태는 CommitmentService 와 공유한다."""

    def __init__(self, svc: Any):
        self.svc = svc

    @property
    def store(self):
        return self.svc.store

    def _structured(self, pid: str) -> list[dict[str, Any]]:
        collab = getattr(self.svc.engine, "collab", None)
        if collab is None:
            return []
        try:
            return collab.list_collabs(project_id=pid, include_closed=True, limit=50)
        except Exception:  # noqa: BLE001
            return []

    def _merge_structured(self, deps: dict[str, dict[str, Any]], pid: str, user_email: str) -> None:
        """구조화된 협조 요청을 같은 의존 건에 합친다 (재요청 금지). 맞는 건이 없으면 요청 자체를 의존 건으로 둔다."""
        em = (user_email or "").lower()
        for r in self._structured(pid):
            st = _COLLAB_STATE.get(str(r.get("status") or ""), "requested")
            title = str(r.get("title") or "")
            hit = None
            for d in deps.values():
                if d["kind"] != "collab":
                    continue
                words = [w for w in re.split(r"\s+", d["item"]) if len(w) >= 2]
                if any(w in title for w in words):
                    hit = d
                    break
            if hit is None:
                if str(r.get("requester_email") or "").lower() != em or st in ("none", "declined"):
                    continue
                did = dep_id(pid, "c" + str(r.get("id"))[:18])
                hit = {"id": did, "project_id": pid, "cp_key": "c" + str(r.get("id"))[:18], "kind": "collab",
                       "item": title[:30] or "협조 요청", "label": r.get("assignee_name") or "협조 담당",
                       "need_qty": None, "rev": "", "test_at": None, "author_email": em, "evidence": [],
                       "events": 0, "cycle": 1, **_fresh()}
                deps[did] = hit
            hit["structured_id"] = str(r.get("id") or "")
            if st == "counter":
                prop = ""
                for resp in reversed(r.get("responses") or []):
                    if isinstance(resp, dict) and resp.get("proposed_due_date"):
                        prop = str(resp["proposed_due_date"])
                        break
                hit["state"], hit["counter_at"] = "counter", (prop + "T18:00:00+09:00") if len(prop) == 10 else (prop or None)
            elif st == "accepted":
                due = str(r.get("due_date") or "")
                hit["state"] = "accepted" if hit["state"] != "delivered" else hit["state"]
                hit["accepted_due"] = (due + "T18:00:00+09:00") if len(due) == 10 else (due or hit["accepted_due"])
            elif st == "delivered":
                hit["state"] = "delivered"
            elif st in ("requested",) and hit["state"] == "none":
                hit["state"] = "requested"
            hit["evidence"].append(f"collab:{r.get('id')}")

    def facts_for_project(self, pid: str, user_email: str, *, display_name: str = "", visible: bool = True,
                          now: Optional[datetime] = None) -> list[ap.HandoffFacts]:
        if visible:
            self.svc.ingest_project(pid, now=now)
        deps, roles = fold_deps(self.store.events(pid))
        if visible:
            self._merge_structured(deps, pid, user_email)
        em = (user_email or "").lower()
        role = roles.get(em, "")
        online = self.svc.pc_online_fn(user_email) if user_email else False
        out = []
        for d in deps.values():
            if d["kind"] == "hwfw":
                owner_is_me = role in ("hw", "fw", "lead") and not (d["owner_name"] and d["owner_name"] != display_name)
            elif d["owner_email"]:
                owner_is_me = d["owner_email"] == em
            elif d["owner_name"]:
                owner_is_me = bool(display_name) and d["owner_name"] == display_name
            else:
                owner_is_me = bool(em) and d["author_email"] == em
            draft = None
            sent = False
            if d["kind"] == "procure":
                draft, sent = self.svc._mail_state(d["id"], d["cycle"], user_email)
            out.append(ap.HandoffFacts(
                id=d["id"], project_id=pid, kind=d["kind"], item=d["item"], counterparty=d["label"],
                role=role, owner_is_me=owner_is_me, status=d["status"], state=d["state"], cycle=d["cycle"],
                need_by=d["review_at"] if d["kind"] == "collab" else d["test_at"],
                accepted_due=d["accepted_due"], counter_at=d["counter_at"], version_ok=d["version_ok"],
                need_qty=d["need_qty"], rev=d["rev"], stock_qty=d["stock_qty"], stock_verified=d["stock_verified"],
                stock_seen=d["stock_seen"], lead_days=d["lead_days"], prep_days=d["prep_days"],
                requested_qty=int(d["requested_qty"] or 0), eta_at=d["eta_at"], policy_decided=d["policy_decided"],
                contract_missing=list(d["contract_missing"]), contract_wip=d["contract_wip"],
                contract_rev=d["contract_rev"], contract_approved_rev=d["contract_approved_rev"],
                baseline_rev=d["baseline_rev"], conflict=d["conflict"], conflict_pending=d["conflict_pending"],
                structured_id=d["structured_id"], draft=draft, sent=sent, pc_online=online, visible=visible,
                evidence=list(d["evidence"])[-6:], version=d["events"]))
        return out

    def decisions_for(self, user_email: str, pids: Iterable[str], *, display_name: str = "",
                      now: Optional[datetime] = None, prefs: Optional[list[Any]] = None,
                      events: Optional[list[dict[str, Any]]] = None) -> list[tuple[ap.HandoffFacts, ap.Decision]]:
        now = now or datetime.now(KST)
        out = []
        for pid in pids:
            for f in self.facts_for_project(pid, user_email, display_name=display_name, now=now):
                out.append((f, self._decide(f, user_email, now, prefs=prefs, events=events)))
        return out

    def _decide(self, f: ap.HandoffFacts, user_email: str, now: datetime, *, prefs: Optional[list[Any]] = None,
                events: Optional[list[dict[str, Any]]] = None) -> ap.Decision:
        d = ap.decide_handoff(f, user_email, now)
        hook = getattr(self.svc, "personalize", None)
        return hook(d, user_email, now, counterparty=f.counterparty, prefs=prefs, events=events) if hook else d

    def find(self, pid: str, did: str, user_email: str, *, display_name: str = "", visible: bool = True,
             now: Optional[datetime] = None) -> Optional[tuple[ap.HandoffFacts, ap.Decision]]:
        now = now or datetime.now(KST)
        for f in self.facts_for_project(pid, user_email, display_name=display_name, visible=visible, now=now):
            if f.id == did:
                return f, self._decide(f, user_email, now)
        return None

    def ref(self, pid: str, did: str) -> Optional[dict[str, Any]]:
        deps, _roles = fold_deps(self.store.events(pid))
        d = deps.get(did)
        return {"cp_key": d["cp_key"], "label": d["label"], "purpose": d["kind"]} if d else None

    def record_event(self, pid: str, user_email: str, event_type: str, *, ref: Optional[dict[str, Any]] = None,
                     payload: Optional[dict[str, Any]] = None, occurred: Optional[datetime] = None) -> bool:
        if event_type not in USER_DEP_EVENT_TYPES:
            raise ValueError("기록할 수 없는 사건입니다.")
        import uuid
        ev = {"type": event_type, "counterparty": (ref or {}).get("cp_key", ""), "label": (ref or {}).get("label", ""),
              "purpose": (ref or {}).get("purpose", ""), "quote": "", "payload": payload or {}}
        when = occurred or datetime.now(KST)
        return self.store.add_event(pid, source_kind="user", source_id=f"{user_email}:{uuid.uuid4().hex[:8]}",
                                    revision="1", event=ev, occurred_at=when.astimezone(timezone.utc).isoformat(),
                                    origin="user", author_email=user_email)

    def answer(self, pid: str, user_email: str, f: ap.HandoffFacts, d: ap.Decision, option: str,
               value: Any = None) -> str:
        """확인 질문 응답 → 사건. 반환: 기록한 결과 코드. 잘못된 입력은 ValueError."""
        ref = {"cp_key": self.ref(pid, f.id)["cp_key"] if self.ref(pid, f.id) else "", "label": f.counterparty,
               "purpose": f.kind}
        if d.action == "check_stock":
            need = int(f.need_qty or 0)
            if option == "확인 중":
                return "later"
            if option == "0개":
                qty = 0
            elif option.endswith("개 이상"):
                qty = need
            else:
                try:
                    qty = int(value)
                except (TypeError, ValueError):
                    raise ValueError("확인된 수량을 숫자로 입력해 주십시오.") from None
                if not 0 <= qty <= max(need, 0) + 1000:
                    raise ValueError("수량 범위를 확인해 주십시오.")
            self.record_event(pid, user_email, "dep_stock", ref=ref, payload={"qty": qty, "verified": True})
            return "stock"
        if d.action == "confirm_power_policy":
            if option == "결정 보류":
                return "later"
            self.record_event(pid, user_email, "dep_policy", ref=ref,
                              payload={"decided": True, "value": "allow" if option == "구동 허용" else "block"})
            return "policy"
        raise ValueError("지원하지 않는 확인 질문입니다.")
