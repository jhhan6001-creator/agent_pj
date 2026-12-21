"""Platform 1.9.0 · 내 AI 구독 연결: 계정 표시와 모델 · 노력 정도 개인 설정.

- connect_accounts : 내 PC(Connect)가 공식 CLI 의 상태 명령(`claude auth status --json`, `codex login status`)으로
  읽어 보낸 로그인 여부 · 계정 이메일 · 요금제. 본인 화면에만 보여 준다(관리자 화면 · 다른 팀원에게 노출하지 않음).
  토큰 · 인증 파일은 PC 밖으로 나오지 않는다.
- ai_model_prefs   : 공급자별 모델과 노력 정도. 서버 GPT 로그인 실행과 PC 실행(Connect) 모두에 적용한다.
"""
from __future__ import annotations

from contextlib import closing
import json
import re
import time
from typing import Any

from .db_utils import connect

# 모델은 공식 CLI 가 받는 별칭만 고른다(빈 값 = 계정 기본값). 새 모델이 나오면 여기만 고친다.
MODEL_OPTIONS: dict[str, list[dict[str, str]]] = {
    "agy": [{"id": "", "label": "계정 기본"}],
    "codex": [{"id": "", "label": "기본 (ChatGPT 계정 기본 모델)"}, {"id": "gpt-5.5", "label": "GPT-5.5"}],
    "claude": [{"id": "", "label": "기본 (Claude Code 기본 모델)"}, {"id": "opus", "label": "Opus (가장 강력)"},
               {"id": "sonnet", "label": "Sonnet (균형)"}, {"id": "haiku", "label": "Haiku (빠름)"}],
}
EFFORT_OPTIONS: dict[str, list[dict[str, str]]] = {
    "agy": [{"id": "", "label": "계정 기본"}],
    "codex": [{"id": "", "label": "기본"}, {"id": "low", "label": "낮음 (빠름)"}, {"id": "medium", "label": "보통"},
              {"id": "high", "label": "높음 (꼼꼼함)"}],
    "claude": [{"id": "", "label": "기본"}, {"id": "low", "label": "낮음 (빠름)"}, {"id": "medium", "label": "보통"},
               {"id": "high", "label": "높음"}, {"id": "xhigh", "label": "매우 높음"}, {"id": "max", "label": "최대 (느림)"}],
}
# Platform 1.17.1: Codex(`codex app-server` model/list)가 알려 주는 노력 정도 중 이 화면이 아는 값. 순서 = 표시 순서.
CODEX_EFFORT_LABELS: dict[str, str] = {
    "none": "없음 (가장 빠름)", "minimal": "최소", "low": "낮음 (빠름)", "medium": "보통", "high": "높음 (꼼꼼함)",
    "xhigh": "매우 높음", "max": "최대 (느림)",
}
MAX_CATALOG = 30
PROVIDERS = ("codex", "claude", "agy")
_SAFE = re.compile(r"^[a-z0-9][a-z0-9.\-]{0,40}$")
_EMAIL = re.compile(r"^[^@\s]{1,64}@[^@\s]{1,190}$")


def clean_catalog(models: Any, provider: str = "codex") -> list[dict[str, Any]]:
    """PC 가 보낸 모델 목록을 안전한 값만 남겨 정리한다. 이상한 항목은 버린다."""
    out: list[dict[str, Any]] = []
    seen: set[str] = set()
    for m in models if isinstance(models, list) else []:
        if not isinstance(m, dict):
            continue
        mid = str(m.get("id") or "")
        if not re.fullmatch(r"[a-z0-9][a-z0-9.\-]{0,63}", mid) or mid in seen:
            continue
        if provider == "agy" and not mid.startswith("gemini-"):
            continue
        label = re.sub(r"[\x00-\x1f<>]", "", str(m.get("label") or ""))[:60].strip() or mid
        known_efforts = (
            CODEX_EFFORT_LABELS if provider == "codex" else
            {o["id"]: o["label"] for o in EFFORT_OPTIONS[provider] if o["id"]}
        )
        efforts = [e for e in known_efforts if e in {str(x) for x in (m.get("efforts") or [])}]
        default_effort = str(m.get("default_effort") or "")
        out.append({"id": mid, "label": label, "efforts": efforts,
                    "default_effort": default_effort if default_effort in efforts else "",
                    "is_default": bool(m.get("is_default"))})
        seen.add(mid)
        if len(out) >= MAX_CATALOG:
            break
    return out


