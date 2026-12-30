"""원클릭 환경 자가 진단기 (명세서 v0.61 3.2).

    python scripts/doctor.py           # 항목별 ✅ OK / ⚠️ WARN / ❌ FAIL(해결 방법) 출력
    python scripts/doctor.py --quick   # PowerPoint COM 실기동 테스트는 건너뜀

처음 세팅하거나 PC 재부팅 후 뭔가 안 될 때 5초 안에 원인을 찾아준다.
  1. Python 3.11+ 및 필수 패키지 설치 여부
  2. .env 필수 키 (Anthropic · Gemini · OpenAI · Slack Bot/App Token · Lead Token)
  3. MS PowerPoint COM(pywin32) 기동·종료 테스트 (Windows)
  4. 포트 점검: 8000 FastAPI, 8001~8008 HTTP MCP (우리 프로그램이 쓰는 중인지, 다른 프로그램과 충돌인지)
  5. SQLite WAL 모드 + 쓰기 잠금, data/qdrant_local 쓰기 권한
  + 일일 비용 한도, 백업 폴더, 마지막 백업 시각
  6. (v0.8) 팀원 개인 키 암호화 키 · 등록 현황 · 팀 공용 키 한도
  7. (v0.8) 외부 접속 종합: cloudflared 서비스 → 127.0.0.1:8000 /health → dashboard/dist → 외부 도메인 HTTPS → /mcp
FAIL 이 하나라도 있으면 종료 코드 1.
"""
from __future__ import annotations

import argparse
import importlib
import json
import os
import sqlite3
import sys
import time
import urllib.error
import urllib.request
import uuid
from dataclasses import dataclass
from pathlib import Path
from typing import Callable, Optional

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

OK, WARN, FAIL, SKIP = "OK", "WARN", "FAIL", "SKIP"
ICON = {OK: "✅ OK  ", WARN: "⚠️  WARN", FAIL: "❌ FAIL", SKIP: "⏭  SKIP"}

# (import 이름, pip 패키지 이름)
REQUIRED_PACKAGES = [
    ("pydantic", "pydantic"), ("dotenv", "python-dotenv"), ("slack_bolt", "slack-bolt"), ("aiohttp", "aiohttp"),
    ("anthropic", "anthropic"), ("google.genai", "google-genai"), ("openai", "openai"), ("httpx", "httpx"),
    ("fastmcp", "fastmcp"), ("qdrant_client", "qdrant-client"), ("pymupdf", "pymupdf"), ("pptx", "python-pptx"),
    ("matplotlib", "matplotlib"), ("PIL", "Pillow"), ("tavily", "tavily-python"), ("openpyxl", "openpyxl"),
    ("fastapi", "fastapi"), ("uvicorn", "uvicorn[standard]"), ("jwt", "PyJWT[crypto]"), ("tenacity", "tenacity"),
    ("cryptography.fernet", "cryptography"),
]


@dataclass
class Check:
    name: str
    status: str
    detail: str = ""
    fix: str = ""


