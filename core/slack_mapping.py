"""Platform 4.40.0 · Slack 사용자 ↔ AX 계정 매핑 점검.

아침 브리핑 · 주간보고 입력 요청은 Slack ID 가 연결된 팀원에게만 간다. 시범 준비 주(W0)에 팀장이
「누가 아직 연결되지 않았는지」를 한눈에 보도록, AX 계정 목록과 Slack 워크스페이스 멤버를 대조한다.
자동으로 고치지 않는다. 연결은 기존 Slack 동기화(이메일 일치) 또는 대시보드 사용자 설정에서 한다.
"""
from __future__ import annotations

from typing import Any, Iterable, Optional


def build_mapping_report(users: Iterable[dict[str, Any]],
                         members: Optional[Iterable[dict[str, Any]]] = None) -> dict[str, Any]:
    """users: ops.list_users() 행, members: Slack users.list 를 줄인 dict(slack_user_id, email, display_name,
    is_bot, deleted, is_restricted). members 가 None 이면 Slack 을 읽지 못한 것으로 본다."""
    active = [u for u in users if u.get("is_active")]
    by_slack = {u["slack_user_id"]: u for u in active if u.get("slack_user_id")}
    humans = [m for m in (members or []) if not m.get("is_bot") and not m.get("deleted")]
    member_ids = {m["slack_user_id"] for m in humans}

    linked, missing, stale = [], [], []
    for u in sorted(active, key=lambda r: (r.get("display_name") or r.get("email") or "")):
        row = {"email": u.get("email", ""), "display_name": u.get("display_name") or u.get("email", ""),
               "role": u.get("role", ""), "slack_user_id": u.get("slack_user_id") or ""}
        if not row["slack_user_id"]:
            missing.append(row)
        elif members is not None and row["slack_user_id"] not in member_ids:
            stale.append(row)  # 연결은 있으나 워크스페이스에 없는 ID (탈퇴 · 다른 워크스페이스)
        else:
            linked.append(row)

    unknown, guests = [], []
    for m in sorted(humans, key=lambda r: r.get("display_name") or ""):
        if m["slack_user_id"] in by_slack:
            continue
        row = {"slack_user_id": m["slack_user_id"], "display_name": m.get("display_name", ""),
               "email": m.get("email", "")}
        (guests if m.get("is_restricted") else unknown).append(row)

    return {
        "slack_read": members is not None,
        "counts": {"accounts": len(active), "linked": len(linked), "missing": len(missing), "stale": len(stale),
                   "unknown_members": len(unknown), "guests": len(guests)},
        "linked": linked,
        "missing": missing,          # AX 계정은 있는데 Slack 연결이 없음 → 브리핑 · 입력 요청을 못 받음
        "stale": stale,
        "unknown_members": unknown,  # Slack 에는 있는데 AX 계정이 없음 (가입 승인 또는 무시)
        "guests": guests,            # 게스트 · Slack Connect 계정은 매핑 대상에서 뺀다 (계획안 보안 고려)
        "ready": not missing and not stale,
    }


def mapping_lines(report: dict[str, Any], limit: int = 8) -> list[str]:
    """App Home · DM 용 짧은 요약 줄."""
    c = report["counts"]
    lines = [f"연결 {c['linked']}/{c['accounts']}명" + ("" if report["slack_read"] else " · Slack 멤버 목록을 읽지 못함")]
    if report["missing"]:
        names = ", ".join(r["display_name"] for r in report["missing"][:limit])
        lines.append(f"Slack 미연결 {c['missing']}명: {names}")
    if report["stale"]:
        names = ", ".join(r["display_name"] for r in report["stale"][:limit])
        lines.append(f"워크스페이스에 없는 Slack ID {c['stale']}명: {names}")
    if report["unknown_members"]:
        names = ", ".join(r["display_name"] for r in report["unknown_members"][:limit])
        lines.append(f"AX 계정이 없는 Slack 멤버 {c['unknown_members']}명: {names}")
    if report["ready"]:
        lines.append("모든 활성 계정이 Slack 과 연결되어 있습니다.")
    return lines