def options_for(provider: str, catalog: list[dict[str, Any]] | None = None) -> tuple[list[dict[str, Any]], list[dict[str, str]]]:
    """화면에 보여 줄 모델 · 노력 정도 목록. Codex 는 내 PC 가 보낸 목록이 있으면 그것을, 없으면 고정 목록을 쓴다."""
    if provider == "agy" and catalog:
        return MODEL_OPTIONS["agy"] + [m for m in catalog if m["id"].startswith("gemini-")], EFFORT_OPTIONS["agy"]
    if not catalog:
        return MODEL_OPTIONS[provider], EFFORT_OPTIONS[provider]
    models: list[dict[str, Any]] = [{**MODEL_OPTIONS[provider][0]}]
    used: set[str] = set()
    for m in catalog:
        label = m["label"] if m["label"] == m["id"] else f'{m["label"]} ({m["id"]})'
        models.append({"id": m["id"], "label": label + (" · 기본" if m.get("is_default") else ""), "efforts": m["efforts"]})
        used.update(m["efforts"])
    labels = CODEX_EFFORT_LABELS if provider == "codex" else {
        o["id"]: o["label"] for o in EFFORT_OPTIONS[provider] if o["id"]
    }
    efforts = [{"id": "", "label": "기본"}] + [{"id": e, "label": l} for e, l in labels.items() if e in used]
    return models, efforts


def valid_choice(provider: str, model: str, effort: str, catalog: list[dict[str, Any]] | None = None) -> tuple[str, str]:
    if provider not in PROVIDERS:
        raise ValueError("지원하지 않는 공급자입니다.")
    model_opts, effort_opts = options_for(provider, catalog)
    chosen = next((o for o in model_opts if o["id"] == model), None)
    efforts = {o["id"] for o in effort_opts}
    if chosen is None or effort not in efforts:
        raise ValueError("목록에 있는 모델과 노력 정도를 고르세요.")
    if effort and "efforts" in chosen and effort not in chosen["efforts"]:
        raise ValueError("이 모델이 지원하지 않는 노력 정도입니다. 다른 값을 고르세요.")
    return model, effort


