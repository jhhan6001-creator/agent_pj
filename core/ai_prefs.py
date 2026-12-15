"""Platform 1.9.0 · 내 AI 구독 연결: 계정 표시와 모델 · 노력 정도 개인 설정.

- connect_accounts : 내 PC(Connect)가 공식 CLI 의 상태 명령(`claude auth status --json`, `codex login status`)으로
  읽어 보낸 로그인 여부 · 계정 이메일 · 요금제. 본인 화면에만 보여 준다(관리자 화면 · 다른 팀원에게 노출하지 않음).
  토큰 · 인증 파일은 PC 밖으로 나오지 않는다.
- ai_model_prefs   : 공급자별 모델과 노력 정도. 서버 GPT 로그인 실행과 PC 실행(Connect) 모두에 적용한다.
"""
from __future__ import annotations

from contextlib import closing
import re
import time
from typing import Any

from .db_utils import connect

# 모델은 공식 CLI 가 받는 별칭만 고른다(빈 값 = 계정 기본값). 새 모델이 나오면 여기만 고친다.
MODEL_OPTIONS: dict[str, list[dict[str, str]]] = {
    "codex": [{"id": "", "label": "기본 (ChatGPT 계정 기본 모델)"}, {"id": "gpt-5.5", "label": "GPT-5.5"}],
    "claude": [{"id": "", "label": "기본 (Claude Code 기본 모델)"}, {"id": "opus", "label": "Opus (가장 강력)"},
               {"id": "sonnet", "label": "Sonnet (균형)"}, {"id": "haiku", "label": "Haiku (빠름)"}],
}
EFFORT_OPTIONS: dict[str, list[dict[str, str]]] = {
    "codex": [{"id": "", "label": "기본"}, {"id": "low", "label": "낮음 (빠름)"}, {"id": "medium", "label": "보통"},
              {"id": "high", "label": "높음 (꼼꼼함)"}],
    "claude": [{"id": "", "label": "기본"}, {"id": "low", "label": "낮음 (빠름)"}, {"id": "medium", "label": "보통"},
               {"id": "high", "label": "높음"}, {"id": "xhigh", "label": "매우 높음"}, {"id": "max", "label": "최대 (느림)"}],
}
PROVIDERS = ("codex", "claude")
_SAFE = re.compile(r"^[a-z0-9][a-z0-9.\-]{0,40}$")
_EMAIL = re.compile(r"^[^@\s]{1,64}@[^@\s]{1,190}$")


def valid_choice(provider: str, model: str, effort: str) -> tuple[str, str]:
    if provider not in PROVIDERS:
        raise ValueError("GPT 또는 Claude 만 설정할 수 있습니다.")
    models = {o["id"] for o in MODEL_OPTIONS[provider]}
    efforts = {o["id"] for o in EFFORT_OPTIONS[provider]}
    if model not in models or effort not in efforts:
        raise ValueError("목록에 있는 모델과 노력 정도를 고르세요.")
    return model, effort


class AiPrefs:
    def __init__(self, db):
        self.db = db
        with closing(connect(db)) as conn, conn:
            conn.executescript("""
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

    # ---------------------------------------------------------------- 모델 · 노력 정도
    def model(self, email: str, provider: str) -> tuple[str, str]:
        with closing(connect(self.db)) as conn:
            r = conn.execute("SELECT model, effort FROM ai_model_prefs WHERE email=? AND provider=?",
                             ((email or "").lower(), provider)).fetchone()
        if not r:
            return "", ""
        try:
            return valid_choice(provider, r["model"], r["effort"])
        except ValueError:  # 목록에서 빠진 옛 값은 기본값으로
            return "", ""

    def models(self, email: str) -> dict[str, dict[str, str]]:
        return {p: dict(zip(("model", "effort"), self.model(email, p))) for p in PROVIDERS}

    def set_model(self, email: str, provider: str, model: str, effort: str) -> dict[str, str]:
        model, effort = valid_choice(provider, model or "", effort or "")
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
                method = method if _SAFE.match(method or "x") else ""
                ver = str(it.get("version") or "")[:40]
                ver = ver if re.match(r"^[\w .\-()]*$", ver) else ""
                conn.execute("INSERT OR REPLACE INTO connect_accounts VALUES (?,?,?,?,?,?,?,?,?,?,?)",
                             (email.lower(), provider, int(bool(it.get("installed"))), int(bool(it.get("logged_in"))),
                              account, plan, method, ver, device, hostname, now))
                conn.execute("INSERT OR REPLACE INTO connect_device_accounts VALUES (?,?,?,?,?,?,?)",
                             (email.lower(), device, provider, int(bool(it.get("logged_in"))), account, plan, now))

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
            rows = conn.execute("SELECT device, provider, logged_in, account, plan, checked_at FROM connect_device_accounts "
                                "WHERE email=?", ((email or "").lower(),)).fetchall()
        out: dict[str, dict[str, dict[str, Any]]] = {}
        for r in rows:
            out.setdefault(r["device"], {})[r["provider"]] = {
                "logged_in": bool(r["logged_in"]), "account": r["account"], "plan": r["plan"], "checked_at": r["checked_at"]}
        return out


def options() -> dict[str, Any]:
    return {"models": MODEL_OPTIONS, "efforts": EFFORT_OPTIONS}
