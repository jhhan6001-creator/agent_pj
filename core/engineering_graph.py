"""Engine 2.3.0 공학 온톨로지 그래프 저장소 (SQLite, 기존 user_version 미변경 · 하위 호환).

프로젝트마다 공학 엔티티(소자/토폴로지/파라미터/소재/제약/결정)와 의존 관계(DRIVES/REQUIRES/CONSTRAINS/REPLACES/IMPACTS/CONFLICTS_WITH)를
그래프로 저장하고, 특정 부품·토폴로지가 바뀔 때 2-hop 연쇄 영향 경로(Impact Subgraph)를 결정적으로 추적해
`workspace/{project_id}/memory/ontology.md` 및 `<engineering_ontology>` 블록으로 제공한다.
"""
from __future__ import annotations

import json
import re
import threading
from collections import deque
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Iterable, Literal, Optional

from pydantic import BaseModel, Field

from .db_utils import connect as db_connect, retry_locked

EntityKind = Literal["component", "topology", "parameter", "material", "constraint", "decision"]
RelationType = Literal["DRIVES", "REQUIRES", "CONSTRAINS", "REPLACES", "IMPACTS", "CONFLICTS_WITH"]
DisciplineTag = Literal["hw", "fw", "me", "regulatory", "general"]

ENTITY_KINDS: tuple[str, ...] = ("component", "topology", "parameter", "material", "constraint", "decision")
REL_TYPES: tuple[str, ...] = ("DRIVES", "REQUIRES", "CONSTRAINS", "REPLACES", "IMPACTS", "CONFLICTS_WITH")

_SCHEMA = """
CREATE TABLE IF NOT EXISTS engineering_entities (
    project_id  TEXT NOT NULL,
    entity_id   TEXT NOT NULL,
    kind        TEXT NOT NULL,
    name        TEXT NOT NULL,
    discipline  TEXT NOT NULL DEFAULT 'general',
    specs_json  TEXT NOT NULL DEFAULT '{}',
    source_ref  TEXT NOT NULL DEFAULT '',
    updated_at  TEXT NOT NULL,
    PRIMARY KEY (project_id, entity_id)
);
CREATE INDEX IF NOT EXISTS idx_eng_entities_proj ON engineering_entities(project_id, discipline, kind);
CREATE TABLE IF NOT EXISTS engineering_relations (
    project_id  TEXT NOT NULL,
    src_id      TEXT NOT NULL,
    rel_type    TEXT NOT NULL,
    dst_id      TEXT NOT NULL,
    note        TEXT NOT NULL DEFAULT '',
    updated_at  TEXT NOT NULL,
    PRIMARY KEY (project_id, src_id, rel_type, dst_id)
);
CREATE INDEX IF NOT EXISTS idx_eng_rels_proj ON engineering_relations(project_id, src_id);
CREATE INDEX IF NOT EXISTS idx_eng_rels_dst  ON engineering_relations(project_id, dst_id);
"""


def _now_iso() -> str:
    return datetime.now(timezone.utc).replace(microsecond=0).isoformat()


def slugify_entity_id(name: str, kind: str = "") -> str:
    """엔티티 이름 → 안정적 식별자(동일 부품/파라미터 중복 방지)."""
    raw = re.sub(r"[^0-9A-Za-z가-힣]+", "_", (name or "").strip().lower()).strip("_")
    base = raw[:48] or "node"
    return f"{kind}:{base}" if kind else base


# =====================================================================
# LLM Structured Output 스키마 (팀원 개인 구독 모델로 추출)
# =====================================================================
class OntologyEntityLLM(BaseModel):
    name: str = Field(description="부품·소자·토폴로지·파라미터·소재·제약의 정확한 명칭 (예: EPC2051, Class-E, GaN Half-Bridge, 피부온도 42℃)")
    kind: EntityKind = "component"
    discipline: DisciplineTag = "general"
    specs: list[str] = Field(default_factory=list, description="핵심 수치/단위 목록 (예: ['Vds=100V', 'Rds(on)=15mOhm', 'fsw=1MHz'])")
    source_ref: str = Field(default="", description="출처 (예: Slack 대화, hw_v1, datasheet)")


