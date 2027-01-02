"""Platform 4.96.0 · 메일 받는 사람과 첨부 공개 범위 확인 · 주소록 초성 추천 (RD-AX 5.0 작업 단위 19, ADR 098).

통합설계안 v1.2 15.2(주소록 · 메일), 7.2 메일 · 협조 행(「첨부는 팀 한정 자료입니다」), 22.5(발송 직전 비활성 계정 · 외부 수신자 · 첨부 공개 범위 재검사),
16.1 단위 19 완료 조건 「수신자와 첨부 공개 범위 확인」.

이 모듈은 화면 · 서버 어느 쪽에도 묶이지 않은 순수 함수다. 받는 사람이 누구인지(등록 팀원 · 활성 · 과제를 볼 수 있는지)는
부르는 쪽이 `Reader` 로 넘긴다. 메일 발송(`mail_client.MailService.send_draft`)과 확인 주소(`GET /api/me/mail/drafts/{id}/check`)가
같은 `evaluate` 를 써서 확인 화면과 실제 발송의 판단이 갈리지 않는다.
"""
from __future__ import annotations

import email.utils
import hashlib
import json
import re
from dataclasses import dataclass, field
from typing import Any, Callable, Iterable, Optional

# ---------------------------------------------------------------- 한글 초성
_CHO = "ㄱㄲㄴㄷㄸㄹㅁㅂㅃㅅㅆㅇㅈㅉㅊㅋㅌㅍㅎ"
_JAMO = set(_CHO)


