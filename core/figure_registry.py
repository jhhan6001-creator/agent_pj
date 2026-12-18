"""코어 PR 4 · 그림 등록부 (Figure Registry) 와 슬라이드 매니페스트.

발표 자료에 들어가는 그림은 폴더를 뒤져 고르지 않는다. 그림을 만든 쪽(실험 판정기 · 공학 스튜디오 · PDF 그림 추출기 ·
컨셉 예상도 생성기)이 만드는 즉시 `figure_assets` 에 등록하고, PPT 빌더는 등록된 그림 ID 만 받는다.

- 등록 단위: (과제, 원천 ID, 그림 종류, 측정 ID). 같은 원천의 새 리비전 그림이 들어오면 이전 그림을 `superseded` 로 돌리고
  `superseded_by` 로 잇는다. 같은 해시를 다시 등록하면 기존 행을 돌려준다(중복 금지).
- 해석(resolve): 파일 존재 · SHA-256 일치 · 같은 과제 · `active` 상태를 모두 만족할 때만 경로를 준다.
  하나라도 어긋나면 이유와 함께 거절한다 (가짜 그림 · 바꿔치기 차단).
- 측정 그림은 측정값(통계 · 한계 · 판정)을 함께 저장해 슬라이드 수치 근거 감사(numeric grounding)에 쓴다.
- `ppt_decks` · `ppt_slide_manifests` 는 생성 당시 장별 XML · 이미지 해시와 묶인 그림 ID 를 남겨,
  「3장만 보완」 같은 부분 정정에서 수동 편집 여부를 판별한다.

LLM 호출 없음. 팀 공용 API 비용 영향 없음.
"""
from __future__ import annotations

import hashlib
import json
import threading
import uuid
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Iterable, Optional

from .db_utils import connect as db_connect, retry_locked

FIGURE_KINDS = frozenset({
    "measurement_plot",   # 실험 CSV 판정 그래프 (lab_data)
    "schematic",          # 회로도 · 블록도 (engineering_studio)
    "simulation_plot",    # 등록 물리 모델 시뮬레이션 그래프
    "concept_image",      # 컨셉 예상도 (이미지 모델)
    "document_figure",    # PDF 추출 도면 · 그래프 (rag)
    "attachment_image",   # 사용자가 첨부한 이미지
})
DISCLOSURE_SCOPES = frozenset({"internal", "external_ok"})
KIND_LABELS = {
    "measurement_plot": "측정 그래프", "schematic": "회로도/블록도", "simulation_plot": "시뮬레이션 그래프",
    "concept_image": "컨셉 예상도", "document_figure": "문서 추출 도면/그래프", "attachment_image": "첨부 이미지",
}
IMAGE_SUFFIXES = (".png", ".jpg", ".jpeg")

_SCHEMA = """
CREATE TABLE IF NOT EXISTS figure_assets (
    figure_id        TEXT PRIMARY KEY,
    project_id       TEXT NOT NULL,
    figure_kind      TEXT NOT NULL,
    source_id        TEXT NOT NULL,
    source_rev       TEXT NOT NULL DEFAULT '',
    test_id          TEXT NOT NULL DEFAULT '',
    file_path        TEXT NOT NULL,
    sha256           TEXT NOT NULL,
    caption          TEXT NOT NULL DEFAULT '',
    units_json       TEXT NOT NULL DEFAULT '{}',
    axis_meta_json   TEXT NOT NULL DEFAULT '{}',
    metrics_json     TEXT NOT NULL DEFAULT '{}',
    disclosure_scope TEXT NOT NULL DEFAULT 'internal',
    status           TEXT NOT NULL DEFAULT 'active',
    superseded_by    TEXT NOT NULL DEFAULT '',
    created_at       TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS ix_figure_assets_project ON figure_assets(project_id, status);
CREATE INDEX IF NOT EXISTS ix_figure_assets_source ON figure_assets(project_id, source_id, figure_kind, test_id);
CREATE INDEX IF NOT EXISTS ix_figure_assets_sha ON figure_assets(project_id, sha256);
CREATE TABLE IF NOT EXISTS ppt_decks (
    deck_id      TEXT PRIMARY KEY,
    project_id   TEXT NOT NULL,
    pptx_path    TEXT NOT NULL,
    parent_deck  TEXT NOT NULL DEFAULT '',
    spec_sha256  TEXT NOT NULL DEFAULT '',
    stage_id     TEXT NOT NULL DEFAULT '',
    stage_title  TEXT NOT NULL DEFAULT '',
    visibility   TEXT NOT NULL DEFAULT 'internal',
    qa_json      TEXT NOT NULL DEFAULT '{}',
    created_at   TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS ix_ppt_decks_project ON ppt_decks(project_id, created_at);
CREATE TABLE IF NOT EXISTS ppt_slide_manifests (
    deck_id         TEXT NOT NULL,
    slide_key       TEXT NOT NULL,
    slide_no        INTEGER NOT NULL,
    position        INTEGER NOT NULL,
    slide_xml_id    INTEGER NOT NULL DEFAULT 0,
    generated_hash  TEXT NOT NULL,
    figure_ids_json TEXT NOT NULL DEFAULT '[]',
    origin          TEXT NOT NULL DEFAULT 'generated',
    PRIMARY KEY (deck_id, slide_key)
);
"""


