"""RD-AX Connect 독립 클라이언트 — 4단계 설치·기기 등록(⑥) 마법사 및 패키징 도우미.

기준 문서:
- PROJECT_CONTEXT.md:
  - "웹 대시보드가 가입, 회사 로그인, 관리자 승인, 계정과 권한, 설치 파일 배포의 출발점이다.
     승인받은 사용자가 개인 PC 연동을 원할 때 Connect를 설치한다. 이후 웹, Slack, PC 바로가기로 접근한다."
  - "1.5 / 0.5: 서명된 설치 파일, 트레이, 자동 시작 선택, 업데이트"
- docs/CONNECT_UX_PROPOSAL.md (시안 ⑥ 및 6장 Antigravity 합의 항목):
  - 설치기 4단계 구성:
    1/4 설치 환경 및 대시보드 서버 주소 확인 (`%LOCALAPPDATA%\\Programs\\RD-AX Connect`, 관리자 권한 불필요)
    2/4 Connect 실행 파일 및 16·20·24·32px 트레이 아이콘 설치
    3/4 이 PC의 AI 도구(Codex · Antigravity · Claude Code · Gemini CLI) 무호출(passive) 상태 점검
    4/4 이 PC를 내 계정에 등록 (`K7Q-42M` 짧은 코드, 10분 유효, 자동 실행·'RD-AX 대시보드' 바탕화면 바로가기 선택,
        [브라우저에서 등록] → 기본 브라우저로 대시보드 기기 등록 페이지 오픈)
"""
from __future__ import annotations

import argparse
import json
import os
import platform
import secrets
import shutil
import sys
import time
from dataclasses import dataclass, field
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Callable, Optional
from urllib.parse import urlencode

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from connect import CONNECT_VERSION  # noqa: E402
from connect.icons import export_icon_pack  # noqa: E402
from connect.shortcuts import (  # noqa: E402
    DASHBOARD_SHORTCUT_NAME,
    autostart_command,
    default_data_dir,
    default_install_dir,
    install_shortcuts,
    open_dashboard,
    remove_shortcuts,
    set_autostart,
    validate_dashboard_url,
)
from worker.provider_status import LABELS, check_all  # noqa: E402

HERE = Path(__file__).resolve().parent
PAIRING_ALPHABET = "23456789ABCDEFGHJKLMNPQRSTUVWXYZ"  # 혼동 문자(0/O, 1/I) 제외
PAIRING_TTL_S = 600  # 시안 ⑥: 10분 유효

INSTALLER_STEPS: tuple[tuple[int, str, str], ...] = (
    (1, "설치 환경 및 대시보드 확인", "RD-AX 웹 대시보드 주소와 이 PC 표시 이름을 확인합니다."),
    (2, "RD-AX Connect 및 트레이 아이콘 설치", "관리자 권한 없이 사용자 폴더에 Connect와 4상태 아이콘(16~32px)을 설치합니다."),
    (3, "이 PC의 AI 도구 상태 점검", "모델 호출이나 인증 파일 열람 없이 PC에 설치된 AI 도구를 점검합니다."),
    (4, "이 PC를 내 계정에 등록합니다", "브라우저가 열리면 대시보드에서 아래 코드가 같은지 확인하고 [등록]을 누르세요."),
)

CONNECT_RUNTIME_FILES: tuple[str, ...] = (
    "__init__.py",
    "icons.py",
    "shortcuts.py",
    "tray.py",
    "installer.py",
)


def generate_pairing_code() -> str:
    """시안 ⑥ 형식의 1회용 짧은 기기 등록 코드 (예: `K7Q-42M`)."""
    left = "".join(secrets.choice(PAIRING_ALPHABET) for _ in range(3))
    right = "".join(secrets.choice(PAIRING_ALPHABET) for _ in range(3))
    return f"{left}-{right}"