def chosung(text: str) -> str:
    """한글 음절은 초성으로, 나머지 글자는 그대로(소문자). 「홍길동」→「ㅎㄱㄷ」."""
    out = []
    for ch in text or "":
        code = ord(ch)
        if 0xAC00 <= code <= 0xD7A3:
            out.append(_CHO[(code - 0xAC00) // 588])
        else:
            out.append(ch.lower())
    return "".join(out)


def is_chosung_query(q: str) -> bool:
    """초성만으로 된 검색어인가(공백 제외 2글자 이상). 한 글자 초성은 후보가 너무 많아 쓰지 않는다."""
    s = re.sub(r"\s+", "", q or "")
    return len(s) >= 2 and all(c in _JAMO for c in s)


def chosung_match(q: str, name: str) -> int:
    """초성 일치 순위: 0 = 전체 일치, 1 = 앞부분, 2 = 중간, 9 = 없음."""
    s = re.sub(r"\s+", "", q or "")
    c = re.sub(r"\s+", "", chosung(name))
    if not s or not c:
        return 9
    return 0 if c == s else 1 if c.startswith(s) else 2 if s in c else 9


# ---------------------------------------------------------------- 받는 사람 판정
KIND_LABEL = {
    "in_scope": "볼 수 있음",
    "no_access": "이 과제를 볼 수 없는 팀원",
    "inactive": "비활성 계정",
    "internal": "회사 주소 · 미등록",
    "external": "외부 주소",
    "unknown": "등록 팀원 아님",
}


@dataclass
class Reader:
    """받는 사람을 판정하는 데 필요한 사실. 부르는 쪽(api_server)이 채운다."""
    member: Callable[[str], Optional[dict[str, Any]]]          # 주소 → 등록 팀원 {name, active} 또는 None
    can_view: Callable[[str, str], bool]                          # (주소, 과제 번호) → 볼 수 있는가(비공개 과제 포함)
    org_domains: tuple[str, ...] = ()
    source_state: Callable[[dict[str, Any]], str] = field(default=lambda _s: "ok")  # 사본이 아직 살아 있는가: ok · withdrawn · gone · no_access


def addresses(raw: str) -> list[str]:
    out: list[str] = []
    for _n, a in email.utils.getaddresses([raw or ""]):
        a = (a or "").strip().lower()
        if "@" in a and a not in out:
            out.append(a)
    return out


def _kind(addr: str, scope: Optional[dict[str, Any]], rd: Reader) -> tuple[str, str]:
    m = rd.member(addr)
    name = (m or {}).get("name") or ""
    if m is not None and not m.get("active", True):
        return "inactive", name
    if m is not None:
        if scope and scope.get("project_id") and not rd.can_view(addr, str(scope["project_id"])):
            return "no_access", name
        return "in_scope", name
    domain = addr.rsplit("@", 1)[-1]
    if rd.org_domains:
        return ("internal" if domain in rd.org_domains else "external"), name
    return "unknown", name


def evaluate(draft: dict[str, Any], rd: Reader) -> dict[str, Any]:
    """발송 직전 확인표. 받는 사람 · 참조마다 종류, 첨부마다 공개 범위, 막힘 · 확인 필요, 확인 지문.

    - 공개 범위(scope)가 없는 초안(일반 메일 · 기존 초안)은 정보만 돌려준다(need_ack False). 외부 주소는 「외부」로 보인다.
    - 공개 범위가 있는 초안(공유 사본에서 만든 메일)은:
      · 비공개 과제의 사본을 그 과제를 볼 수 없는 사람에게 보내면 막는다(blocked, 확인으로 풀 수 없다).
      · 사본이 철회됐거나 지워졌거나 보내는 사람이 볼 수 없게 되면 막는다.
      · 그 밖에 범위 밖 사람(외부 · 미등록 · 과제를 볼 수 없는 팀원)이 있으면 그 사람과 까닭을 보이고 확인(need_ack)을 받는다.
    - 지문은 받는 사람 · 참조 · 첨부 · 공개 범위를 묶는다. 하나라도 바뀌면 이전 확인은 쓸 수 없다(22.5 「수신자나 첨부가 바뀌면 새 확인」).
    """
    scope = draft.get("scope") or None
    to, cc = addresses(draft.get("to_addrs") or ""), addresses(draft.get("cc_addrs") or "")
    cc = [a for a in cc if a not in to]
    rows = []
    for field_name, addrs in (("to", to), ("cc", cc)):
        for a in addrs:
            kind, name = _kind(a, scope, rd)
            rows.append({"address": a, "name": name, "field": field_name, "kind": kind, "label": KIND_LABEL[kind],
                         "outside": bool(scope) and kind != "in_scope"})
    atts = []
    for a in draft.get("attachments") or []:
        atts.append({"name": a.get("name", ""), "scoped": bool(a.get("scope")) and bool(scope),
                     "scope_label": (scope or {}).get("label", "") if a.get("scope") else ""})
    blocked: list[dict[str, str]] = []
    outside = [r for r in rows if r["outside"]]
    if scope:
        state = rd.source_state(scope)
        if state != "ok":
            blocked.append({"code": f"source_{state}", "text": {
                "withdrawn": f"{scope.get('source', '사본')}이 철회되어 보낼 수 없습니다.",
                "gone": f"{scope.get('source', '사본')}을 찾을 수 없습니다.",
                "no_access": "이 과제의 자료를 볼 권한이 없어 보낼 수 없습니다.",
            }.get(state, "원본 자료를 확인하지 못해 보낼 수 없습니다.")})
        if scope.get("private") and outside:
            blocked.append({"code": "private_scope", "text": "비공개 과제의 사본은 그 과제에 참여한 팀원에게만 보낼 수 있습니다: "
                            + ", ".join(r["address"] for r in outside)})
    fp = fingerprint(to, cc, draft.get("attachments") or [], scope)
    summary = ""
    if blocked:
        summary = blocked[0]["text"]
    elif outside:
        n_att = sum(1 for a in atts if a["scoped"])
        summary = (f"{(scope or {}).get('label', '팀 한정')} 자료입니다. 범위 밖 {len(outside)}명에게 본문"
                   + (f"과 첨부 {n_att}건" if n_att else "") + "이 갑니다.")
    return {"scope": scope, "recipients": rows, "attachments": atts, "outside": outside, "blocked": blocked,
            "need_ack": bool(scope) and not blocked and bool(outside), "fingerprint": fp, "summary": summary,
            "external": [r["address"] for r in rows if r["kind"] == "external"]}


def fingerprint(to: Iterable[str], cc: Iterable[str], attachments: Iterable[dict[str, Any]], scope: Optional[dict[str, Any]]) -> str:
    raw = json.dumps({"to": sorted(to), "cc": sorted(cc), "att": sorted(str(a.get("path") or a.get("name") or "") for a in attachments),
                      "scope": {k: (scope or {}).get(k) for k in ("kind", "project_id", "snapshot_id", "private")}},
                     ensure_ascii=False, sort_keys=True)
    return hashlib.sha256(raw.encode("utf-8")).hexdigest()[:20]


class MailScopeError(ValueError):
    """공개 범위 때문에 보내지 않았다. code: scope_blocked(풀 수 없음) · scope_ack(확인 필요)."""

    def __init__(self, message: str, *, code: str, check: dict[str, Any]):
        super().__init__(message)
        self.code = code
        self.check = check


def guard(check: dict[str, Any], ack: str) -> None:
    """발송 직전: 막힘이면 보내지 않는다. 확인이 필요하면 지금 지문과 같은 확인만 받는다."""
    if check["blocked"]:
        raise MailScopeError(check["blocked"][0]["text"], code="scope_blocked", check=check)
    if check["need_ack"] and ack != check["fingerprint"]:
        raise MailScopeError(check["summary"] + " 받는 사람과 첨부를 확인한 뒤 보내 주세요.", code="scope_ack", check=check)


# ---------------------------------------------------------------- 공유 사본 → 메일 본문
def snapshot_mail(snap: dict[str, Any], *, project_name: str, sender_name: str) -> tuple[str, str]:
    """공유 사본(ADR 092)을 메일 제목 · 본문(일반 글)으로. 사람이 적은 칸과 고른 문장만 싣는다. 모델을 부르지 않는다."""
    from .me_share import FIELDS, LEARN, SOURCE_LABEL

    label = snap.get("snapshot_label") or f"S-{snap.get('snapshot_id')}"
    title = str(snap.get("title") or "").strip() or "제안"
    subject = f"[{project_name}] {title} ({label})"
    lines = ["안녕하세요,", f"선행연구팀 {sender_name}입니다.", "", f"'{project_name}' 아이디어방에 올린 제안을 공유드립니다.", "", f"■ {title}"]
    fields = snap.get("fields") or {}
    for k, lab in FIELDS:
        if fields.get(k):
            lines.append(f"- {lab}: {fields[k]}")
    quotes = [q for q in snap.get("quotes") or [] if q]
    if quotes:
        lines += ["", "고른 문장:"] + [f"  「{q}」" for q in quotes]
    learn = snap.get("learn") or {}
    if any(learn.values()):
        lines += ["", "판단 변경 이유(일반화한 절차):"] + [f"- {lab}: {learn[k]}" for k, lab in LEARN if learn.get(k)]
    files = snap.get("files") or []
    if files:
        lines += ["", f"세부 자료({len(files)}건)를 함께 첨부드립니다."]
    lines += ["", f"※ {label} · {SOURCE_LABEL}"]
    return subject[:240], "\n".join(lines)
