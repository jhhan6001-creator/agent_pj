"""코어 PR 2 · 공통 설계 IR — Belnap 4가 격자 + Salsa Early-Cutoff Merkle DAG.

`SourceRevision → Requirement / BoardBaseline → SignalNet → FwUnit / TestSpec → MeasurementRun → FigureAsset → SlideSlot`
흐름을 무제한 홉 방향성 비순환 그래프(DAG)로 저장하고, 속성 단위 인식 상태(`unknown`, `unconfirmed`, `verified`,
`conflict`)를 Belnap 4가 격자로 병합한다.

- 병합 규칙(`merge_attribute`): 근거 없음(⊥)은 어떤 값에도 흡수된다. AI 추출·신규 업로드 후보(U)는 기존 확정값(V)을
  덮어쓰지 못하고 후보로만 남는다. 확정값끼리 값이 다르면 충돌(⊤)로 올리고 두 근거 위치를 함께 보존한다. 충돌은
  자동 해소하지 않으며 담당자 결정(`resolve_conflict`)으로만 확정된다.
- 부분 진행 분할(`partition_ready_blocked`): 하드 의존 속성이 모두 확정이면 즉시 실행, 하나라도 근거 없음 · 충돌이면
  차단, 그 외(미확인 후보 포함)는 참고 · 모의 작업만 허용하는 잠정 집합으로 나눈다.
- 증분 변경 전파(`propagate_change`): 변경 노드의 하위 노드를 위상 순서로 재계산하되, 재계산한 의미 해시가 이전과
  같으면 그 아래로는 전파하지 않는다(Early Cutoff). 해시가 달라진 노드만 `stale` 로 표시하고 이전 검증 기준 해시를
  `generated_against_hash` 로 보존한다.

저장소는 기존 `blackboard.db` 에 테이블 3개를 추가할 뿐 `user_version` 을 바꾸지 않는다(하위 호환).
"""
from __future__ import annotations

import hashlib
import json
import threading
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Callable, Iterable, Optional

import networkx as nx

from .db_utils import connect as db_connect, retry_locked

EPISTEMIC_STATES: tuple[str, ...] = ("unknown", "unconfirmed", "verified", "conflict")
EDGE_TYPES: tuple[str, ...] = ("CONNECTS", "USES_PART", "EXTRACTS", "CONSTRAINS", "BINDS", "IMPLEMENTS", "SPECIFIES", "TESTED_BY", "JUDGES",
                               "RENDERS", "EMBEDS", "SUPERSEDES", "CONFLICTS_WITH")
# 충돌 표시 관계는 의존 방향이 아니므로 DAG · 전파 계산에서 제외한다
NON_DEPENDENCY_EDGES = {"CONFLICTS_WITH"}

_SCHEMA = """
CREATE TABLE IF NOT EXISTS design_nodes (
    project_id TEXT NOT NULL,
    node_id TEXT NOT NULL,
    node_type TEXT NOT NULL,
    rev INTEGER NOT NULL DEFAULT 1,
    semantic_hash TEXT NOT NULL,
    tree_hash TEXT NOT NULL DEFAULT '',
    epistemic_state TEXT NOT NULL DEFAULT 'unconfirmed',
    status TEXT NOT NULL DEFAULT 'active',
    payload_json TEXT NOT NULL DEFAULT '{}',
    source_refs_json TEXT NOT NULL DEFAULT '[]',
    generated_against_hash TEXT NOT NULL DEFAULT '',
    updated_at TEXT NOT NULL,
    PRIMARY KEY (project_id, node_id)
);
CREATE TABLE IF NOT EXISTS design_edges (
    project_id TEXT NOT NULL,
    src_id TEXT NOT NULL,
    edge_type TEXT NOT NULL,
    dst_id TEXT NOT NULL,
    hard_dep INTEGER NOT NULL DEFAULT 1,
    note TEXT NOT NULL DEFAULT '',
    PRIMARY KEY (project_id, src_id, edge_type, dst_id)
);
CREATE INDEX IF NOT EXISTS idx_design_edges_dst ON design_edges(project_id, dst_id);
CREATE TABLE IF NOT EXISTS design_attributes (
    project_id TEXT NOT NULL,
    node_id TEXT NOT NULL,
    attr_key TEXT NOT NULL,
    value_json TEXT NOT NULL DEFAULT 'null',
    unit TEXT NOT NULL DEFAULT '',
    epistemic_state TEXT NOT NULL DEFAULT 'unknown',
    authority_rank INTEGER NOT NULL DEFAULT 0,
    provenance_json TEXT NOT NULL DEFAULT '{}',
    conflict_candidates_json TEXT NOT NULL DEFAULT '[]',
    updated_at TEXT NOT NULL,
    PRIMARY KEY (project_id, node_id, attr_key)
);
"""


