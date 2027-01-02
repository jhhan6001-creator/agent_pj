"""Engine 2.8.0 · 회사 메일 연동 (이카운트 IMAP/SMTP · 암호화 자격증명 · AI 초안 · 임시보관함 저장 · 확인 후 발송).

- 회사 기본 서버: IMAP `wmbox2.ecount.com:993` (SSL), SMTP `wsmtp.ecount.com:465` (SSL) 또는 `587` (STARTTLS)
- 비밀번호는 `core/crypto_vault.py`의 Fernet Vault로 암호화 보관한다 (평문 반환 API 없음 · 관리자도 열람 불가).
- 안전 가드레일: 무승인 자동 발송 금지. `send_draft()`는 반드시 사용자가 미리보기 확인 후 `confirm_send=True`로 호출해야 한다.
"""
from __future__ import annotations

import csv
import email.header
import email.message
import email.utils
import imaplib
import io
import json
import logging
import mimetypes
import re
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
from .mail_scope import MailScopeError, chosung_match, guard as scope_guard, is_chosung_query
from .ops_store import DISCIPLINE_LABELS

log = logging.getLogger("rdax.mail")


def now_iso() -> str:
    return datetime.now(timezone.utc).isoformat()


def _decode_mime_str(raw: str) -> str:
    if not raw:
        return ""
    parts = []
    for chunk, enc in email.header.decode_header(raw):
        if isinstance(chunk, bytes):
            try:
                parts.append(chunk.decode(enc or "utf-8", errors="replace"))
            except LookupError:
                parts.append(chunk.decode("utf-8", errors="replace"))
        else:
            parts.append(str(chunk))
    return "".join(parts).strip().strip('"').strip("'")


def _test_imap_smtp_credentials(
    *,
    mail_email: str,
    password: str,
    imap_host: str,
    imap_port: int,
    smtp_host: str,
    smtp_port: int,
) -> dict[str, Any]:
    """실제 이카운트 IMAP(993 SSL) 및 SMTP(465 SSL / 587 STARTTLS) 로그인을 검증한다."""
    ctx = ssl.create_default_context()
    with imaplib.IMAP4_SSL(imap_host, int(imap_port), ssl_context=ctx) as imap:
        imap.login(mail_email, password)
        drafts_folder = _find_imap_folder(imap, want="drafts")
    port = int(smtp_port)
    used_smtp_port = port
    try:
        if port == 465:
            with smtplib.SMTP_SSL(smtp_host, port, timeout=15, context=ctx) as smtp:
                smtp.login(mail_email, password)
        else:
            with smtplib.SMTP(smtp_host, port, timeout=15) as smtp:
                smtp.ehlo()
                smtp.starttls(context=ctx)
                smtp.login(mail_email, password)
    except Exception:
        # 465 SSL 실패 시 587 STARTTLS 자동 폴백 시도
        if port == 465:
            with smtplib.SMTP(smtp_host, 587, timeout=15) as smtp:
                smtp.ehlo()
                smtp.starttls(context=ctx)
                smtp.login(mail_email, password)
            used_smtp_port = 587
        else:
            raise
    return {"drafts_folder": drafts_folder, "smtp_port": used_smtp_port}


_ADDR_RE = re.compile(r"^[^\s@<>\",]+@[^\s@<>\",]+\.[^\s@<>\",]+$")


def unresolved_recipients(raw: str) -> list[str]:
    """받는 사람 칸에 남은, 이메일 주소가 아닌 조각 (예: 고르지 않은 이름)."""
    parts = [p.strip() for p in (raw or "").replace(";", ",").split(",") if p.strip()]
    return [p for p in parts if not _ADDR_RE.match((re.search(r"<([^<>]*)>\s*$", p) or [None, p])[1].strip())]


def _unique_addrs(addrs: list[str], skip: Iterable[str] = ()) -> list[str]:
    def key(a: str) -> str:
        return (email.utils.parseaddr(a)[1] or a).lower()

    seen, out = {key(a) for a in skip}, []
    for a in addrs:
        if key(a) not in seen:
            seen.add(key(a))
            out.append(a)
    return out


def _parse_addrs(raw: str) -> list[str]:
    return [a.strip() for a in (raw or "").replace(";", ",").split(",") if a.strip() and "@" in a]


MAX_ATTACH_BYTES = 15 * 1024 * 1024  # 메일 첨부 한 건 상한 (초과 파일은 조용히 빼지 않고 발송을 막는다)
ATTACH_LINE_RE = re.compile(r"세부 자료\(\d+건\)를 함께 첨부드립니다\.")


SEND_STALE_SECONDS = 10 * 60  # 「보내는 중」으로 이만큼 멈춰 있으면 결과를 모르는 발송으로 본다
ROLE_LABELS = {"lead": "팀장"}
SEND_STATUS_LABELS = {"draft": "초안", "saved_imap": "임시보관함 저장", "sending": "보내는 중", "sent": "보냄", "failed": "보내지 못함",
                      "unknown": "발송 결과 미확인"}
# SMTP 서버가 분명히 거절한 오류: 접수되지 않았으므로 다시 보내도 중복이 아니다
_REJECTED = (smtplib.SMTPRecipientsRefused, smtplib.SMTPSenderRefused, smtplib.SMTPDataError, smtplib.SMTPNotSupportedError,
             smtplib.SMTPHeloError)


class MailResultUnknown(ValueError):
    """4.21.0 (COL-01): 앞선 발송의 결과를 모른다. 보낸편지함에서도 찾지 못했으면 사람이 확인한 뒤에만 다시 보낸다."""

    def __init__(self, message: str, *, checked_sent: bool):
        super().__init__(message)
        self.checked_sent = checked_sent


class MailInactiveRecipients(ValueError):
    """4.21.0 (COL-01): 비활성으로 바뀐 팀원 주소가 있다. 전송 직전에 한 번 더 확인받는다."""

    def __init__(self, message: str, *, addresses: list[str]):
        super().__init__(message)
        self.addresses = addresses


class MailAttachmentError(ValueError):
    """Platform 1.21: 확인 화면의 첨부 목록과 실제 발송 목록이 다르면 발송하지 않는다."""

    def __init__(self, message: str, *, blocked: list[dict[str, Any]], sendable: list[str]):
        super().__init__(message)
        self.blocked = blocked
        self.sendable = sendable


def attachment_status(att: dict[str, Any]) -> dict[str, Any]:
    """첨부 한 건의 전송 가능 여부 (missing · too_large)."""
    p = Path(str(att.get("path") or ""))
    size = p.stat().st_size if att.get("path") and p.is_file() else -1
    reason = "missing" if size < 0 else ("too_large" if size > MAX_ATTACH_BYTES else "")
    label = {"missing": "파일 없음", "too_large": "15MB 초과"}.get(reason, "")
    out = {"name": att.get("name") or p.name, "path": str(att.get("path") or ""), "size": max(size, 0),
           "file_id": att.get("file_id", ""), "sendable": not reason, "reason": reason, "reason_label": label}
    if att.get("scope"):  # 4.97.0 (단위 19): 팀 한정 자료 표시. 발송 직전 받는 사람과 대조한다(mail_scope)
        out["scope"] = True
    return out


def rewrite_attach_line(body: str, count: int) -> str:
    """본문의 「세부 자료(N건)」 한 줄만 실제 첨부 수에 맞춘다. 수신자 · 다른 본문은 그대로 둔다."""
    if not ATTACH_LINE_RE.search(body or ""):
        return body
    if count <= 0:
        return re.sub(r"\n?\n?" + ATTACH_LINE_RE.pattern, "", body, count=1)
    return ATTACH_LINE_RE.sub(f"세부 자료({count}건)를 함께 첨부드립니다.", body, count=1)


