"""v0.8 팀원 개인 API 키(BYOK) 암호화 보관소 (명세서 v0.8 4.1).

- 암호화: Fernet(AES-128-CBC + HMAC-SHA256) 대칭키. 키는 .env 의 CREDENTIAL_MASTER_KEY.
  .env 에 없으면 처음 한 번 data/secrets/credential_master.key 를 만들어 쓴다 (doctor 가 .env 로 옮기라고 안내).
  이 키를 잃어버리면 저장된 개인 키는 복호화할 수 없다 → 팀원이 다시 등록하면 된다.
- API 응답에는 끝 4자리 마스킹(`sk-...9a2f`)만 내보낸다. 원문 키를 돌려주는 API 는 없다 (팀장 포함).
- 복호화는 LLM 호출 직전에 이 프로세스 안에서만 한다.
"""
from __future__ import annotations

import logging
import os
import threading
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Iterable, Optional

from .db_utils import connect as db_connect, retry_locked
from .db_v085_migration import migrate

log = logging.getLogger("rdax.vault")

# 팀원이 등록할 수 있는 제공사 → 엔진 내부 제공사 이름
BYOK_PROVIDERS: dict[str, str] = {"anthropic": "claude", "openai": "openai",
                                  "openrouter": "openrouter"}
ENGINE_TO_BYOK: dict[str, str] = {"claude": "anthropic", "openai": "openai"}
PROVIDER_LABELS = {"anthropic": "Anthropic (Claude)", "openai": "OpenAI (GPT)",
                   "openrouter": "OpenRouter"}
# v0.92: 「내 AI 연결」 개인 BYOK 는 GPT · OpenRouter 만 (Anthropic/Claude 차단, 팀 공용 키는 그대로)
PERSONAL_BYOK_PROVIDERS: dict[str, str] = {"openai": "openai", "openrouter": "openrouter"}
KEY_FILE_NAME = "credential_master.key"


def is_claude_model(model: str) -> bool:
    m = (model or "").strip().lower()
    return m.startswith("anthropic/") or "claude" in m


def now_iso() -> str:
    return datetime.now(timezone.utc).isoformat()


def mask_key(api_key: str) -> str:
    """`sk-ant-...9a2f` 처럼 앞 접두어 일부와 끝 4자리만."""
    k = (api_key or "").strip()
    if not k:
        return ""
    head = k.split("-")[0] + "-" if "-" in k[:8] else k[:3]
    return f"{head}...{k[-4:]}" if len(k) > 8 else "...." + k[-2:]


def normalize_provider(provider: str) -> str:
    p = (provider or "").strip().lower()
    alias = {"claude": "anthropic", "gpt": "openai"}
    p = alias.get(p, p)
    if p == "anthropic":
        raise ValueError("개인 API 키는 OpenAI · OpenRouter 만 등록할 수 있습니다 (Anthropic/Claude 는 지원하지 않음).")
    if p not in PERSONAL_BYOK_PROVIDERS:
        raise ValueError(f"provider 는 {', '.join(PERSONAL_BYOK_PROVIDERS)} 중 하나여야 합니다: {provider}")
    return p