class Doctor:
    def __init__(self, env_file: Optional[str] = None, quick: bool = False):
        from core.config import load_settings

        self.env_path = Path(env_file) if env_file else ROOT / ".env"
        self.settings = load_settings(env_file)
        self.quick = quick
        self.results: list[Check] = []

    def add(self, name: str, status: str, detail: str = "", fix: str = "") -> None:
        self.results.append(Check(name, status, detail, fix))

    def run(self) -> list[Check]:
        steps: list[tuple[str, Callable[[], None]]] = [
            ("1. Python·패키지", self.check_python),
            ("2. .env 키", self.check_env),
            ("3. PowerPoint COM", self.check_powerpoint),
            ("4. 포트", self.check_ports),
            ("5. 데이터 저장소", self.check_storage),
            ("+ 운영 설정", self.check_ops),
            ("6. 개인 LLM(BYOK)", self.check_byok),
            ("6-1. 내 AI 연결(서버 CLI)", self.check_hosted_cli),
            ("7. 외부 접속", self.check_external),
        ]
        for label, fn in steps:
            try:
                fn()
            except Exception as exc:  # noqa: BLE001  진단기 자체가 죽지 않도록
                self.add(label, FAIL, f"진단 중 오류: {exc}", "이 메시지를 그대로 담당자에게 전달하세요.")
        return self.results

    # ------------------------------------------------------------ 1
    def check_python(self) -> None:
        v = sys.version_info
        ver = f"{v.major}.{v.minor}.{v.micro}"
        if (v.major, v.minor) >= (3, 11):
            self.add("Python 버전", OK, f"{ver} ({sys.executable})")
        else:
            self.add("Python 버전", FAIL, ver, "Python 3.11 이상(권장 3.12)을 설치하고 .venv 를 다시 만드세요.")
        venv = sys.prefix != getattr(sys, "base_prefix", sys.prefix)
        if not venv:
            self.add("가상환경(.venv)", WARN, "가상환경 밖에서 실행 중",
                     ".venv\\Scripts\\activate 후 다시 실행하거나 .venv\\Scripts\\python scripts\\doctor.py 로 실행하세요.")
        missing = []
        for mod, pkg in REQUIRED_PACKAGES:
            try:
                importlib.import_module(mod)
            except Exception:  # noqa: BLE001
                missing.append(pkg)
        if missing:
            self.add("필수 패키지", FAIL, "없음: " + ", ".join(missing),
                     "프로젝트 폴더에서: pip install -r requirements.txt")
        else:
            self.add("필수 패키지", OK, f"{len(REQUIRED_PACKAGES)}개 모두 설치됨")
        if sys.platform == "win32":
            try:
                importlib.import_module("win32com.client")
                self.add("pywin32", OK)
            except Exception:  # noqa: BLE001
                self.add("pywin32", FAIL, "win32com 을 불러올 수 없음", "pip install pywin32 후 다시 실행하세요.")
        utf8 = sys.flags.utf8_mode or os.environ.get("PYTHONUTF8") == "1"
        if not utf8 and sys.platform == "win32":
            self.add("UTF-8 모드", WARN, "PYTHONUTF8=1 이 아님 (이 창에서만 해당)",
                     "24시간 실행(start_rd_ax_24h.bat · supervisor)은 자동으로 켭니다. 직접 실행할 때는 set PYTHONUTF8=1")

    # ------------------------------------------------------------ 2
    def check_env(self) -> None:
        from core.config import DEFAULT_LEAD_TOKEN

        if not self.env_path.exists():
            self.add(".env 파일", FAIL, f"없음: {self.env_path}", ".env.example 을 복사해 .env 를 만들고 키를 넣으세요.")
            return
        self.add(".env 파일", OK, str(self.env_path))
        s = self.settings
        llm = {"ANTHROPIC_API_KEY": s.api_keys.get("claude"), "GEMINI_API_KEY": s.api_keys.get("gemini"),
               "OPENAI_API_KEY": s.api_keys.get("openai")}
        have = [k for k, v in llm.items() if v]
        lack = [k for k, v in llm.items() if not v]
        if not have:
            self.add("LLM API 키", FAIL, "3개 모두 없음", ".env 에 ANTHROPIC_API_KEY / GEMINI_API_KEY / OPENAI_API_KEY 를 넣으세요.")
        elif lack:
            self.add("LLM API 키", WARN, f"있음: {', '.join(have)} / 없음: {', '.join(lack)}",
                     "없는 제공사는 키가 있는 제공사로 자동 대체됩니다. 교차 리뷰 품질을 위해 3개 모두 권장.")
        else:
            self.add("LLM API 키", OK, "Anthropic · Gemini · OpenAI")
        slack_missing = [k for k, v in (("SLACK_BOT_TOKEN", s.slack_bot_token), ("SLACK_APP_TOKEN", s.slack_app_token)) if not v]
        if slack_missing:
            self.add("Slack 토큰", FAIL, "없음: " + ", ".join(slack_missing),
                     "Slack 앱 설정에서 Bot Token(xoxb-)과 App-Level Token(xapp-)을 .env 에 넣으세요.")
        else:
            bad = [n for n, v, p in (("SLACK_BOT_TOKEN", s.slack_bot_token, "xoxb-"), ("SLACK_APP_TOKEN", s.slack_app_token, "xapp-"))
                   if not v.startswith(p)]
            if bad:
                self.add("Slack 토큰", WARN, "형식이 이상함: " + ", ".join(bad), "Bot 토큰은 xoxb-, App 토큰은 xapp- 로 시작합니다.")
            else:
                self.add("Slack 토큰", OK, "Bot(xoxb-) · App(xapp-)")
        if s.lead_mcp_token == DEFAULT_LEAD_TOKEN:
            self.add("LEAD_MCP_TOKEN", WARN, "기본값 그대로", ".env 에 LEAD_MCP_TOKEN=아무도 모르는 긴 문자열 을 넣으세요.")
        else:
            self.add("LEAD_MCP_TOKEN", OK, "설정됨")
        # v0.62.1: 외부 접속 (Cloudflare Tunnel + Access)
        if not s.public_url:
            self.add("Cloudflare Access", WARN, "PUBLIC_URL 없음 (외부 접속 미설정)",
                     "외부 접속을 쓰려면 docs/ziaco_dev_Cloudflare_연결_가이드.md 를 따라 하세요. 이 PC 에서만 쓰면 무시해도 됩니다.")
        elif not s.require_cf_access:
            self.add("Cloudflare Access", FAIL, f"{s.public_url} 인데 REQUIRE_CF_ACCESS=false",
                     ".env 에 REQUIRE_CF_ACCESS=true 로 바꾸세요. 아니면 로그인 없이 누구나 들어올 수 있습니다.")
        elif not (s.cf_access_team_domain and s.cf_access_aud):
            self.add("Cloudflare Access", WARN, f"{s.public_url} · 로그인 필수 · 토큰 서명 검증 꺼짐",
                     ".env 에 CF_ACCESS_TEAM_DOMAIN 과 CF_ACCESS_AUD 를 넣으면 서명까지 검증합니다 (가이드 4단계).")
        else:
            self.add("Cloudflare Access", OK, f"{s.public_url} · 로그인 필수 · 서명 검증 ({s.cf_access_team_domain})")

    # ------------------------------------------------------------ 3
    def check_powerpoint(self) -> None:
        if sys.platform != "win32":
            self.add("PowerPoint COM", SKIP, "Windows 가 아님 (LibreOffice/텍스트 방식 사용)")
            return
        if self.quick:
            self.add("PowerPoint COM", SKIP, "--quick")
            return
        try:
            import pythoncom  # type: ignore[import-not-found]
            import win32com.client  # type: ignore[import-not-found]
        except Exception as exc:  # noqa: BLE001
            self.add("PowerPoint COM", FAIL, f"pywin32 없음: {exc}", "pip install pywin32")
            return
        from core.ppt_lock import PptLockTimeout, com_session, ppt_com_lock

        started = time.time()
        try:
            with ppt_com_lock(self.settings.data_dir, timeout=20):
                with com_session(pythoncom):
                    app = win32com.client.Dispatch("PowerPoint.Application")
                    was_running = False
                    try:
                        was_running = app.Presentations.Count > 0
                        version = str(app.Version)
                    finally:
                        if not was_running:
                            app.Quit()
            self.add("PowerPoint COM", OK, f"기동·종료 정상 (버전 {version}, {time.time() - started:.1f}초)")
        except PptLockTimeout:
            self.add("PowerPoint COM", WARN, "다른 PPT 작업이 진행 중이라 테스트를 건너뜀", "잠시 후 다시 실행하세요.")
        except Exception as exc:  # noqa: BLE001
            self.add("PowerPoint COM", FAIL, str(exc)[:200],
                     "MS PowerPoint 가 설치·정품 인증되어 있는지, 작업 관리자에 멈춘 POWERPNT.EXE 가 없는지 확인하세요. "
                     "(없어도 동작은 하지만 PPT 이미지 검수가 텍스트 추정으로 바뀝니다)")

    # ------------------------------------------------------------ 4
    def _health(self) -> Optional[dict]:
        url = f"http://127.0.0.1:{self.settings.dashboard_port}/health"
        try:
            with urllib.request.urlopen(url, timeout=3) as r:  # noqa: S310 (로컬 고정)
                return json.loads(r.read().decode("utf-8"))
        except Exception:  # noqa: BLE001
            return None

    def check_ports(self) -> None:
        from core.mcp_client import ANTIGRAVITY_NAMES, SERVERS, port_open, server_port

        s = self.settings
        health = self._health()
        port = s.dashboard_port
        if health and health.get("status") == "ok":
            self.add(f"포트 {port} (지휘통제실)", OK, f"RD-AX v{health.get('version')} 실행 중")
        elif port_open("127.0.0.1", port):
            self.add(f"포트 {port} (지휘통제실)", FAIL, "다른 프로그램이 사용 중",
                     f"명령 프롬프트에서 netstat -ano | findstr :{port} 로 PID 를 찾아 종료하거나 .env 의 DASHBOARD_PORT 를 바꾸세요.")
        else:
            self.add(f"포트 {port} (지휘통제실)", WARN, "비어 있음 (RD-AX 가 꺼져 있음)",
                     "24시간 실행: 작업 스케줄러에서 RD-AX-Core-24H 를 실행하세요.")
        ours = bool(health)
        busy, free = [], []
        for name in SERVERS:
            p = server_port(s, name)
            (busy if port_open(s.mcp_host, p) else free).append(f"{p} {ANTIGRAVITY_NAMES[name]}")
        rng = f"{server_port(s, list(SERVERS)[0])}~{server_port(s, list(SERVERS)[-1])}"
        if ours and not free:
            self.add(f"포트 {rng} (MCP)", OK, f"{len(busy)}개 모두 실행 중")
        elif ours:
            self.add(f"포트 {rng} (MCP)", FAIL, "꺼진 서버: " + ", ".join(free),
                     "logs/mcp_gateway.log 와 data/logs/mcp_http_<서버>.log 를 확인하세요. supervisor 가 1분 안에 다시 켭니다.")
        elif busy:
            self.add(f"포트 {rng} (MCP)", FAIL, "본체는 꺼져 있는데 사용 중: " + ", ".join(busy),
                     "예전 버전 서버나 다른 프로그램이 포트를 잡고 있습니다. scripts\\stop_rd_ax_24h.bat 실행 후 다시 진단하세요.")
        else:
            self.add(f"포트 {rng} (MCP)", OK, "모두 비어 있음 (시작 가능)")
        legacy = s.mcp_base_port + len(SERVERS)  # v0.6 의 8009 (lab_data) 가 아직 떠 있으면 예전 버전이 돌고 있는 것
        if port_open(s.mcp_host, legacy):
            self.add(f"포트 {legacy} (옛 v0.6)", WARN, "아직 사용 중 → 예전 버전 프로그램이 남아 있음",
                     "옛 폴더의 scripts\\stop_rd_ax_24h.bat 을 실행해 끄세요.")

    # ------------------------------------------------------------ 5
    def check_storage(self) -> None:
        from core.db_utils import connect, journal_mode

        s = self.settings
        db = s.db_path
        if not db.exists():
            self.add("SQLite DB", WARN, f"아직 없음: {db}", "처음 실행하면 자동으로 만들어집니다.")
        else:
            try:
                conn = connect(db, isolation_level=None)
                try:
                    mode = journal_mode(conn)
                    conn.execute("BEGIN IMMEDIATE")  # 쓰기 잠금을 얻을 수 있는지
                    conn.execute("ROLLBACK")
                    ver = conn.execute("PRAGMA user_version").fetchone()[0]
                    integrity = conn.execute("PRAGMA quick_check").fetchone()[0]
                finally:
                    conn.close()
                if mode != "wal":
                    self.add("SQLite WAL", FAIL, f"journal_mode={mode}",
                             "DB 파일이 읽기 전용이거나 네트워크 드라이브에 있습니다. data 폴더를 로컬 디스크로 옮기세요.")
                elif integrity != "ok":
                    self.add("SQLite 무결성", FAIL, str(integrity), "backups 폴더의 최근 백업으로 복원하세요 (가이드 참고).")
                else:
                    self.add("SQLite WAL", OK, f"WAL · 쓰기 잠금 가능 · 스키마 v{ver} ({db.stat().st_size // 1024:,}KB)")
                    if ver < 7:  # v0.62
                        self.add("v0.62 마이그레이션", WARN, f"스키마 v{ver} (v7 필요)",
                                 "python scripts/migrate_v062.py 를 실행하세요 (프로그램을 켜도 자동 적용됩니다).")
                    elif ver < 8:  # v0.7
                        self.add("v0.7 마이그레이션", WARN, f"스키마 v{ver} (v8 필요)",
                                 "python scripts/migrate_v07.py 를 실행하세요 (프로그램을 켜도 자동 적용됩니다).")
                    elif ver < 9:  # v0.8
                        self.add("v0.8 마이그레이션", WARN, f"스키마 v{ver} (v9 필요)",
                                 "python scripts/migrate_v08.py 를 실행하세요 (프로그램을 켜도 자동 적용됩니다).")
            except sqlite3.OperationalError as exc:
                self.add("SQLite WAL", FAIL, str(exc), "다른 프로그램(DB Browser 등)이 DB 를 잡고 있으면 닫으세요.")
        from core.db_utils import is_test_env

        if is_test_env():  # v0.62
            self.add("실행 환경", WARN, f"RD_AX_ENV=test → {db.name} / {Path(s.qdrant_path).name} 사용",
                     "운영(실과제) 데이터가 아니라 테스트 DB 입니다. 운영이면 .env 에서 RD_AX_ENV 를 지우세요.")
        else:
            self.add("실행 환경", OK, f"운영 (DB {db.name}, 지식창고 {Path(s.qdrant_path).name})")
        qdir = Path(s.qdrant_path)
        try:
            qdir.mkdir(parents=True, exist_ok=True)
            probe = qdir / f".doctor_{uuid.uuid4().hex[:6]}"
            probe.write_text("ok", encoding="utf-8")
            probe.unlink()
            self.add("qdrant_local 쓰기", OK, str(qdir))
        except OSError as exc:
            self.add("qdrant_local 쓰기", FAIL, str(exc), "폴더 권한을 확인하세요 (OneDrive 동기화 폴더 안이면 밖으로 옮기기).")
        ws = s.workspace_dir
        try:
            ws.mkdir(parents=True, exist_ok=True)
            probe = ws / f".doctor_한글_{uuid.uuid4().hex[:6]}.txt"
            probe.write_text("한글 파일명 테스트", encoding="utf-8")
            ok = probe.read_text(encoding="utf-8") == "한글 파일명 테스트"
            probe.unlink()
            self.add("workspace 한글 파일명", OK if ok else FAIL, str(ws))
        except OSError as exc:
            self.add("workspace 한글 파일명", FAIL, str(exc), "workspace 폴더 권한을 확인하세요.")

    # ------------------------------------------------------------ +
    def check_ops(self) -> None:
        s = self.settings
        try:  # v0.62.1: 상위 Tier 공통 시드 지식
            from scripts.ingest_company_kb import load_manifest
            from scripts.seed_knowledge import SEEDS

            manifest = load_manifest(s)
            missing = [rel for rel, _t, _d in SEEDS if rel not in manifest]
            if missing:
                self.add("공통 시드 지식", WARN, f"미적재 {len(missing)}건 (company/domain Tier 문서 없음)",
                         "python scripts/seed_knowledge.py 실행 (24시간 모드가 켜져 있으면 시작 30초 뒤 자동 적재도 시도합니다)")
            else:
                self.add("공통 시드 지식", OK, f"{len(SEEDS)}건 적재됨 (company · domain/regulatory)")
        except Exception as exc:  # noqa: BLE001
            self.add("공통 시드 지식", WARN, f"확인 실패: {exc}")
        if s.daily_cost_limit_usd > 0:
            spent = None
            if s.db_path.exists():
                try:
                    from core.telemetry import Telemetry

                    t = Telemetry(s.db_path)
                    spent = t.today_cost_usd()
                    t.close()
                except Exception:  # noqa: BLE001
                    spent = None
            detail = f"한도 ${s.daily_cost_limit_usd:.2f}" + (f", 오늘 사용 ${spent:.2f}" if spent is not None else "")
            if spent is not None and spent >= s.daily_cost_limit_usd:
                self.add("일일 비용 차단기", WARN, detail + " → 지금 새 실행이 차단된 상태",
                         "내일 0시에 풀립니다. 급하면 .env 의 DAILY_COST_LIMIT_USD 를 올리고 재시작하세요.")
            else:
                self.add("일일 비용 차단기", OK, detail)
        else:
            self.add("일일 비용 차단기", WARN, "꺼짐 (DAILY_COST_LIMIT_USD=0)", "잘못된 반복 실행에 대비해 20 정도로 켜 두세요.")
        from scripts.backup import backup_root, list_backups

        root = backup_root(s)
        backups = list_backups(root)
        if not s.backup_dir:
            self.add("백업 폴더", WARN, f"BACKUP_DIR 없음 → {root}",
                     ".env 에 BACKUP_DIR=OneDrive 또는 NAS 폴더 경로 를 넣어야 PC 고장에도 안전합니다.")
        else:
            self.add("백업 폴더", OK if root.exists() or root.parent.exists() else FAIL, str(root),
                     "" if root.parent.exists() else "BACKUP_DIR 경로가 존재하지 않습니다.")
        if backups:
            last = backups[-1]
            age_h = (time.time() - last.stat().st_mtime) / 3600
            self.add("마지막 백업", OK if age_h < 48 else WARN, f"{last.name} ({age_h:.0f}시간 전)",
                     "" if age_h < 48 else "작업 스케줄러의 RD-AX-Daily-Backup 이 실행되는지 확인하세요.")
        else:
            self.add("마지막 백업", WARN, "아직 없음",
                     "powershell -ExecutionPolicy Bypass -File scripts\\register_backup_task.ps1 -RunNow")


    # ------------------------------------------------------------ 6 (v0.8)
    def check_byok(self) -> None:
        s = self.settings
        key = os.getenv("CREDENTIAL_MASTER_KEY", "").strip()
        key_file = Path(s.data_dir) / "secrets" / "credential_master.key"
        if key:
            try:
                from cryptography.fernet import Fernet

                Fernet(key.encode())
                self.add("개인 키 암호화 키", OK, "CREDENTIAL_MASTER_KEY (.env)")
            except Exception:  # noqa: BLE001
                self.add("개인 키 암호화 키", FAIL, "CREDENTIAL_MASTER_KEY 형식 오류 (44자 Fernet 키 아님)",
                         "python scripts/migrate_v08.py --new-key 로 만든 값을 .env 에 넣으세요. (기존 등록 키는 다시 등록 필요)")
        elif key_file.exists():
            self.add("개인 키 암호화 키", WARN, f"파일 키 사용 중: {key_file}",
                     "이 파일을 지우면 팀원 개인 키를 다시 등록해야 합니다. python scripts/migrate_v08.py --show-key 로 "
                     "값을 확인해 .env 에 CREDENTIAL_MASTER_KEY=... 로 옮기고 비밀번호 관리자에도 보관하세요.")
        else:
            self.add("개인 키 암호화 키", OK, "아직 없음 (첫 실행 때 data/secrets 에 자동 생성)")
        if s.db_path.exists():
            try:
                from core.db_v08_migration import check

                info = check(s.db_path)
                self.add("팀원 개인 키 · MCP 토큰", OK,
                         f"개인 키 {info.get('credentials_count', 0)}개 · MCP 토큰 {info.get('mcp_tokens_count', 0)}개 등록")
            except Exception as exc:  # noqa: BLE001
                self.add("팀원 개인 키 · MCP 토큰", WARN, f"확인 실패: {exc}")
        if s.team_fallback_daily_limit_usd > 0:
            self.add("팀 공용 키 한도(개인 키 없는 팀원)", OK, f"${s.team_fallback_daily_limit_usd:.2f}/일")
        else:
            self.add("팀 공용 키 한도(개인 키 없는 팀원)", OK, "끔 (TEAM_FALLBACK_DAILY_LIMIT_USD=0, 전체 한도만 적용)")

    # ------------------------------------------------------------ 6-1 (v0.92) 서버 호스팅 「내 AI 연결」
    def check_hosted_cli(self) -> None:
        """서버 PC 의 codex / gemini CLI · 팀원 프로필 폴더 · 만료된 팀원 연결."""
        import subprocess

        from core.hosted_cli import ALLOWED_ENGINES, find_binary

        s = self.settings
        if not s.hosted_cli_enabled:
            self.add("내 AI 연결 (서버 CLI)", WARN, "꺼짐 (HOSTED_CLI_ENABLED=false)", "켜려면 .env 에서 true 로 바꾸세요.")
            return
        overrides = {"codex": s.hosted_codex_bin, "gemini": s.hosted_gemini_bin}
        found = 0
        for engine in ALLOWED_ENGINES:
            path = find_binary(engine, overrides[engine])
            label = {"codex": "GPT (codex CLI)", "gemini": "Gemini (gemini CLI)"}[engine]
            pkg = {"codex": "@openai/codex", "gemini": "@google/gemini-cli"}[engine]
            if not path:
                self.add(label, WARN, "서버 PC 에 설치되어 있지 않음",
                         f"관리자 PowerShell 에서: npm i -g {pkg}  (Node.js 가 먼저 필요합니다) → 서버 재시작")
                continue
            found += 1
            version = ""
            if not self.quick:
                try:
                    argv = [path, "--version"]
                    if sys.platform == "win32" and path.lower().endswith((".cmd", ".bat")):
                        argv = [os.environ.get("COMSPEC", "cmd.exe"), "/d", "/s", "/c", path, "--version"]
                    out = subprocess.run(argv, capture_output=True, text=True, timeout=20, encoding="utf-8", errors="replace")
                    version = (out.stdout or out.stderr).strip().splitlines()[-1:][0] if (out.stdout or out.stderr).strip() else ""
                except Exception as exc:  # noqa: BLE001
                    version = f"버전 확인 실패: {exc}"
            self.add(label, OK, f"{path}" + (f" · {version}" if version else ""))
        if found == 0:
            self.add("내 AI 연결 (서버 CLI)", WARN, "codex / gemini 가 모두 없어 팀원은 브라우저 연결을 할 수 없습니다",
                     "docs/v0_92_PC_확인_가이드.md 의 '관리자 1회 설정'을 따라 설치하세요.")
        if sys.platform == "win32":
            try:
                import winpty  # type: ignore[import-not-found]  # noqa: F401
                self.add("Gemini 로그인용 가상 터미널 (pywinpty)", OK, "설치됨")
            except ImportError:
                self.add("Gemini 로그인용 가상 터미널 (pywinpty)", WARN, "없음 (Gemini 브라우저 연결 불가)",
                         "python -m pip install -r requirements.txt")
        root = Path(s.data_dir) / "cli_profiles"
        try:
            root.mkdir(parents=True, exist_ok=True)
            probe = root / ".write_test"
            probe.write_text("ok", encoding="utf-8")
            probe.unlink()
            self.add("팀원 프로필 폴더", OK, f"{root} (쓰기 가능)")
        except OSError as exc:
            self.add("팀원 프로필 폴더", FAIL, f"{root} 쓰기 실패: {exc}", "폴더 권한을 확인하세요.")
        if s.db_path.exists():
            try:
                import sqlite3
                from contextlib import closing

                with closing(sqlite3.connect(s.db_path)) as conn:
                    tables = {r[0] for r in conn.execute("SELECT name FROM sqlite_master WHERE type='table'")}
                    if "user_cli_profiles" not in tables:
                        self.add("팀원 내 AI 연결 상태", OK, "아직 DB 업그레이드 전 (서버를 한 번 켜면 자동)")
                        return
                    rows = conn.execute("SELECT user_email, engine, status FROM user_cli_profiles").fetchall()
                connected = sum(1 for r in rows if r[2] == "connected")
                expired = [f"{r[0]}({r[1]})" for r in rows if r[2] == "expired"]
                self.add("팀원 내 AI 연결 상태", WARN if expired else OK,
                         f"연결 {connected}건" + (f" · 만료 {len(expired)}건: {', '.join(expired[:5])}" if expired else ""),
                         "만료된 팀원에게 대시보드 [내 AI 연결]에서 [브라우저로 연결]을 다시 누르도록 안내하세요." if expired else "")
            except Exception as exc:  # noqa: BLE001
                self.add("팀원 내 AI 연결 상태", WARN, f"확인 실패: {exc}")

    # ------------------------------------------------------------ 7 (v0.8) 외부 도메인 상시 접속
    @staticmethod
    def _cloudflared_status() -> tuple[str, str]:
        """(상태, 설명). Windows 서비스 Cloudflared 가 Running 인지."""
        if sys.platform != "win32":
            import shutil

            return ("unknown", "Windows 가 아니어서 서비스 점검 생략") if not shutil.which("cloudflared") else \
                ("unknown", "cloudflared 설치됨 (서비스 상태는 Windows 에서만 점검)")
        import subprocess

        try:
            out = subprocess.run(["sc", "query", "cloudflared"], capture_output=True, text=True, timeout=10,
                                 encoding="cp949", errors="replace").stdout
        except Exception as exc:  # noqa: BLE001
            return "error", str(exc)
        if "RUNNING" in out:
            return "running", "Cloudflared 서비스 실행 중"
        if "STOPPED" in out or "STOP_PENDING" in out:
            return "stopped", "Cloudflared 서비스가 멈춰 있음"
        return "missing", "Cloudflared 서비스가 설치되지 않음"

    @staticmethod
    def _http_status(
        url: str, timeout: float = 8.0, headers: Optional[dict] = None, *, max_bytes: int = 300
    ) -> tuple[int, str]:
        req = urllib.request.Request(url, headers={"User-Agent": "rd-ax-doctor", **(headers or {})})
        try:
            with urllib.request.urlopen(req, timeout=timeout) as r:  # noqa: S310
                return r.status, r.read(max_bytes).decode("utf-8", "replace")
        except urllib.error.HTTPError as exc:
            return exc.code, exc.read(300).decode("utf-8", "replace") if exc.fp else ""
        except Exception as exc:  # noqa: BLE001
            return 0, str(exc)

    def check_external(self) -> None:
        s = self.settings
        # 1) cloudflared 서비스
        state, detail = self._cloudflared_status()
        if state == "running":
            self.add("Cloudflare Tunnel (cloudflared)", OK, detail)
        elif state in ("stopped", "missing"):
            self.add("Cloudflare Tunnel (cloudflared)", FAIL if s.public_url else WARN, detail,
                     "관리자 명령 프롬프트: sc start cloudflared  (설치 전이면 ziaco_dev_Cloudflare_연결_가이드.md 2단계)")
        else:
            self.add("Cloudflare Tunnel (cloudflared)", SKIP, detail)
        # 2) 127.0.0.1:8000 리스닝 + /health
        health = self._health()
        port = s.dashboard_port
        if health and health.get("status") == "ok":
            self.add(f"127.0.0.1:{port} /health", OK, f"v{health.get('version')} 응답 (외부 도메인 502 의 흔한 원인 아님)")
        else:
            self.add(f"127.0.0.1:{port} /health", FAIL if s.public_url else WARN,
                     "응답 없음 → 외부 도메인 접속 시 502 Bad Gateway",
                     "cloudflared 가 Running 이어도 본체가 꺼져 있으면 502 입니다. 작업 스케줄러에서 RD-AX-Core-24H 실행 "
                     "또는 scripts\\start_rd_ax_24h.bat 더블클릭.")
        # 3) dashboard/dist 빌드본 (Vite 5173 이 아니라 8000 통합 서빙)
        dist = ROOT / "dashboard" / "dist" / "index.html"
        if dist.exists():
            self.add("대시보드 빌드본(dist)", OK, f"{dist.relative_to(ROOT)} · 8000 포트에서 통합 서빙")
        else:
            self.add("대시보드 빌드본(dist)", FAIL, "dashboard/dist/index.html 없음",
                     "ZIP 을 새로 받으면 들어 있습니다. 직접 빌드: cd dashboard → npm install → npm run build")
        if health and dist.exists():
            code, body = self._http_status(f"http://127.0.0.1:{port}/", max_bytes=64 * 1024)
            if code == 200 and 'id="root"' in body:
                self.add("대시보드 화면(8000)", OK, "index.html 응답")
            else:
                self.add("대시보드 화면(8000)", WARN, f"HTTP {code}", "프로그램을 재시작하세요.")
        # 4) 외부 도메인 HTTPS
        public = os.getenv("PUBLIC_DASHBOARD_URL", "").strip().rstrip("/") or s.public_url
        if not public:
            self.add("외부 도메인", SKIP, "PUBLIC_URL 없음", "외부 접속을 쓰려면 .env 에 PUBLIC_URL=https://rd-ax.ziaco.dev")
        else:
            code, body = self._http_status(public + "/health", timeout=12)
            if code == 200:
                self.add("외부 도메인", OK, f"{public} → 200 (터널 + 본체 정상)")
            elif code in (302, 401, 403) or "cloudflareaccess" in body:
                self.add("외부 도메인", OK, f"{public} → {code} (Cloudflare Access 로그인 화면 = 터널 정상)")
            elif code in (502, 530, 1033):
                self.add("외부 도메인", FAIL, f"{public} → {code} Bad Gateway / Tunnel error",
                         "위 cloudflared 와 127.0.0.1:8000 항목을 먼저 고치세요. 둘 다 OK 면 Cloudflare 대시보드 → "
                         "Networks → Tunnels 에서 Public Hostname 이 http://localhost:8000 인지 확인.")
            else:
                self.add("외부 도메인", WARN, f"{public} → {code or '연결 실패'} {body[:80]}",
                         "인터넷 연결 · DNS(ziaco.dev) · Cloudflare 터널 Public Hostname 설정을 확인하세요.")
        # 5) 팀원 MCP 게이트웨이 (mcp.<도메인>)
        if health:
            code, _ = self._http_status(f"http://127.0.0.1:{port}/mcp", headers={"Accept": "application/json"})
            if code == 401:
                self.add("팀원 MCP 게이트웨이(/mcp)", OK, "토큰 검사 동작 (401 = 토큰 없는 요청 거부)")
            else:
                self.add("팀원 MCP 게이트웨이(/mcp)", WARN, f"HTTP {code}", "fastmcp 버전을 확인하세요: pip install -r requirements.txt")
        if s.public_mcp_url:
            code, body = self._http_status(s.public_mcp_url, timeout=12, headers={"Accept": "application/json"})
            if code == 401:
                self.add("외부 MCP 주소", OK, f"{s.public_mcp_url} → 401 (토큰 검사 = 정상)")
            elif code in (302, 403) or "cloudflareaccess" in body:
                self.add("외부 MCP 주소", FAIL, f"{s.public_mcp_url} → Cloudflare Access 로그인으로 막힘",
                         "Zero Trust → Access → Applications 에서 mcp.ziaco.dev 를 Bypass(또는 Access 앱에서 제외)하세요. "
                         "팀원 MCP 는 개인 토큰으로 따로 인증합니다.")
            else:
                self.add("외부 MCP 주소", WARN, f"{s.public_mcp_url} → {code or '연결 실패'}",
                         "터널 Public Hostname 에 mcp.ziaco.dev → http://localhost:8000 을 추가했는지 확인하세요.")
        else:
            self.add("외부 MCP 주소", SKIP, "PUBLIC_MCP_URL 없음", "팀원 개인 구독 앱 연동: .env 에 PUBLIC_MCP_URL=https://mcp.ziaco.dev/mcp")