def _build_mime(
    *,
    from_addr: str,
    to_addrs: list[str],
    cc_addrs: list[str],
    subject: str,
    body_text: str,
    attachments: Optional[list[Path]] = None,
    message_id: str = "",
) -> email.message.EmailMessage:
    msg = email.message.EmailMessage()
    msg["From"] = from_addr
    if message_id:  # 4.21.0: 다시 보내도 같은 식별값. 받는 쪽과 보낸편지함에서 같은 메일로 찾는다
        msg["Message-ID"] = message_id
    if to_addrs:
        msg["To"] = ", ".join(to_addrs)
    if cc_addrs:
        msg["Cc"] = ", ".join(cc_addrs)
    msg["Subject"] = subject or "(제목 없음)"
    msg["Date"] = email.utils.formatdate(localtime=True)
    msg.set_content(body_text or "")

    for path in attachments or []:
        p = Path(path)
        if not p.is_file() or p.stat().st_size > MAX_ATTACH_BYTES:
            # 1.21: 조용히 빼면 본문 · 확인 화면과 실제 첨부가 달라진다 → 발송 자체를 막는다
            raise MailAttachmentError(f"첨부를 보낼 수 없습니다: {p.name}", blocked=[attachment_status({"path": str(p)})],
                                      sendable=[])
        ctype, _ = mimetypes.guess_type(str(p))
        maintype, subtype = (ctype.split("/", 1) if ctype and "/" in ctype else ("application", "octet-stream"))
        msg.add_attachment(p.read_bytes(), maintype=maintype, subtype=subtype, filename=p.name)
    return msg


def imap_utf7_decode(name: str) -> str:
    """IMAP 폴더 이름(수정 UTF-7, RFC 3501)을 사람이 읽는 글자로 바꾼다. 예: &vPSwuNO4ycDVaA- → 보낸편지함."""
    import base64

    out: list[str] = []
    i = 0
    while i < len(name):
        ch = name[i]
        if ch != "&":
            out.append(ch)
            i += 1
            continue
        j = name.find("-", i)
        if j < 0:
            out.append(name[i:])
            break
        chunk = name[i + 1:j]
        if not chunk:
            out.append("&")
        else:
            b64 = chunk.replace(",", "/")
            b64 += "=" * (-len(b64) % 4)
            try:
                out.append(base64.b64decode(b64).decode("utf-16-be"))
            except Exception:  # noqa: BLE001
                out.append(name[i:j + 1])
        i = j + 1
    return "".join(out)


_LIST_RE = re.compile(r'^\((?P<flags>[^)]*)\)\s+(?P<delim>"[^"]*"|NIL)\s+(?P<name>.+)$')


def parse_imap_list_line(raw: bytes) -> tuple[str, str]:
    """LIST 응답 한 줄 → (서버에 보낼 폴더 이름, 플래그). 구분자가 / · . 무엇이든 처리한다."""
    text = raw.decode("utf-8", errors="ignore").strip()
    m = _LIST_RE.match(text)
    if not m:
        return text.split()[-1].strip('"') if text else "", ""
    name = m.group("name").strip()
    if name.startswith('"') and name.endswith('"'):
        name = name[1:-1].replace('\\"', '"')
    return name, m.group("flags")


def imap_quote(folder: str) -> str:
    """select · append 에 넘길 폴더 이름 (공백 · 특수문자가 있어도 되게 늘 따옴표로 감싼다)."""
    return '"' + folder.replace("\\", "\\\\").replace('"', '\\"') + '"'


def _find_imap_folder(imap: imaplib.IMAP4_SSL, *, want: str = "drafts") -> str:
    """IMAP 서버의 임시보관함(Drafts) 또는 보낸편지함(Sent) 폴더명을 자동 탐색한다.
    3.5.0: 한글 폴더 이름은 수정 UTF-7 로 오므로(예: 보낸편지함) 풀어서 비교하고, 서버에는 원래 이름을 돌려준다."""
    typ, boxes = imap.list()
    if typ != "OK" or not boxes:
        return "Drafts" if want == "drafts" else "Sent"
    flag_key = "\\drafts" if want == "drafts" else "\\sent"
    name_hints = ("drafts", "draft", "임시보관함", "임시 보관함") if want == "drafts" else ("sent", "보낸편지함", "보낸 편지함", "보낸메일함", "보낸 메일함")
    fallback = "Drafts" if want == "drafts" else "Sent"
    for raw in boxes:
        if not isinstance(raw, bytes):
            continue
        folder, flags = parse_imap_list_line(raw)
        if not folder:
            continue
        if flag_key in flags.lower():
            return folder
        readable = imap_utf7_decode(folder).lower()
        if any(h in readable for h in name_hints) or (want == "sent" and re.search("보낸|발신함|발송함|발송메일", readable)):
            fallback = folder
    return fallback


def _mail_ids(imap, selection, limit):
    try:
        typ, data = imap.search(None, "ALL")
        if typ == "OK" and data and data[0]:
            return data[0].split()[-limit:]
    except imaplib.IMAP4.error:
        pass
    count = int(selection[0] or 0) if selection else 0
    return [str(i).encode() for i in range(max(1, count-limit+1), count+1)]


def _select_mail(imap, folder):
    # Servers differ on quoted names, EXAMINE support and UTF-8 mailbox names.
    name = imap_quote(folder)
    variants = [name] if name.isascii() else [name.encode("utf-8")]
    if re.fullmatch(r"[A-Za-z0-9._/-]+", folder):
        variants.append(folder)
    for readonly in (True, False):
        for candidate in variants:
            try:
                status, rows = imap.select(candidate, readonly=readonly)
                if status == "OK":
                    return rows
            except imaplib.IMAP4.error:
                pass
    return None


def _fetch_mail(imap, ids, *, headers=False):
    queries = ("(BODY.PEEK[HEADER.FIELDS (FROM TO CC)])", "(RFC822.HEADER)") if headers else ("(BODY.PEEK[])", "(RFC822)")
    for query in queries:
        try:
            typ, rows = imap.fetch(b",".join(ids), query)
            valid = [x for x in rows or [] if isinstance(x, tuple) and len(x) > 1 and isinstance(x[1], bytes) and x[1].strip()]
            if typ == "OK" and valid:
                return valid
        except imaplib.IMAP4.error:
            continue
    if len(ids) > 1:
        return [row for mid in ids for row in _fetch_mail(imap, [mid], headers=headers)]
    return []


def html_to_text(html: str) -> str:
    """HTML 메일 본문 → 줄 단위 글자 (서명 찾기용, 표 · 이미지는 버린다)."""
    import html as _html

    t = re.sub(r"(?is)<(script|style)[^>]*>.*?</\1>", "", html or "")
    t = re.sub(r"(?i)<br\s*/?>|</(p|div|tr|li|h[1-6])>", "\n", t)
    t = re.sub(r"(?s)<[^>]+>", "", t)
    t = _html.unescape(t).replace("\xa0", " ")
    return "\n".join(ln.rstrip() for ln in t.splitlines())


