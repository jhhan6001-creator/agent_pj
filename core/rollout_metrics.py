"""Platform 4.91.0 · 운영 전환 측정 (RD-AX 5.0 작업 단위 14, ADR 091).

통합설계안 v1.2 17.1(실제 쓰임 지표) · 17.2(반응 속도와 비용) · 30.2(평가표), 통합개발기준 2.9(비교 실험) · 2.13(중지 기준) · 충돌 C4 · C5.

원칙
- 개인방 질문 · 답 · 기억의 글은 읽지 않는다. 방 · 발화의 시각과 건수만 센다(17.1 「개인방의 질문 내용을 읽는 방식으로 측정하지 않는다」).
- 사람별 표 · 순위 · 수락률을 만들지 않는다. 모든 값은 팀 전체 건수다(18.1 팀장 화면 직원 자동 점수 없음, C5).
- 비율보다 분자 / 분모를 먼저 낸다. 표본이 SMALL_N 보다 작으면 비율을 내지 않는다. 95 백분위는 AI 관측(ADR 069)의 P95_MIN 규칙을 따른다.
- 결과당 토큰의 분모는 사람이 맞음으로 판정한 결과 수다. 0건이면 「산출 불가」(17.2, C4). 자동 판정 통과는 분모가 아니다.
- 연결된 자료가 없는 지표는 「연결 전」과 그 지표를 채울 단위를 적는다. 수치를 꾸며 채우지 않는다.
- 체류 시간 · 메시지 수 · 모델 소비를 늘리는 목표를 두지 않는다(17.1).
"""
from __future__ import annotations

import json
import os
import sqlite3
from contextlib import closing
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any, Optional

from . import ai_observe
from .db_utils import connect
from .work_calendar import KST

SMALL_N = 10
DAYS_DEFAULT = 14
DAYS_MAX = 90


def _since(days: int, now: Optional[datetime] = None) -> str:
    now = now or datetime.now(timezone.utc)
    return (now - timedelta(days=days)).isoformat(timespec="seconds")


def _kst_day(ts: str) -> str:
    try:
        d = datetime.fromisoformat(ts)
    except (TypeError, ValueError):
        return ""
    if d.tzinfo is None:
        d = d.replace(tzinfo=timezone.utc)
    return d.astimezone(KST).date().isoformat()


def _has(conn: Any, table: str) -> bool:
    return conn.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name=?", (table,)).fetchone() is not None


def ratio(num: int, den: int) -> dict[str, Any]:
    """분자 / 분모. 분모가 0 이면 값 없음, 작은 표본이면 비율을 내지 않는다."""
    out: dict[str, Any] = {"num": int(num), "den": int(den), "rate": None, "small": den < SMALL_N}
    if den and not out["small"]:
        out["rate"] = round(num / den, 3)
    return out


def metric(key: str, label: str, status: str, *, value: Any = None, note: str = "", basis: str = "", target: str = "",
           unit: str = "") -> dict[str, Any]:
    return {"key": key, "label": label, "status": status, "value": value, "note": note, "basis": basis, "target": target,
            "unit": unit}


def not_connected(key: str, label: str, by: str, basis: str, target: str = "") -> dict[str, Any]:
    return metric(key, label, "not_connected", note=f"측정 자료가 아직 연결되지 않았습니다({by}).", basis=basis, target=target)


