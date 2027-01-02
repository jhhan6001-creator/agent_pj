"""Platform 1.7.0: 개인별 화면 설정 (현황 홈 라이브 오피스 캐릭터 꾸미기).

- 사용자 이메일별로 서버 SQLite(user_ui_prefs)에 저장해 PC·모바일에서 같은 모습으로 보인다. 다른 팀원 화면에는 영향 없음.
- 저장 전에 허용 값만 남긴다(프리셋·색·소품·별명·64×64 PNG 아바타). 알 수 없는 키는 버린다.
- 아바타는 브라우저에서 64×64 PNG 로 줄여 data URL 로 보낸다. 서버는 PNG 서명과 크기만 확인한다(SVG·스크립트 차단).
- 4.58.0(ADR 060)부터 화면은 색과 별명만 쓴다. 테마·소품·그림은 예전에 저장한 값을 잃지 않도록 받고 돌려주기만 한다.
- 4.80.0(ADR 080): panel_office_open = 오른쪽 「내 작업」 아래 축소 오피스를 펼쳐 둘지. 처음은 접힘(5.0 설계안 18.1).
"""
from __future__ import annotations

import base64
import json
from io import BytesIO
import re
import sqlite3
from contextlib import closing
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Callable

from fastapi import HTTPException, Request
from PIL import Image

PRESETS = ("minimal", "pixel", "mascot", "geometric")
AGENTS = ("router", "planner", "strategist", "researcher", "hw_eng", "fw_eng", "me_eng", "reviewer", "ppt_builder",
          "pmo_wbs")
ACCESSORIES = ("", "glasses", "headset", "helmet", "laptop", "coffee", "badge")
COLOR = re.compile(r"^#[0-9A-Fa-f]{6}$")
NICK_MAX = 12
AVATAR_MAX_BYTES = 24 * 1024  # 64×64 PNG 는 보통 2~12KB
PNG_SIG = b"\x89PNG\r\n\x1a\n"

DEFAULTS: dict[str, Any] = {"preset": "minimal", "office_collapsed": False, "office_lights_off": False,
                            "panel_office_open": False, "agents": {}}


def _connect(db: Path) -> sqlite3.Connection:
    conn = sqlite3.connect(str(db), timeout=10)
    conn.row_factory = sqlite3.Row
    return conn


def _avatar(value: Any) -> str:
    if not value:
        return ""
    if not isinstance(value, str) or not value.startswith("data:image/png;base64,"):
        raise HTTPException(400, "아바타는 64×64 PNG 로 변환해 올려 주세요.")
    try:
        raw = base64.b64decode(value.split(",", 1)[1], validate=True)
    except (ValueError, IndexError):
        raise HTTPException(400, "아바타 이미지를 읽을 수 없습니다.") from None
    if len(raw) > AVATAR_MAX_BYTES or not raw.startswith(PNG_SIG):
        raise HTTPException(400, "아바타는 64×64 PNG 24KB 이하만 저장할 수 있습니다.")
    # IHDR 의 가로·세로 (PNG 서명 8바이트 + 길이 4 + 'IHDR' 4 뒤)
    if len(raw) < 24 or raw[12:16] != b"IHDR":
        raise HTTPException(400, "아바타 이미지 형식이 올바르지 않습니다.")
    width, height = int.from_bytes(raw[16:20], "big"), int.from_bytes(raw[20:24], "big")
    if width > 64 or height > 64:
        raise HTTPException(400, "아바타는 64×64 이하로 줄여 올려 주세요.")
    return value


def _body_image(value: Any, *, encode: bool) -> str:
    prefix = "data:image/webp;base64,"
    if not isinstance(value, str) or not value.startswith(prefix) or len(value) > 22000:
        raise HTTPException(400, "전신 이미지는 16KB 이하 WebP로 변환해 주세요.")
    try:
        raw = base64.b64decode(value[len(prefix):], validate=True)
        if len(raw) > 16 * 1024:
            raise ValueError("size")
        with Image.open(BytesIO(raw), formats=("WEBP",)) as image:
            if image.size != (128, 160) or getattr(image, "is_animated", False):
                raise ValueError("dimensions")
            image.load()
            if not encode:
                return value
            output = BytesIO()
            image.convert("RGBA").save(output, format="WEBP", quality=76)
        if output.tell() > 16 * 1024:
            raise ValueError("size")
        return prefix + base64.b64encode(output.getvalue()).decode("ascii")
    except (OSError, ValueError, Image.DecompressionBombError):
        raise HTTPException(400, "전신 이미지를 읽을 수 없습니다. 다른 이미지를 선택해 주세요.") from None