def message_plain_text(msg: Any) -> str:
    """메일 한 통의 본문 글자. text/plain 이 없으면 text/html 을 글자로 바꿔 쓴다 (이카운트 웹메일은 HTML만 보내기도 한다)."""
    def dec(part: Any) -> str:
        payload = part.get_payload(decode=True) or b""
        cs = part.get_content_charset() or "utf-8"
        try:
            return payload.decode(cs, errors="replace")
        except LookupError:
            return payload.decode("utf-8", errors="replace")

    parts = list(msg.walk()) if msg.is_multipart() else [msg]
    html = ""
    for part in parts:
        if "attachment" in str(part.get("Content-Disposition") or "").lower():
            continue
        ctype = part.get_content_type()
        if ctype == "text/plain":
            text = dec(part)
            if text.strip():
                return text
        elif ctype == "text/html" and not html:
            html = dec(part)
    return html_to_text(html) if html else ""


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
                CREATE TABLE IF NOT EXISTS mail_contacts (
                    id TEXT PRIMARY KEY,
                    user_email TEXT NOT NULL,
                    contact_email TEXT NOT NULL,
                    display_name TEXT NOT NULL DEFAULT '',
                    source TEXT NOT NULL DEFAULT 'imap',
                    freq INTEGER NOT NULL DEFAULT 1,
                    last_seen_at TEXT NOT NULL
                );
                CREATE UNIQUE INDEX IF NOT EXISTS idx_mail_contacts_uniq ON mail_contacts(user_email, contact_email);
            """)
            d_cols = {r[1] for r in self._conn.execute("PRAGMA table_info(mail_drafts)")}
            # 4.21.0 (COL-01): 발송마다 같은 메시지 식별값 · 발송을 맡은 시각(결과를 못 받았을 때 보낸편지함과 대조)
            # 4.97.0 (단위 19): 공유 사본에서 만든 초안의 공개 범위(과제 · 사본 · 비공개 여부 · 고를 수 있는 첨부)
            for name in ("message_id", "send_started_at", "scope_json"):
                if name not in d_cols:
                    self._conn.execute(f"ALTER TABLE mail_drafts ADD COLUMN {name} TEXT NOT NULL DEFAULT ''")
            u_cols = {r[1] for r in self._conn.execute("PRAGMA table_info(user_mail_accounts)")}
            if "signature_text" not in u_cols:
                self._conn.execute("ALTER TABLE user_mail_accounts ADD COLUMN signature_text TEXT NOT NULL DEFAULT ''")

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
                "verified": False,
                "mail_email": em if "@" in em else "",
                "imap_host": self.settings.mail_imap_host,
                "imap_port": self.settings.mail_imap_port,
                "smtp_host": self.settings.mail_smtp_host,
                "smtp_port": self.settings.mail_smtp_port,
                "last_test_ok": None,
                "last_test_at": "",
                "last_error": "",
                "contact_count": 0,
                "signature_text": "",
            }
        cnt_row = self._one("SELECT COUNT(*) AS c FROM mail_contacts WHERE lower(user_email)=lower(?)", (em,))
        return {
            "configured": True,
            "verified": bool(row["last_test_ok"]),
            "mail_email": row["mail_email"],
            "imap_host": row["imap_host"],
            "imap_port": row["imap_port"],
            "smtp_host": row["smtp_host"],
            "smtp_port": row["smtp_port"],
            "last_test_ok": None if row["last_test_ok"] is None else bool(row["last_test_ok"]),
            "last_test_at": row["last_test_at"],
            "last_error": row["last_error"],
            "updated_at": row["updated_at"],
            "contact_count": int((cnt_row or {}).get("c") or 0),
            "signature_text": row.get("signature_text") or "",
        }

    def save_signature(self, user_email: str, signature_text: str) -> dict[str, Any]:
        em = (user_email or "").strip().lower()
        cur = self._one("SELECT user_email FROM user_mail_accounts WHERE lower(user_email)=lower(?)", (em,))
        if not cur:
            raise ValueError("먼저 회사 메일 계정을 연결해 주세요.")
        sig = (signature_text or "").strip()[:2000]
        self._exec(
            "UPDATE user_mail_accounts SET signature_text=?, updated_at=? WHERE lower(user_email)=lower(?)",
            (sig, now_iso(), em),
        )
        return self.get_account_public(em)

    def extract_signature_from_sent(self, user_email: str, *, max_messages: int = 8) -> dict[str, Any]:
        """이카운트 보낸편지함(Sent) 최근 발송 메일에서 반복되는 개인 서명 블록을 자동 추출한다."""
        em = (user_email or "").strip().lower()
        acc = self._load_secret_account(em)
        ctx = ssl.create_default_context()
        tails: list[list[str]] = []
        scanned = 0
        try:
            with imaplib.IMAP4_SSL(acc["imap_host"], int(acc["imap_port"]), ssl_context=ctx) as imap:
                imap.login(acc["mail_email"], acc["password"])
                sent_box = _find_imap_folder(imap, want="sent")
                selected = _select_mail(imap, sent_box)
                if selected is None:
                    return {"ok": False, "message": f"보낸편지함({imap_utf7_decode(sent_box)})을 열지 못했습니다.", "signature_text": "", "scanned": 0}
                ids = _mail_ids(imap, selected, max_messages)
                if not ids:
                    return {"ok": False, "message": "보낸편지함에 최근 발송 메일이 없습니다.", "signature_text": "", "scanned": 0}
                for mid in reversed(ids):
                    msg_data = _fetch_mail(imap, [mid])
                    if not msg_data:
                        continue
                    raw_bytes = next((item[1] for item in msg_data if isinstance(item, tuple) and len(item) > 1 and isinstance(item[1], bytes)), None)
                    if not raw_bytes:
                        continue
                    scanned += 1
                    msg = email.message_from_bytes(raw_bytes)
                    plain = message_plain_text(msg)
                    if not plain.strip():
                        continue
                    # 회신 인용구(Original Message / >) 이전 본문만 추출
                    cleaned_lines: list[str] = []
                    for ln in plain.splitlines():
                        s = ln.rstrip()
                        if re.match(r"^\s*(?:---+\s*Original Message|From:|보낸\s*사람:|>)", s, re.I):
                            break
                        cleaned_lines.append(s)
                    non_empty = [l.strip() for l in cleaned_lines if l.strip()]
                    if non_empty:
                        tails.append(non_empty[-10:])
        except Exception as exc:  # noqa: BLE001
            return {"ok": False, "message": f"보낸편지함 서명 추출 실패: {exc}", "signature_text": "", "scanned": scanned}

        if not scanned:
            return {"ok": False, "message": "보낸편지함 목록은 조회했지만 본문 수신에 실패했습니다.", "signature_text": "", "scanned": 0}
        if not tails:
            return {"ok": False, "message": "추출할 텍스트 서명을 찾지 못했습니다. 아래 입력칸에 직접 등록해 주세요.", "signature_text": "", "scanned": scanned}

        # 2통 이상에서 공통으로 반복되는 하단 줄 우선 채택, 없으면 가장 최근 메일의 서명 키워드 포함 하단 블록
        from collections import Counter
        line_freq = Counter(ln for tail in tails for ln in set(tail))
        common = max(([ln for ln in tail if line_freq[ln] >= 2] for tail in tails), key=len)
        if len(common) >= 2:
            sig = "\n".join(common[-8:])
        else:
            sig_cues = re.compile(r"(@|tel|phone|mobile|hp|fax|010-|02-|031-|032-|easytem|이지템|팀장|선임|책임|선행연구|드림|--)", re.I)
            matched = next(([ln for ln in tail if sig_cues.search(ln)] for tail in tails if any(sig_cues.search(ln) for ln in tail)), [])
            sig = "\n".join(matched[-6:])
        sig = sig.strip()[:1500]
        if not sig:
            return {"ok": False, "message": f"{scanned}통에서 텍스트 서명을 구분하지 못했습니다. 이미지 서명은 직접 입력해 주세요.", "signature_text": "", "scanned": scanned}
        return {"ok": True, "message": f"발송 메일 {scanned}통에서 서명 후보를 찾았습니다. 내용을 검토한 뒤 저장하세요.", "signature_text": sig, "scanned": scanned}

    def add_contact(self, user_email: str, *, contact_email: str, display_name: str = "") -> list[dict[str, Any]]:
        c_em = (contact_email or "").strip().lower()
        if "@" not in c_em:
            raise ValueError("올바른 이메일 주소를 입력해 주세요.")
        self._upsert_contact(user_email, c_em, display_name, source="manual", inc=3)
        return self.list_contacts(user_email, limit=80)

    def delete_contact(self, user_email: str, contact_email: str) -> bool:
        return self._exec(
            "DELETE FROM mail_contacts WHERE lower(user_email)=lower(?) AND lower(contact_email)=lower(?)",
            ((user_email or "").strip().lower(), (contact_email or "").strip().lower()),
        ) > 0

    def import_contacts_bytes(self, user_email: str, raw_bytes: bytes) -> dict[str, Any]:
        """이카운트 주소록 내보내기(UTF-8/UTF-8-SIG/CP949/EUC-KR CSV 또는 vCard)를 인코딩 자동 감지로 가져온다."""
        text = ""
        for enc in ("utf-8-sig", "utf-8", "cp949", "euc-kr"):
            try:
                text = raw_bytes.decode(enc)
                break
            except UnicodeDecodeError:
                continue
        if not text:
            text = raw_bytes.decode("utf-8", errors="replace")
        return self.import_contacts_text(user_email, text)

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
        verify: bool = True,
    ) -> dict[str, Any]:
        em = (user_email or "").strip().lower()
        m_em = (mail_email or em).strip().lower()
        if not em or "@" not in m_em:
            raise ValueError("올바른 회사 메일 주소를 입력해 주세요.")
        cur = self._one("SELECT * FROM user_mail_accounts WHERE lower(user_email)=lower(?)", (em,))
        raw_pw = password.strip()
        if raw_pw:
            pw_enc = self.vault.encrypt(raw_pw)
        elif cur and cur.get("password_enc"):
            pw_enc = cur["password_enc"]
            raw_pw = self.vault.decrypt(pw_enc)
        else:
            raise ValueError("메일 비밀번호(또는 앱 비밀번호)를 입력해 주세요.")

        ih = (imap_host or self.settings.mail_imap_host).strip()
        ip = int(imap_port or self.settings.mail_imap_port)
        sh = (smtp_host or self.settings.mail_smtp_host).strip()
        sp = int(smtp_port or self.settings.mail_smtp_port)
        now = now_iso()

        last_test_ok: Optional[int] = None
        last_test_at = ""
        last_error = ""
        if verify:
            try:
                res = _test_imap_smtp_credentials(
                    mail_email=m_em,
                    password=raw_pw,
                    imap_host=ih,
                    imap_port=ip,
                    smtp_host=sh,
                    smtp_port=sp,
                )
                sp = int(res.get("smtp_port") or sp)
                last_test_ok = 1
                last_test_at = now
            except Exception as exc:  # noqa: BLE001
                err_msg = str(exc)[:260]
                raise ValueError(
                    f"이카운트 메일 서버 인증에 실패했습니다 ({err_msg}). "
                    "이메일/비밀번호와 이카운트 웹메일의 'IMAP/SMTP 사용 허용' 설정을 확인해 주세요."
                ) from exc

        self._exec(
            "INSERT INTO user_mail_accounts(user_email, mail_email, password_enc, imap_host, imap_port, smtp_host, smtp_port, last_test_ok, last_test_at, last_error, updated_at) "
            "VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?) "
            "ON CONFLICT(user_email) DO UPDATE SET mail_email=excluded.mail_email, password_enc=excluded.password_enc, "
            "imap_host=excluded.imap_host, imap_port=excluded.imap_port, smtp_host=excluded.smtp_host, "
            "smtp_port=excluded.smtp_port, last_test_ok=excluded.last_test_ok, last_test_at=excluded.last_test_at, "
            "last_error=excluded.last_error, updated_at=excluded.updated_at",
            (em, m_em, pw_enc, ih, ip, sh, sp, last_test_ok, last_test_at, last_error, now),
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
            res = _test_imap_smtp_credentials(
                mail_email=acc["mail_email"],
                password=acc["password"],
                imap_host=acc["imap_host"],
                imap_port=int(acc["imap_port"]),
                smtp_host=acc["smtp_host"],
                smtp_port=int(acc["smtp_port"]),
            )
            drafts_folder = res["drafts_folder"]
            self._exec(
                "UPDATE user_mail_accounts SET last_test_ok=1, last_test_at=?, last_error='', smtp_port=? WHERE lower(user_email)=lower(?)",
                (now, int(res.get("smtp_port") or acc["smtp_port"]), user_email.strip().lower()),
            )
            return {"ok": True, "message": f"이카운트 IMAP · SMTP 인증 성공 (임시보관함: {drafts_folder})", "drafts_folder": drafts_folder}
        except Exception as exc:  # noqa: BLE001
            err = str(exc)[:300]
            self._exec(
                "UPDATE user_mail_accounts SET last_test_ok=0, last_test_at=?, last_error=? WHERE lower(user_email)=lower(?)",
                (now, err, user_email.strip().lower()),
            )
            return {"ok": False, "message": f"메일 서버 인증 실패: {err}"}

    # ------------------------------------------------------------------ 주소록 동기화 · 검색 · 가져오기
    def _upsert_contact(self, user_email: str, contact_email: str, display_name: str = "", source: str = "imap", inc: int = 1) -> None:
        u_em = (user_email or "").strip().lower()
        c_em = (contact_email or "").strip().lower()
        if not u_em or "@" not in c_em or c_em == u_em:
            return
        name = (display_name or "").strip()[:80]
        now = now_iso()
        self._exec(
            "INSERT INTO mail_contacts(id, user_email, contact_email, display_name, source, freq, last_seen_at) "
            "VALUES (?, ?, ?, ?, ?, ?, ?) "
            "ON CONFLICT(user_email, contact_email) DO UPDATE SET "
            "display_name=CASE WHEN excluded.display_name != '' THEN excluded.display_name ELSE mail_contacts.display_name END, "
            "freq=mail_contacts.freq + excluded.freq, last_seen_at=excluded.last_seen_at",
            (f"mc_{uuid.uuid4().hex[:10]}", u_em, c_em, name, source, max(1, int(inc)), now),
        )

    def sync_contacts(self, user_email: str, *, max_messages: int = 120) -> dict[str, Any]:
        """이카운트 IMAP 보낸편지함/받은편지함 헤더와 팀원 DB에서 주소록을 자동 수집한다."""
        em = (user_email or "").strip().lower()
        added_team = 0
        for u in self.engine.ops.list_users():
            u_email = (u.get("email") or "").strip().lower()
            if "@" in u_email and u_email != em:
                self._upsert_contact(em, u_email, u.get("display_name") or "", source="team", inc=1)
                added_team += 1

        scanned = 0
        imap_err = ""
        try:
            acc = self._load_secret_account(em)
            ctx = ssl.create_default_context()
            with imaplib.IMAP4_SSL(acc["imap_host"], int(acc["imap_port"]), ssl_context=ctx) as imap:
                imap.login(acc["mail_email"], acc["password"])
                sent_box = _find_imap_folder(imap, want="sent")
                seen_counts: dict[str, tuple[str, int]] = {}
                issues = []
                for folder in (sent_box, "INBOX"):
                    try:
                        selected = _select_mail(imap, folder)
                        if selected is None:
                            issues.append(f"{imap_utf7_decode(folder)} 열기 실패")
                            continue
                        ids = _mail_ids(imap, selected, max(1, max_messages // 2))
                        if not ids:
                            continue
                        msg_data = _fetch_mail(imap, ids, headers=True)
                        if len(msg_data) < len(ids):
                            issues.append(f"{imap_utf7_decode(folder)} 헤더 {len(msg_data)}/{len(ids)}통 수신")
                        for item in msg_data:
                            if not isinstance(item, tuple) or len(item) < 2 or not isinstance(item[1], bytes):
                                continue
                            scanned += 1
                            hdr_msg = email.message_from_bytes(item[1])
                            raw_vals = [str(v) for key in ("From", "To", "Cc") for v in hdr_msg.get_all(key, [])]
                            for raw_name, addr in email.utils.getaddresses(raw_vals):
                                addr_clean = (addr or "").strip().lower()
                                if "@" not in addr_clean or addr_clean == acc["mail_email"].lower():
                                    continue
                                dec_name = _decode_mime_str(raw_name)
                                prev_name, prev_cnt = seen_counts.get(addr_clean, ("", 0))
                                seen_counts[addr_clean] = (dec_name or prev_name, prev_cnt + 1)
                    except Exception as exc:
                        issues.append(f"{imap_utf7_decode(folder)} 조회 실패 ({type(exc).__name__})")
                if not seen_counts:
                    issues.append(f"메일 {scanned}통에서 본인 외 주소를 찾지 못했습니다. 웹메일 주소록은 CSV로 가져오세요.")
                imap_err = " · ".join(issues)
                for c_addr, (c_name, c_cnt) in seen_counts.items():
                    self._upsert_contact(em, c_addr, c_name, source="imap", inc=c_cnt)
        except Exception as exc:  # noqa: BLE001
            imap_err = str(exc)[:200]

        items = self.list_contacts(em, limit=60)
        return {
            "ok": not bool(imap_err),
            "scanned_messages": scanned,
            "team_contacts": added_team,
            "total_contacts": self._one("SELECT COUNT(*) AS n FROM mail_contacts WHERE user_email=?", (em,))["n"],
            "error": imap_err,
            "items": items,
        }

    def import_contacts_text(self, user_email: str, raw_text: str) -> dict[str, Any]:
        """이카운트 주소록 내보내기(CSV 또는 vCard .vcf) 텍스트를 파싱해 주소록에 추가한다."""
        em = (user_email or "").strip().lower()
        text = (raw_text or "").strip()
        imported = 0
        if "BEGIN:VCARD" in text.upper():
            for block in re.split(r"END:VCARD", text, flags=re.IGNORECASE):
                m_em = re.search(r"EMAIL[^:]*:([^\r\n]+)", block, flags=re.IGNORECASE)
                if not m_em:
                    continue
                addr = m_em.group(1).strip().lower()
                m_fn = re.search(r"FN[^:]*:([^\r\n]+)", block, flags=re.IGNORECASE)
                name = m_fn.group(1).strip() if m_fn else ""
                if "@" in addr:
                    self._upsert_contact(em, addr, name, source="import", inc=2)
                    imported += 1
        else:
            reader = csv.reader(io.StringIO(text))
            for row in reader:
                if not row:
                    continue
                addr = next((c.strip().lower() for c in row if "@" in c), "")
                if not addr:
                    continue
                name = next((c.strip() for c in row if c.strip() and "@" not in c), "")
                self._upsert_contact(em, addr, name, source="import", inc=2)
                imported += 1
        return {"ok": True, "imported": imported, "items": self.list_contacts(em, limit=60)}

    def list_contacts(self, user_email: str, *, query: str = "", limit: int = 40) -> list[dict[str, Any]]:
        em = (user_email or "").strip().lower()
        q = (query or "").strip().lower()
        if q:
            like = f"%{q}%"
            rows = self._rows(
                "SELECT contact_email, display_name, source, freq, last_seen_at FROM mail_contacts "
                "WHERE lower(user_email)=lower(?) AND (lower(contact_email) LIKE ? OR lower(display_name) LIKE ?) "
                "ORDER BY freq DESC, last_seen_at DESC LIMIT ?",
                (em, like, like, max(1, min(limit, 100))),
            )
        else:
            rows = self._rows(
                "SELECT contact_email, display_name, source, freq, last_seen_at FROM mail_contacts "
                "WHERE lower(user_email)=lower(?) ORDER BY freq DESC, last_seen_at DESC LIMIT ?",
                (em, max(1, min(limit, 100))),
            )
        # 주소록이 비어 있으면 팀원 DB라도 바로 자동완성으로 노출
        if not rows and not q:
            team = []
            for u in self.engine.ops.list_users():
                u_em = (u.get("email") or "").strip().lower()
                if "@" in u_em and u_em != em:
                    team.append({
                        "contact_email": u_em,
                        "display_name": u.get("display_name") or "",
                        "source": "team",
                        "freq": 1,
                        "last_seen_at": "",
                    })
            return team[:limit]
        return rows

    def search_recipients(self, user_email: str, query: str = "", limit: int = 5) -> dict[str, Any]:
        """4.20.0: 받는 사람 · 참조 추천. 등록 팀원과 내 주소록을 이메일 하나당 한 줄로 합친다.
        검색어가 없으면 최근 연락처, 있으면 이름 일치 → 이름 시작 → 이름 포함 → 이메일 순서. 같은 이름은 모두 보여 주고 고르지 않는다."""
        em = (user_email or "").strip().lower()
        q = " ".join((query or "").split()).lower()
        mine = self._rows("SELECT contact_email, display_name, freq, last_seen_at FROM mail_contacts "
                          "WHERE lower(user_email)=lower(?)", (em,))
        people: dict[str, dict[str, Any]] = {}
        for c in mine:
            addr = c["contact_email"].strip().lower()
            people[addr] = {"email": addr, "name": c["display_name"] or "", "freq": int(c["freq"] or 0),
                            "last_seen_at": c["last_seen_at"] or "", "member": False, "team": ""}
        for u in self.engine.ops.list_users():
            addr = (u.get("email") or "").strip().lower()
            if "@" not in addr or addr == em or not u.get("is_active", 1):
                continue
            cur = people.setdefault(addr, {"email": addr, "name": "", "freq": 0, "last_seen_at": ""})
            cur.update(name=u.get("display_name") or cur["name"], member=True,
                       team=DISCIPLINE_LABELS.get(u.get("discipline") or "", ""), role=ROLE_LABELS.get(u.get("role") or "", ""))
        initials = is_chosung_query(q)

        def rank(p: dict[str, Any]) -> int:
            name = p["name"].lower()
            if not q:
                return 0
            if initials:  # 4.97.0 (단위 19): 「ㅎㄱㄷ」처럼 초성만 치면 이름의 초성과 맞춘다. 순위는 이름 일치 다음
                c = chosung_match(q, p["name"])
                return 3 + c if c < 9 else 9
            return (0 if name == q else 1 if name.startswith(q) else 2 if q in name else 3 if q in p["email"] else 9)

        hits = [(rank(p), p) for p in people.values()]
        hits = [h for h in hits if h[0] < 9]
        if q:  # 안정 정렬: 최근 → 빈도 → 일치 순위
            hits.sort(key=lambda h: h[1]["last_seen_at"], reverse=True)
            hits.sort(key=lambda h: h[1]["freq"], reverse=True)
            hits.sort(key=lambda h: h[0])
        else:  # 주소록을 한꺼번에 동기화하면 시각이 몇 초씩만 달라 날짜까지만 비교한다
            hits.sort(key=lambda h: (h[1]["last_seen_at"][:10], h[1]["freq"], h[1]["last_seen_at"]), reverse=True)
        domains = self.engine.settings.org_email_domains
        # 4.97.0 (단위 19): 동명이인은 끝까지 구분한다. 후보 안에서 이름이 같은 사람 수를 붙이고, 서버는 누구도 대신 고르지 않는다
        same: dict[str, int] = {}
        for _r, p in hits:
            if p["name"]:
                same[p["name"].strip()] = same.get(p["name"].strip(), 0) + 1
        items = [{**p, "rank": r, "external": (not p["member"] and p["email"].rsplit("@", 1)[-1] not in domains) if domains else None,
                  "same_name": same.get(p["name"].strip(), 0) if p["name"] and same.get(p["name"].strip(), 0) > 1 else 0,
                  "role": p.get("role", "")}
                 for r, p in hits[:max(1, min(limit, 20))]]
        return {"items": items, "total": len(hits), "synced": bool(mine), "org_domains": list(domains)}

    # ------------------------------------------------------------------ 초안 생성 · 조회 · 수정
    def _hydrate_draft(self, row: dict[str, Any]) -> dict[str, Any]:
        try:
            atts = json.loads(row.get("attachments_json") or "[]")
        except ValueError:
            atts = []
        atts = atts if isinstance(atts, list) else []
        checked = [attachment_status(a) for a in atts]
        try:
            scope = json.loads(row.get("scope_json") or "null")
        except ValueError:
            scope = None
        row = {**row, "scope": scope if isinstance(scope, dict) and scope else None}
        collected = self._collected_files(row)
        # 1.21: 「수집 N · 선택 M · 전송 가능 K」 — 미리보기 목록 = 발송 목록 = 본문 건수
        return {**row, "attachments": checked, "collected_files": collected,
                "status_label": SEND_STATUS_LABELS.get(row.get("status") or "", row.get("status") or ""),
                "attachment_summary": {
                    "collected": len(collected) if collected else len(checked),
                    "selected": len(checked),
                    "sendable": sum(1 for a in checked if a["sendable"]),
                    "blocked": [a for a in checked if not a["sendable"]],
                    "max_bytes": MAX_ATTACH_BYTES,
                }}

    def _collected_files(self, row: dict[str, Any]) -> list[dict[str, Any]]:
        """초안의 맥락(#긴급업무 · 공유 사본)에서 취합된 전체 자료. 교체 · 추가 후보로 쓴다."""
        if row.get("context_type") == "share_snapshot" and row.get("scope"):
            return [attachment_status({**f, "scope": True}) for f in (row["scope"].get("files") or [])]
        if row.get("context_type") != "urgent_task" or not row.get("context_id"):
            return []
        urgent = getattr(self.engine, "urgent", None)
        ut = urgent.get(row["context_id"]) if urgent is not None else None
        if not ut:
            return []
        return [attachment_status({"name": f["original_name"], "path": f["stored_path"], "file_id": f["id"]})
                for f in ut.get("files") or []]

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
        commitment: Optional[dict[str, Any]] = None,
        regenerate: bool = False,
    ) -> dict[str, Any]:
        """과제 · #긴급업무 · 병목 맥락을 취합해 한국어 비즈니스 메일 초안을 생성한다."""
        em = (user_email or "local").strip().lower()
        u = self.engine.ops.get_user(em)
        sender_name = (u or {}).get("display_name") or "선행연구팀"
        if context_type == "commitment":
            return self._commitment_draft(em, sender_name, context_id, commitment or {}, to_addrs=to_addrs,
                                          cc_addrs=cc_addrs, regenerate=regenerate)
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
                    attachments.append({"name": f["original_name"], "path": f["stored_path"], "file_id": f["id"]})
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

        acc_pub = self.get_account_public(em)
        sig = (acc_pub.get("signature_text") or "").strip()
        if sig:
            body_lines += ["", "감사합니다.", "", "--", sig]
        else:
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

    # ------------------------------------------------------------------ 4.97.0 (단위 19): 공유 사본 → 메일 초안
    def snapshot_draft(self, user_email: str, *, context_id: str, subject: str, body_text: str,
                       files: list[dict[str, Any]], scope: dict[str, Any], to_addrs: str = "", cc_addrs: str = "") -> dict[str, Any]:
        """공유 사본(ADR 092)에서 만든 메일 초안. 첨부는 사본의 가린 그림뿐이고, 공개 범위를 초안에 붙여 발송 직전에 받는 사람과 대조한다.
        같은 사람 · 같은 사본의 보내지 않은 초안이 있으면 그것을 이어 쓴다(새로 만들지 않는다). 본문 · 받는 사람은 그 초안 그대로 둔다."""
        em = (user_email or "").strip().lower()
        sig = (self.get_account_public(em).get("signature_text") or "").strip()
        sender = (self.engine.ops.get_user(em) or {}).get("display_name") or "선행연구팀"
        body = body_text + ("\n\n감사합니다.\n\n--\n" + sig if sig else f"\n\n감사합니다.\n{sender} 드림")
        att = [{"name": f["name"], "path": f["path"], "file_id": f.get("file_id", ""), "scope": True} for f in files]
        scope = {**scope, "files": [{"name": f["name"], "path": f["path"], "file_id": f.get("file_id", "")} for f in files]}
        with self._lock:
            mine = self._one("SELECT id FROM mail_drafts WHERE context_type='share_snapshot' AND context_id=? AND lower(user_email)=lower(?) "
                             "AND status IN ('draft', 'saved_imap', 'failed') ORDER BY created_at DESC LIMIT 1", (context_id, em))
            if mine:
                self._exec("UPDATE mail_drafts SET scope_json=?, updated_at=? WHERE id=?",
                           (json.dumps(scope, ensure_ascii=False), now_iso(), mine["id"]))
                return {**(self.get_draft(mine["id"], em) or {}), "reused": True}
            did = f"md_{uuid.uuid4().hex[:10]}"
            now = now_iso()
            self._exec(
                "INSERT INTO mail_drafts(id, user_email, to_addrs, cc_addrs, subject, body_text, attachments_json, context_type, context_id, "
                "status, scope_json, created_at, updated_at) VALUES (?, ?, ?, ?, ?, ?, ?, 'share_snapshot', ?, 'draft', ?, ?, ?)",
                (did, em, to_addrs.strip(), cc_addrs.strip(), subject[:240], body[:10000], json.dumps(att, ensure_ascii=False),
                 context_id, json.dumps(scope, ensure_ascii=False), now, now))
        return {**(self.get_draft(did, em) or {}), "reused": False}

    # ------------------------------------------------------------------ Platform 4.3.0: 고객 약속 초안
    def _commitment_body(self, sender_name: str, c: dict[str, Any]) -> tuple[str, list[str]]:
        """승인된 범위만 적는 틀. 결과 수치 · 완료 주장 · 내부 표는 서버가 지어내지 않고 기입 칸으로 남긴다."""
        who = c.get("counterparty") or "고객"
        pname = c.get("project_name") or "과제"
        action = c.get("action") or ""
        open_items = [str(x)[:60] for x in (c.get("open_items") or [])][:5]
        head = [f"안녕하세요, {who} 담당자님.", f"이지템 선행연구팀 {sender_name}입니다.", ""]
        if action == "draft_sample_inquiry":
            # 4.4.0: 공급사 수량 · 납기 문의. 구매 확약 · 발주 문구는 넣지 않는다
            pv = c.get("preview") or {}
            qty = pv.get("qty")
            rev = str(pv.get("rev") or "")[:12]
            item = str(c.get("item") or "샘플")[:30]
            subject = f"[이지템 선행연구팀] {item} 공급 가능 여부 문의"
            lines = head + [f"'{pname}' 시험에 필요한 {item}{' (' + rev + ')' if rev and rev not in item else ''}의 공급 가능 여부를 문의드립니다.",
                            f"- 필요 수량: {int(qty)}개" if isinstance(qty, int) else "- 필요 수량: [수량 기입]",
                            "- 확인 요청: 공급 가능 여부, 예상 도착일",
                            "- 본 문의는 구매 확약이 아니며, 발주는 회신 확인 후 별도로 진행합니다."]
            open_items = []
        elif action == "prepare_clarification":
            qs = [str(x)[:80] for x in (c.get("questions") or [])][:2] or ["[확인이 필요한 사항]"]
            subject = f"[이지템 선행연구팀] {pname} 관련 확인 요청"
            lines = head + [f"요청하신 '{pname}' 건을 진행하기 위해 아래 사항 확인을 부탁드립니다."]
            lines += [f"{i}. {q}" for i, q in enumerate(qs, 1)]
        elif action == "prepare_delay_update":
            subject = f"[이지템 선행연구팀] {pname} 진행 상황 및 일정 안내"
            lines = head + [f"'{pname}' 건의 진행 상황을 안내드립니다.",
                            "- 확인된 진행 상황: [확인된 사실만 기입]",
                            "- 일정 변동 가능성: [사유와 범위]",
                            "- 진행 중인 조치: [조치 내용]",
                            "- 미확정 사항: [확정 전 사항은 미정으로 표기]"]
        elif action == "draft_answer":
            subject = f"[이지템 선행연구팀] {pname} 문의 답변"
            lines = head + [f"문의하신 '{pname}' 건에 대해 답변드립니다.",
                            "- 질문별 답변: [최초 질문 순서대로 기입]",
                            "- 시험 조건: [조건 기입]",
                            "- 한계와 다음 조치: [기입]"]
        elif action == "prepare_schedule_notice":
            subject = f"[이지템 선행연구팀] {pname} 진행 상황 안내"
            lines = head + [f"'{pname}' 건은 현재 내부 검토 중이며, 승인된 결과가 나오는 대로 공유드리겠습니다.",
                            "- 진행 상황: [수치 없이 기입]",
                            "- 다음 안내 시점: [미정이면 미정]"]
        else:  # draft_progress
            subject = f"[이지템 선행연구팀] {pname} 진행 결과 공유"
            lines = head + [f"'{pname}' 건의 공유 승인된 결과를 아래와 같이 안내드립니다.",
                            "- 승인된 결과 요약: [승인 범위 내 결과만 기입]"]
        for it in open_items:
            lines.append(f"- {it}: 진행 중")
        if action in ("draft_progress", "prepare_schedule_notice"):
            lines.append("- 다음 업데이트 일정: 미정 (확정 시 안내드리겠습니다)")
        return subject, lines

    def _commitment_draft(self, em: str, sender_name: str, context_id: str, c: dict[str, Any], *, to_addrs: str,
                          cc_addrs: str, regenerate: bool) -> dict[str, Any]:
        """약속 1회차당 미발송 초안 1건. 기존 초안은 이어서 쓰고, 다시 만들기는 같은 초안을 갱신한다. 첨부는 0건."""
        if not context_id:
            raise ValueError("약속 회차 정보가 없습니다.")
        subject, body_lines = self._commitment_body(sender_name, c)
        acc_pub = self.get_account_public(em)
        sig = (acc_pub.get("signature_text") or "").strip()
        body_lines += (["", "감사합니다.", "", "--", sig] if sig else ["", "감사합니다.", f"{sender_name} 드림"])
        body_text = "\n".join(body_lines)
        with self._lock:
            rows = self._rows("SELECT id, user_email, status FROM mail_drafts WHERE context_type='commitment' AND context_id=?",
                              (context_id,))
            if any(r["status"] in ("sent", "sending") for r in rows):
                raise ValueError("이 회차의 메일은 이미 발송되었습니다. 회신을 기다리는 중입니다.")
            if any(r["status"] == "unknown" for r in rows):  # 4.21.0: 결과를 모르는 회차에 새 초안을 만들면 두 번 갈 수 있다
                raise ValueError("이 회차의 메일은 발송 결과를 확인하지 못했습니다. 먼저 그 초안에서 보낸편지함을 확인해 주세요.")
            mine = next((r for r in rows if r["user_email"] == em and r["status"] in ("draft", "saved_imap", "failed")), None)
            now = now_iso()
            if mine and not regenerate:
                out = self.get_draft(mine["id"], em) or {}
                return {**out, "reused": True}
            if mine:
                self._exec("UPDATE mail_drafts SET subject=?, body_text=?, attachments_json='[]', status='draft', error_msg='',"
                           " updated_at=? WHERE id=?", (subject[:240], body_text[:10000], now, mine["id"]))
                return {**(self.get_draft(mine["id"], em) or {}), "reused": True, "regenerated": True}
            did = f"md_{uuid.uuid4().hex[:10]}"
            self._exec(
                "INSERT INTO mail_drafts(id, user_email, to_addrs, cc_addrs, subject, body_text, attachments_json, "
                "context_type, context_id, status, created_at, updated_at) VALUES (?, ?, ?, ?, ?, ?, '[]', 'commitment', ?, 'draft', ?, ?)",
                (did, em, to_addrs.strip(), cc_addrs.strip(), subject[:240], body_text[:10000], context_id, now, now))
            return {**(self.get_draft(did, em) or {}), "reused": False}

    def update_draft(self, draft_id: str, user_email: str, **changes: Any) -> Optional[dict[str, Any]]:
        cur = self.get_draft(draft_id, user_email)
        if not cur:
            return None
        if "attachment_ids" in changes:
            cur = self._set_attachments(cur, user_email, changes.pop("attachment_ids"))
            if "body_text" in changes:  # 함께 온 본문도 건수 한 줄은 새 첨부 수에 맞춘다
                changes["body_text"] = rewrite_attach_line(str(changes["body_text"]), len(cur["attachments"]))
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

    def _set_attachments(self, cur: dict[str, Any], user_email: str, keys: Any) -> dict[str, Any]:
        """첨부 제외 · 교체. 후보는 현재 첨부와 같은 맥락에서 취합된 자료뿐이다 (임의 경로 불가).
        본문의 「세부 자료(N건)」 한 줄만 새 건수로 고치고, 수신자 · 제목 · 다른 본문은 유지한다."""
        if not isinstance(keys, list):
            raise ValueError("attachment_ids 는 목록이어야 합니다.")
        pool: dict[str, dict[str, Any]] = {}
        for a in list(cur.get("attachments") or []) + list(cur.get("collected_files") or []):
            for key in (a.get("file_id"), a.get("path")):
                if key:
                    pool.setdefault(str(key), a)
        chosen: list[dict[str, Any]] = []
        for key in keys:
            a = pool.get(str(key))
            if a is None:
                raise ValueError("이 초안에서 고를 수 없는 첨부입니다.")
            if all(c["path"] != a["path"] for c in chosen):
                chosen.append({"name": a["name"], "path": a["path"], "file_id": a.get("file_id", ""), **({"scope": True} if a.get("scope") else {})})
        body = rewrite_attach_line(cur["body_text"], len(chosen))
        self._exec("UPDATE mail_drafts SET attachments_json=?, body_text=?, updated_at=? WHERE id=? AND lower(user_email)=lower(?)",
                   (json.dumps(chosen, ensure_ascii=False), body, now_iso(), cur["id"], user_email.strip().lower()))
        return self.get_draft(cur["id"], user_email)  # type: ignore[return-value]

    def check_attachments(self, draft: dict[str, Any], expected: Optional[list[str]] = None) -> list[Path]:
        """발송 직전 대조: 전송 불가 첨부가 있거나, 확인 화면의 목록(expected)과 다르면 막는다."""
        atts = draft.get("attachments") or []
        blocked = [a for a in atts if not a["sendable"]]
        names = [a["name"] for a in atts if a["sendable"]]
        if blocked:
            shown = ", ".join(f"{a['name']}({a['reason_label']})" for a in blocked)
            raise MailAttachmentError(f"보낼 수 없는 첨부 {len(blocked)}건: {shown}. 제외하거나 교체한 뒤 발송해 주세요.",
                                      blocked=blocked, sendable=names)
        if expected is not None and sorted(expected) != sorted(names):
            raise MailAttachmentError("확인 화면의 첨부 목록과 실제 발송 목록이 다릅니다. 다시 확인해 주세요.",
                                      blocked=[], sendable=names)
        return [Path(a["path"]) for a in atts]

    def save_draft_to_imap(self, draft_id: str, user_email: str) -> dict[str, Any]:
        """작성된 초안을 이카운트 메일함의 「임시보관함(Drafts)」에 IMAP APPEND로 저장한다."""
        draft = self.get_draft(draft_id, user_email)
        if not draft:
            raise ValueError("메일 초안을 찾을 수 없습니다.")
        att_paths = self.check_attachments(draft)
        acc = self._load_secret_account(user_email)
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
            imap.append(imap_quote(folder), r"(\Draft \Seen)", imaplib.Time2Internaldate(time.time()), mime.as_bytes())
        self._exec(
            "UPDATE mail_drafts SET status='saved_imap', imap_folder=?, error_msg='', updated_at=? WHERE id=?",
            (folder, now_iso(), draft_id),
        )
        return self.get_draft(draft_id, user_email)  # type: ignore[return-value]

    def _find_in_sent(self, acc: dict[str, Any], message_id: str) -> Optional[bool]:
        """보낸편지함에 이 식별값의 메일이 있는가. 확인하지 못하면 None (있다고도 없다고도 하지 않는다)."""
        if not message_id:
            return None
        try:
            ctx = ssl.create_default_context()
            with imaplib.IMAP4_SSL(acc["imap_host"], int(acc["imap_port"]), ssl_context=ctx) as imap:
                imap.login(acc["mail_email"], acc["password"])
                folder = _find_imap_folder(imap, want="sent")
                typ, _ = imap.select(imap_quote(folder), readonly=True)
                if typ != "OK":
                    return None
                typ, data = imap.search(None, "HEADER", "Message-ID", message_id.strip("<>"))
                if typ != "OK":
                    return None
                return bool(data and data[0] and data[0].split())
        except Exception:  # noqa: BLE001
            log.debug("보낸편지함 대조 실패", exc_info=True)
            return None

    def _inactive_members(self, addrs: list[str]) -> list[str]:
        """받는 사람 중 비활성(퇴사 · 정지 · 휴직 처리)으로 바뀐 등록 팀원의 주소."""
        off = {(u.get("email") or "").strip().lower() for u in self.engine.ops.list_users() if not u.get("is_active", 1)}
        return [a for a in (email.utils.parseaddr(x)[1].lower() for x in addrs) if a in off]

    def send_draft(self, draft_id: str, user_email: str, *, confirm_send: bool = False,
                   expected_attachments: Optional[list[str]] = None, resend_unknown: bool = False,
                   confirm_inactive: bool = False, scope_check: Optional[Any] = None, scope_ack: str = "") -> dict[str, Any]:
        """사용자가 최종 확인(`confirm_send=True`)한 메일 초안을 SMTP로 발송하고 보낸편지함에 보관한다.

        4.21.0 (COL-01): 초안마다 메시지 식별값을 한 번 정해 다시 보낼 때도 쓴다. 서버가 분명히 거절하지 않은 오류(끊김 · 시간 초과)는
        「발송 결과 미확인」으로 두고, 다음 발송 요청은 먼저 보낸편지함에서 그 식별값을 찾는다. 찾으면 보낸 것으로 적고 다시 보내지 않는다.
        찾지 못했거나 확인할 수 없으면 사람이 도착하지 않았음을 확인한 뒤(`resend_unknown=True`)에만 다시 보낸다.
        서버가 접수한 뒤 연결 종료에서 난 오류는 발송 성공으로 둔다."""
        if not confirm_send:
            raise ValueError("외부 오발송 방지를 위해 사용자 확인(confirm_send=true)이 필요합니다.")
        draft = self.get_draft(draft_id, user_email)
        if not draft:
            raise ValueError("메일 초안을 찾을 수 없습니다.")
        if draft["status"] == "sent":
            raise ValueError("이미 발송된 메일입니다. 중복 발송을 막기 위해 보내지 않았습니다.")
        # 4.20.0: 주소가 아닌 이름을 조용히 빼고 보내지 않는다. 받는 사람과 참조에 겹친 주소는 한 번만 보낸다
        for label, raw in (("받는 사람", draft["to_addrs"]), ("참조", draft["cc_addrs"])):
            unknown = unresolved_recipients(raw)
            if unknown:
                raise ValueError(f"{label}에 확인되지 않은 이름이 있어 보내지 않았습니다: {', '.join(unknown)}. 주소를 골라 주세요.")
        to_list = _unique_addrs(_parse_addrs(draft["to_addrs"]))
        cc_list = _unique_addrs(_parse_addrs(draft["cc_addrs"]), skip=to_list)
        if not to_list:
            raise ValueError("받는 사람(To) 이메일 주소를 1개 이상 입력해 주세요.")
        inactive = self._inactive_members(to_list + cc_list)
        if inactive and not confirm_inactive:
            raise MailInactiveRecipients(f"비활성으로 바뀐 팀원 주소가 있습니다: {', '.join(inactive)}. 그래도 보낼지 확인해 주세요.",
                                         addresses=inactive)
        att_paths = self.check_attachments(draft, expected_attachments)
        # 4.97.0 (단위 19): 공개 범위가 있는 초안은 발송 직전에 받는 사람 · 첨부 · 원본 사본 상태를 다시 대조한다(22.5)
        if draft.get("scope"):
            if scope_check is None:
                raise MailScopeError("공개 범위를 확인하지 못해 보내지 않았습니다.", code="scope_blocked",
                                     check={"blocked": [{"code": "no_check", "text": "공개 범위 확인 없음"}]})
            scope_guard(scope_check(draft), scope_ack)
        acc = self._load_secret_account(user_email)
        stale_before = datetime.fromtimestamp(time.time() - SEND_STALE_SECONDS, timezone.utc).isoformat()
        unclear = draft["status"] == "unknown" or (
            draft["status"] == "sending" and (draft.get("send_started_at") or draft["updated_at"]) < stale_before)
        if unclear:
            found = self._find_in_sent(acc, draft.get("message_id") or "")
            if found:
                now = now_iso()
                self._exec("UPDATE mail_drafts SET status='sent', sent_at=?, error_msg=?, updated_at=? WHERE id=? AND status IN ('unknown', 'sending')",
                           (now, "보낸편지함에서 앞선 발송을 확인해 다시 보내지 않았습니다.", now, draft_id))
                out = self.get_draft(draft_id, user_email)
                out["confirmed_from_sent"] = True  # type: ignore[index]
                return out  # type: ignore[return-value]
            if not resend_unknown:
                raise MailResultUnknown(
                    "앞선 발송의 결과를 확인하지 못했습니다. " + ("보낸편지함에서 찾지 못했습니다. " if found is False else "보낸편지함을 열지 못했습니다. ")
                    + "받는 분께 도착했는지 확인한 뒤, 도착하지 않았을 때만 다시 보내 주세요.", checked_sent=found is False)
        message_id = draft.get("message_id") or email.utils.make_msgid(domain=(acc["mail_email"].rsplit("@", 1)[-1] or None))
        mime = _build_mime(
            from_addr=acc["mail_email"],
            to_addrs=to_list,
            cc_addrs=cc_list,
            subject=draft["subject"],
            body_text=draft["body_text"],
            attachments=att_paths,
            message_id=message_id,
        )
        # Platform 4.3.0: 발송 잠금. 동시 클릭 · 재클릭 · 같은 약속 회차의 다른 초안 발송을 원자적으로 막는다
        # 4.21.0: 결과 미확인 · 멈춘 발송은 사람이 확인한 다시 보내기(resend_unknown)로만 잡는다
        if resend_unknown:
            may_take, extra = ("(status NOT IN ('sending', 'sent') OR (status='sending' AND "
                               "(CASE WHEN send_started_at <> '' THEN send_started_at ELSE updated_at END) < ?))"), (stale_before,)
        else:
            may_take, extra = "status NOT IN ('sending', 'sent', 'unknown')", ()
        started = now_iso()
        claimed = self._exec(
            "UPDATE mail_drafts SET status='sending', message_id=?, send_started_at=?, updated_at=? WHERE id=? AND " + may_take
            + " AND NOT (context_type='commitment' AND context_id != '' AND EXISTS (SELECT 1 FROM mail_drafts o "
            "WHERE o.context_type='commitment' AND o.context_id=mail_drafts.context_id AND o.id != mail_drafts.id "
            "AND o.status IN ('sending', 'sent', 'unknown')))",  # 결과 미확인 회차도 다른 초안으로 다시 보내지 않는다
            (message_id, started, started, draft_id) + extra)
        if claimed != 1:
            raise ValueError("이미 발송 중이거나 발송된 메일입니다. 중복 발송을 막기 위해 보내지 않았습니다.")
        ctx = ssl.create_default_context()
        port = int(acc["smtp_port"])
        accepted = False
        stage = "connect"
        try:
            if port == 465:
                with smtplib.SMTP_SSL(acc["smtp_host"], port, timeout=20, context=ctx) as smtp:
                    smtp.login(acc["mail_email"], acc["password"])
                    stage = "data"
                    smtp.send_message(mime, from_addr=acc["mail_email"], to_addrs=to_list + cc_list)
                    accepted = True
            else:
                with smtplib.SMTP(acc["smtp_host"], port, timeout=20) as smtp:
                    smtp.ehlo()
                    smtp.starttls(context=ctx)
                    smtp.login(acc["mail_email"], acc["password"])
                    stage = "data"
                    smtp.send_message(mime, from_addr=acc["mail_email"], to_addrs=to_list + cc_list)
                    accepted = True
        except Exception as exc:  # noqa: BLE001
            if not accepted:
                # 접속 · 로그인 단계나 서버가 분명히 거절한 오류는 보내지 않은 것이다. 본문을 넘기다 끊긴 것은 결과를 모른다
                state = "failed" if stage == "connect" or isinstance(exc, _REJECTED) else "unknown"
                self._exec("UPDATE mail_drafts SET status=?, error_msg=?, updated_at=? WHERE id=?",
                           (state, str(exc)[:300], now_iso(), draft_id))
                if state == "unknown":
                    raise MailResultUnknown(f"메일을 넘기는 중 연결이 끊겨 발송 결과를 확인하지 못했습니다({exc}). 다시 누르면 먼저 보낸편지함을 확인합니다.",
                                            checked_sent=False) from exc
                raise ValueError(f"메일 발송 실패: {exc}") from exc
            log.debug("메일 접수 뒤 연결 종료 오류(발송은 성공)", exc_info=True)
        # 보낸편지함(Sent) 사본 저장 시도 (실패해도 발송 성공은 유지)
        try:
            with imaplib.IMAP4_SSL(acc["imap_host"], int(acc["imap_port"]), ssl_context=ctx) as imap:
                imap.login(acc["mail_email"], acc["password"])
                sent_folder = _find_imap_folder(imap, want="sent")
                imap.append(imap_quote(sent_folder), r"(\Seen)", imaplib.Time2Internaldate(time.time()), mime.as_bytes())
        except Exception:  # noqa: BLE001
            log.debug("보낸편지함 IMAP 사본 저장 생략", exc_info=True)
        now = now_iso()
        self._exec(
            "UPDATE mail_drafts SET status='sent', sent_at=?, error_msg='', updated_at=? WHERE id=?",
            (now, now, draft_id),
        )
        try:  # 실제로 보낸 사람이 다음 추천의 「최근」이 된다. 기록에 실패해도 발송 성공은 유지
            for name, addr in email.utils.getaddresses(to_list + cc_list):
                self._upsert_contact(user_email, addr, name, source="sent", inc=1)
        except Exception:  # noqa: BLE001
            log.debug("보낸 연락처 기록 생략", exc_info=True)
        return self.get_draft(draft_id, user_email)  # type: ignore[return-value]