class OntologyRelationLLM(BaseModel):
    src_name: str = Field(description="출발 엔티티 이름")
    rel_type: RelationType = "IMPACTS"
    dst_name: str = Field(description="도착 엔티티 이름")
    note: str = Field(default="", description="물리·공학적 인과 설명 1줄 (예: '스위칭 속도 증가로 데드타임 10ns 이하 필요')")


class OntologyPatchLLM(BaseModel):
    entities: list[OntologyEntityLLM] = Field(default_factory=list)
    relations: list[OntologyRelationLLM] = Field(default_factory=list)


# =====================================================================
# 저장소 + 2-hop 연쇄 영향 탐색기
# =====================================================================
class EngineeringGraphStore:
    def __init__(self, db_path: Path):
        self.db_path = Path(db_path)
        self.db_path.parent.mkdir(parents=True, exist_ok=True)
        self._lock = threading.RLock()
        self._conn = db_connect(self.db_path)
        with self._lock, self._conn:
            self._conn.executescript(_SCHEMA)

    def close(self) -> None:
        self._conn.close()

    @retry_locked
    def upsert_entity(
        self,
        project_id: str,
        name: str,
        *,
        kind: str = "component",
        discipline: str = "general",
        specs: Optional[dict[str, Any] | list[str]] = None,
        source_ref: str = "",
        entity_id: str = "",
    ) -> str:
        k = kind if kind in ENTITY_KINDS else "component"
        d = discipline if discipline in ("hw", "fw", "me", "regulatory", "general") else "general"
        clean_name = (name or "").strip()[:120]
        if not clean_name:
            raise ValueError("엔티티 이름이 비어 있습니다.")
        eid = entity_id.strip() if entity_id else slugify_entity_id(clean_name, k)
        with self._lock:
            existing = self._conn.execute(
                "SELECT specs_json FROM engineering_entities WHERE project_id = ? AND entity_id = ?",
                (project_id, eid),
            ).fetchone()
        merged_specs: dict[str, Any] = {}
        if existing:
            try:
                loaded = json.loads(existing["specs_json"] or "{}")
                if isinstance(loaded, dict):
                    merged_specs.update(loaded)
            except ValueError:
                pass
        if isinstance(specs, dict):
            merged_specs.update({str(sk): sv for sk, sv in specs.items() if sv not in (None, "")})
        elif isinstance(specs, list):
            items = list(dict.fromkeys([*merged_specs.get("notes", []), *(str(x).strip() for x in specs if str(x).strip())]))
            if items:
                merged_specs["notes"] = items[:12]

        with self._lock, self._conn:
            self._conn.execute(
                "INSERT INTO engineering_entities(project_id, entity_id, kind, name, discipline, specs_json, source_ref, updated_at) "
                "VALUES (?, ?, ?, ?, ?, ?, ?, ?) "
                "ON CONFLICT(project_id, entity_id) DO UPDATE SET name=excluded.name, discipline=excluded.discipline, "
                "specs_json=excluded.specs_json, source_ref=CASE WHEN excluded.source_ref != '' THEN excluded.source_ref ELSE engineering_entities.source_ref END, "
                "updated_at=excluded.updated_at",
                (project_id, eid, k, clean_name, d, json.dumps(merged_specs, ensure_ascii=False), (source_ref or "")[:120], _now_iso()),
            )
        return eid

    @retry_locked
    def upsert_relation(
        self,
        project_id: str,
        src_id: str,
        rel_type: str,
        dst_id: str,
        *,
        note: str = "",
    ) -> None:
        rt = rel_type if rel_type in REL_TYPES else "IMPACTS"
        if not src_id or not dst_id or src_id == dst_id:
            return
        with self._lock, self._conn:
            self._conn.execute(
                "INSERT INTO engineering_relations(project_id, src_id, rel_type, dst_id, note, updated_at) "
                "VALUES (?, ?, ?, ?, ?, ?) "
                "ON CONFLICT(project_id, src_id, rel_type, dst_id) DO UPDATE SET note=excluded.note, updated_at=excluded.updated_at",
                (project_id, src_id, rt, dst_id, (note or "").strip()[:300], _now_iso()),
            )

    def apply_patch(self, project_id: str, patch: OntologyPatchLLM, *, default_source: str = "") -> dict[str, int]:
        """LLM 이 추출한 엔티티·관계 패치를 그래프에 병합한다."""
        name_to_id: dict[str, str] = {}
        # 기존 엔티티 이름 매핑을 먼저 로드해 관계 연결률을 높인다
        for row in self.list_entities(project_id):
            name_to_id[row["name"].strip().lower()] = row["entity_id"]

        e_count = 0
        for ent in patch.entities[:25]:
            if not ent.name.strip():
                continue
            eid = self.upsert_entity(
                project_id,
                ent.name,
                kind=ent.kind,
                discipline=ent.discipline,
                specs=ent.specs,
                source_ref=ent.source_ref or default_source,
            )
            name_to_id[ent.name.strip().lower()] = eid
            e_count += 1

        r_count = 0
        for rel in patch.relations[:30]:
            s_key = (rel.src_name or "").strip().lower()
            d_key = (rel.dst_name or "").strip().lower()
            if not s_key or not d_key or s_key == d_key:
                continue
            src_id = name_to_id.get(s_key) or self.upsert_entity(project_id, rel.src_name, kind="component", source_ref=default_source)
            dst_id = name_to_id.get(d_key) or self.upsert_entity(project_id, rel.dst_name, kind="component", source_ref=default_source)
            name_to_id[s_key] = src_id
            name_to_id[d_key] = dst_id
            self.upsert_relation(project_id, src_id, rel.rel_type, dst_id, note=rel.note)
            r_count += 1
        return {"entities": e_count, "relations": r_count}

    def list_entities(self, project_id: str) -> list[dict[str, Any]]:
        with self._lock:
            rows = self._conn.execute(
                "SELECT * FROM engineering_entities WHERE project_id = ? ORDER BY updated_at DESC, name",
                (project_id,),
            ).fetchall()
        out = []
        for r in rows:
            d = dict(r)
            try:
                d["specs"] = json.loads(d.pop("specs_json") or "{}")
            except ValueError:
                d["specs"] = {}
            out.append(d)
        return out

    def list_relations(self, project_id: str) -> list[dict[str, Any]]:
        with self._lock:
            rows = self._conn.execute(
                "SELECT * FROM engineering_relations WHERE project_id = ? ORDER BY updated_at DESC",
                (project_id,),
            ).fetchall()
        return [dict(r) for r in rows]

    def impact_subgraph(self, project_id: str, query_text: str, *, max_hops: int = 2) -> dict[str, Any]:
        """질의/변경 요청에 언급된 부품·토폴로지·파라미터와 연결된 최대 `max_hops` 연쇄 영향 서브그래프를 추출한다."""
        entities = self.list_entities(project_id)
        relations = self.list_relations(project_id)
        if not entities:
            return {"matched_seeds": [], "entities": [], "relations": [], "conflicts": []}

        by_id = {e["entity_id"]: e for e in entities}
        low_q = (query_text or "").lower()
        q_tokens = {t for t in re.findall(r"[0-9A-Za-z가-힣_\-]{2,}", low_q)}

        seeds: list[str] = []
        for e in entities:
            ename = e["name"].lower()
            if ename in low_q or any(tok in ename for tok in q_tokens if len(tok) >= 3):
                seeds.append(e["entity_id"])

        adj: dict[str, list[dict[str, Any]]] = {}
        for r in relations:
            adj.setdefault(r["src_id"], []).append(r)
            adj.setdefault(r["dst_id"], []).append(r)

        visited: set[str] = set(seeds)
        q: deque[tuple[str, int]] = deque((s, 0) for s in seeds)
        picked_rels: list[dict[str, Any]] = []
        seen_rel_keys: set[tuple[str, str, str]] = set()

        while q:
            cur, depth = q.popleft()
            if depth >= max_hops:
                continue
            for r in adj.get(cur, ()):
                rkey = (r["src_id"], r["rel_type"], r["dst_id"])
                if rkey not in seen_rel_keys:
                    seen_rel_keys.add(rkey)
                    picked_rels.append(r)
                nxt = r["dst_id"] if r["src_id"] == cur else r["src_id"]
                if nxt not in visited and nxt in by_id:
                    visited.add(nxt)
                    q.append((nxt, depth + 1))

        # 시드가 없으면 프로젝트 전체 핵심 노드/관계 상위 요약 반환
        if not seeds:
            picked_entities = entities[:20]
            picked_rels = relations[:25]
        else:
            picked_entities = [by_id[eid] for eid in visited if eid in by_id][:24]

        conflicts = [r for r in relations if r["rel_type"] == "CONFLICTS_WITH"]
        return {
            "matched_seeds": [by_id[s]["name"] for s in seeds if s in by_id],
            "entities": picked_entities,
            "relations": picked_rels[:30],
            "conflicts": conflicts[:10],
        }

    def directed_impact(self, project_id: str, seed_ids: Iterable[str], *,
                        max_hops: Optional[int] = None) -> dict[str, Any]:
        """코어 PR 2: 방향성 하위 영향 경로 (기본 무제한 홉). 순환 관계가 있어도 각 노드를 한 번만 방문한다.
        CONFLICTS_WITH 는 의존 방향이 아니므로 전파에서 제외하고 conflicts 로 따로 돌려준다."""
        relations = self.list_relations(project_id)
        known = {e["entity_id"] for e in self.list_entities(project_id)}
        out_adj: dict[str, list[dict[str, Any]]] = {}
        for r in relations:
            if r["rel_type"] != "CONFLICTS_WITH":
                out_adj.setdefault(r["src_id"], []).append(r)
        seeds = [s for s in seed_ids if s in known]
        depth: dict[str, int] = {s: 0 for s in seeds}
        q: deque[str] = deque(seeds)
        picked: list[dict[str, Any]] = []
        while q:
            cur = q.popleft()
            if max_hops is not None and depth[cur] >= max_hops:
                continue
            for r in out_adj.get(cur, ()):
                picked.append(r)
                nxt = r["dst_id"]
                if nxt not in depth:
                    depth[nxt] = depth[cur] + 1
                    q.append(nxt)
        impacted = {n: d for n, d in depth.items() if n not in seeds}
        touched = set(depth)
        return {"seeds": seeds, "impacted": impacted, "max_depth": max(impacted.values(), default=0),
                "relations": picked,
                "conflicts": [r for r in relations if r["rel_type"] == "CONFLICTS_WITH"
                              and (r["src_id"] in touched or r["dst_id"] in touched)]}

    def render_markdown(self, project_id: str, query_text: str = "") -> str:
        """`workspace/{pid}/memory/ontology.md` 및 `<engineering_ontology>` 주입용 Markdown."""
        sub = self.impact_subgraph(project_id, query_text)
        entities = sub["entities"]
        relations = sub["relations"]
        if not entities and not relations:
            return ""
        by_id = {e["entity_id"]: e["name"] for e in self.list_entities(project_id)}
        lines = ["# 공학 온톨로지 · 파라미터 의존 그래프", ""]
        if sub["matched_seeds"]:
            lines.append(f"- **현재 요청과 직결된 노드**: {', '.join(sub['matched_seeds'])}")
            lines.append("")
        lines.append("## 핵심 엔티티 (부품 · 토폴로지 · 파라미터 · 소재 · 제약)")
        for e in entities:
            specs = e.get("specs") or {}
            spec_str = ", ".join(specs.get("notes", [])) if isinstance(specs.get("notes"), list) else ", ".join(
                f"{k}={v}" for k, v in specs.items()
            )
            src = f" *(출처: {e['source_ref']})*" if e.get("source_ref") else ""
            lines.append(
                f"- **[{e['discipline'].upper()}/{e['kind']}] {e['name']}**"
                + (f": {spec_str}" if spec_str else "")
                + src
            )
        if relations:
            lines += ["", "## 의존 및 연쇄 영향 관계"]
            for r in relations:
                s_name = by_id.get(r["src_id"], r["src_id"])
                d_name = by_id.get(r["dst_id"], r["dst_id"])
                note = f" — {r['note']}" if r.get("note") else ""
                lines.append(f"- `{s_name}` --**{r['rel_type']}**--> `{d_name}`{note}")
        if sub["conflicts"]:
            lines += ["", "## ⚠️ 감지된 설계 충돌 (CONFLICTS_WITH)"]
            for c in sub["conflicts"]:
                s_name = by_id.get(c["src_id"], c["src_id"])
                d_name = by_id.get(c["dst_id"], c["dst_id"])
                lines.append(f"- `{s_name}` ⚔ `{d_name}`: {c.get('note', '')}")
        return "\n".join(lines).strip() + "\n"