def clean_prefs(body: Any, *, previous_images: dict[str, str] | None = None) -> dict[str, Any]:
    """요청 본문 → 저장할 설정. 허용 값만 남기고 형식이 틀린 값은 400."""
    if not isinstance(body, dict):
        raise HTTPException(400, "설정 형식이 올바르지 않습니다.")
    preset = body.get("preset", DEFAULTS["preset"])
    if preset not in PRESETS:
        raise HTTPException(400, "알 수 없는 캐릭터 테마입니다.")
    agents_in = body.get("agents") or {}
    if not isinstance(agents_in, dict):
        raise HTTPException(400, "에이전트별 설정 형식이 올바르지 않습니다.")
    agents: dict[str, dict[str, Any]] = {}
    for key, cfg in agents_in.items():
        if key not in AGENTS or not isinstance(cfg, dict):
            continue
        out: dict[str, Any] = {}
        color = cfg.get("color") or ""
        if color:
            if not isinstance(color, str) or not COLOR.match(color):
                raise HTTPException(400, "색은 #RRGGBB 형식으로 지정하세요.")
            out["color"] = color.upper()
        acc = cfg.get("accessory") or ""
        if acc not in ACCESSORIES:
            raise HTTPException(400, "알 수 없는 소품입니다.")
        if acc:
            out["accessory"] = acc
        nick = cfg.get("nickname") or ""
        if not isinstance(nick, str):
            raise HTTPException(400, "별명은 글자로 입력하세요.")
        nick = re.sub(r"[\x00-\x1f<>]", "", nick).strip()[:NICK_MAX]
        if nick:
            out["nickname"] = nick
        avatar = _avatar(cfg.get("avatar"))
        if avatar:
            out["avatar"] = avatar
        if cfg.get("bodyImage"):
            value = cfg["bodyImage"]
            changed = previous_images is not None and previous_images.get(key) != value
            out["bodyImage"] = _body_image(value, encode=changed)
        if isinstance(cfg.get("classic"), bool):
            out["classic"] = cfg["classic"]
        if out:
            agents[key] = out
    return {"preset": preset, "office_collapsed": bool(body.get("office_collapsed", False)),
            "office_lights_off": body.get("office_lights_off") is True,
            "panel_office_open": body.get("panel_office_open") is True, "agents": agents}


class UiPrefsStore:
    def __init__(self, db: Path):
        self.db = Path(db)
        with closing(_connect(self.db)) as conn, conn:
            conn.execute("CREATE TABLE IF NOT EXISTS user_ui_prefs(email TEXT PRIMARY KEY, prefs_json TEXT NOT NULL, "
                         "updated_at TEXT NOT NULL)")

    def get(self, email: str) -> dict[str, Any]:
        with closing(_connect(self.db)) as conn:
            row = conn.execute("SELECT prefs_json, updated_at FROM user_ui_prefs WHERE email=?",
                               (email.lower(),)).fetchone()
        if not row:
            return {**DEFAULTS, "agents": {}, "updated_at": ""}
        try:
            data = clean_prefs(json.loads(row["prefs_json"]))
        except (HTTPException, ValueError):  # 예전 형식이 깨졌으면 기본값으로 연다
            data = {**DEFAULTS, "agents": {}}
        return {**data, "updated_at": row["updated_at"]}

    def put(self, email: str, body: Any) -> dict[str, Any]:
        previous_images = {
            agent: look["bodyImage"] for agent, look in self.get(email)["agents"].items() if "bodyImage" in look
        }
        data = clean_prefs(body, previous_images=previous_images)
        now = datetime.now(timezone.utc).isoformat(timespec="seconds")
        with closing(_connect(self.db)) as conn, conn:
            conn.execute("INSERT INTO user_ui_prefs(email, prefs_json, updated_at) VALUES (?,?,?) "
                         "ON CONFLICT(email) DO UPDATE SET prefs_json=excluded.prefs_json, updated_at=excluded.updated_at",
                         (email.lower(), json.dumps(data, ensure_ascii=False), now))
        return {**data, "updated_at": now}


def install_ui_prefs_routes(app: Any, db: Path, owner: Callable[[Request], str]) -> UiPrefsStore:
    """GET/PUT /api/me/ui-prefs. owner(request) 는 로그인 이메일을 돌려주거나 403 을 올린다."""
    store = UiPrefsStore(db)

    @app.get("/api/me/ui-prefs")
    def get_prefs(request: Request) -> dict[str, Any]:
        return {**store.get(owner(request)), "presets": list(PRESETS), "accessories": [a for a in ACCESSORIES if a]}

    @app.put("/api/me/ui-prefs")
    async def put_prefs(request: Request) -> dict[str, Any]:
        email = owner(request)
        raw = await request.body()
        if len(raw) > 560 * 1024:
            raise HTTPException(413, "설정이 너무 큽니다. 아바타 수를 줄여 주세요.")
        try:
            body = json.loads(raw or b"{}")
        except ValueError:
            raise HTTPException(400, "설정 형식이 올바르지 않습니다.") from None
        return store.put(email, body)

    return store