def registration_url(dashboard_url: str, pairing_code: str, device_name: str = "") -> str:
    """대시보드의 Connect 기기 등록 페이지 주소를 만든다 (웹 AI 구독 연결이 아닌 PC 기기 등록 전용 경로)."""
    base = validate_dashboard_url(dashboard_url).rstrip("/")
    qs = urlencode({
        "code": pairing_code,
        "device": (device_name or platform.node())[:40],
        "connect_version": CONNECT_VERSION,
    })
    return f"{base}/connect/register?{qs}"


@dataclass
class InstallOptions:
    dashboard_url: str = "http://127.0.0.1:8000"
    install_dir: Path = field(default_factory=default_install_dir)
    data_dir: Path = field(default_factory=default_data_dir)
    device_name: str = field(default_factory=lambda: platform.node()[:40] or "내 PC")
    enable_autostart: bool = True
    create_desktop_shortcut: bool = True
    create_start_menu_shortcut: bool = True
    open_browser_for_pairing: bool = False
    pairing_code: str = field(default_factory=generate_pairing_code)


@dataclass
class InstallResult:
    install_dir: Path
    data_dir: Path
    copied_files: list[str]
    icon_path: Path
    providers: list[dict[str, Any]]
    pairing_code: str
    pairing_expires_in_s: int
    pairing_url: str
    autostart_enabled: bool
    desktop_shortcut: Optional[Path]
    start_menu_connect: Optional[Path]
    start_menu_dashboard: Optional[Path]


def copy_connect_files(source_connect_dir: Path, target_dir: Path) -> list[str]:
    """독립 Connect 모듈과 PC 공급자 점검 모듈(`provider_status.py`)을 설치 폴더에 배치한다."""
    source_connect_dir = Path(source_connect_dir).resolve()
    target_dir = Path(target_dir).resolve()
    pkg_dst = target_dir / "connect"
    pkg_dst.mkdir(parents=True, exist_ok=True)
    copied: list[str] = []

    for fname in CONNECT_RUNTIME_FILES:
        src = source_connect_dir / fname
        if src.is_file():
            dst = pkg_dst / fname
            if src != dst:
                shutil.copy2(src, dst)
            # 최상위 진입 스크립트 호환용 복사본
            if fname == "tray.py":
                top_tray = target_dir / "tray.py"
                if src != top_tray:
                    shutil.copy2(src, top_tray)
            copied.append(f"connect/{fname}")

    prov_src = source_connect_dir.parent / "worker" / "provider_status.py"
    if prov_src.is_file():
        worker_dst = target_dir / "worker"
        worker_dst.mkdir(parents=True, exist_ok=True)
        (worker_dst / "__init__.py").write_text("", encoding="utf-8")
        dst = worker_dst / "provider_status.py"
        if prov_src.resolve() != dst.resolve():
            shutil.copy2(prov_src, dst)
        copied.append("worker/provider_status.py")

    return copied