# ---------------------------------------------------------------- 개별 지표
def rooms_usage(conn: Any, since: str) -> list[dict[str, Any]]:
    """개인방 재방문 · 같은 방 이어 쓰기(17.1 팀 정착). 시각 · 건수만 읽는다."""
    basis = "v1.2 17.1 「자발적 재방문, 같은 방 이어 쓰기」"
    if not (_has(conn, "me_rooms") and _has(conn, "me_turns")):
        return [not_connected("revisit", "자발적 재방문", "05 개인방 표 없음", basis)]
    rows = conn.execute("SELECT owner, room_id, created_at FROM me_turns WHERE role='user' AND created_at>=?", (since,)).fetchall()
    owner_days: dict[str, set[str]] = {}
    room_days: dict[str, set[str]] = {}
    for r in rows:
        d = _kst_day(r["created_at"])
        owner_days.setdefault(r["owner"], set()).add(d)
        room_days.setdefault(r["room_id"], set()).add(d)
    users = len(owner_days)
    back = sum(1 for ds in owner_days.values() if len(ds) >= 2)
    rooms = len(room_days)
    cont = sum(1 for ds in room_days.values() if len(ds) >= 2)
    return [
        metric("revisit", "자발적 재방문", "measured", value=ratio(back, users), unit="명",
               note="기간 안에 개인방에 질문한 사람 중 이틀 이상 질문한 사람. 사람 이름 없이 건수만", basis=basis),
        metric("same_room", "같은 방 이어 쓰기", "measured", value=ratio(cont, rooms), unit="방",
               note="질문이 있었던 방 중 이틀 이상 이어 쓴 방", basis=basis),
    ]


def job_recovery(conn: Any, since: str) -> list[dict[str, Any]]:
    """작업 회복 · 중복 실행(17.1, 30.3 ④ 완료 · 진행 · 미확인 분리)."""
    basis = "v1.2 17.1 「작업 회복」, 30.3 ④"
    if not _has(conn, "job_refs"):
        return [not_connected("job_recovery", "작업 회복", "04 작업-결과 연결표 없음", basis)]
    rows = conn.execute("SELECT status, result_kind, interrupted, seen_at FROM job_refs "
                        "WHERE started_at>=?", (since,)).fetchall()
    status = {"running": 0, "done": 0, "failed": 0, "stopped": 0, "interrupted": 0, "other": 0}
    with_result = seen = 0
    for r in rows:
        if r["interrupted"]:
            status["interrupted"] += 1
        elif r["status"] == "failed" and r["result_kind"] == "cancelled":
            status["stopped"] += 1
        elif r["status"] in status:
            status[r["status"]] += 1
        else:
            status["other"] += 1
        if r["status"] == "done":
            with_result += 1
            seen += 1 if r["seen_at"] else 0
    dup = conn.execute("SELECT COUNT(*) AS n FROM (SELECT owner, request_id FROM job_refs WHERE request_id<>'' AND started_at>=? "
                       "GROUP BY owner, request_id HAVING COUNT(*)>1)", (since,)).fetchone()["n"]
    return [
        metric("jobs_by_state", "작업 상태 분리", "measured", value={**status, "total": len(rows)}, unit="건",
               note="완료 · 진행 · 멈춤 · 재시작으로 끊김을 따로 센다. 끊긴 작업은 성공으로 꾸미지 않는다(ADR 079)", basis=basis),
        metric("results_opened", "결과 열람", "measured", value=ratio(seen, with_result), unit="건",
               note="결과가 난 작업 중 실제로 연 작업(ADR 079: 열었을 때만 확인)", basis=basis),
        metric("duplicate_runs", "같은 요청 번호의 중복 실행", "measured", value=int(dup), unit="건", target="0건",
               note="한 요청 번호로 작업이 둘 이상 선 경우", basis="v1.2 17.1 「중복 외부 동작 0건」, 16.4 표"),
    ]


def edit_safety(conn: Any, since: str, signals: list[dict[str, Any]]) -> dict[str, Any]:
    basis = "v1.2 17.1 「동시 편집 안전」, 16.4 표"
    kept = conn.execute("SELECT COUNT(*) AS n FROM edit_drafts WHERE created_at>=?", (since,)).fetchone()["n"] \
        if _has(conn, "edit_drafts") else None
    lost = sum(1 for s in signals if s["signal"] == "draft_loss")
    return metric("edit_safety", "동시 편집 안전", "measured",
                  value={"drafts_kept": kept, "loss_reports": lost}, unit="건", target="유실 보고 0건(1건이면 공개 중단)",
                  note="충돌 때 개인 초안으로 남긴 입력 수와 사람이 보고한 유실 · 무단 덮어쓰기 수", basis=basis)