class Vault:
    """Fernet 암호화/복호화. master_key 가 없으면 data/secrets/ 에 만든다."""

    def __init__(self, master_key: str = "", key_dir: Optional[Path] = None):
        from cryptography.fernet import Fernet

        self.source = "env"
        key = (master_key or "").strip()
        if not key and key_dir is not None:
            key = self._file_key(Path(key_dir))
            self.source = "file"
        if not key:
            key = Fernet.generate_key().decode()
            self.source = "memory"
            log.warning("CREDENTIAL_MASTER_KEY 가 없어 임시 키를 씁니다. 재시작하면 개인 키를 다시 등록해야 합니다.")
        try:
            self._f = Fernet(key.encode() if isinstance(key, str) else key)
        except (ValueError, TypeError) as exc:
            raise ValueError("CREDENTIAL_MASTER_KEY 형식이 잘못됐습니다 (Fernet 키: 44자 base64). "
                             "python scripts/migrate_v08.py --new-key 로 새 키를 만드세요.") from exc

    @staticmethod
    def _file_key(key_dir: Path) -> str:
        from cryptography.fernet import Fernet

        path = key_dir / KEY_FILE_NAME
        if path.exists():
            return path.read_text(encoding="utf-8").strip()
        key_dir.mkdir(parents=True, exist_ok=True)
        key = Fernet.generate_key().decode()
        path.write_text(key, encoding="utf-8")
        try:
            os.chmod(path, 0o600)
        except OSError:
            pass
        log.warning("CREDENTIAL_MASTER_KEY 가 .env 에 없어 %s 를 새로 만들었습니다. 이 파일을 지우면 팀원 개인 키를 "
                    "다시 등록해야 합니다. (.env 에 CREDENTIAL_MASTER_KEY=<파일 내용> 으로 옮기는 것을 권장)", path)
        return key

    def encrypt(self, plain: str) -> str:
        return self._f.encrypt(plain.encode("utf-8")).decode("ascii")

    def decrypt(self, token: str) -> str:
        return self._f.decrypt(token.encode("ascii")).decode("utf-8")