def run_install(
    opts: InstallOptions,
    *,
    source_dir: Path = HERE,
    probe_fn: Optional[Callable[..., list[dict[str, Any]]]] = None,
    reg_module: Optional[object] = None,
    desktop_override: Optional[Path] = None,
    start_menu_override: Optional[Path] = None,
    browser_opener: Optional[Callable[[str], bool]] = None,
    python_exe: Optional[str] = None,
) -> InstallResult:
    """Connect 4단계 설치 및 기기 등록 준비 파이프라인."""
    # 1/4: 주소·경로 검증
    url = validate_dashboard_url(opts.dashboard_url)
    target_dir = Path(opts.install_dir).resolve()
    state_dir = Path(opts.data_dir).resolve()
    state_dir.mkdir(parents=True, exist_ok=True)

    # 2/4: Connect 실행 모듈 및 다중 해상도 트레이 아이콘(16·20·24·32px) 설치
    copied = copy_connect_files(source_dir, target_dir)
    icons = export_icon_pack(target_dir / "icons")
    app_ico = icons["ico:app"]

    # 3/4: 이 PC의 AI 공급자 무호출(passive) 상태 점검
    checker = probe_fn or check_all
    providers = checker(active=False)

    # 4/4: 기기 등록 코드·상태 기록 + 자동 실행 + 바로가기('RD-AX 대시보드', 'RD-AX Connect')
    pair_code = opts.pairing_code or generate_pairing_code()
    pair_url = registration_url(url, pair_code, opts.device_name)

    state_payload = {
        "connect_version": CONNECT_VERSION,
        "dashboard_url": url,
        "install_dir": str(target_dir),
        "device_name": opts.device_name,
        "pairing_code": pair_code,
        "pairing_created_at": datetime.now(timezone.utc).replace(microsecond=0).isoformat(),
        "pairing_ttl_s": PAIRING_TTL_S,
        "installed_at": datetime.now(timezone.utc).replace(microsecond=0).isoformat(),
    }
    (state_dir / "connect_state.json").write_text(
        json.dumps(state_payload, ensure_ascii=False, indent=2), encoding="utf-8"
    )

    auto_applied = False
    if opts.enable_autostart:
        cmd = autostart_command(target_dir, python_exe=python_exe)
        auto_applied = set_autostart(True, cmd, reg_module=reg_module)
    else:
        set_autostart(False, "", reg_module=reg_module)

    shortcuts = install_shortcuts(
        install_dir=target_dir,
        dashboard_url=url,
        icon_path=app_ico,
        create_desktop_dashboard=opts.create_desktop_shortcut,
        create_start_menu=opts.create_start_menu_shortcut,
        desktop_override=desktop_override,
        start_menu_override=start_menu_override,
        python_exe=python_exe,
    )

    if opts.open_browser_for_pairing:
        open_dashboard(pair_url, opener=browser_opener)

    return InstallResult(
        install_dir=target_dir,
        data_dir=state_dir,
        copied_files=copied,
        icon_path=app_ico,
        providers=providers,
        pairing_code=pair_code,
        pairing_expires_in_s=PAIRING_TTL_S,
        pairing_url=pair_url,
        autostart_enabled=auto_applied,
        desktop_shortcut=shortcuts.desktop_dashboard,
        start_menu_connect=shortcuts.start_menu_connect,
        start_menu_dashboard=shortcuts.start_menu_dashboard,
    )


def run_uninstall(
    install_dir: Optional[Path] = None,
    data_dir: Optional[Path] = None,
    *,
    purge_data: bool = False,
    reg_module: Optional[object] = None,
    desktop_override: Optional[Path] = None,
    start_menu_override: Optional[Path] = None,
) -> dict[str, Any]:
    """자동 시작 해제, 바로가기 제거, 설치 폴더 삭제를 수행한다."""
    target = Path(install_dir or default_install_dir()).resolve()
    d_dir = Path(data_dir or default_data_dir()).resolve()
    set_autostart(False, "", reg_module=reg_module)
    removed_shortcuts = remove_shortcuts(
        desktop_override=desktop_override,
        start_menu_override=start_menu_override,
    )
    dir_removed = False
    if target.is_dir() and target != HERE.resolve() and target != ROOT.resolve():
        shutil.rmtree(target, ignore_errors=True)
        dir_removed = not target.exists()
    data_removed = False
    if purge_data and d_dir.is_dir() and d_dir != ROOT.resolve():
        shutil.rmtree(d_dir, ignore_errors=True)
        data_removed = not d_dir.exists()
    return {
        "install_dir": str(target),
        "dir_removed": dir_removed,
        "data_removed": data_removed,
        "removed_shortcuts": [str(p) for p in removed_shortcuts],
    }