def print_report(results: list[Check]) -> int:
    width = max(len(r.name) for r in results) + 2
    print("\n=== RD-AX 자가 진단 (scripts/doctor.py) ===\n")
    for r in results:
        print(f"{ICON[r.status]}  {r.name:<{width}} {r.detail}")
        if r.fix and r.status in (FAIL, WARN):
            print(f"{'':10}{'':<{width}} → {r.fix}")
    fails = sum(r.status == FAIL for r in results)
    warns = sum(r.status == WARN for r in results)
    print()
    if fails:
        print(f"❌ FAIL {fails}개, ⚠️ WARN {warns}개 — 위의 → 해결 방법을 따라 고친 뒤 다시 실행하세요.")
    elif warns:
        print(f"✅ 필수 항목 모두 통과 (⚠️ 권장 사항 {warns}개)")
    else:
        print("✅ 모든 항목 통과")
    return 1 if fails else 0


def main(argv: Optional[list[str]] = None) -> int:
    for stream in (sys.stdout, sys.stderr):
        try:
            stream.reconfigure(encoding="utf-8", errors="replace")  # type: ignore[attr-defined]
        except (AttributeError, ValueError):
            pass
    p = argparse.ArgumentParser(description="RD-AX 원클릭 환경 자가 진단")
    p.add_argument("--env", default=None, help=".env 파일 경로")
    p.add_argument("--quick", action="store_true", help="PowerPoint COM 실기동 테스트 생략")
    args = p.parse_args(argv)
    return print_report(Doctor(args.env, quick=args.quick).run())


if __name__ == "__main__":
    sys.exit(main())