def protection(signals: list[dict[str, Any]]) -> dict[str, Any]:
    by: dict[str, int] = {}
    for s in signals:
        by[s["signal"]] = by.get(s["signal"], 0) + 1
    return metric("stop_signals", "중지 징후 보고", "measured", value=by, unit="건", target="모두 0건",
                  note="사람이 재현해 보고한 징후. 자동 탐지가 아니다", basis="통합개발기준 2.13, v1.2 17.1 「개인방 보호」")


def ai_cost(store: Any, since: str) -> list[dict[str, Any]]:
    """결과당 토큰 · 첫 응답 · 완료 시간(17.2). 분모는 사람이 맞음으로 판정한 결과(C4)."""
    basis = "v1.2 17.2, 통합개발기준 충돌 C4"
    if store is None:
        return [not_connected("per_result", "결과당 토큰", "AI 관측(ADR 069) 저장소 없음", basis)]
    rows = store.recent(since=since, limit=1000)
    runs = [r for r in rows if r["surface"] != "compare"]  # 비교 실행은 평가용이라 운영 관측에서 뺀다
    per = ai_observe.per_result(runs)
    first = ai_observe.times(r.get("first_ms") for r in runs)
    total = ai_observe.times(r.get("total_ms") for r in runs)
    value = {k: per[k] for k in ("judged", "passed", "unjudged", "total", "per_result", "missing_rate", "model_calls", "cache_hits")}
    return [
        metric("per_result", "결과당 토큰", "measured" if per["per_result"] is not None else "not_computable", value=value,
               unit="토큰", note="" if per["per_result"] is not None else "사람이 맞음으로 판정한 결과가 없어 산출하지 않습니다.",
               basis=basis),
        metric("latency", "첫 응답 · 완료 시간", "measured",
               value={"first_ms": {k: first[k] for k in ("n", "median", "p95")}, "total_ms": {k: total[k] for k in ("n", "median", "p95")}},
               unit="ms", note=f"95 백분위는 {ai_observe.P95_MIN}건 이상일 때만", basis="v1.2 17.2"),
    ]


def policy_fixed() -> dict[str, Any]:
    """추천 비교 변수(2.7 재현 비교: 교환 0.2 · 탐색 0). 실제 운영 값과 다르면 비교 기록에 그 사실을 남긴다."""
    from .copilot_policy_v2 import PREFIX, setting

    fixed = {"swap": 0.2, "explore": 0.0}
    actual = {"swap": setting("SWAP", fixed["swap"]), "explore": setting("EXPLORE", fixed["explore"])}
    out = {"fixed": fixed, "actual": actual, "same": actual == fixed}
    if not out["same"]:
        out["warning"] = (f"환경 변수 {PREFIX}SWAP · {PREFIX}EXPLORE 가 비교 고정값(0.2 · 0)과 다릅니다. "
                          "이 기간의 추천 순위 비교는 재현 조건을 벗어납니다.")
    return out


def eval_link(workspace_dir: Optional[Path]) -> dict[str, Any]:
    """23 의 AX 평가 세트 기록 중 가장 최근 것을 30.2 평가표 요약으로 잇는다. 운영 관측과 섞지 않고 나란히 둔다."""
    env = os.getenv("RDAX_AX_EVAL_DIR", "")
    root = Path(env) if env else (Path(workspace_dir) / "_benchmarks" if workspace_dir else None)
    if root is None or not root.is_dir():
        return {"status": "none", "note": "평가 세트 기록이 없습니다. scripts/ax_eval.py 로 먼저 남기세요."}
    found = sorted((p for p in root.glob("*/result.json") if p.is_file()), key=lambda p: p.stat().st_mtime, reverse=True)
    if not found:
        return {"status": "none", "note": "평가 세트 기록이 없습니다. scripts/ax_eval.py 로 먼저 남기세요."}
    try:
        from .ax_eval.report import NOTE_HR, summarize

        result = json.loads(found[0].read_text(encoding="utf-8"))
        s = summarize(result)
    except Exception as exc:  # noqa: BLE001 — 읽지 못하면 운영 측정은 그대로 낸다
        return {"status": "unreadable", "note": f"최근 평가 기록을 읽지 못했습니다({type(exc).__name__})."}
    stages = {}
    for st, v in s["stages"].items():
        stages[st] = {"conditions": v["conditions"], "scenes": v["scenes"], "metrics": v["metrics"],
                      "false_alarms": v["false_alarms"], "guard": len(v["guard"]), "unsupported": v["unsupported"],
                      "per_result": v["per_result"]["per_result"], "judged": v["per_result"]["judged"]}
    cfg = s["config"]
    return {"status": "linked", "folder": found[0].parent.name, "created_at": cfg.get("created_at", ""),
            "set_version": cfg.get("set_version"), "subject": cfg.get("subject"), "model": cfg.get("model"),
            "policy_fixed": bool((cfg.get("policy") or {}).get("fixed")), "stages": stages, "changes": len(s["changes"]),
            "note": NOTE_HR}