def launch_wizard_gui(initial: InstallOptions) -> int:  # pragma: no cover - GUI 대화형 전용
    import tkinter as tk

    BG = "#0E0E11"
    S2 = "#141417"
    LINE = "#2E2E34"
    TX = "#E4E4E7"
    TX2 = "#A1A1AA"
    TX3 = "#71717A"
    OK = "#10B981"

    root = tk.Tk()
    root.title("RD-AX Connect 설치")
    root.geometry("420x480")
    root.resizable(False, False)
    root.configure(bg=BG)

    step_var = tk.IntVar(value=1)
    url_var = tk.StringVar(value=initial.dashboard_url)
    dev_var = tk.StringVar(value=initial.device_name)
    auto_var = tk.BooleanVar(value=initial.enable_autostart)
    desk_var = tk.BooleanVar(value=initial.create_desktop_shortcut)
    pair_code = initial.pairing_code or generate_pairing_code()
    created_mono = time.monotonic()
    installed_res: list[InstallResult] = []

    bar_frame = tk.Frame(root, bg=BG, padx=16, pady=12)
    bar_frame.pack(fill="x")
    bars = []
    for i in range(4):
        b = tk.Frame(bar_frame, bg=TX if i == 0 else LINE, height=3, width=90)
        b.pack(side="left", expand=True, fill="x", padx=(0 if i == 0 else 3, 0))
        bars.append(b)

    head_frame = tk.Frame(root, bg=BG, padx=16)
    head_frame.pack(fill="x")
    title_lbl = tk.Label(head_frame, text="", fg=TX, bg=BG, font=("Malgun Gothic", 12, "bold"), anchor="w")
    title_lbl.pack(side="left")
    step_lbl = tk.Label(head_frame, text="1 / 4", fg=TX3, bg=BG, font=("Consolas", 10), anchor="e")
    step_lbl.pack(side="right")

    desc_lbl = tk.Label(root, text="", fg=TX2, bg=BG, font=("Malgun Gothic", 9), wraplength=386, justify="left", anchor="w", padx=16, pady=6)
    desc_lbl.pack(fill="x")

    body = tk.Frame(root, bg=BG, padx=16, pady=8)
    body.pack(fill="both", expand=True)

    foot = tk.Frame(root, bg=BG, padx=16, pady=12)
    foot.pack(fill="x", side="bottom")

    def clear(frame: tk.Widget) -> None:
        for w in frame.winfo_children():
            w.destroy()

    def render_step() -> None:
        st = step_var.get()
        for i, b in enumerate(bars):
            b.configure(bg=TX if i < st else LINE)
        _, t_text, d_text = INSTALLER_STEPS[st - 1]
        title_lbl.configure(text=t_text)
        step_lbl.configure(text=f"{st} / 4")
        desc_lbl.configure(text=d_text)
        clear(body)
        clear(foot)

        if st == 1:
            tk.Label(body, text="RD-AX 웹 대시보드 주소", fg=TX2, bg=BG, font=("Malgun Gothic", 9)).pack(anchor="w", pady=(6, 2))
            tk.Entry(body, textvariable=url_var, bg=S2, fg=TX, insertbackground=TX, relief="flat", font=("Consolas", 10)).pack(fill="x", ipady=6)
            tk.Label(body, text="이 PC 표시 이름", fg=TX2, bg=BG, font=("Malgun Gothic", 9)).pack(anchor="w", pady=(14, 2))
            tk.Entry(body, textvariable=dev_var, bg=S2, fg=TX, insertbackground=TX, relief="flat", font=("Malgun Gothic", 10)).pack(fill="x", ipady=6)
            tk.Label(body, text=f"설치 경로: {initial.install_dir}", fg=TX3, bg=BG, font=("Consolas", 8), wraplength=386, justify="left").pack(anchor="w", pady=(16, 0))
            tk.Button(foot, text="취소", command=root.destroy, bg=S2, fg=TX2, relief="flat", padx=14, pady=5).pack(side="left")
            tk.Button(foot, text="다음 · 설치", command=do_install_and_next, bg="#F4F4F5", fg="#09090B", relief="flat", padx=16, pady=5).pack(side="right")

        elif st == 2:
            tk.Label(body, text="Connect 및 16·20·24·32px 트레이 아이콘 설치 완료", fg=OK, bg=BG, font=("Malgun Gothic", 10, "bold")).pack(anchor="w", pady=(12, 6))
            if installed_res:
                tk.Label(body, text=f"경로: {installed_res[0].install_dir}\n설치 항목: {len(installed_res[0].copied_files)}개", fg=TX2, bg=BG, justify="left", font=("Consolas", 9)).pack(anchor="w")
            tk.Button(foot, text="다음 · AI 도구 점검", command=lambda: (step_var.set(3), render_step()), bg="#F4F4F5", fg="#09090B", relief="flat", padx=16, pady=5).pack(side="right")

        elif st == 3:
            rows = installed_res[0].providers if installed_res else []
            for r in rows:
                row_f = tk.Frame(body, bg=S2, padx=10, pady=7)
                row_f.pack(fill="x", pady=3)
                name = LABELS.get(r["provider"], r["provider"])
                ver = r.get("version") or "미설치"
                auth = (r.get("auth") or {}).get("state", "unknown")
                tk.Label(row_f, text=f"{name} ({ver})", fg=TX, bg=S2, font=("Malgun Gothic", 9, "bold")).pack(side="left")
                tk.Label(row_f, text=auth, fg=OK if auth == "signed_in" else TX2, bg=S2, font=("Consolas", 9)).pack(side="right")
            tk.Button(foot, text="다음 · 기기 등록", command=lambda: (step_var.set(4), render_step()), bg="#F4F4F5", fg="#09090B", relief="flat", padx=16, pady=5).pack(side="right")

        elif st == 4:
            tk.Label(body, text=pair_code, fg=TX, bg=BG, font=("Consolas", 26, "bold"), pady=12).pack()
            rem = max(0, PAIRING_TTL_S - int(time.monotonic() - created_mono))
            tk.Label(body, text=f"10분 동안 유효 · {rem // 60:02d}:{rem % 60:02d} 남음", fg=TX3, bg=BG, font=("Consolas", 9)).pack()
            tk.Checkbutton(
                body, text="Windows 시작 시 Connect 자동 실행 (나중에 설정에서 변경)",
                variable=auto_var, command=apply_step4_toggles,
                fg=TX, bg=BG, selectcolor=S2, activebackground=BG, activeforeground=TX, font=("Malgun Gothic", 9),
            ).pack(anchor="w", pady=(14, 4))
            tk.Checkbutton(
                body, text=f"바탕화면에 '{DASHBOARD_SHORTCUT_NAME}' 바로가기",
                variable=desk_var, command=apply_step4_toggles,
                fg=TX, bg=BG, selectcolor=S2, activebackground=BG, activeforeground=TX, font=("Malgun Gothic", 9),
            ).pack(anchor="w", pady=2)

            def copy_code() -> None:
                root.clipboard_clear()
                root.clipboard_append(pair_code)

            def register_in_browser() -> None:
                apply_step4_toggles()
                open_dashboard(registration_url(url_var.get(), pair_code, dev_var.get()))
                root.destroy()

            tk.Button(foot, text="나중에", command=lambda: (apply_step4_toggles(), root.destroy()), bg=S2, fg=TX2, relief="flat", padx=12, pady=5).pack(side="left")
            tk.Button(foot, text="브라우저에서 등록", command=register_in_browser, bg="#F4F4F5", fg="#09090B", relief="flat", padx=14, pady=5).pack(side="right")
            tk.Button(foot, text="코드 복사", command=copy_code, bg=S2, fg=TX, relief="flat", padx=12, pady=5).pack(side="right", padx=6)

    def do_install_and_next() -> None:
        opts = InstallOptions(
            dashboard_url=url_var.get().strip(),
            install_dir=initial.install_dir,
            data_dir=initial.data_dir,
            device_name=dev_var.get().strip() or initial.device_name,
            enable_autostart=auto_var.get(),
            create_desktop_shortcut=desk_var.get(),
            pairing_code=pair_code,
        )
        res = run_install(opts)
        installed_res.clear()
        installed_res.append(res)
        step_var.set(2)
        render_step()

    def apply_step4_toggles() -> None:
        if not installed_res:
            return
        res = installed_res[0]
        cmd = autostart_command(res.install_dir)
        set_autostart(bool(auto_var.get()), cmd)
        if desk_var.get():
            install_shortcuts(
                install_dir=res.install_dir,
                dashboard_url=url_var.get().strip(),
                icon_path=res.icon_path,
                create_desktop_dashboard=True,
                create_start_menu=True,
            )

    render_step()
    root.mainloop()
    return 0


