"""Platform 4.90.0 · 공유 사본 · 아이디어방 · 간단한 중복 대조 (RD-AX 5.0 작업 단위 07, ADR 092).

설계 기준: 통합설계안 v1.2 5.1(팀에 제안 7단계) · 5.2(공유 직전 확인) · 5.3(중복 처리) · 5.5(수명과 소유권) · 12.1 · 13.1(`share_snapshot` ·
`handoff`) · 13.2(`/api/me/handoffs/preview` · `/submit`), AX 코파일럿 · AI 엔진 통합개발기준 4장 07(판단 변경 이유 네 줄 사본,
일반화한 절차만, 팀 학습 사용 동의 기본 꺼짐. 인수: 사본에 원문 · 사적 링크 · 개인 성향 · 다른 과제 수치 0).

- 개인방의 한 발화에서 **고른 문장**과 방에 올린 그림의 **표시한 영역**만 사본이 된다. 문장은 그 발화 본문에 실제로 있는 구절만 받는다.
  그림은 EXIF 를 뺀 표시본(단위 06)에서 잘라 가릴 곳을 실제 픽셀로 칠한 **새 PNG** 로 만든다(원본 · 촬영 정보 · 숨은 개체 없음).
- 미리보기(preview)가 받는 사람 화면 그대로를 서버에 고정하고 확인 번호를 준다. 보내기(submit)는 그 확인 번호로 **한 번만** 접수한다.
  본문 · 받는 곳 · 첨부 · 공개 범위 중 하나라도 바뀌면 새 미리보기를 만들어야 하고, 이전 확인은 만료된다. 모델은 전송 순간 다시 쓰지 않는다.
- 팀 기록(`share_snapshots`, 아이디어방 의견)에는 개인방 · 발화 번호를 적지 않는다. 개인방 → 사본의 대응은 소유자만 보는 `me_handoffs` 에만 있다.
  팀 화면에서 개인방을 거슬러 찾는 길이 없다(5.5). 개인방을 지워도 팀 사본은 남고, 팀이 철회했거나 권한을 잃으면 개인방에서도 팀 상세를 다시 열지 않는다.
- 보내기 전 검사: 비밀값 · 사적 링크 · 다른 과제 이름은 지워야 보낼 수 있다. 연락처는 「그대로 보내기」를 고르면 보낸다.
  판단 변경 이유 네 줄은 일반화한 절차만 받는다(수치 · 단위 · 개인 성향 문장은 고쳐야 한다). 팀 학습 사용 동의는 기본 꺼짐.
- 간단한 중복 대조: 같은 아이디어방의 의견과 글자 두 개 묶음 겹침(짧은 쪽 기준)과 같이 쓴 낱말 2개 이상으로 최대 3건을 보인다. 근거는 같이 쓴 낱말이며 확률 수치를 쓰지 않는다.
  합칠지(기존 의견에 붙이기)는 사람이 고른다.
"""
from __future__ import annotations

import hashlib
import io
import json
import os
import re
import shutil
import uuid
from contextlib import closing
from dataclasses import dataclass, field
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any, Callable, Iterable, Optional

from . import data_scope as ds
from .db_utils import connect, retry_locked

PREVIEW_MINUTES = 30
MAX_QUOTES = 8
MAX_QUOTE = 600
MAX_FIELD = 600
MAX_TITLE = 80
MAX_IMAGES = 4
MAX_MASKS = 8
MIN_CROP_PX = 8
MAX_BODY = 6000
DUP_LIMIT = 3
DUP_MIN = 0.25          # 짧은 쪽 글자 두 개 묶음 중 겹친 비율 하한(화면에는 보이지 않는다 — 근거는 같이 쓴 낱말)
SOURCE_LABEL = "제안자가 제공한 발췌본"
NOT_FOUND = "찾을 수 없거나 볼 수 없는 자료입니다."

FIELDS = (("problem", "문제"), ("proposal", "제안"), ("effect", "기대 효과"), ("unknowns", "미확인 사항"), ("first_step", "첫 실험"))
LEARN = (("problem", "문제"), ("missed", "놓친 조건"), ("approach", "수정한 접근"), ("check", "확인 방법"))
PROPOSAL_LABEL = {"received": "접수", "reviewing": "검토 중", "needs_info": "보완 요청", "adopted": "채택", "applied": "반영",
                  "verified": "검증 완료", "held": "보류", "rejected": "반려", "withdrawn": "철회", "merged": "다른 제안에 합침"}
DEST_KINDS = ("idea", "project")   # 단위 08: 진행 과제의 「검토할 제안」으로도 보낸다(ADR 093)
BLOCKING = ("secret", "private_link", "other_project", "specific_value", "personal_trait")
FLAG_LABEL = {
    "secret": "비밀값으로 보이는 문구", "private_link": "개인 · 내부 링크", "other_project": "다른 과제 이름",
    "contact": "연락처", "specific_value": "구체 수치(일반화한 절차만 보냅니다)", "personal_trait": "개인 성향 문장",
}


def now_iso() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def _parse(ts: str) -> Optional[datetime]:
    try:
        d = datetime.fromisoformat(ts)
    except (TypeError, ValueError):
        return None
    return d if d.tzinfo else d.replace(tzinfo=timezone.utc)


def _rowdict(cur: Any, row: tuple[Any, ...]) -> dict[str, Any]:
    return {d[0]: v for d, v in zip(cur.description, row)}


def _mine(account: str, owner: str) -> bool:
    return ds.decide(ds.Subject(account, "member"), ds.Resource("personal", owner=owner)).allowed


def _owner_dir(owner: str) -> str:
    return hashlib.sha256(owner.encode("utf-8")).hexdigest()[:24]


class ShareError(Exception):
    def __init__(self, message: str, status: int = 400, code: str = "", extra: Optional[dict[str, Any]] = None):
        super().__init__(message)
        self.status = status
        self.code = code
        self.extra = extra or {}

    def detail(self) -> dict[str, Any]:
        return {"code": self.code or "invalid", "message": str(self), **self.extra}


# ---------------------------------------------------------------- 순수 함수: 문장 · 검사 · 중복 · 그림
def squash(text: str) -> str:
    return re.sub(r"\s+", " ", str(text or "")).strip()


