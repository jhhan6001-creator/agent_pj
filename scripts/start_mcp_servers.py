"""공용 HTTP MCP 게이트웨이 일괄 실행기 (명세서 v0.4 5.1).

    python scripts/start_mcp_servers.py            # 8개 서버를 127.0.0.1:8001~8008 에 띄우고 Ctrl+C 까지 유지
    python scripts/start_mcp_servers.py --mock     # API 키 없이 (모의 LLM/임베딩)
    python scripts/start_mcp_servers.py --write-antigravity-config
                                                   # .env 의 토큰으로 .agents/mcp_config.json 을 만들고 종료

  8001 rd_rag (+RAG 정화 도구 통합, v0.61) | 8002 rd_ppt | 8003 rd_research | 8004 rd_compute | 8005 rd_blackboard
  8006 rd_artifact_curator | 8007 rd_meeting_milestone | 8008 rd_lab_data
  (v0.61: rd_rag_admin 은 Qdrant 파일 잠금 충돌을 없애려고 rd_rag 안으로 합쳤다)

서버가 켜져 있으면 `python run.py` 본체도 자동으로 이 HTTP 서버를 쓴다(MCP_TRANSPORT=auto).
그래서 본체와 팀장님 Antigravity App 이 같은 Qdrant 를 동시에 써도 파일 잠금 충돌이 없다.
로그: data/logs/mcp_http_<서버>.log
"""
from __future__ import annotations

import argparse
import json
import os
import signal
import subprocess
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from core.config import DEFAULT_LEAD_TOKEN, Settings, load_settings  # noqa: E402
from core.mcp_client import ANTIGRAVITY_NAMES, RETIRED_ANTIGRAVITY_NAMES, SERVERS, port_open, server_port, server_url  # noqa: E402


def antigravity_config(settings: Settings) -> dict:
    # Antigravity 는 원격(Streamable HTTP) 서버 주소를 "serverUrl" 로 받는다 (명세서 예시의 "url" 은 지원 안 됨)
    return {"mcpServers": {
        ANTIGRAVITY_NAMES[name]: {"serverUrl": server_url(settings, name),
                                  "headers": {"X-Lead-Token": settings.lead_mcp_token}}
        for name in SERVERS
    }}


GLOBAL_ANTIGRAVITY_CONFIG = Path.home() / ".gemini" / "config" / "mcp_config.json"


def write_antigravity_config(settings: Settings, path: Path | None = None, merge: bool = False) -> Path:
    """Antigravity MCP 설정 파일 작성. merge=True 면 기존 파일의 다른 서버 설정은 그대로 두고 rd_* 만 넣는다(백업 생성)."""
    path = path or ROOT / ".agents" / "mcp_config.json"
    path.parent.mkdir(parents=True, exist_ok=True)
    data = antigravity_config(settings)
    if merge and path.exists():
        raw = path.read_text(encoding="utf-8-sig")
        path.with_name(path.name + ".bak").write_text(raw, encoding="utf-8")
        try:
            old = json.loads(raw) if raw.strip() else {}
        except json.JSONDecodeError:
            old = {}
        servers = dict(old.get("mcpServers") or {})
        for retired in RETIRED_ANTIGRAVITY_NAMES:  # v0.61: 없앤 서버(rd_rag_admin) 설정은 지운다
            servers.pop(retired, None)
        servers.update(data["mcpServers"])
        data = {**old, "mcpServers": servers}
    path.write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8")
    return path


def _child_env(settings: Settings, mock: bool) -> dict[str, str]:
    env = dict(os.environ)
    env["PYTHONIOENCODING"] = "utf-8"
    env["PYTHONUTF8"] = "1"
    if mock:
        env["LLM_MOCK"] = "1"
    env["DATA_DIR"] = str(settings.data_dir)
    env["WORKSPACE_DIR"] = str(settings.workspace_dir)
    env["QDRANT_PATH"] = str(settings.qdrant_path)
    env["PPT_TEMPLATE"] = str(settings.template_path)
    return env