def _now() -> str:
    return datetime.now(timezone.utc).replace(microsecond=0).isoformat()


def canonical_json(obj: Any) -> str:
    """키 정렬 · 공백 제거 · 유니코드 보존 직렬화 (의미 해시 입력)."""
    return json.dumps(obj, ensure_ascii=False, sort_keys=True, separators=(",", ":"), default=str)


def semantic_hash(fields: dict[str, Any]) -> str:
    return hashlib.sha256(canonical_json(fields).encode("utf-8")).hexdigest()


def tree_hash(sem_hash: str, parent_tree_hashes: Iterable[str]) -> str:
    h = hashlib.sha256(sem_hash.encode("ascii"))
    for p in sorted(parent_tree_hashes):
        h.update(b"|")
        h.update(p.encode("ascii"))
    return h.hexdigest()


# ---------------------------------------------------------------- Belnap 4가 병합
def _same_value(a: Any, b: Any) -> bool:
    return canonical_json(a) == canonical_json(b)


def _candidate(attr: dict[str, Any]) -> dict[str, Any]:
    return {"value": attr.get("value"), "epistemic_state": attr.get("epistemic_state", "unknown"),
            "source": dict(attr.get("source") or {}), "unit": attr.get("unit", "")}


def merge_attribute(current: Optional[dict[str, Any]], incoming: dict[str, Any]) -> dict[str, Any]:
    """속성 병합 연산자 ⊔.

    입력 · 출력 형식: {"value", "epistemic_state", "source": {"source_id", "locator"}, "unit", "authority_rank",
    "conflict_candidates": [...]}.
    """
    inc_state = incoming.get("epistemic_state", "unconfirmed")
    if inc_state not in EPISTEMIC_STATES:
        raise ValueError(f"epistemic_state 는 {EPISTEMIC_STATES} 중 하나여야 합니다: {inc_state}")
    inc = {"value": incoming.get("value"), "epistemic_state": inc_state, "source": dict(incoming.get("source") or {}),
           "unit": incoming.get("unit", ""), "authority_rank": int(incoming.get("authority_rank", 0) or 0),
           "conflict_candidates": []}
    if inc_state == "unknown" and inc["value"] is not None:
        inc["epistemic_state"] = "unconfirmed"  # 값이 있으면 최소한 후보다
    if current is None or current.get("epistemic_state", "unknown") == "unknown":
        return inc
    cur = {**current, "conflict_candidates": list(current.get("conflict_candidates") or [])}
    cur_state = cur.get("epistemic_state")
    if inc["epistemic_state"] == "unknown":
        return cur
    if cur_state == "conflict":
        # 충돌은 자동 해소 금지: 새 근거는 후보로만 덧붙인다
        if not any(_same_value(c.get("value"), inc["value"]) and c.get("source") == inc["source"]
                   for c in cur["conflict_candidates"]):
            cur["conflict_candidates"].append(_candidate(inc))
        return cur
    if inc["epistemic_state"] == "conflict":
        cur["epistemic_state"] = "conflict"
        cur["conflict_candidates"] = [_candidate(current), *cur["conflict_candidates"], _candidate(inc)]
        return cur
    if cur_state == "verified":
        if inc["epistemic_state"] == "verified":
            if _same_value(cur.get("value"), inc["value"]) and cur.get("unit", "") == inc["unit"]:
                return cur
            return {"value": None, "epistemic_state": "conflict", "source": {}, "unit": "",
                    "authority_rank": max(int(cur.get("authority_rank", 0) or 0), inc["authority_rank"]),
                    "conflict_candidates": [_candidate(cur), _candidate(inc)]}
        # 미확인 후보는 확정값을 덮어쓰지 못한다
        if not _same_value(cur.get("value"), inc["value"]):
            cur["conflict_candidates"].append(_candidate(inc))
        return cur
    # 현재가 미확인 후보
    if inc["epistemic_state"] == "verified":
        out = dict(inc)
        if not _same_value(cur.get("value"), inc["value"]):
            out["conflict_candidates"] = [_candidate(cur)]
        return out
    # 후보끼리: 최신 후보로 바꾸되 이전 후보를 남긴다 (둘 다 미확인이므로 확정 잠금은 없다)
    out = dict(inc)
    if not _same_value(cur.get("value"), inc["value"]):
        out["conflict_candidates"] = [*cur["conflict_candidates"], _candidate(cur)]
    return out