def _plain(text: str) -> str:
    """마크다운 강조 기호를 걷어 낸 비교용 문장(화면에서 고른 글과 본문이 기호만 다를 때)."""
    return squash(re.sub(r"[*_`#>]+", "", str(text or "")))


def verify_quotes(content: str, quotes: Iterable[Any]) -> list[str]:
    """고른 구절이 그 발화 본문에 실제로 있는지. 없는 구절이 하나라도 있으면 거절한다(다른 발화 · 기억 · 지어낸 문장 차단)."""
    body, plain = squash(content), _plain(content)
    out: list[str] = []
    for q in quotes:
        s = squash(q)
        if not s:
            continue
        if len(s) > MAX_QUOTE:
            raise ShareError(f"고른 문장이 너무 깁니다({MAX_QUOTE}자 이하로 나눠 고르세요).", 400, "quote_too_long")
        if s not in body and _plain(s) not in plain:
            raise ShareError("고른 문장이 이 답변에 없습니다. 화면을 새로 고친 뒤 다시 고르세요.", 409, "quote_not_in_turn")
        if s not in out:
            out.append(s)
    if len(out) > MAX_QUOTES:
        raise ShareError(f"문장은 {MAX_QUOTES}개까지 고를 수 있습니다.", 400, "too_many_quotes")
    return out


def split_sentences(content: str) -> list[str]:
    """화면이 고를 수 있는 단위: 줄 · 문장 끝. 빈 줄과 표 구분선은 뺀다."""
    out: list[str] = []
    for line in str(content or "").splitlines():
        line = line.strip()
        if not line or re.fullmatch(r"[|\-: ]+", line):
            continue
        parts = re.split(r"(?<=[.!?。])\s+|(?<=다\.)\s*|(?<=요\.)\s*", line)
        out.extend(p.strip() for p in parts if p and p.strip())
    return out


_SECRET = re.compile(
    r"(sk-[A-Za-z0-9_-]{16,}|AKIA[0-9A-Z]{16}|xox[abprs]-[A-Za-z0-9-]{10,}|gh[pousr]_[A-Za-z0-9]{20,}|-----BEGIN [A-Z ]*KEY-----"
    r"|(?:password|passwd|pwd|비밀번호|암호|api[ _-]?key|secret|token|토큰)\s*[:=]\s*\S{4,})", re.I)
_URL = re.compile(r"(?:https?|file|smb|ftp)://[^\s<>()\"']+|\\\\[A-Za-z0-9._-]+\\[^\s]+", re.I)
_PRIVATE_URL = re.compile(
    r"^(?:file|smb)://|^\\\\|//(?:localhost|127\.|10\.|192\.168\.|172\.(?:1[6-9]|2\d|3[01])\.)|/api/me/|/me/rooms|/rooms/|/my/"
    r"|[?&](?:token|sig|signature|key|auth|session|code|access_token)=", re.I)
_EMAIL = re.compile(r"[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}")
_PHONE = re.compile(r"(?<!\d)(?:0\d{1,2}[-. ]?\d{3,4}[-. ]?\d{4}|\+\d{1,3}[-. ]?\d{1,4}[-. ]?\d{3,4}[-. ]?\d{4})(?!\d)")
_UNIT = r"(?:mAh|mA|μA|uA|A|mV|kV|V|mW|kW|W|Wh|kWh|mm|cm|μm|um|nm|m|kg|mg|g|Ω|ohm|kΩ|MΩ|kHz|MHz|GHz|Hz|°C|℃|ms|us|μs|ns|dB|%|원|개|시간|분|초|일|주)"
_NUMERIC = re.compile(r"\d+(?:[.,]\d+)?\s*" + _UNIT + r"(?![A-Za-z])|\d+(?:\.\d+)")
_TRAIT = re.compile(r"(성향|성격|습관|버릇|나는 원래|내가 늘|내가 자주|제가 늘|제가 자주|덜렁|꼼꼼하지)")


def scan(parts: dict[str, str], *, other_projects: dict[str, str], learn_keys: Iterable[str] = ()) -> list[dict[str, Any]]:
    """보내기 전 강조할 문구. parts: {칸 이름: 글}. other_projects: {찾을 이름: 보일 이름}(받는 과제 제외).

    반환 줄마다 kind · field · text · label · blocking. 지워야 보낼 수 있는 것은 blocking=True.
    """
    learn = set(learn_keys)
    found: list[dict[str, Any]] = []

    def add(kind: str, key: str, text: str) -> None:
        item = {"kind": kind, "field": key, "text": text[:80], "label": FLAG_LABEL[kind], "blocking": kind in BLOCKING}
        if item not in found:
            found.append(item)

    names = sorted(((k, v) for k, v in other_projects.items() if k and len(k.strip()) >= 3), key=lambda kv: -len(kv[0]))
    for key, text in parts.items():
        if not text:
            continue
        for m in _SECRET.finditer(text):
            add("secret", key, m.group(0))
        for m in _URL.finditer(text):
            if _PRIVATE_URL.search(m.group(0)):
                add("private_link", key, m.group(0))
        for m in _EMAIL.finditer(text):
            add("contact", key, m.group(0))
        for m in _PHONE.finditer(text):
            add("contact", key, m.group(0))
        low = text.lower()
        for name, label in names:
            if name.lower() in low:
                add("other_project", key, label)
        if key in learn:
            for m in _NUMERIC.finditer(text):
                add("specific_value", key, m.group(0))
            for m in _TRAIT.finditer(text):
                add("personal_trait", key, m.group(0))
    return found


def _bigrams(text: str) -> set[str]:
    s = re.sub(r"[^0-9A-Za-z가-힣]+", "", str(text or "").lower())
    return {s[i:i + 2] for i in range(len(s) - 1)}


def _words(text: str) -> set[str]:
    stop = {"그리고", "하지만", "있다", "있습니다", "합니다", "한다", "있는", "하는", "위해", "대한", "이번", "우리", "제안"}
    out = set()
    for w in re.findall(r"[0-9A-Za-z가-힣]{2,}", str(text or "").lower()):
        w = re.sub(r"(은|는|이|가|을|를|의|에|에서|으로|로|와|과|도|만|하고|이다|입니다|한다|합니다)$", "", w)
        if len(w) >= 2 and w not in stop:
            out.add(w)
    return out