class CredentialStore:
    """user_llm_credentials 표. 원문 키는 decrypt_for() 로만 꺼낸다 (LLM 호출용)."""

    def __init__(self, db_path: Path, vault: Vault):
        self.db_path = Path(db_path)
        migrate(self.db_path)
        self.vault = vault
        self._lock = threading.RLock()
        self._conn = db_connect(self.db_path)
        self._cache: dict[str, list[dict[str, Any]]] = {}

    def close(self) -> None:
        self._conn.close()

    def _rows(self, sql: str, args: Iterable[Any] = ()) -> list[dict[str, Any]]:
        with self._lock:
            return [dict(r) for r in self._conn.execute(sql, tuple(args)).fetchall()]

    @retry_locked
    def _exec(self, sql: str, args: Iterable[Any] = ()) -> int:
        with self._lock, self._conn:
            n = self._conn.execute(sql, tuple(args)).rowcount
        self._cache.clear()
        return n

    @staticmethod
    def _public(r: dict[str, Any]) -> dict[str, Any]:
        return {"user_email": r["user_email"], "provider": r["provider"],
                "provider_label": PROVIDER_LABELS.get(r["provider"], r["provider"]),
                "masked_key": r["key_last4"], "preferred_model": r["preferred_model"],
                "is_active": bool(r["is_active"]),
                "last_test_ok": None if r["last_test_ok"] is None else bool(r["last_test_ok"]),
                "last_test_at": r["last_test_at"] or "", "last_error": r["last_error"] or "",
                "updated_at": r["updated_at"]}

    # ------------------------------------------------------------ 조회 (마스킹)
    def list_for(self, email: str) -> list[dict[str, Any]]:
        return [self._public(r) for r in self._rows(
            "SELECT * FROM user_llm_credentials WHERE lower(user_email) = lower(?) AND provider IN ('openai','openrouter','anthropic') ORDER BY provider", (email,))]

    def summary(self) -> dict[str, list[str]]:
        """팀원 이메일 → 연결된 제공사 목록 (팀원 활동 매트릭스의 BYOK 상태 표시용, 키 정보 없음)."""
        out: dict[str, list[str]] = {}
        for r in self._rows("SELECT user_email, provider FROM user_llm_credentials WHERE is_active = 1 "
                            "AND provider IN ('openai','openrouter')"):
            out.setdefault(r["user_email"].lower(), []).append(r["provider"])
        return out

    # ------------------------------------------------------------ 등록 / 삭제
    def upsert(self, email: str, provider: str, api_key: Optional[str] = None, *, preferred_model: Optional[str] = None,
               is_active: Optional[bool] = None) -> dict[str, Any]:
        email = (email or "").strip().lower()
        if not email:
            raise ValueError("로그인한 사용자만 개인 키를 등록할 수 있습니다.")
        provider = normalize_provider(provider)
        if preferred_model is not None and is_claude_model(preferred_model):
            raise ValueError("선호 모델에 Claude(anthropic/…) 모델은 쓸 수 없습니다. 예: openai/gpt-5")
        if preferred_model and ("gemini" in preferred_model.lower() or
                                (provider == "openrouter" and not preferred_model.lower().startswith("openai/"))):
            raise ValueError("OpenAI 모델을 선택하세요.")
        now = now_iso()
        existing = self._rows("SELECT * FROM user_llm_credentials WHERE user_email = ? AND provider = ?",
                              (email, provider))
        key = (api_key or "").strip()
        if not existing:
            if not key:
                raise ValueError("API 키를 입력하세요.")
            self._exec("INSERT INTO user_llm_credentials(user_email, provider, encrypted_api_key, key_last4, "
                       "preferred_model, is_active, created_at, updated_at) VALUES (?, ?, ?, ?, ?, ?, ?, ?)",
                       (email, provider, self.vault.encrypt(key), mask_key(key), (preferred_model or "").strip(),
                        1 if is_active is None or is_active else 0, now, now))
        else:
            sets, args = ["updated_at = ?"], [now]
            if key:
                sets += ["encrypted_api_key = ?", "key_last4 = ?", "last_test_ok = NULL", "last_error = ''"]
                args += [self.vault.encrypt(key), mask_key(key)]
            if preferred_model is not None:
                sets.append("preferred_model = ?")
                args.append(preferred_model.strip())
            if is_active is not None:
                sets.append("is_active = ?")
                args.append(1 if is_active else 0)
            self._exec(f"UPDATE user_llm_credentials SET {', '.join(sets)} WHERE user_email = ? AND provider = ?",
                       (*args, email, provider))
        return next(c for c in self.list_for(email) if c["provider"] == provider)

    def delete(self, email: str, provider: str) -> bool:
        p = (provider or "").strip().lower()
        p = "anthropic" if p in ("anthropic", "claude") else normalize_provider(p)  # 예전 Claude 키 정리는 허용
        return self._exec("DELETE FROM user_llm_credentials WHERE lower(user_email) = lower(?) AND provider = ?",
                          (email, p)) > 0

    def record_test(self, email: str, provider: str, ok: bool, error: str = "") -> None:
        self._exec("UPDATE user_llm_credentials SET last_test_ok = ?, last_test_at = ?, last_error = ? "
                   "WHERE lower(user_email) = lower(?) AND provider = ?",
                   (1 if ok else 0, now_iso(), error[:300], email, normalize_provider(provider)))

    # ------------------------------------------------------------ 복호화 (LLM 호출 직전에만)
    def active_keys(self, email: str) -> list[dict[str, Any]]:
        """[{provider(byok), engine_provider, api_key, preferred_model}] — 프로세스 메모리 안에서만 쓴다."""
        email = (email or "").strip().lower()
        if not email:
            return []
        if email in self._cache:
            return self._cache[email]
        out = []
        for r in self._rows("SELECT * FROM user_llm_credentials WHERE user_email = ? AND is_active = 1", (email,)):
            if r["provider"] not in PERSONAL_BYOK_PROVIDERS:  # v0.92: anthropic 등은 무시
                continue
            if r["provider"] == "openrouter" and is_claude_model(r["preferred_model"] or ""):
                log.warning("%s 의 OpenRouter 선호 모델(%s)이 Claude 라서 비워 둡니다.", email, r["preferred_model"])
                r = {**r, "preferred_model": ""}
            try:
                key = self.vault.decrypt(r["encrypted_api_key"])
            except Exception:  # noqa: BLE001  마스터 키가 바뀌었으면 복호화 실패 → 그 키는 건너뛴다
                log.warning("%s 의 %s 개인 키를 복호화하지 못했습니다 (CREDENTIAL_MASTER_KEY 변경?). 다시 등록이 필요합니다.",
                            email, r["provider"])
                continue
            out.append({"provider": r["provider"], "engine_provider": BYOK_PROVIDERS[r["provider"]],
                        "api_key": key, "preferred_model": r["preferred_model"] or "", "user_email": email})
        self._cache[email] = out
        return out


def build_vault(settings: Any) -> Vault:
    return Vault(os.getenv("CREDENTIAL_MASTER_KEY", ""), key_dir=Path(settings.data_dir) / "secrets")