# ---------------------------------------------------------------- 묶음
def measure(engine: Any, *, days: int = DAYS_DEFAULT, now: Optional[datetime] = None) -> dict[str, Any]:
    days = max(1, min(int(days), DAYS_MAX))
    since = _since(days, now)
    rollout = getattr(engine, "rollout", None)
    signals = rollout.signals(since=since, limit=1000) if rollout is not None else []
    out: list[dict[str, Any]] = []
    try:
        with closing(connect(engine.settings.db_path)) as conn:
            out += rooms_usage(conn, since)
            out += job_recovery(conn, since)
            out.append(edit_safety(conn, since, signals))
    except sqlite3.Error as exc:
        out.append(metric("db", "운영 DB", "error", note=f"운영 DB 를 읽지 못했습니다({type(exc).__name__})."))
    out.append(protection(signals))
    out += ai_cost(getattr(engine, "observe", None), since)
    if rollout is not None:
        out.append(metric("blocked_writes", "멈춤 중 받지 않은 쓰기", "measured", value=rollout.blocked_counts(since[:10]), unit="건",
                          note="기능이 꺼져 있을 때 돌려준 요청 수(기능별). 보낸 사람 · 내용은 남기지 않음", basis="v1.2 16.4 ②"))
        out.append(metric("classic_ui", "이전 화면 선택", "measured", value=rollout.classic_counts(), unit="명",
                          note="본인이 이전 화면을 고른 사람 수(명단 없음)", basis="v1.2 16.4 ⑥"))
    # 다른 단위의 자료가 있어야 잴 수 있는 지표. 숫자를 꾸며 채우지 않는다
    out += [
        not_connected("handoff_time", "결과 전달 시간", "07 · 08 전달 · 제안 기록", "v1.2 17.1", "간단한 한 문단 중앙값 60초"),
        not_connected("placement_fit", "반영 위치 적합성", "08 반영 위치 기록", "v1.2 17.1", "첫 10건 건별 이유 검토"),
        not_connected("closure", "업무 연결 완주", "08 결과 회신", "v1.2 17.1"),
        not_connected("slack_match", "Slack 일치", "02 · 03 비교 기록", "v1.2 17.1", "시범 질문 모두 일치"),
        not_connected("lead_support", "팀장 활용", "12 지원 카드 결과", "v1.2 17.1"),
        not_connected("weekly", "주간보고 제출 시간", "15 주간보고", "v1.2 17.1", "확인 · 수정 2분 안"),
    ]
    return {"days": days, "since": since, "metrics": out, "policy": policy_fixed(),
            "eval": eval_link(getattr(engine.settings, "workspace_dir", None)),
            "rules": ["개인방 글은 읽지 않고 시각 · 건수만 셉니다.", "사람별 표 · 순위 · 수락률은 만들지 않습니다.",
                      f"표본이 {SMALL_N}건보다 적으면 비율 대신 건수만 보입니다.",
                      "결과당 토큰은 사람이 맞음으로 판정한 결과가 있을 때만 냅니다."]}