def overlap(a: str, b: str) -> float:
    """짧은 쪽 기준 겹침(긴 제안과 짧은 기존 의견도 비교되게)."""
    x, y = _bigrams(a), _bigrams(b)
    if not x or not y:
        return 0.0
    return len(x & y) / min(len(x), len(y))


def duplicates(text: str, notes: Iterable[dict[str, Any]], *, limit: int = DUP_LIMIT) -> list[dict[str, Any]]:
    """비슷한 기존 의견 최대 limit 건. 근거는 같이 쓴 낱말. 점수는 순서에만 쓰고 화면에 싣지 않는다(검증 안 된 확률 금지, 5.3)."""
    mine = _words(text)
    scored = []
    for n in notes:
        if n.get("withdrawn_at"):
            continue
        body = f"{n.get('body') or ''}\n{n.get('digest') or ''}"
        score = overlap(text, body)
        shared = sorted(mine & _words(body), key=lambda w: (-len(w), w))[:5]
        if score >= DUP_MIN and len(shared) >= 2:
            scored.append((score, n, shared))
    scored.sort(key=lambda x: -x[0])
    out = []
    for _, n, shared in scored[:limit]:
        excerpt = squash(n.get("body") or "")[:120]
        out.append({"note_id": n["id"], "author": n.get("author_name") or "", "created_at": n.get("created_at") or "",
                    "excerpt": excerpt, "shared_words": shared,
                    "snapshot": f"S-{n['snapshot_id']}" if n.get("snapshot_id") else "",
                    "reason": "같이 쓴 낱말: " + " · ".join(shared)})
    return out


def _rect(r: Any) -> tuple[float, float, float, float]:
    try:
        x, y, w, h = (float(r[k]) for k in ("x", "y", "w", "h"))
    except (KeyError, TypeError, ValueError):
        raise ShareError("표시한 영역을 읽지 못했습니다. 다시 표시하세요.", 400, "bad_rect") from None
    x, y = min(max(x, 0.0), 1.0), min(max(y, 0.0), 1.0)
    w, h = min(max(w, 0.0), 1.0 - x), min(max(h, 0.0), 1.0 - y)
    return x, y, w, h


def crop_image(display_png: bytes, rect: Any, masks: Iterable[Any] = ()) -> tuple[bytes, int, int]:
    """표시본에서 영역을 잘라 가릴 곳을 칠한 새 PNG. 원본 메타데이터 · 나머지 픽셀은 남지 않는다."""
    from PIL import Image

    x, y, w, h = _rect(rect)
    with Image.open(io.BytesIO(display_png)) as im:
        im.load()
        W, H = im.size
        box = (round(x * W), round(y * H), round((x + w) * W), round((y + h) * H))
        if box[2] - box[0] < MIN_CROP_PX or box[3] - box[1] < MIN_CROP_PX:
            raise ShareError("표시한 영역이 너무 작습니다. 조금 더 넓게 표시하세요.", 400, "rect_too_small")
        part = im.convert("RGB").crop(box)
    fresh = Image.new("RGB", part.size, (255, 255, 255))
    fresh.paste(part, (0, 0))  # 새 그림에 픽셀만 옮긴다(텍스트 청크 · 색 프로필 · 촬영 정보 없음)
    masks = list(masks or [])[:MAX_MASKS]
    if masks:
        from PIL import ImageDraw

        draw = ImageDraw.Draw(fresh)
        for m in masks:
            mx, my, mw, mh = _rect(m)
            mb = (round(mx * W) - box[0], round(my * H) - box[1], round((mx + mw) * W) - box[0], round((my + mh) * H) - box[1])
            if mb[2] <= 0 or mb[3] <= 0 or mb[0] >= fresh.width or mb[1] >= fresh.height:
                continue
            draw.rectangle(mb, fill=(0, 0, 0))
    out = io.BytesIO()
    fresh.save(out, format="PNG", optimize=True)
    return out.getvalue(), fresh.width, fresh.height


def clean_fields(raw: Any, keys: Iterable[tuple[str, str]], limit: int = MAX_FIELD) -> dict[str, str]:
    src = raw if isinstance(raw, dict) else {}
    out: dict[str, str] = {}
    for k, _ in keys:
        v = str(src.get(k) or "").strip()
        if len(v) > limit:
            raise ShareError(f"한 칸은 {limit}자 이하로 적어 주세요.", 400, "field_too_long")
        out[k] = v
    return out


def render_body(title: str, fields: dict[str, str], quotes: list[str], learn: dict[str, str], *, n_files: int,
                snapshot_label: str = "") -> str:
    """받는 사람이 보는 의견 본문(마크다운). 개인방 · 발화 번호 · 기억 · 제외한 문장은 싣지 않는다."""
    lines = [f"**{title}**", ""]
    for k, label in FIELDS:
        if fields.get(k):
            lines.append(f"- **{label}**: {fields[k]}")
    if quotes:
        lines += ["", "고른 문장:"] + [f"> {q}" for q in quotes]
    if any(learn.values()):
        lines += ["", "판단 변경 이유(일반화한 절차):"] + [f"- {label}: {learn[k]}" for k, label in LEARN if learn.get(k)]
    if n_files:
        lines += ["", f"첨부: 표시한 영역 {n_files}장"]
    lines += ["", f"_{snapshot_label + ' · ' if snapshot_label else ''}{SOURCE_LABEL}_"]
    return "\n".join(lines).strip()