def main(argv: list[str] | None = None) -> int:
    for stream in (sys.stdout, sys.stderr):
        try:
            stream.reconfigure(encoding="utf-8", errors="replace")  # type: ignore[attr-defined]
        except (AttributeError, ValueError):
            pass
    p = argparse.ArgumentParser(description="rd-ax-core HTTP MCP 서버 8종 일괄 실행")
    p.add_argument("--mock", action="store_true", help="모의 LLM/임베딩으로 실행 (API 키 불필요)")
    p.add_argument("--env", default=None, help=".env 파일 경로")
    p.add_argument("--only", nargs="*", choices=list(SERVERS), help="일부 서버만 실행")
    p.add_argument("--write-antigravity-config", action="store_true",
                   help=".agents/mcp_config.json 을 .env 토큰으로 생성하고 종료")
    p.add_argument("--global", dest="global_config", action="store_true",
                   help="--write-antigravity-config 와 함께: Antigravity 전역 설정(~/.gemini/config/mcp_config.json)에 합쳐 넣기")
    args = p.parse_args(argv)

    settings = load_settings(args.env, mock=True if args.mock else None)
    settings.ensure_dirs()
    if args.write_antigravity_config:
        if args.global_config:
            path = write_antigravity_config(settings, GLOBAL_ANTIGRAVITY_CONFIG, merge=True)
        else:
            path = write_antigravity_config(settings)
        print(f"✅ Antigravity MCP 설정 파일을 만들었습니다: {path}")
        print("   Antigravity 를 다시 시작하거나 MCP 서버 목록에서 Refresh 를 누르세요.")
        return 0
    if settings.lead_mcp_token == DEFAULT_LEAD_TOKEN:
        print("⚠️  LEAD_MCP_TOKEN 이 기본값입니다. .env 에 LEAD_MCP_TOKEN=원하는긴문자열 을 넣는 것을 권장합니다.")

    log_dir = settings.data_dir / "logs"
    log_dir.mkdir(parents=True, exist_ok=True)
    env = _child_env(settings, args.mock or settings.mock_llm)
    names = args.only or list(SERVERS)
    procs: dict[str, subprocess.Popen] = {}
    logs = []
    for name in names:
        port = server_port(settings, name)
        if port_open(settings.mcp_host, port):
            print(f"⚠️  {name}: 포트 {port} 가 이미 사용 중이라 건너뜁니다. (이미 실행 중인지 확인하세요)")
            continue
        log_file = open(log_dir / f"mcp_http_{name}.log", "a", encoding="utf-8")
        logs.append(log_file)
        script = ROOT / "mcp_servers" / f"{SERVERS[name]}.py"
        procs[name] = subprocess.Popen(
            [sys.executable, str(script), "--http", "--host", settings.mcp_host, "--port", str(port)],
            cwd=str(ROOT), env=env, stdout=log_file, stderr=subprocess.STDOUT,
        )

    # 기동 확인 (최대 60초: Qdrant/모델 로딩)
    deadline = time.time() + 60
    pending = set(procs)
    while pending and time.time() < deadline:
        for name in list(pending):
            if procs[name].poll() is not None:
                pending.discard(name)
            elif port_open(settings.mcp_host, server_port(settings, name)):
                pending.discard(name)
        time.sleep(0.3)

    print("\n=== rd-ax-core HTTP MCP 게이트웨이 ===")
    ok = True
    for name in names:
        if name not in procs:
            continue
        alive = procs[name].poll() is None and port_open(settings.mcp_host, server_port(settings, name))
        ok = ok and alive
        mark = "✅" if alive else "❌"
        print(f"{mark} {ANTIGRAVITY_NAMES[name]:<14} {server_url(settings, name)}"
              + ("" if alive else f"   (로그 확인: data/logs/mcp_http_{name}.log)"))
    print("\n모든 요청에 X-Lead-Token 헤더가 필요합니다. 종료하려면 Ctrl+C 를 누르세요.\n")
    if not procs:
        return 1

    def stop(*_: object) -> None:
        raise KeyboardInterrupt

    try:
        signal.signal(signal.SIGTERM, stop)
    except (ValueError, AttributeError):
        pass
    try:
        while True:
            for name, proc in procs.items():
                if proc.poll() is not None and not getattr(proc, "_reported", False):
                    proc._reported = True  # type: ignore[attr-defined]
                    print(f"❌ {name} 서버가 종료되었습니다 (코드 {proc.returncode}). 로그: data/logs/mcp_http_{name}.log")
            time.sleep(1)
    except KeyboardInterrupt:
        print("\n서버를 종료합니다...")
    finally:
        for proc in procs.values():
            if proc.poll() is None:
                proc.terminate()
        for proc in procs.values():
            try:
                proc.wait(timeout=10)
            except subprocess.TimeoutExpired:
                proc.kill()
        for f in logs:
            f.close()
    return 0 if ok else 1


if __name__ == "__main__":
    sys.exit(main())