def now_iso() -> str:
    return datetime.now(timezone.utc).isoformat()


def file_sha256(path: Path) -> str:
    h = hashlib.sha256()
    with Path(path).open("rb") as fh:
        for chunk in iter(lambda: fh.read(1 << 16), b""):
            h.update(chunk)
    return h.hexdigest()


def _loads(raw: Any, default: Any) -> Any:
    try:
        return json.loads(raw) if raw else default
    except (TypeError, ValueError):
        return default


def _row(r: Any) -> dict[str, Any]:
    d = dict(r)
    for key, default in (("units_json", {}), ("axis_meta_json", {}), ("metrics_json", {})):
        d[key.removesuffix("_json")] = _loads(d.pop(key, ""), default)
    return d


class FigureRegistry:
    """SQLite(WAL) 기반 그림 등록부. 엔진 · MCP 서버 프로세스가 같은 DB 파일을 공유한다."""

    def __init__(self, db_path: Path | str):
        self.db_path = Path(db_path)
        self._lock = threading.Lock()
        with self._conn() as conn:
            conn.executescript(_SCHEMA)

    def _conn(self) -> Any:
        return db_connect(self.db_path)

    # ------------------------------------------------------------------ 등록
    @retry_locked
    def register(self, project_id: str, file_path: str | Path, figure_kind: str, source_id: str, *,
                 source_rev: str = "", test_id: str = "", caption: str = "",
                 units: Optional[dict[str, Any]] = None, axis_meta: Optional[dict[str, Any]] = None,
                 metrics: Optional[dict[str, Any]] = None, disclosure_scope: str = "internal") -> dict[str, Any]:
        """그림을 등록한다. 같은 (과제, 원천, 종류, 측정 ID, 해시)는 기존 행을 돌려준다.
        같은 원천 · 종류 · 측정 ID 의 다른 해시가 active 로 있으면 그 행을 superseded 로 돌린다."""
        if not project_id or not source_id:
            raise ValueError("project_id 와 source_id 가 필요합니다.")
        if figure_kind not in FIGURE_KINDS:
            raise ValueError(f"figure_kind 는 {sorted(FIGURE_KINDS)} 중 하나입니다: {figure_kind}")
        if disclosure_scope not in DISCLOSURE_SCOPES:
            raise ValueError(f"disclosure_scope 는 {sorted(DISCLOSURE_SCOPES)} 중 하나입니다.")
        path = Path(file_path).resolve()
        if not path.is_file() or path.suffix.lower() not in IMAGE_SUFFIXES:
            raise FileNotFoundError(f"등록할 이미지 파일이 없습니다: {file_path}")
        sha = file_sha256(path)
        with self._lock, self._conn() as conn:
            same = conn.execute(
                "SELECT * FROM figure_assets WHERE project_id=? AND source_id=? AND figure_kind=? AND test_id=? "
                "AND sha256=? AND status='active'", (project_id, source_id, figure_kind, test_id, sha)).fetchone()
            if same is not None:
                return {"figure_id": same["figure_id"], "created": False, "superseded": []}
            fid = "fig_" + uuid.uuid4().hex[:16]
            olds = [r["figure_id"] for r in conn.execute(
                "SELECT figure_id FROM figure_assets WHERE project_id=? AND source_id=? AND figure_kind=? AND test_id=? "
                "AND status='active'", (project_id, source_id, figure_kind, test_id))]
            conn.execute(
                "INSERT INTO figure_assets (figure_id, project_id, figure_kind, source_id, source_rev, test_id, file_path,"
                " sha256, caption, units_json, axis_meta_json, metrics_json, disclosure_scope, created_at)"
                " VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
                (fid, project_id, figure_kind, source_id, source_rev, test_id, str(path), sha, caption[:300],
                 json.dumps(units or {}, ensure_ascii=False), json.dumps(axis_meta or {}, ensure_ascii=False),
                 json.dumps(metrics or {}, ensure_ascii=False), disclosure_scope, now_iso()))
            for old in olds:
                conn.execute("UPDATE figure_assets SET status='superseded', superseded_by=? WHERE figure_id=?", (fid, old))
            conn.commit()
        return {"figure_id": fid, "created": True, "superseded": olds}

    @retry_locked
    def set_disclosure(self, figure_id: str, scope: str) -> None:
        if scope not in DISCLOSURE_SCOPES:
            raise ValueError(f"disclosure_scope 는 {sorted(DISCLOSURE_SCOPES)} 중 하나입니다.")
        with self._lock, self._conn() as conn:
            conn.execute("UPDATE figure_assets SET disclosure_scope=? WHERE figure_id=?", (scope, figure_id))
            conn.commit()

    # ------------------------------------------------------------------ 조회
    def get(self, figure_id: str) -> Optional[dict[str, Any]]:
        with self._conn() as conn:
            r = conn.execute("SELECT * FROM figure_assets WHERE figure_id=?", (figure_id,)).fetchone()
        return _row(r) if r is not None else None

    def find_by_sha(self, project_id: str, sha: str) -> Optional[dict[str, Any]]:
        with self._conn() as conn:
            r = conn.execute("SELECT * FROM figure_assets WHERE project_id=? AND sha256=? AND status='active' "
                             "ORDER BY created_at DESC LIMIT 1", (project_id, sha)).fetchone()
        return _row(r) if r is not None else None

    def find_by_path(self, project_id: str, path: str | Path) -> Optional[dict[str, Any]]:
        """경로가 가리키는 파일의 해시로 등록 그림을 찾는다 (경로 문자열이 아니라 내용으로 대조)."""
        p = Path(path)
        if not p.is_file():
            return None
        return self.find_by_sha(project_id, file_sha256(p))

    def resolve(self, figure_id: str, project_id: str) -> tuple[Optional[Path], str]:
        """(경로, 사유). 경로가 None 이면 사유가 거절 이유다."""
        fig = self.get(figure_id)
        if fig is None:
            return None, "figure_unregistered"
        if fig["project_id"] != project_id:
            return None, "figure_other_project"
        if fig["status"] != "active":
            return None, "figure_superseded"
        path = Path(fig["file_path"])
        if not path.is_file():
            return None, "figure_file_missing"
        if file_sha256(path) != fig["sha256"]:
            return None, "figure_hash_mismatch"
        return path, ""

    def successor(self, figure_id: str) -> Optional[str]:
        """superseded 사슬을 따라 현재 active 그림 ID. 없으면 None."""
        seen: set[str] = set()
        cur = self.get(figure_id)
        while cur is not None and cur["status"] != "active" and cur["superseded_by"] and cur["figure_id"] not in seen:
            seen.add(cur["figure_id"])
            cur = self.get(cur["superseded_by"])
        return cur["figure_id"] if cur is not None and cur["status"] == "active" else None

    def whitelist(self, project_id: str, *, limit: int = 12, external_only: bool = False,
                  prefer_sources: Iterable[str] = ()) -> list[dict[str, Any]]:
        """PPT 빌더에 넘길 수 있는 그림 목록: active · 파일 존재 · 해시 일치. prefer_sources 원천을 앞에 둔다."""
        sql = "SELECT * FROM figure_assets WHERE project_id=? AND status='active'"
        args: list[Any] = [project_id]
        if external_only:
            sql += " AND disclosure_scope='external_ok'"
        with self._conn() as conn:
            rows = [_row(r) for r in conn.execute(sql + " ORDER BY created_at DESC", args)]
        pref = set(prefer_sources)
        rows.sort(key=lambda r: (0 if r["source_id"] in pref else 1))
        out: list[dict[str, Any]] = []
        for r in rows:
            p = Path(r["file_path"])
            if p.is_file() and file_sha256(p) == r["sha256"]:
                out.append(r)
            if len(out) >= limit:
                break
        return out

    # ------------------------------------------------------------------ 덱 · 매니페스트
    @retry_locked
    def save_deck(self, project_id: str, pptx_path: str | Path, slides: list[dict[str, Any]], *,
                  deck_id: str = "", parent_deck: str = "", spec_sha256: str = "", stage_id: str = "",
                  stage_title: str = "", visibility: str = "internal", qa: Optional[dict[str, Any]] = None) -> str:
        """slides: [{slide_key, slide_no, position, slide_xml_id, generated_hash, figure_ids, origin}]"""
        did = deck_id or "deck_" + uuid.uuid4().hex[:16]
        with self._lock, self._conn() as conn:
            conn.execute("DELETE FROM ppt_slide_manifests WHERE deck_id=?", (did,))
            conn.execute("DELETE FROM ppt_decks WHERE deck_id=?", (did,))
            conn.execute(
                "INSERT INTO ppt_decks (deck_id, project_id, pptx_path, parent_deck, spec_sha256, stage_id, stage_title,"
                " visibility, qa_json, created_at) VALUES (?,?,?,?,?,?,?,?,?,?)",
                (did, project_id, str(pptx_path), parent_deck, spec_sha256, stage_id, stage_title, visibility,
                 json.dumps(qa or {}, ensure_ascii=False), now_iso()))
            for s in slides:
                conn.execute(
                    "INSERT INTO ppt_slide_manifests (deck_id, slide_key, slide_no, position, slide_xml_id, generated_hash,"
                    " figure_ids_json, origin) VALUES (?,?,?,?,?,?,?,?)",
                    (did, str(s["slide_key"]), int(s["slide_no"]), int(s["position"]), int(s.get("slide_xml_id") or 0),
                     s["generated_hash"], json.dumps(list(s.get("figure_ids") or [])), s.get("origin", "generated")))
            conn.commit()
        return did

    def get_deck(self, deck_id: str) -> Optional[dict[str, Any]]:
        with self._conn() as conn:
            d = conn.execute("SELECT * FROM ppt_decks WHERE deck_id=?", (deck_id,)).fetchone()
            if d is None:
                return None
            slides = [dict(r) for r in conn.execute(
                "SELECT * FROM ppt_slide_manifests WHERE deck_id=? ORDER BY position", (deck_id,))]
        deck = dict(d)
        deck["qa"] = _loads(deck.pop("qa_json", ""), {})
        for s in slides:
            s["figure_ids"] = _loads(s.pop("figure_ids_json", ""), [])
        deck["slides"] = slides
        return deck

    def latest_deck(self, project_id: str, pptx_path: str | Path | None = None) -> Optional[dict[str, Any]]:
        sql, args = "SELECT deck_id FROM ppt_decks WHERE project_id=?", [project_id]
        if pptx_path is not None:
            sql += " AND pptx_path=?"
            args.append(str(pptx_path))
        with self._conn() as conn:
            r = conn.execute(sql + " ORDER BY created_at DESC, rowid DESC LIMIT 1", args).fetchone()
        return self.get_deck(r["deck_id"]) if r is not None else None

    def stale_slides(self, deck_id: str) -> dict[str, dict[str, str]]:
        """덱에 묶인 그림 중 superseded 된 것: {slide_key: {old_figure_id: new_figure_id 또는 ''}}."""
        deck = self.get_deck(deck_id)
        out: dict[str, dict[str, str]] = {}
        for s in (deck or {}).get("slides", []):
            for fid in s["figure_ids"]:
                fig = self.get(fid)
                if fig is None or fig["status"] != "active":
                    out.setdefault(s["slide_key"], {})[fid] = self.successor(fid) or ""
        return out
