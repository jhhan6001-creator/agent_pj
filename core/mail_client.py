"""Engine 2.8.0 · 회사 메일 연동 (이카운트 IMAP/SMTP · 암호화 자격증명 · AI 초안 · 임시보관함 저장 · 확인 후 발송).

- 회사 기본 서버: IMAP `wmbox2.ecount.com:993` (SSL), SMTP `wsmtp.ecount.com:465` (SSL) 또는 `587` (STARTTLS)
- 비밀번호는 `core/crypto_vault.py`의 Fernet Vault로 암호화 보관한다 (평문 반환 API 없음 · 관리자도 열람 불가).
- 안전 가드레일: 무승인 자동 발송 금지. `send_draft()`는 반드시 사용자가 미리보기 확인 후 `confirm_send=True`로 호출해야 한다.
"""
from __future__ import annotations

import email.message
import email.utils
import imaplib
import json
import logging
import mimetypes
import smtplib
import ssl
import threading
import time
import uuid
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Iterable, Optional

from .crypto_vault import Vault, build_vault
from .db_utils import connect as db_connect, retry_locked

log = logging.getLogger("rdax.mail")


def now_iso() -> str:
    return datetime.now(timezone.utc).isoformat()


def _parse_addrs(raw: str) -> list[str]:
    return [a.strip() for a in (raw or "").replace(";", ",").split(",") if a.strip() and "@" in a]


def _build_mime(
    *,
    from_addr: str,
    to_addrs: list[str],
    cc_addrs: list[str],
    subject: str,
    body_text: str,
    attachments: Optional[list[Path]] = None,
) -> email.message.EmailMessage:
    msg = email.message.EmailMessage()
    msg["From"] = from_addr
    if to_addrs:
        msg["To"] = ", ".join(to_addrs)
    if cc_addrs:
        msg["Cc"] = ", ".join(cc_addrs)
    msg["Subject"] = subject or "(제목 없음)"
    msg["Date"] = email.utils.formatdate(localtime=True)
    msg.set_content(body_text or "")

    for path in attachments or []:
        p = Path(path)
        if not p.is_file() or p.stat().st_size > 15 * 1024 * 1024:
            continue
        ctype, _ = mimetypes.guess_type(str(p))
        maintype, subtype = (ctype.split("/", 1) if ctype and "/" in ctype else ("application", "octet-stream"))
        msg.add_attachment(p.read_bytes(), maintype=maintype, subtype=subtype, filename=p.name)
    return msg


def _find_imap_folder(imap: imaplib.IMAP4_SSL, *, want: str = "drafts") -> str:
    """IMAP 서버의 임시보관함(Drafts) 또는 보낸편지함(Sent) 폴더명을 자동 탐색한다."""
    typ, boxes = imap.list()
    if typ != "OK" or not boxes:
        return "Drafts" if want == "drafts" else "Sent"
    flag_key = b"\\Drafts" if want == "drafts" else b"\\Sent"
    name_hints = ("drafts", "draft", "임시보관함") if want == "drafts" else ("sent", "보낸편지함")
    fallback = "Drafts" if want == "drafts" else "Sent"
    for raw in boxes:
        if not isinstance(raw, bytes):
            continue
        text = raw.decode("utf-8", errors="ignore")
        folder = text.split(' "/" ')[-1].strip().strip('"') if ' "/" ' in text else text.split()[-1].strip('"')
        if flag_key in raw:
            return folder
        if any(h in folder.lower() for h in name_hints):
            fallback = folder
    return fallback