def main(argv: Optional[list[str]] = None) -> int:
    for stream in (sys.stdout, sys.stderr):
        try:
            stream.reconfigure(encoding="utf-8", errors="replace")  # type: ignore[attr-defined]
        except (AttributeError, ValueError):
            pass

    ap = argparse.ArgumentParser(description="RD-AX Connect 독립 설치기 및 기기 등록 마법사")
    ap.add_argument("--dashboard", default=os.getenv("RDAX_DASHBOARD_URL", "http://127.0.0.1:8000"))
    ap.add_argument("--install-dir", default="")
    ap.add_argument("--data-dir", default="")
    ap.add_argument("--device-name", default=platform.node()[:40] or "내 PC")
    ap.add_argument("--no-autostart", action="store_true")
    ap.add_argument("--no-desktop-shortcut", action="store_true")
    ap.add_argument("--open-browser", action="store_true")
    ap.add_argument("--headless", action="store_true")
    ap.add_argument("--json", action="store_true")
    ap.add_argument("--register-stage", action="store_true", help="NSIS 설치기가 파일 복사 후 4단계(기기 등록)만 띄울 때 사용")
    ap.add_argument("--uninstall", action="store_true")
    ap.add_argument("--purge-data", action="store_true")
    args = ap.parse_args(argv)

    target_dir = Path(args.install_dir) if args.install_dir else default_install_dir()
    state_dir = Path(args.data_dir) if args.data_dir else default_data_dir()

    if args.uninstall:
        out = run_uninstall(target_dir, state_dir, purge_data=args.purge_data)
        print(json.dumps(out, ensure_ascii=False, indent=2) if args.json else f"RD-AX Connect 제거 완료: {out['install_dir']}")
        return 0

    opts = InstallOptions(
        dashboard_url=args.dashboard,
        install_dir=target_dir,
        data_dir=state_dir,
        device_name=args.device_name,
        enable_autostart=not args.no_autostart,
        create_desktop_shortcut=not args.no_desktop_shortcut,
        open_browser_for_pairing=args.open_browser,
    )

    if args.headless or sys.platform != "win32":
        res = run_install(opts)
        if args.json:
            print(json.dumps({
                "install_dir": str(res.install_dir),
                "data_dir": str(res.data_dir),
                "copied_files": res.copied_files,
                "icon_path": str(res.icon_path),
                "pairing_code": res.pairing_code,
                "pairing_expires_in_s": res.pairing_expires_in_s,
                "pairing_url": res.pairing_url,
                "autostart_enabled": res.autostart_enabled,
                "desktop_shortcut": str(res.desktop_shortcut) if res.desktop_shortcut else None,
            }, ensure_ascii=False, indent=2))
        else:
            print(f"[1/4] 대시보드 확인: {opts.dashboard_url}")
            print(f"[2/4] Connect 설치 완료: {res.install_dir}")
            print(f"[3/4] 공급자 점검 완료: {len(res.providers)}개 공급자 (모델 호출 없음)")
            print(f"[4/4] 기기 등록 코드: {res.pairing_code} (10분 유효) → {res.pairing_url}")
        return 0

    return launch_wizard_gui(opts)


if __name__ == "__main__":
    sys.exit(main())