class AiPrefs:
    def __init__(self, db):
        self.db = db
        with closing(connect(db)) as conn, conn:
            conn.executescript("""
                CREATE TABLE IF NOT EXISTS ai_priority(email TEXT PRIMARY KEY, first_provider TEXT NOT NULL);
                CREATE TRIGGER IF NOT EXISTS ai_priority_cleanup AFTER DELETE ON users BEGIN
                    DELETE FROM ai_priority WHERE email=lower(OLD.email);
                END;
                CREATE TABLE IF NOT EXISTS ai_model_prefs(
                    email TEXT NOT NULL, provider TEXT NOT NULL, model TEXT NOT NULL DEFAULT '',
                    effort TEXT NOT NULL DEFAULT '', updated_at INTEGER NOT NULL, PRIMARY KEY(email, provider));
                CREATE TABLE IF NOT EXISTS connect_accounts(
                    email TEXT NOT NULL, provider TEXT NOT NULL, installed INTEGER NOT NULL DEFAULT 0,
                    logged_in INTEGER NOT NULL DEFAULT 0, account TEXT NOT NULL DEFAULT '', plan TEXT NOT NULL DEFAULT '',
                    method TEXT NOT NULL DEFAULT '', cli_version TEXT NOT NULL DEFAULT '', device TEXT NOT NULL DEFAULT '',
                    hostname TEXT NOT NULL DEFAULT '', checked_at INTEGER NOT NULL, PRIMARY KEY(email, provider));
                -- Platform 1.17.0 멀티 디바이스: 기기마다 로그인된 구독. connect_accounts 는 공급자별 최근 기기 하나만
                -- 남기므로(이전 화면 호환) 기기 목록 · 자동 배정은 이 표를 읽는다.
                CREATE TABLE IF NOT EXISTS connect_device_accounts(
                    email TEXT NOT NULL, device TEXT NOT NULL, provider TEXT NOT NULL,
                    logged_in INTEGER NOT NULL DEFAULT 0, account TEXT NOT NULL DEFAULT '', plan TEXT NOT NULL DEFAULT '',
                    checked_at INTEGER NOT NULL, PRIMARY KEY(email, device, provider));
                CREATE TRIGGER IF NOT EXISTS ai_prefs_on_user_delete AFTER DELETE ON users BEGIN
                    DELETE FROM ai_model_prefs WHERE email=lower(OLD.email);
                    DELETE FROM connect_accounts WHERE email=lower(OLD.email);
                END;
                CREATE TRIGGER IF NOT EXISTS device_accounts_on_user_delete AFTER DELETE ON users BEGIN
                    DELETE FROM connect_device_accounts WHERE email=lower(OLD.email);
                END;
            """)
            # Platform 1.17.1: 기기가 보낸 Codex 모델 목록(JSON). 빈 값 = 목록 없음(0.10.3 이하 Connect) → 고정 목록.
            cols = {r[1] for r in conn.execute("PRAGMA table_info(connect_device_accounts)")}
            if "models" not in cols:
                conn.execute("ALTER TABLE connect_device_accounts ADD COLUMN models TEXT NOT NULL DEFAULT ''")

            if "usage_json" not in cols:
                conn.execute("ALTER TABLE connect_device_accounts ADD COLUMN usage_json TEXT NOT NULL DEFAULT '[]'")
            if "installed" not in cols:
                conn.execute("ALTER TABLE connect_device_accounts ADD COLUMN installed INTEGER")
            if "order_json" not in {r[1] for r in conn.execute("PRAGMA table_info(ai_priority)")}:
                conn.execute("ALTER TABLE ai_priority ADD COLUMN order_json TEXT NOT NULL DEFAULT ''")

    def priority(self, email):
        with closing(connect(self.db)) as conn:
            row = conn.execute("SELECT first_provider,order_json FROM ai_priority WHERE email=?", (email.lower(),)).fetchone()
        if not row:
            return list(PROVIDERS)
        try:
            order = json.loads(row[1])
            if isinstance(order, list) and sorted(order) == sorted(PROVIDERS):
                return order
        except (ValueError, TypeError):
            pass
        return sorted(PROVIDERS, key=lambda p: p != row[0])

    def set_priority(self, email, first, order=None):
        if first not in PROVIDERS:
            raise ValueError("지원하지 않는 구독입니다.")
        order = order if order is not None else sorted(self.priority(email), key=lambda p: p != first)
        if sorted(order) != sorted(PROVIDERS) or order[0] != first:
            raise ValueError("구독 순서를 확인하세요.")
        with closing(connect(self.db)) as conn, conn:
            conn.execute("INSERT OR REPLACE INTO ai_priority(email,first_provider,order_json) VALUES (?,?,?)",
                         (email.lower(), first, json.dumps(order)))
        return order

    def model(self, email: str, provider: str, device: str = "") -> tuple[str, str]:
        with closing(connect(self.db)) as conn:
            r = conn.execute("SELECT model, effort FROM ai_model_prefs WHERE email=? AND provider=?",
                             ((email or "").lower(), provider)).fetchone()
        if not r:
            return "", ""
        try:
            return valid_choice(provider, r["model"], r["effort"], self.catalog(email, provider, device))
        except ValueError:  # 목록에서 빠진 옛 값은 기본값으로
            return "", ""

    def models(self, email: str) -> dict[str, dict[str, str]]:
        return {p: dict(zip(("model", "effort"), self.model(email, p))) for p in PROVIDERS}

    def catalog(self, email: str, provider: str, device: str = "") -> list[dict[str, Any]] | None:
        """내 기기 중 로그인된 채 가장 최근에 모델 목록을 보낸 기기의 목록. 없으면 None(고정 목록 사용)."""
        with closing(connect(self.db)) as conn:
            r = conn.execute("SELECT models FROM connect_device_accounts WHERE email=? AND provider=? AND logged_in=1 "
                             "AND models!='' AND (?='' OR device=?) ORDER BY checked_at DESC, rowid DESC LIMIT 1",
                             ((email or "").lower(), provider, device, device)).fetchone()
        if not r:
            return None
        try:
            return clean_catalog(json.loads(r["models"]), provider) or None
        except ValueError:
            return None

    def options(self, email: str) -> dict[str, Any]:
        out: dict[str, Any] = {"models": {}, "efforts": {}, "source": {}}
        for p in PROVIDERS:
            cat = self.catalog(email, p)
            out["models"][p], out["efforts"][p] = options_for(p, cat)
            out["source"][p] = "pc" if cat else "builtin"
        return out

    def set_model(self, email: str, provider: str, model: str, effort: str) -> dict[str, str]:
        model, effort = valid_choice(provider, model or "", effort or "", self.catalog(email, provider))
        with closing(connect(self.db)) as conn, conn:
            conn.execute("INSERT OR REPLACE INTO ai_model_prefs VALUES (?,?,?,?,?)",
                         (email.lower(), provider, model, effort, int(time.time())))
        return {"model": model, "effort": effort}

    # ---------------------------------------------------------------- 내 PC 계정 상태
    def save_accounts(self, email: str, device: str, hostname: str, items: list[dict[str, Any]]) -> None:
        now = int(time.time())
        with closing(connect(self.db)) as conn, conn:
            for it in items:
                provider = it.get("provider")
                if provider not in PROVIDERS:
                    continue
                account = str(it.get("account") or "")[:254]
                if account and not _EMAIL.match(account):
                    account = ""
                plan = str(it.get("plan") or "").lower().replace("_", "-")[:32]  # Codex planType 예: self_serve_business_prolite
                plan = plan if _SAFE.match(plan or "x") else ""
                method = str(it.get("method") or "").lower()[:32]
                method = method if method == "update_required" or _SAFE.match(method or "x") else ""
                ver = str(it.get("version") or "")[:40]
                ver = ver if re.match(r"^[\w .\-()]*$", ver) else ""
                conn.execute("INSERT OR REPLACE INTO connect_accounts VALUES (?,?,?,?,?,?,?,?,?,?,?)",
                             (email.lower(), provider, int(bool(it.get("installed"))), int(bool(it.get("logged_in"))),
                              account, plan, method, ver, device, hostname, now))
                catalog = clean_catalog(it.get("models"), provider) if it.get("logged_in") else []
                conn.execute("INSERT OR REPLACE INTO connect_device_accounts(email, device, provider, logged_in, account, "
                             "plan, checked_at, models, usage_json, installed) VALUES (?,?,?,?,?,?,?,?,?,?)",
                             (email.lower(), device, provider, int(bool(it.get("logged_in"))), account, plan, now,
                              json.dumps(catalog, ensure_ascii=False) if catalog else "",
                              json.dumps(it.get("usage") or []) if it.get("logged_in") else "[]", bool(it.get("installed"))))

    def accounts(self, email: str) -> dict[str, dict[str, Any]]:
        with closing(connect(self.db)) as conn:
            rows = conn.execute("SELECT provider, installed, logged_in, account, plan, method, cli_version, device, "
                                "hostname, checked_at FROM connect_accounts WHERE email=?", ((email or "").lower(),)).fetchall()
        return {r["provider"]: {**dict(r), "installed": bool(r["installed"]), "logged_in": bool(r["logged_in"])}
                for r in rows}

    def logged_in_on(self, email: str, device: str, provider: str) -> bool:
        with closing(connect(self.db)) as conn:
            r = conn.execute("SELECT logged_in FROM connect_device_accounts WHERE email=? AND device=? AND provider=?",
                             ((email or "").lower(), device, provider)).fetchone()
        if r is not None:
            return bool(r["logged_in"])
        a = self.accounts(email).get(provider)  # 1.17.0 이전 보고만 있는 기기
        return bool(a and a["logged_in"] and a["device"] == device)

    def device_accounts(self, email: str) -> dict[str, dict[str, dict[str, Any]]]:
        """기기 id → 공급자 → 로그인 여부 · 계정 · 요금제 (본인 화면용)."""
        with closing(connect(self.db)) as conn:
            rows = conn.execute("SELECT device, provider, logged_in, account, plan, checked_at, usage_json, installed FROM connect_device_accounts "
                                "WHERE email=?", ((email or "").lower(),)).fetchall()
        out: dict[str, dict[str, dict[str, Any]]] = {}
        for r in rows:
            out.setdefault(r["device"], {})[r["provider"]] = {
                "usage": json.loads(r["usage_json"]), "installed": None if r["installed"] is None else bool(r["installed"]),
                "logged_in": bool(r["logged_in"]), "account": r["account"], "plan": r["plan"], "checked_at": r["checked_at"]}
        return out


def options() -> dict[str, Any]:
    return {"models": MODEL_OPTIONS, "efforts": EFFORT_OPTIONS}