class MailService:
    """개인별 암호화 메일 계정 관리 · AI 초안 생성 · IMAP 임시보관함 저장 · 확인 후 SMTP 발송."""

    def __init__(self, engine: Any, vault: Optional[Vault] = None):
        self.engine = engine
        self.settings = engine.settings
        self.vault = vault or build_vault(self.settings)
        self.db_path = Path(self.settings.db_path)
        self._lock = threading.RLock()
        self._conn = db_connect(self.db_path)
        with self._lock, self._conn:
            self._conn.executescript("""
                CREATE TABLE IF NOT EXISTS user_mail_accounts (
                    user_email TEXT PRIMARY KEY,
                    mail_email TEXT NOT NULL,
                    password_enc TEXT NOT NULL,
                    imap_host TEXT NOT NULL,
                    imap_port INTEGER NOT NULL DEFAULT 993,
                    smtp_host TEXT NOT NULL,
                    smtp_port INTEGER NOT NULL DEFAULT 465,
                    last_test_ok INTEGER,
                    last_test_at TEXT NOT NULL DEFAULT '',
                    last_error TEXT NOT NULL DEFAULT '',
                    updated_at TEXT NOT NULL
                );
                CREATE TABLE IF NOT EXISTS mail_drafts (
                    id TEXT PRIMARY KEY,
                    user_email TEXT NOT NULL,
                    to_addrs TEXT NOT NULL DEFAULT '',
                    cc_addrs TEXT NOT NULL DEFAULT '',
                    subject TEXT NOT NULL DEFAULT '',
                    body_text TEXT NOT NULL DEFAULT '',
                    attachments_json TEXT NOT NULL DEFAULT '[]',
                    context_type TEXT NOT NULL DEFAULT 'general',
                    context_id TEXT NOT NULL DEFAULT '',
                    status TEXT NOT NULL DEFAULT 'draft',
                    imap_folder TEXT NOT NULL DEFAULT '',
                    sent_at TEXT NOT NULL DEFAULT '',
                    error_msg TEXT NOT NULL DEFAULT '',
                    created_at TEXT NOT NULL,
                    updated_at TEXT NOT NULL
                );
                CREATE INDEX IF NOT EXISTS idx_mail_drafts_user ON mail_drafts(user_email, updated_at DESC);
            """)

    def close(self) -> None:
        self._conn.close()

    def _rows(self, sql: str, args: Iterable[Any] = ()) -> list[dict[str, Any]]:
        with self._lock:
            return [dict(r) for r in self._conn.execute(sql, tuple(args)).fetchall()]

    def _one(self, sql: str, args: Iterable[Any] = ()) -> Optional[dict[str, Any]]:
        with self._lock:
            row = self._conn.execute(sql, tuple(args)).fetchone()
        return dict(row) if row else None

    @retry_locked
    def _exec(self, sql: str, args: Any = ()) -> int:
        params = args if isinstance(args, dict) else tuple(args)
        with self._lock, self._conn:
            return self._conn.execute(sql, params).rowcount

    # ------------------------------------------------------------------ 계정 설정 (암호화 보관)
    def get_account_public(self, user_email: str) -> dict[str, Any]:
        """비밀번호를 제외한 메일 연동 상태 반환 (회사 기본 서버 정보 포함)."""
        em = (user_email or "").strip().lower()
        row = self._one("SELECT * FROM user_mail_accounts WHERE lower(user_email)=lower(?)", (em,)) if em else None
        if not row:
            return {
                "configured": False,
                "mail_email": em if "@" in em else "",
                "imap_host": self.settings.mail_imap_host,
                "imap_port": self.settings.mail_imap_port,
                "smtp_host": self.settings.mail_smtp_host,
                "smtp_port": self.settings.mail_smtp_port,
                "last_test_ok": None,
                "last_test_at": "",
                "last_error": "",
            }
        return {
            "configured": True,
            "mail_email": row["mail_email"],
            "imap_host": row["imap_host"],
            "imap_port": row["imap_port"],
            "smtp_host": row["smtp_host"],
            "smtp_port": row["smtp_port"],
            "last_test_ok": None if row["last_test_ok"] is None else bool(row["last_test_ok"]),
            "last_test_at": row["last_test_at"],
            "last_error": row["last_error"],
            "updated_at": row["updated_at"],
        }

    def save_account(
        self,
        user_email: str,
        *,
        mail_email: str,
        password: str = "",
        imap_host: str = "",
        imap_port: Optional[int] = None,
        smtp_host: str = "",
        smtp_port: Optional[int] = None,
    ) -> dict[str, Any]:
        em = (user_email or "").strip().lower()
        m_em = (mail_email or em).strip().lower()
        if not em or "@" not in m_em:
            raise ValueError("올바른 회사 메일 주소를 입력해 주세요.")
        cur = self._one("SELECT * FROM user_mail_accounts WHERE lower(user_email)=lower(?)", (em,))
        if password.strip():
            pw_enc = self.vault.encrypt(password.strip())
        elif cur and cur.get("password_enc"):
            pw_enc = cur["password_enc"]
        else:
            raise ValueError("메일 비밀번호(또는 앱 비밀번호)를 입력해 주세요.")
        now = now_iso()
        self._exec(
            "INSERT INTO user_mail_accounts(user_email, mail_email, password_enc, imap_host, imap_port, smtp_host, smtp_port, updated_at) "
            "VALUES (?, ?, ?, ?, ?, ?, ?, ?) "
            "ON CONFLICT(user_email) DO UPDATE SET mail_email=excluded.mail_email, password_enc=excluded.password_enc, "
            "imap_host=excluded.imap_host, imap_port=excluded.imap_port, smtp_host=excluded.smtp_host, "
            "smtp_port=excluded.smtp_port, updated_at=excluded.updated_at",
            (
                em,
                m_em,
                pw_enc,
                (imap_host or self.settings.mail_imap_host).strip(),
                int(imap_port or self.settings.mail_imap_port),
                (smtp_host or self.settings.mail_smtp_host).strip(),
                int(smtp_port or self.settings.mail_smtp_port),
                now,
            ),
        )
        return self.get_account_public(em)

    def delete_account(self, user_email: str) -> bool:
        return self._exec("DELETE FROM user_mail_accounts WHERE lower(user_email)=lower(?)", (user_email.strip().lower(),)) > 0

    def _load_secret_account(self, user_email: str) -> dict[str, Any]:
        em = (user_email or "").strip().lower()
        row = self._one("SELECT * FROM user_mail_accounts WHERE lower(user_email)=lower(?)", (em,))
        if not row:
            raise ValueError("회사 메일 계정이 아직 연결되지 않았습니다. 먼저 메일 비밀번호를 등록해 주세요.")
        return {**row, "password": self.vault.decrypt(row["password_enc"])}

    # ------------------------------------------------------------------ IMAP / SMTP 실제 통신
    def test_connection(self, user_email: str) -> dict[str, Any]:
        """IMAP(993 SSL) 및 SMTP(465 SSL / 587 TLS) 로그인 연결을 검증한다."""
        acc = self._load_secret_account(user_email)
        now = now_iso()
        try:
            ctx = ssl.create_default_context()
            with imaplib.IMAP4_SSL(acc["imap_host"], int(acc["imap_port"]), ssl_context=ctx) as imap:
                imap.login(acc["mail_email"], acc["password"])
                drafts_folder = _find_imap_folder(imap, want="drafts")
            port = int(acc["smtp_port"])
            if port == 465:
                with smtplib.SMTP_SSL(acc["smtp_host"], port, timeout=15, context=ctx) as smtp:
                    smtp.login(acc["mail_email"], acc["password"])
            else:
                with smtplib.SMTP(acc["smtp_host"], port, timeout=15) as smtp:
                    smtp.ehlo()
                    smtp.starttls(context=ctx)
                    smtp.login(acc["mail_email"], acc["password"])
            self._exec(
                "UPDATE user_mail_accounts SET last_test_ok=1, last_test_at=?, last_error='' WHERE lower(user_email)=lower(?)",
                (now, user_email.strip().lower()),
            )
            return {"ok": True, "message": f"IMAP · SMTP 연결 성공 (임시보관함: {drafts_folder})", "drafts_folder": drafts_folder}
        except Exception as exc:  # noqa: BLE001
            err = str(exc)[:300]
            self._exec(
                "UPDATE user_mail_accounts SET last_test_ok=0, last_test_at=?, last_error=? WHERE lower(user_email)=lower(?)",
                (now, err, user_email.strip().lower()),
            )
            return {"ok": False, "message": f"메일 서버 연결 실패: {err}"}

    # ------------------------------------------------------------------ 초안 생성 · 조회 · 수정
    @staticmethod
    def _hydrate_draft(row: dict[str, Any]) -> dict[str, Any]:
        try:
            atts = json.loads(row.get("attachments_json") or "[]")
        except ValueError:
            atts = []
        return {**row, "attachments": atts if isinstance(atts, list) else []}

    def list_drafts(self, user_email: str, *, limit: int = 30) -> list[dict[str, Any]]:
        rows = self._rows(
            "SELECT * FROM mail_drafts WHERE lower(user_email)=lower(?) ORDER BY updated_at DESC LIMIT ?",
            ((user_email or "").strip().lower(), max(1, min(limit, 100))),
        )
        return [self._hydrate_draft(r) for r in rows]

    def get_draft(self, draft_id: str, user_email: str) -> Optional[dict[str, Any]]:
        row = self._one(
            "SELECT * FROM mail_drafts WHERE id=? AND lower(user_email)=lower(?)",
            (draft_id, (user_email or "").strip().lower()),
        )
        return self._hydrate_draft(row) if row else None

    def generate_draft(
        self,
        user_email: str,
        *,
        context_type: str = "general",
        context_id: str = "",
        instruction: str = "",
        to_addrs: str = "",
        cc_addrs: str = "",
    ) -> dict[str, Any]:
        """과제 · #긴급업무 · 병목 맥락을 취합해 한국어 비즈니스 메일 초안을 생성한다."""
        em = (user_email or "local").strip().lower()
        u = self.engine.ops.get_user(em)
        sender_name = (u or {}).get("display_name") or "선행연구팀"
        subject = ""
        body_lines: list[str] = []
        attachments: list[dict[str, str]] = []

        if context_type == "urgent_task" and context_id and getattr(self.engine, "urgent", None):
            ut = self.engine.urgent.get(context_id)
            if ut:
                subject = f"[선행연구팀 보고] {ut['title']} 취합 결과 공유"
                body_lines = [
                    "안녕하세요,",
                    f"선행연구팀 {sender_name}입니다.",
                    "",
                    f"요청하신 '{ut['title']}' 진행 및 취합 결과를 아래와 같이 공유드립니다.",
                    f"- 마감 기한: {ut.get('due_date') or '금일'} ({ut.get('d_label') or '완료'})",
                    f"- 진행 현황: {ut['done_count']}/{ut['total_count']} 완료 ({ut['progress_pct']}%)",
                    "",
                ]
                for it in ut.get("items") or []:
                    mark = "완료" if it["status"] == "done" else "진행 중"
                    body_lines.append(f"  · [{mark}] {it['title']} ({it.get('assignee_name') or '담당'})")
                for f in (ut.get("files") or [])[:5]:
                    attachments.append({"name": f["original_name"], "path": f["stored_path"]})
                if attachments:
                    body_lines += ["", f"세부 자료({len(attachments)}건)를 함께 첨부드립니다."]

        elif context_type == "bottleneck" and context_id and getattr(self.engine, "bottlenecks", None):
            bn = self.engine.bottlenecks.get(context_id)
            if bn:
                cp = bn.get("counterparty") or "담당자"
                subject = f"[일정 확인 요청] {bn['title']} 진행 현황 및 회신 일정 문의"
                body_lines = [
                    f"안녕하세요, {cp} 담당자님.",
                    f"이지템 선행연구팀 {sender_name}입니다.",
                    "",
                    f"현재 진행 중인 '{bn['title']}' 건과 관련하여 회신 및 예상 일정을 확인 부탁드립니다.",
                    f"- 경과 현황: {bn.get('d_label', '')} (해소 예정일: {bn.get('expected_resolve_date') or '협의 필요'})",
                ]
                if bn.get("impact_summary"):
                    body_lines.append(f"- 영향 사항: {bn['impact_summary']}")
                body_lines += ["", "가능하신 예상 회신 일정을 회신해 주시면 내부 일정 조율에 큰 도움이 되겠습니다."]

        elif context_type == "project" and context_id:
            p = self.engine.bb.get_project(context_id)
            subject = f"[선행연구팀 공유] {p.project_name} 진행 현황 공유"
            body_lines = [
                "안녕하세요,",
                f"이지템 선행연구팀 {sender_name}입니다.",
                "",
                f"'{p.project_name}' 과제 최신 진행 현황을 공유드립니다.",
            ]
            if p.latest_intent:
                body_lines.append(f"- 최근 핵심 내용: {p.latest_intent[:240]}")

        if not subject:
            clean_inst = (instruction or "업무 공유").strip()
            subject = f"[이지템 선행연구팀] {clean_inst[:60]}"
            body_lines = [
                "안녕하세요,",
                f"이지템 선행연구팀 {sender_name}입니다.",
                "",
                clean_inst,
            ]
        elif instruction and instruction.strip():
            body_lines += ["", f"[추가 요청 사항] {instruction.strip()}"]

        body_lines += ["", "감사합니다.", f"{sender_name} 드림"]
        body_text = "\n".join(body_lines)

        did = f"md_{uuid.uuid4().hex[:10]}"
        now = now_iso()
        self._exec(
            "INSERT INTO mail_drafts(id, user_email, to_addrs, cc_addrs, subject, body_text, attachments_json, "
            "context_type, context_id, status, created_at, updated_at) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, 'draft', ?, ?)",
            (
                did, em, to_addrs.strip(), cc_addrs.strip(), subject[:240], body_text[:10000],
                json.dumps(attachments, ensure_ascii=False), context_type, context_id, now, now,
            ),
        )
        return self.get_draft(did, em)  # type: ignore[return-value]

    def update_draft(self, draft_id: str, user_email: str, **changes: Any) -> Optional[dict[str, Any]]:
        cur = self.get_draft(draft_id, user_email)
        if not cur:
            return None
        self._exec(
            "UPDATE mail_drafts SET to_addrs=?, cc_addrs=?, subject=?, body_text=?, updated_at=? WHERE id=? AND lower(user_email)=lower(?)",
            (
                str(changes.get("to_addrs", cur["to_addrs"])).strip(),
                str(changes.get("cc_addrs", cur["cc_addrs"])).strip(),
                str(changes.get("subject", cur["subject"])).strip()[:240],
                str(changes.get("body_text", cur["body_text"]))[:10000],
                now_iso(),
                draft_id,
                user_email.strip().lower(),
            ),
        )
        return self.get_draft(draft_id, user_email)

    def save_draft_to_imap(self, draft_id: str, user_email: str) -> dict[str, Any]:
        """작성된 초안을 이카운트 메일함의 「임시보관함(Drafts)」에 IMAP APPEND로 저장한다."""
        draft = self.get_draft(draft_id, user_email)
        if not draft:
            raise ValueError("메일 초안을 찾을 수 없습니다.")
        acc = self._load_secret_account(user_email)
        att_paths = [Path(a["path"]) for a in draft.get("attachments") or [] if a.get("path")]
        mime = _build_mime(
            from_addr=acc["mail_email"],
            to_addrs=_parse_addrs(draft["to_addrs"]),
            cc_addrs=_parse_addrs(draft["cc_addrs"]),
            subject=draft["subject"],
            body_text=draft["body_text"],
            attachments=att_paths,
        )
        ctx = ssl.create_default_context()
        with imaplib.IMAP4_SSL(acc["imap_host"], int(acc["imap_port"]), ssl_context=ctx) as imap:
            imap.login(acc["mail_email"], acc["password"])
            folder = _find_imap_folder(imap, want="drafts")
            imap.append(folder, r"(\Draft \Seen)", imaplib.Time2Internaldate(time.time()), mime.as_bytes())
        self._exec(
            "UPDATE mail_drafts SET status='saved_imap', imap_folder=?, error_msg='', updated_at=? WHERE id=?",
            (folder, now_iso(), draft_id),
        )
        return self.get_draft(draft_id, user_email)  # type: ignore[return-value]

    def send_draft(self, draft_id: str, user_email: str, *, confirm_send: bool = False) -> dict[str, Any]:
        """사용자가 최종 확인(`confirm_send=True`)한 메일 초안을 SMTP로 발송하고 보낸편지함에 보관한다."""
        if not confirm_send:
            raise ValueError("외부 오발송 방지를 위해 사용자 확인(confirm_send=true)이 필요합니다.")
        draft = self.get_draft(draft_id, user_email)
        if not draft:
            raise ValueError("메일 초안을 찾을 수 없습니다.")
        to_list = _parse_addrs(draft["to_addrs"])
        cc_list = _parse_addrs(draft["cc_addrs"])
        if not to_list:
            raise ValueError("받는 사람(To) 이메일 주소를 1개 이상 입력해 주세요.")
        acc = self._load_secret_account(user_email)
        att_paths = [Path(a["path"]) for a in draft.get("attachments") or [] if a.get("path")]
        mime = _build_mime(
            from_addr=acc["mail_email"],
            to_addrs=to_list,
            cc_addrs=cc_list,
            subject=draft["subject"],
            body_text=draft["body_text"],
            attachments=att_paths,
        )
        ctx = ssl.create_default_context()
        port = int(acc["smtp_port"])
        try:
            if port == 465:
                with smtplib.SMTP_SSL(acc["smtp_host"], port, timeout=20, context=ctx) as smtp:
                    smtp.login(acc["mail_email"], acc["password"])
                    smtp.send_message(mime, from_addr=acc["mail_email"], to_addrs=to_list + cc_list)
            else:
                with smtplib.SMTP(acc["smtp_host"], port, timeout=20) as smtp:
                    smtp.ehlo()
                    smtp.starttls(context=ctx)
                    smtp.login(acc["mail_email"], acc["password"])
                    smtp.send_message(mime, from_addr=acc["mail_email"], to_addrs=to_list + cc_list)
            # 보낸편지함(Sent) 사본 저장 시도 (실패해도 발송 성공은 유지)
            try:
                with imaplib.IMAP4_SSL(acc["imap_host"], int(acc["imap_port"]), ssl_context=ctx) as imap:
                    imap.login(acc["mail_email"], acc["password"])
                    sent_folder = _find_imap_folder(imap, want="sent")
                    imap.append(sent_folder, r"(\Seen)", imaplib.Time2Internaldate(time.time()), mime.as_bytes())
            except Exception:  # noqa: BLE001
                log.debug("보낸편지함 IMAP 사본 저장 생략", exc_info=True)
            now = now_iso()
            self._exec(
                "UPDATE mail_drafts SET status='sent', sent_at=?, error_msg='', updated_at=? WHERE id=?",
                (now, now, draft_id),
            )
            return self.get_draft(draft_id, user_email)  # type: ignore[return-value]
        except Exception as exc:  # noqa: BLE001
            self._exec(
                "UPDATE mail_drafts SET status='failed', error_msg=?, updated_at=? WHERE id=?",
                (str(exc)[:300], now_iso(), draft_id),
            )
            raise ValueError(f"메일 발송 실패: {exc}") from exc