# ---------------------------------------------------------------- 저장소
_DDL = (
    # 팀 업무 자료: 개인방 · 발화 번호를 적지 않는다
    """CREATE TABLE IF NOT EXISTS share_snapshots(
        snapshot_id INTEGER PRIMARY KEY AUTOINCREMENT, project_id TEXT NOT NULL, dest_kind TEXT NOT NULL DEFAULT 'idea',
        note_id INTEGER, parent_note_id INTEGER, title TEXT NOT NULL DEFAULT '', content_json TEXT NOT NULL DEFAULT '{}',
        body_md TEXT NOT NULL DEFAULT '', files_json TEXT NOT NULL DEFAULT '[]', audience_json TEXT NOT NULL DEFAULT '{}',
        learn_json TEXT NOT NULL DEFAULT '{}', team_learning INTEGER NOT NULL DEFAULT 0, created_by TEXT NOT NULL,
        created_by_name TEXT NOT NULL DEFAULT '', body_hash TEXT NOT NULL DEFAULT '', status TEXT NOT NULL DEFAULT 'submitted',
        withdrawn_at TEXT NOT NULL DEFAULT '', created_at TEXT NOT NULL)""",
    "CREATE INDEX IF NOT EXISTS share_snapshots_project ON share_snapshots(project_id, snapshot_id)",
    # 소유자만 보는 전달 기록: 개인방 · 발화 → 팀 사본 번호
    """CREATE TABLE IF NOT EXISTS me_handoffs(
        handoff_id TEXT PRIMARY KEY, owner TEXT NOT NULL, room_id TEXT NOT NULL, turn_id TEXT NOT NULL,
        snapshot_id INTEGER NOT NULL, project_id TEXT NOT NULL, created_at TEXT NOT NULL)""",
    "CREATE INDEX IF NOT EXISTS me_handoffs_owner ON me_handoffs(owner, room_id, created_at)",
    """CREATE TABLE IF NOT EXISTS me_handoff_previews(
        preview_id TEXT PRIMARY KEY, owner TEXT NOT NULL, room_id TEXT NOT NULL, turn_id TEXT NOT NULL, project_id TEXT NOT NULL,
        payload_json TEXT NOT NULL, files_json TEXT NOT NULL DEFAULT '[]', confirm TEXT NOT NULL, status TEXT NOT NULL DEFAULT 'ready',
        result_json TEXT NOT NULL DEFAULT '{}', expires_at TEXT NOT NULL, created_at TEXT NOT NULL)""",
    "CREATE INDEX IF NOT EXISTS me_handoff_previews_owner ON me_handoff_previews(owner, room_id, turn_id)",
)
_IDEA_COLUMNS = (("snapshot_id", "INTEGER"), ("parent_note_id", "INTEGER"), ("withdrawn_at", "TEXT NOT NULL DEFAULT ''"))
# 단위 08: 과제로 보낸 사본은 의견 번호 대신 제안 번호(proposals.id)를 적는다
_PROPOSAL_COLUMNS = (("share_snapshots", "proposal_id", "TEXT NOT NULL DEFAULT ''"), ("me_handoffs", "proposal_id", "TEXT NOT NULL DEFAULT ''"),
                     ("me_handoffs", "dest_kind", "TEXT NOT NULL DEFAULT 'idea'"))


@dataclass
class Draft:
    """미리보기 한 건의 확정 내용. 보내기는 이것만 보낸다."""
    owner: str
    room_id: str
    turn_id: str
    project_id: str
    project_name: str
    mode: str                       # new · attach
    parent_note_id: Optional[int]
    title: str
    fields: dict[str, str]
    quotes: list[str]
    learn: dict[str, str]
    team_learning: bool
    allow_contacts: bool
    audience: dict[str, Any]
    images: list[bytes] = field(default_factory=list)
    image_sizes: list[tuple[int, int]] = field(default_factory=list)
    excluded: dict[str, int] = field(default_factory=dict)
    dest_kind: str = "idea"                                              # idea · project(단위 08)
    target: dict[str, Any] = field(default_factory=dict)                 # project: 반영 위치(주 대상)
    changes: list[dict[str, Any]] = field(default_factory=list)          # project: 바꿀 값(제안할 때 값은 서버가 읽은 것)


