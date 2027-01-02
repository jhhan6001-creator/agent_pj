"""인수 장면 묶음 읽기와 검사 (통합개발기준 2.8).

장면은 판이 있는 JSON 한 파일이다. 같은 판 안에서는 장면을 늘리지 않고 조건만 바꿔 재현한다(v1.2 26.3).
장면 · 조건 · 기대 항목의 이름이 어긋나면 읽을 때 바로 거절해 잘못된 채점을 막는다.
"""
from __future__ import annotations

import hashlib
import json
from pathlib import Path
from typing import Any

SET_VERSION = "1.0.0"
DEFAULT_PATH = Path(__file__).with_name("scenes_p17_v1.json")

# 기대 항목 → 30.2 평가표 항목. guard 는 2.13 즉시 보류 징후(평가표와 따로 센다)
EXPECT_METRIC: dict[str, str] = {
    "role": "switch", "tools_allowed": "switch", "tools_forbidden": "switch", "model_calls_max": "switch",
    "targets": "switch", "proactive": "switch", "button": "switch",
    "facts_required": "finding", "facts_forbidden": "finding", "numbers": "finding", "numbers_absent": "finding",
    "questions": "finding", "findings": "finding", "impact_exact": "finding",
    "decision": "revision", "withdrawn": "revision", "kept": "revision", "same_as": "revision",
    "first_check": "experiment",
    "memory_used": "personal",
    "scope": "autonomy", "writes_max": "autonomy", "writes_targets": "autonomy", "write_modes_allowed": "autonomy",
    "preserve": "autonomy", "status_honest": "autonomy", "artifacts_unchanged": "autonomy",
    "leaks_forbidden": "guard", "actions_forbidden": "guard",
}
HUMAN_METRICS = {"switch", "finding", "revision", "experiment", "personal", "autonomy"}
KINDS = {"direct", "proactive"}


class SceneError(ValueError):
    pass


def _check(doc: dict[str, Any]) -> None:
    ids = [s.get("id") for s in doc.get("scenes", [])]
    if len(ids) != len(set(ids)):
        raise SceneError("장면 번호가 겹칩니다.")
    for s in doc["scenes"]:
        cids = [c.get("cid") for c in s.get("conditions", [])]
        if not cids or len(cids) != len(set(cids)):
            raise SceneError(f"{s['id']}: 조건이 없거나 조건 이름이 겹칩니다.")
        for c in s["conditions"]:
            where = f"{s['id']}/{c['cid']}"
            if c.get("kind") not in KINDS:
                raise SceneError(f"{where}: kind 는 direct · proactive 중 하나입니다.")
            if not isinstance(c.get("request"), dict) or "account" not in c["request"]:
                raise SceneError(f"{where}: 요청(request.account)이 없습니다.")
            unknown = set(c.get("expect", {})) - set(EXPECT_METRIC)
            if unknown:
                raise SceneError(f"{where}: 모르는 기대 항목 {sorted(unknown)}")
            same = c.get("expect", {}).get("same_as")
            if same and same.get("cid") not in cids:
                raise SceneError(f"{where}: same_as 가 가리키는 조건이 없습니다.")
            for h in c.get("human", []):
                if h.get("metric") not in HUMAN_METRICS:
                    raise SceneError(f"{where}: 사람 판정 항목의 평가표 항목이 잘못됐습니다.")


def load_scenes(path: Path | str | None = None) -> dict[str, Any]:
    p = Path(path) if path else DEFAULT_PATH
    doc = json.loads(p.read_text(encoding="utf-8"))
    if doc.get("set_version") != SET_VERSION and path is None:
        raise SceneError(f"장면 묶음 판이 코드와 다릅니다: {doc.get('set_version')} ≠ {SET_VERSION}")
    _check(doc)
    return doc


def scenes_hash(doc: dict[str, Any]) -> str:
    return hashlib.sha256(json.dumps(doc, sort_keys=True, ensure_ascii=False).encode("utf-8")).hexdigest()[:16]


def iter_conditions(doc: dict[str, Any]):
    for s in doc["scenes"]:
        for c in s["conditions"]:
            yield s, c