# ---------------------------------------------------------------- 저장소
class DesignIR:
    def __init__(self, db_path: Path | str):
        self.db_path = Path(db_path)
        self.db_path.parent.mkdir(parents=True, exist_ok=True)
        self._lock = threading.RLock()
        self._conn = db_connect(self.db_path)
        with self._lock, self._conn:
            self._conn.executescript(_SCHEMA)

    def close(self) -> None:
        self._conn.close()

    # ---------------------------------------------------------- 노드 · 관계
    @retry_locked
    def upsert_node(self, project_id: str, node_id: str, node_type: str, fields: dict[str, Any], *,
                    epistemic_state: str = "unconfirmed", source_refs: Optional[list[dict[str, Any]]] = None,
                    status: str = "active") -> dict[str, Any]:
        if epistemic_state not in EPISTEMIC_STATES:
            raise ValueError(f"epistemic_state 오류: {epistemic_state}")
        sem = semantic_hash(fields)
        with self._lock, self._conn:
            row = self._conn.execute("SELECT rev, semantic_hash FROM design_nodes WHERE project_id=? AND node_id=?",
                                     (project_id, node_id)).fetchone()
            rev = 1 if row is None else (row["rev"] + (0 if row["semantic_hash"] == sem else 1))
            self._conn.execute(
                "INSERT INTO design_nodes(project_id, node_id, node_type, rev, semantic_hash, epistemic_state, status,"
                " payload_json, source_refs_json, updated_at) VALUES (?,?,?,?,?,?,?,?,?,?)"
                " ON CONFLICT(project_id, node_id) DO UPDATE SET node_type=excluded.node_type, rev=excluded.rev,"
                " semantic_hash=excluded.semantic_hash, epistemic_state=excluded.epistemic_state,"
                " status=excluded.status, payload_json=excluded.payload_json,"
                " source_refs_json=excluded.source_refs_json, updated_at=excluded.updated_at,"
                " generated_against_hash=CASE WHEN excluded.status='active' THEN ''"
                " ELSE design_nodes.generated_against_hash END",
                (project_id, node_id, node_type, rev, sem, epistemic_state, status, canonical_json(fields),
                 canonical_json(source_refs or []), _now()))
        self.refresh_tree_hashes(project_id)
        return self.get_node(project_id, node_id) or {}

    def get_node(self, project_id: str, node_id: str) -> Optional[dict[str, Any]]:
        row = self._conn.execute("SELECT * FROM design_nodes WHERE project_id=? AND node_id=?",
                                 (project_id, node_id)).fetchone()
        if row is None:
            return None
        d = dict(row)
        d["payload"] = json.loads(d.pop("payload_json") or "{}")
        d["source_refs"] = json.loads(d.pop("source_refs_json") or "[]")
        return d

    def list_nodes(self, project_id: str) -> list[dict[str, Any]]:
        ids = [r["node_id"] for r in self._conn.execute(
            "SELECT node_id FROM design_nodes WHERE project_id=? ORDER BY node_id", (project_id,))]
        return [n for n in (self.get_node(project_id, i) for i in ids) if n]

    @retry_locked
    def add_edge(self, project_id: str, src_id: str, edge_type: str, dst_id: str, *, hard_dep: bool = True,
                 note: str = "") -> None:
        if edge_type not in EDGE_TYPES:
            raise ValueError(f"edge_type 은 {EDGE_TYPES} 중 하나여야 합니다: {edge_type}")
        for nid in (src_id, dst_id):
            if self.get_node(project_id, nid) is None:
                raise ValueError(f"노드가 없습니다: {nid}")
        if edge_type not in NON_DEPENDENCY_EDGES:
            g = self.graph(project_id)
            if src_id == dst_id or (dst_id in g and src_id in g and nx.has_path(g, dst_id, src_id)):
                raise ValueError(f"순환 의존이 생깁니다: {src_id} → {dst_id}")
        with self._lock, self._conn:
            self._conn.execute(
                "INSERT INTO design_edges(project_id, src_id, edge_type, dst_id, hard_dep, note) VALUES (?,?,?,?,?,?)"
                " ON CONFLICT(project_id, src_id, edge_type, dst_id) DO UPDATE SET hard_dep=excluded.hard_dep,"
                " note=excluded.note", (project_id, src_id, edge_type, dst_id, int(bool(hard_dep)), note))
        self.refresh_tree_hashes(project_id)

    def edges(self, project_id: str) -> list[dict[str, Any]]:
        return [dict(r) for r in self._conn.execute(
            "SELECT src_id, edge_type, dst_id, hard_dep, note FROM design_edges WHERE project_id=?"
            " ORDER BY src_id, dst_id", (project_id,))]

    def graph(self, project_id: str) -> nx.DiGraph:
        g = nx.DiGraph()
        for r in self._conn.execute("SELECT node_id FROM design_nodes WHERE project_id=?", (project_id,)):
            g.add_node(r["node_id"])
        for e in self.edges(project_id):
            if e["edge_type"] not in NON_DEPENDENCY_EDGES:
                g.add_edge(e["src_id"], e["dst_id"], edge_type=e["edge_type"], hard_dep=bool(e["hard_dep"]))
        return g

    def refresh_tree_hashes(self, project_id: str) -> None:
        g = self.graph(project_id)
        sems = {r["node_id"]: r["semantic_hash"] for r in self._conn.execute(
            "SELECT node_id, semantic_hash FROM design_nodes WHERE project_id=?", (project_id,))}
        trees: dict[str, str] = {}
        for nid in nx.topological_sort(g):
            trees[nid] = tree_hash(sems[nid], (trees[p] for p in g.predecessors(nid)))
        with self._lock, self._conn:
            self._conn.executemany("UPDATE design_nodes SET tree_hash=? WHERE project_id=? AND node_id=?",
                                   [(h, project_id, nid) for nid, h in trees.items()])

    def descendants(self, project_id: str, node_ids: Iterable[str]) -> list[str]:
        """무제한 홉 하위 노드 (위상 순서)."""
        g = self.graph(project_id)
        seen: set[str] = set()
        for nid in node_ids:
            if nid in g:
                seen |= nx.descendants(g, nid)
        return [n for n in nx.topological_sort(g) if n in seen]

    # ---------------------------------------------------------- 속성
    @retry_locked
    def set_attribute(self, project_id: str, node_id: str, key: str, value: Any, *, epistemic_state: str,
                      source: Optional[dict[str, Any]] = None, unit: str = "", authority_rank: int = 0) -> dict[str, Any]:
        if self.get_node(project_id, node_id) is None:
            raise ValueError(f"노드가 없습니다: {node_id}")
        merged = merge_attribute(self.get_attribute(project_id, node_id, key),
                                 {"value": value, "epistemic_state": epistemic_state, "source": source or {},
                                  "unit": unit, "authority_rank": authority_rank})
        self._write_attribute(project_id, node_id, key, merged)
        return merged

    def _write_attribute(self, project_id: str, node_id: str, key: str, attr: dict[str, Any]) -> None:
        with self._lock, self._conn:
            self._conn.execute(
                "INSERT INTO design_attributes(project_id, node_id, attr_key, value_json, unit, epistemic_state,"
                " authority_rank, provenance_json, conflict_candidates_json, updated_at) VALUES (?,?,?,?,?,?,?,?,?,?)"
                " ON CONFLICT(project_id, node_id, attr_key) DO UPDATE SET value_json=excluded.value_json,"
                " unit=excluded.unit, epistemic_state=excluded.epistemic_state,"
                " authority_rank=excluded.authority_rank, provenance_json=excluded.provenance_json,"
                " conflict_candidates_json=excluded.conflict_candidates_json, updated_at=excluded.updated_at",
                (project_id, node_id, key, canonical_json(attr.get("value")), attr.get("unit", ""),
                 attr["epistemic_state"], int(attr.get("authority_rank", 0) or 0),
                 canonical_json(attr.get("source") or {}), canonical_json(attr.get("conflict_candidates") or []),
                 _now()))

    def get_attribute(self, project_id: str, node_id: str, key: str) -> Optional[dict[str, Any]]:
        row = self._conn.execute("SELECT * FROM design_attributes WHERE project_id=? AND node_id=? AND attr_key=?",
                                 (project_id, node_id, key)).fetchone()
        if row is None:
            return None
        return {"value": json.loads(row["value_json"]), "epistemic_state": row["epistemic_state"],
                "source": json.loads(row["provenance_json"] or "{}"), "unit": row["unit"],
                "authority_rank": row["authority_rank"],
                "conflict_candidates": json.loads(row["conflict_candidates_json"] or "[]")}

    def attributes(self, project_id: str, node_id: str) -> dict[str, dict[str, Any]]:
        keys = [r["attr_key"] for r in self._conn.execute(
            "SELECT attr_key FROM design_attributes WHERE project_id=? AND node_id=?", (project_id, node_id))]
        return {k: a for k in keys if (a := self.get_attribute(project_id, node_id, k)) is not None}

    def resolve_conflict(self, project_id: str, node_id: str, key: str, value: Any, *, decided_by: str,
                         unit: str = "", note: str = "") -> dict[str, Any]:
        """담당자 결정으로만 충돌을 확정한다 (자동 해소 경로 없음)."""
        if not decided_by:
            raise ValueError("결정자(decided_by)가 필요합니다.")
        cur = self.get_attribute(project_id, node_id, key) or {}
        attr = {"value": value, "epistemic_state": "verified", "unit": unit,
                "source": {"source_id": f"decision:{decided_by}", "locator": note},
                "authority_rank": int(cur.get("authority_rank", 0) or 0),
                "conflict_candidates": list(cur.get("conflict_candidates") or [])}
        self._write_attribute(project_id, node_id, key, attr)
        return attr

    # ---------------------------------------------------------- 부분 진행 분할
    def hard_dep_attributes(self, project_id: str, task_id: str) -> dict[str, dict[str, Any]]:
        out: dict[str, dict[str, Any]] = {}
        for e in self.edges(project_id):
            if e["dst_id"] == task_id and e["hard_dep"] and e["edge_type"] not in NON_DEPENDENCY_EDGES:
                for k, a in self.attributes(project_id, e["src_id"]).items():
                    out[f"{e['src_id']}.{k}"] = a
        return out

    def partition_ready_blocked(self, project_id: str, task_ids: Iterable[str]) -> dict[str, Any]:
        ready: list[str] = []
        blocked: list[str] = []
        provisional: list[str] = []
        reasons: dict[str, list[str]] = {}
        for t in task_ids:
            deps = self.hard_dep_attributes(project_id, t)
            bad = [f"{k}:{a['epistemic_state']}" for k, a in deps.items()
                   if a["epistemic_state"] in ("unknown", "conflict")]
            weak = [f"{k}:unconfirmed" for k, a in deps.items() if a["epistemic_state"] == "unconfirmed"]
            if bad:
                blocked.append(t)
                reasons[t] = bad + weak
            elif weak:
                provisional.append(t)
                reasons[t] = weak
            else:
                ready.append(t)
        return {"ready": ready, "blocked": blocked, "provisional": provisional, "reasons": reasons}

    # ---------------------------------------------------------- Early-Cutoff 전파
    def propagate_change(self, project_id: str, changed_ids: Iterable[str],
                         recompute: Optional[Callable[[str, dict[str, dict[str, Any]]], Optional[dict[str, Any]]]] = None,
                         ) -> dict[str, Any]:
        """`changed_ids` 는 이미 내용이 바뀐 노드다. 하위 노드를 위상 순서로 재계산한다.

        recompute(node_id, {parent_id: parent_payload}) → 새 의미 필드. None 을 돌려주거나 recompute 가 없으면
        재계산할 수 없으므로 보수적으로 바뀐 것으로 보고 `stale` 로 표시한다.
        """
        g = self.graph(project_id)
        changed: set[str] = {c for c in changed_ids if c in g}
        order = self.descendants(project_id, changed)
        visited: list[str] = []
        cutoff: list[str] = []
        stale: list[str] = []
        recomputed = 0
        for nid in order:
            if not any(p in changed for p in g.predecessors(nid)):
                continue  # 바뀐 부모가 없다 → 상위에서 이미 끊김
            visited.append(nid)
            node = self.get_node(project_id, nid) or {}
            old_hash = node.get("semantic_hash", "")
            new_fields = None
            if recompute is not None:
                parents = {p: (self.get_node(project_id, p) or {}).get("payload", {}) for p in g.predecessors(nid)}
                new_fields = recompute(nid, parents)
                recomputed += 1
            if new_fields is not None and semantic_hash(new_fields) == old_hash:
                cutoff.append(nid)
                continue
            changed.add(nid)
            stale.append(nid)
            with self._lock, self._conn:
                self._conn.execute(
                    "UPDATE design_nodes SET status='stale',"
                    " generated_against_hash=CASE WHEN generated_against_hash='' THEN ? ELSE generated_against_hash END,"
                    " updated_at=? WHERE project_id=? AND node_id=?", (old_hash, _now(), project_id, nid))
            if new_fields is not None:
                with self._lock, self._conn:
                    self._conn.execute(
                        "UPDATE design_nodes SET payload_json=?, semantic_hash=?, rev=rev+1"
                        " WHERE project_id=? AND node_id=?",
                        (canonical_json(new_fields), semantic_hash(new_fields), project_id, nid))
        self.refresh_tree_hashes(project_id)
        return {"visited": visited, "cutoff": cutoff, "stale": stale, "recomputed": recomputed}