class ShareStore:
    """공유 사본 저장소. 개인 쪽(me_*)은 소유 계정만, 팀 쪽(share_snapshots)은 목적지 과제 권한으로 읽는다."""

    def __init__(self, db_path: Path, root: Optional[Path] = None, *, clock: Callable[[], str] = now_iso):
        self._db = db_path
        self._root = root or (Path(db_path).parent / "me_share_staging")
        self._now = clock
        self.proposals: Any = None   # 단위 08 의 ProposalStore. 과제 목적지는 이것이 있을 때만 된다
        self.project_gate: Any = None  # 4.93.0 (단위 14, ADR 095): 「과제 반영 제안」이 멈췄으면 과제 목적지 보내기만 받지 않는다
        with closing(connect(db_path)) as conn, conn:
            for stmt in _DDL:
                conn.execute(stmt)
            for table, col, ddl in _PROPOSAL_COLUMNS:
                if col not in {r[1] for r in conn.execute(f"PRAGMA table_info({table})").fetchall()}:
                    conn.execute(f"ALTER TABLE {table} ADD COLUMN {col} {ddl}")
        self.ensure_idea_columns()

    def ensure_idea_columns(self) -> None:
        """아이디어방 의견에 사본 번호 · 붙인 의견 · 철회 시각 열을 더한다(표가 있을 때만, 여러 번 불러도 같다)."""
        with closing(connect(self._db)) as conn, conn:
            if not conn.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='idea_notes'").fetchone():
                return
            cols = {r[1] for r in conn.execute("PRAGMA table_info(idea_notes)").fetchall()}
            for col, ddl in _IDEA_COLUMNS:
                if col not in cols:
                    conn.execute(f"ALTER TABLE idea_notes ADD COLUMN {col} {ddl}")

    def _conn(self) -> Any:
        conn = connect(self._db)
        conn.row_factory = _rowdict
        return conn

    def _one(self, sql: str, args: tuple[Any, ...] = ()) -> Optional[dict[str, Any]]:
        with closing(self._conn()) as conn:
            return conn.execute(sql, args).fetchone()

    def _all(self, sql: str, args: tuple[Any, ...] = ()) -> list[dict[str, Any]]:
        with closing(self._conn()) as conn:
            return conn.execute(sql, args).fetchall()

    def _stage(self, owner: str, preview_id: str) -> Path:
        return self._root / _owner_dir(owner) / preview_id

    # ------------------------------------------------------------ 아이디어방 읽기(중복 대조 · 붙일 의견 확인)
    def idea_notes(self, project_id: str) -> list[dict[str, Any]]:
        self.ensure_idea_columns()
        try:
            return self._all("SELECT * FROM idea_notes WHERE project_id=? ORDER BY id DESC LIMIT 300", (project_id,))
        except Exception:  # noqa: BLE001 — 아이디어방 표가 아직 없으면 비교할 의견도 없다
            return []

    def idea_stage(self, project_id: str) -> str:
        """받는 곳이 아직 아이디어방(IDEA · INCUBATING)인지. 표가 없으면 빈 값."""
        try:
            r = self._one("SELECT lifecycle_stage FROM projects WHERE project_id=?", (project_id,))
        except Exception:  # noqa: BLE001
            return ""
        return str((r or {}).get("lifecycle_stage") or "")

    def idea_note(self, project_id: str, note_id: int) -> Optional[dict[str, Any]]:
        self.ensure_idea_columns()
        return self._one("SELECT * FROM idea_notes WHERE project_id=? AND id=?", (project_id, int(note_id)))

    # ------------------------------------------------------------ 미리보기
    def sweep(self, owner: str = "") -> int:
        """만료된 미리보기를 닫고 준비해 둔 그림을 지운다."""
        now = self._now()
        rows = self._all("SELECT preview_id, owner FROM me_handoff_previews WHERE status='ready' AND expires_at<?"
                         + (" AND owner=?" if owner else ""), (now, owner) if owner else (now,))
        with closing(self._conn()) as conn, conn:
            for r in rows:
                conn.execute("UPDATE me_handoff_previews SET status='expired' WHERE preview_id=? AND status='ready'", (r["preview_id"],))
        for r in rows:
            shutil.rmtree(self._stage(r["owner"], r["preview_id"]), ignore_errors=True)
        return len(rows)

    @retry_locked
    def save_preview(self, d: Draft, flags: list[dict[str, Any]], dups: list[dict[str, Any]]) -> dict[str, Any]:
        """받는 화면 그대로를 고정하고 확인 번호를 준다. 같은 발화의 이전 미리보기는 만료시킨다(하나가 바뀌면 이전 확인은 무효)."""
        self.sweep(d.owner)
        preview_id = "hp_" + uuid.uuid4().hex[:16]
        stage = self._stage(d.owner, preview_id)
        files = []
        if d.images:
            stage.mkdir(parents=True, exist_ok=True)
        for i, raw in enumerate(d.images, 1):
            (stage / f"{i}.png").write_bytes(raw)
            w, h = d.image_sizes[i - 1]
            files.append({"n": i, "sha256": hashlib.sha256(raw).hexdigest(), "bytes": len(raw), "width": w, "height": h})
        body = render_body(d.title, d.fields, d.quotes, d.learn, n_files=len(files))
        if len(body) > MAX_BODY:
            shutil.rmtree(stage, ignore_errors=True)
            raise ShareError("보낼 글이 너무 깁니다. 문장이나 칸을 줄여 주세요.", 400, "body_too_long")
        payload = {"project_id": d.project_id, "project_name": d.project_name, "mode": d.mode, "parent_note_id": d.parent_note_id,
                   "title": d.title, "fields": d.fields, "quotes": d.quotes, "learn": d.learn, "team_learning": d.team_learning,
                   "allow_contacts": d.allow_contacts, "audience": d.audience, "body_md": body, "excluded": d.excluded,
                   "dest_kind": d.dest_kind, "target": d.target, "changes": d.changes}
        confirm = hashlib.sha256(json.dumps({"p": payload, "f": [f["sha256"] for f in files]}, ensure_ascii=False,
                                            sort_keys=True).encode("utf-8")).hexdigest()[:24]
        blocking = [f for f in flags if f["blocking"] or (f["kind"] == "contact" and not d.allow_contacts)]
        now = self._now()
        exp = ((_parse(now) or datetime.now(timezone.utc)) + timedelta(minutes=PREVIEW_MINUTES)).isoformat(timespec="seconds")
        old = self._all("SELECT preview_id FROM me_handoff_previews WHERE owner=? AND room_id=? AND turn_id=? AND status='ready'",
                        (d.owner, d.room_id, d.turn_id))
        with closing(self._conn()) as conn, conn:
            for o in old:
                conn.execute("UPDATE me_handoff_previews SET status='expired' WHERE preview_id=? AND status='ready'", (o["preview_id"],))
            conn.execute("INSERT INTO me_handoff_previews(preview_id, owner, room_id, turn_id, project_id, payload_json, files_json, confirm, "
                         "status, expires_at, created_at) VALUES(?,?,?,?,?,?,?,?,?,?,?)",
                         (preview_id, d.owner, d.room_id, d.turn_id, d.project_id, json.dumps(payload, ensure_ascii=False),
                          json.dumps(files), confirm, "ready" if not blocking else "blocked", exp, now))
        for o in old:
            shutil.rmtree(self._stage(d.owner, o["preview_id"]), ignore_errors=True)
        return {"preview_id": preview_id, "confirm": confirm, "expires_at": exp, "ready": not blocking,
                "recipient_view": {"title": d.title, "body_md": body, "source_label": SOURCE_LABEL, "audience": d.audience,
                                   "files": [{k: f[k] for k in ("n", "width", "height", "bytes")} for f in files]},
                "destination": {"kind": d.dest_kind, "project_id": d.project_id, "project_name": d.project_name, "mode": d.mode,
                                "note_id": d.parent_note_id, "target": d.target, "changes": d.changes},
                "excluded": d.excluded, "flags": flags, "blocking": blocking, "duplicates": dups,
                "team_learning": d.team_learning}

    def _preview(self, owner: str, preview_id: str) -> dict[str, Any]:
        p = self._one("SELECT * FROM me_handoff_previews WHERE preview_id=?", (preview_id,)) if owner and preview_id else None
        if p is None or not _mine(owner, p["owner"]):
            raise ShareError(NOT_FOUND, 404, "not_found")
        return p

    def preview_file(self, owner: str, preview_id: str, n: int) -> bytes:
        p = self._preview(owner, preview_id)
        if p["status"] not in ("ready", "blocked"):
            raise ShareError("미리보기가 끝났습니다. 다시 미리 보세요.", 404, "not_found")
        path = self._stage(p["owner"], preview_id) / f"{int(n)}.png"
        if not path.is_file():
            raise ShareError(NOT_FOUND, 404, "not_found")
        return path.read_bytes()

    # ------------------------------------------------------------ 보내기(한 번)
    def submit(self, owner: str, preview_id: str, confirm: str, *, author_email: str, author_name: str,
               can_view: Callable[[str], bool], is_private: Callable[[str], bool], inputs_dir: Callable[[str], Path],
               safe_name: Callable[[str], str]) -> dict[str, Any]:
        p = self._preview(owner, preview_id)
        if p["status"] == "submitted":
            return {**json.loads(p["result_json"] or "{}"), "repeated": True}  # 같은 확인은 처음 접수 결과
        if p["status"] == "blocked":
            raise ShareError("지워야 할 문구가 남아 있습니다. 고친 뒤 다시 미리 보세요.", 409, "preview_blocked")
        if p["status"] != "ready" or (p["expires_at"] < self._now()):
            raise ShareError("미리보기가 만료됐습니다. 다시 미리 본 뒤 보내 주세요.", 409, "preview_expired")
        if not confirm or confirm != p["confirm"]:
            raise ShareError("확인한 내용과 보낼 내용이 다릅니다. 다시 미리 본 뒤 보내 주세요.", 409, "confirm_mismatch")
        payload = json.loads(p["payload_json"])
        pid = payload["project_id"]
        if not can_view(pid):
            raise ShareError("이 과제에 보낼 권한이 없습니다." if payload.get("dest_kind") == "project" else "이 아이디어방에 보낼 권한이 없습니다.",
                             403, "no_access")
        if payload.get("dest_kind") == "project" and self.proposals is None:
            raise ShareError("지금은 과제로 보낼 수 없습니다.", 503, "dest_unsupported")
        if payload.get("dest_kind") == "project" and self.project_gate is not None:
            self.project_gate(author_email)  # 멈췄으면 rollout.Paused(423). 미리보기는 그대로라 다시 켜면 같은 확인 번호로 보낸다
        if bool(is_private(pid)) != bool(payload["audience"].get("private")):
            raise ShareError("받는 곳의 공개 범위가 바뀌었습니다. 다시 미리 본 뒤 보내 주세요.", 409, "audience_changed")
        parent = payload.get("parent_note_id")
        if parent:
            n = self.idea_note(pid, parent)
            if n is None or n.get("withdrawn_at"):
                raise ShareError("붙이려던 의견이 지워졌거나 철회됐습니다. 다시 미리 보세요.", 409, "target_changed")
        # 한 번만: ready → sending 을 먼저 잡는다(두 번 누름 · 두 창)
        with closing(self._conn()) as conn, conn:
            cur = conn.execute("UPDATE me_handoff_previews SET status='sending' WHERE preview_id=? AND status='ready'", (preview_id,))
            if cur.rowcount != 1:
                raise ShareError("같은 사본을 보내는 중입니다. 잠시 뒤 내 방에서 접수 번호를 확인하세요.", 409, "in_progress")
        copied: list[Path] = []
        try:
            files = json.loads(p["files_json"] or "[]")
            stage = self._stage(p["owner"], preview_id)
            dest = inputs_dir(pid)
            out_files = []
            for f in files:
                raw = (stage / f"{f['n']}.png").read_bytes()
                if hashlib.sha256(raw).hexdigest() != f["sha256"]:
                    raise ShareError("준비한 그림이 바뀌었습니다. 다시 미리 보세요.", 409, "file_changed")
                stored = safe_name(f"share_{f['n']}.png")
                tmp = dest / f".{stored}.part"
                tmp.write_bytes(raw)
                os.replace(tmp, dest / stored)
                copied.append(dest / stored)
                out_files.append({"name": f"표시한 영역 {f['n']}.png", "stored": stored, "kind": "image", "bytes": len(raw),
                                  "shared_copy": True, "width": f["width"], "height": f["height"]})
            result = self._commit(owner, p, payload, out_files, author_email=author_email, author_name=author_name)
        except Exception:
            for c in copied:
                c.unlink(missing_ok=True)
            with closing(self._conn()) as conn, conn:
                conn.execute("UPDATE me_handoff_previews SET status='ready' WHERE preview_id=? AND status='sending'", (preview_id,))
            raise
        shutil.rmtree(self._stage(p["owner"], preview_id), ignore_errors=True)
        if result.get("dest_kind") == "project" and result.get("proposal_id") and hasattr(self.proposals, "_emit"):
            # 5.0 단위 16: 거래가 끝난 뒤 검토 권한자 Slack DM(제안 저장소의 알림 자리)
            self.proposals._emit(result["project_id"], result["proposal_id"], "received", author_name)
        return result

    @retry_locked
    def _commit(self, owner: str, p: dict[str, Any], payload: dict[str, Any], files: list[dict[str, Any]], *,
                author_email: str, author_name: str) -> dict[str, Any]:
        """아이디어방 의견 · 변경 이력 · 팀 사본 · 본인 전달 기록 · 미리보기 상태를 한 거래로 확정한다."""
        from .idea_room import NOTE

        pid, now = payload["project_id"], self._now()
        body_hash = hashlib.sha256(payload["body_md"].encode("utf-8")).hexdigest()[:24]
        with closing(connect(self._db)) as conn, conn:
            conn.execute("BEGIN IMMEDIATE")
            cur = conn.execute(
                "INSERT INTO share_snapshots(project_id, dest_kind, parent_note_id, title, content_json, body_md, files_json, audience_json, "
                "learn_json, team_learning, created_by, created_by_name, body_hash, created_at) VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
                (pid, "idea", payload.get("parent_note_id"), payload["title"],
                 json.dumps({"fields": payload["fields"], "quotes": payload["quotes"]}, ensure_ascii=False), "",
                 json.dumps(files, ensure_ascii=False), json.dumps(payload["audience"], ensure_ascii=False),
                 json.dumps(payload["learn"], ensure_ascii=False), 1 if payload.get("team_learning") else 0, owner, author_name,
                 body_hash, now))
            sid = int(cur.lastrowid)
            label = f"S-{sid}"
            body = render_body(payload["title"], payload["fields"], payload["quotes"], payload["learn"], n_files=len(files),
                               snapshot_label=label)
            if payload.get("dest_kind") == "project":
                return self._commit_project(conn, owner, p, payload, sid, label, body, author_name=author_name, now=now)
            cur = conn.execute(
                # 사람이 고르고 다듬은 사본이라 AI 정리가 없다(digest 빈 값, 상태 done). 초안 · 정리 파일은 본문을 그대로 읽는다
            "INSERT INTO idea_notes(project_id, author_email, author_name, body, files_json, digest, status, created_at, digested_at, "
                "snapshot_id, parent_note_id) VALUES(?,?,?,?,?,?,?,?,?,?,?)",
                (pid, author_email, author_name, body, json.dumps(files, ensure_ascii=False), "", "done", now, now, sid,
                 payload.get("parent_note_id")))
            note_id = int(cur.lastrowid)
            NOTE.write(conn, note_id, None, NOTE.row(conn, note_id))
            conn.execute("UPDATE share_snapshots SET note_id=?, body_md=? WHERE snapshot_id=?", (note_id, body, sid))
            handoff_id = "ho_" + uuid.uuid4().hex[:16]
            conn.execute("INSERT INTO me_handoffs(handoff_id, owner, room_id, turn_id, snapshot_id, project_id, created_at) "
                         "VALUES(?,?,?,?,?,?,?)", (handoff_id, owner, p["room_id"], p["turn_id"], sid, pid, now))
            result = {"ok": True, "handoff_id": handoff_id, "snapshot_id": sid, "snapshot_label": label, "note_id": note_id,
                      "project_id": pid, "project_name": payload.get("project_name") or "", "mode": payload["mode"],
                      "parent_note_id": payload.get("parent_note_id"), "status": "submitted", "created_at": now}
            conn.execute("UPDATE me_handoff_previews SET status='submitted', result_json=? WHERE preview_id=?",
                         (json.dumps(result, ensure_ascii=False), p["preview_id"]))
        return result

    def _commit_project(self, conn: Any, owner: str, p: dict[str, Any], payload: dict[str, Any], sid: int, label: str, body: str, *,
                        author_name: str, now: str) -> dict[str, Any]:
        """단위 08: 같은 거래에서 과제의 「검토할 제안」으로 접수한다. 사본 · 제안 · 전달 기록이 함께 생기거나 함께 없다."""
        f = payload["fields"]
        snap = {"id": label, "title": payload["title"], "current": f.get("problem", ""), "proposed": f.get("proposal") or "\n".join(payload["quotes"]),
                "basis": "\n".join(payload["quotes"]), "success": f.get("effect", ""), "changes": payload.get("changes") or []}
        from .proposals import ProposalError

        try:
            prp = self.proposals.receive_in(conn, payload["project_id"], owner, author_name, snap, payload.get("target") or None)
        except ProposalError as exc:  # 반영 위치가 그 사이 사라졌다 등: 사본도 남기지 않는다(거래 전체 취소)
            raise ShareError(str(exc), exc.status if exc.status in (400, 403, 404, 409) else 409, exc.code or "target_changed") from exc
        conn.execute("UPDATE share_snapshots SET dest_kind='project', proposal_id=?, body_md=? WHERE snapshot_id=?", (prp["id"], body, sid))
        handoff_id = "ho_" + uuid.uuid4().hex[:16]
        conn.execute("INSERT INTO me_handoffs(handoff_id, owner, room_id, turn_id, snapshot_id, project_id, created_at, proposal_id, dest_kind) "
                     "VALUES(?,?,?,?,?,?,?,?,?)", (handoff_id, owner, p["room_id"], p["turn_id"], sid, payload["project_id"], now, prp["id"], "project"))
        result = {"ok": True, "handoff_id": handoff_id, "snapshot_id": sid, "snapshot_label": label, "dest_kind": "project",
                  "proposal_id": prp["id"], "proposal_number": prp["number"], "project_id": payload["project_id"],
                  "project_name": payload.get("project_name") or "", "target": prp["target"].get("label", ""),
                  "status": "received", "created_at": now}
        conn.execute("UPDATE me_handoff_previews SET status='submitted', result_json=? WHERE preview_id=?",
                     (json.dumps(result, ensure_ascii=False), p["preview_id"]))
        return result

    def origin_of(self, owner: str, dest_kind: str, dest_ref: str) -> Optional[dict[str, Any]]:
        """단위 08: 제안 번호(proposals.id)로 그 제안을 보낸 원래 방 · 발화를 찾는다. 소유자 본인 것만."""
        if not owner or not dest_ref:
            return None
        r = self._one("SELECT owner, room_id, turn_id FROM me_handoffs WHERE owner=? AND dest_kind=? AND proposal_id=? ORDER BY created_at LIMIT 1",
                      (owner, dest_kind, dest_ref))
        return {"room_id": r["room_id"], "turn_id": r["turn_id"]} if r and _mine(owner, r["owner"]) else None

    # ------------------------------------------------------------ 되돌아오기 · 철회
    def handoffs(self, owner: str, room_id: str = "", *, can_view: Callable[[str], bool],
                 project_name: Callable[[str], str] = lambda _p: "") -> list[dict[str, Any]]:
        """내 전달 기록. 목적지 권한을 잃었으면 팀 상세(제목 · 과제 이름)를 다시 열지 않는다(5.5)."""
        if not owner:
            return []
        sql = ("SELECT h.*, s.title, s.status AS s_status, s.withdrawn_at, s.note_id, s.parent_note_id FROM me_handoffs h "
               "LEFT JOIN share_snapshots s ON s.snapshot_id=h.snapshot_id WHERE h.owner=?")
        args: tuple[Any, ...] = (owner,)
        if room_id:
            sql += " AND h.room_id=?"
            args += (room_id,)
        out = []
        for r in self._all(sql + " ORDER BY h.created_at DESC", args):
            item = {"handoff_id": r["handoff_id"], "room_id": r["room_id"], "turn_id": r["turn_id"],
                    "snapshot_label": f"S-{r['snapshot_id']}", "created_at": r["created_at"]}
            if r.get("dest_kind") == "project":
                prp = self._proposal(r.get("proposal_id") or "") if can_view(r["project_id"]) else None
                if prp:
                    item.update(project_id=r["project_id"], project_name=project_name(r["project_id"]), title=r["title"], dest_kind="project",
                                proposal_id=prp["id"], proposal_number=f"PRP-{prp['seq']}", status=prp["status"],
                                status_label=f"PRP-{prp['seq']} {PROPOSAL_LABEL.get(prp['status'], prp['status'])}", visible=True)
                else:
                    item.update(visible=False, status="hidden", status_label="팀 자료를 볼 권한이 없습니다", dest_kind="project")
                out.append(item)
                continue
            if can_view(r["project_id"]) and r.get("note_id") is not None:
                withdrawn = bool(r.get("withdrawn_at"))
                item.update(project_id=r["project_id"], project_name=project_name(r["project_id"]), title=r["title"],
                            note_id=r["note_id"], parent_note_id=r.get("parent_note_id"),
                            status="withdrawn" if withdrawn else "submitted",
                            status_label="철회함" if withdrawn else ("기존 의견에 붙임" if r.get("parent_note_id") else "아이디어방 접수"),
                            visible=True)
            else:
                item.update(visible=False, status="hidden", status_label="팀 자료를 볼 권한이 없습니다")
            out.append(item)
        return out

    @retry_locked
    def withdraw(self, owner: str, handoff_id: str, *, can_view: Callable[[str], bool]) -> dict[str, Any]:
        h = self._one("SELECT * FROM me_handoffs WHERE handoff_id=?", (handoff_id,)) if owner and handoff_id else None
        if h is None or not _mine(owner, h["owner"]) or not can_view(h["project_id"]):
            raise ShareError(NOT_FOUND, 404, "not_found")
        s = self._one("SELECT * FROM share_snapshots WHERE snapshot_id=?", (h["snapshot_id"],))
        if s is None:
            raise ShareError(NOT_FOUND, 404, "not_found")
        if s["withdrawn_at"]:
            return {"ok": True, "repeated": True, "snapshot_label": f"S-{s['snapshot_id']}"}
        if (h.get("dest_kind") or "idea") == "project":
            return self._withdraw_project(owner, h, s)
        from .idea_room import NOTE

        now = self._now()
        with closing(connect(self._db)) as conn, conn:
            conn.execute("UPDATE share_snapshots SET status='withdrawn', withdrawn_at=? WHERE snapshot_id=?", (now, s["snapshot_id"]))
            if s["note_id"] is not None:
                conn.execute("UPDATE idea_notes SET withdrawn_at=? WHERE id=?", (now, s["note_id"]))
                NOTE.note(conn, s["note_id"], "철회", summary=f"제안자가 공유 사본 S-{s['snapshot_id']} 을 철회했습니다.")
        return {"ok": True, "snapshot_label": f"S-{s['snapshot_id']}", "project_id": s["project_id"], "withdrawn_at": now}

    def _proposal(self, proposal_id: str) -> Optional[dict[str, Any]]:
        if not proposal_id:
            return None
        try:
            return self._one("SELECT id, seq, status, decision_no, project_id FROM proposals WHERE id=?", (proposal_id,))
        except Exception:  # noqa: BLE001 — 제안 표가 아직 없으면 없는 것
            return None

    def _withdraw_project(self, owner: str, h: dict[str, Any], s: dict[str, Any]) -> dict[str, Any]:
        """과제로 보낸 사본의 철회 = 제안 철회(단위 08 의 상태 전환 규칙). 채택 뒤에는 철회하지 않는다."""
        prp = self._proposal(h.get("proposal_id") or "")
        if prp is None or self.proposals is None:
            raise ShareError(NOT_FOUND, 404, "not_found")
        if prp["status"] not in ("received", "reviewing", "needs_info", "held"):
            raise ShareError("이미 채택 · 반영되었거나 끝난 제안은 철회할 수 없습니다. 과제 담당자와 이야기해 주세요.", 409, "not_withdrawable")
        from .proposals import ProposalError

        try:
            self.proposals.act(prp["project_id"], prp["id"], "withdraw", actor=owner, actor_name="제안자", can=lambda _n: False,
                               decision_no=prp["decision_no"])
        except ProposalError as exc:
            raise ShareError(str(exc), exc.status, exc.code) from exc
        now = self._now()
        with closing(connect(self._db)) as conn, conn:
            conn.execute("UPDATE share_snapshots SET status='withdrawn', withdrawn_at=? WHERE snapshot_id=?", (now, s["snapshot_id"]))
        return {"ok": True, "snapshot_label": f"S-{s['snapshot_id']}", "project_id": s["project_id"], "withdrawn_at": now,
                "proposal_number": f"PRP-{prp['seq']}"}

    def count_for_room(self, owner: str, room_id: str) -> int:
        r = self._one("SELECT COUNT(*) AS n FROM me_handoffs WHERE owner=? AND room_id=?", (owner, room_id))
        return int(r["n"]) if r else 0

    def purge_room(self, owner: str, room_id: str = "") -> int:
        """방 영구 삭제 · 계정 정리: 본인 전달 기록과 준비 중 미리보기만 지운다. 팀 사본은 팀 업무 자료라 남는다(5.5)."""
        where, args = ("owner=? AND room_id=?", (owner, room_id)) if room_id else ("owner=?", (owner,))
        previews = self._all(f"SELECT preview_id FROM me_handoff_previews WHERE {where}", args)
        with closing(self._conn()) as conn, conn:
            n = conn.execute(f"DELETE FROM me_handoffs WHERE {where}", args).rowcount
            conn.execute(f"DELETE FROM me_handoff_previews WHERE {where}", args)
        for p in previews:
            shutil.rmtree(self._stage(owner, p["preview_id"]), ignore_errors=True)
        return int(n or 0)

    # ------------------------------------------------------------ 팀 쪽 읽기
    def snapshot(self, project_id: str, snapshot_id: int) -> Optional[dict[str, Any]]:
        s = self._one("SELECT * FROM share_snapshots WHERE project_id=? AND snapshot_id=?", (project_id, int(snapshot_id)))
        if s is None:
            return None
        content = json.loads(s["content_json"] or "{}")
        return {"snapshot_id": s["snapshot_id"], "snapshot_label": f"S-{s['snapshot_id']}", "project_id": s["project_id"],
                "dest_kind": s["dest_kind"], "note_id": s["note_id"], "parent_note_id": s["parent_note_id"], "title": s["title"],
                "fields": content.get("fields") or {}, "quotes": content.get("quotes") or [], "body_md": s["body_md"],
                "files": json.loads(s["files_json"] or "[]"), "audience": json.loads(s["audience_json"] or "{}"),
                "learn": json.loads(s["learn_json"] or "{}"), "team_learning": bool(s["team_learning"]),
                "author": s["created_by_name"], "source_label": SOURCE_LABEL, "status": s["status"],
                "withdrawn_at": s["withdrawn_at"], "created_at": s["created_at"]}
