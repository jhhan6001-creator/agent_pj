"""RD-AX Connect 독립 클라이언트 — Windows 바로가기(.lnk / .url) 및 로그인 자동 시작(HKCU\\...\\Run).

기준서 원칙:
- 웹 대시보드가 가입·승인·Connect 설치 파일(`RD-AX-Connect-Setup.exe`) 배포의 출발점이다.
- 설치 후에는 웹, Slack, PC 바로가기('RD-AX 대시보드', 'RD-AX Connect')로 접근한다.
- Connect에서도 기본 브라우저로 웹 대시보드를 연다 (크롬 확장 제외).
- 자동 시작은 관리자 권한이 필요 없는 사용자 레지스트리 `HKCU\\Software\\Microsoft\\Windows\\CurrentVersion\\Run`에
  사용자 선택으로 등록/해제한다.
"""
from __future__ import annotations

import os
import subprocess
import sys
import webbrowser
from dataclasses import dataclass
from pathlib import Path
from typing import Callable, Optional
from urllib.parse import urlparse

CONNECT_EXE_NAME = "RD-AX-Connect.exe"
CONNECT_SHORTCUT_NAME = "RD-AX Connect"
DASHBOARD_SHORTCUT_NAME = "RD-AX 대시보드"
RUN_VALUE_NAME = "RD-AX Connect"
RUN_KEY_PATH = r"Software\Microsoft\Windows\CurrentVersion\Run"
UNINSTALL_KEY_PATH = r"Software\Microsoft\Windows\CurrentVersion\Uninstall\RDAXConnect"
CREATE_NO_WINDOW = 0x08000000


def validate_dashboard_url(url: str) -> str:
    """기본 브라우저/바로가기에 넣을 대시보드 URL 검증 (http/https 만 허용, 제어문자 차단)."""
    clean = (url or "").strip()
    if not clean or any(ord(c) < 32 for c in clean) or any(c in clean for c in ('"', "'", "`", "\r", "\n")):
        raise ValueError("유효한 대시보드 주소(http/https)가 필요합니다.")
    parsed = urlparse(clean)
    if parsed.scheme not in ("http", "https") or not parsed.netloc:
        raise ValueError("대시보드 주소는 http:// 또는 https:// 로 시작해야 합니다.")
    return clean


def open_dashboard(url: str, opener: Optional[Callable[[str], bool]] = None) -> bool:
    """기본 브라우저로 RD-AX 웹 대시보드를 연다."""
    target = validate_dashboard_url(url)
    fn = opener or webbrowser.open
    return bool(fn(target))


def default_install_dir(local_appdata: Optional[Path] = None) -> Path:
    """관리자 권한이 필요 없는 사용자별 독립 설치 경로 (`%LOCALAPPDATA%\\Programs\\RD-AX Connect`)."""
    base = Path(local_appdata) if local_appdata else Path(
        os.environ.get("LOCALAPPDATA") or (Path.home() / "AppData" / "Local")
    )
    return base / "Programs" / "RD-AX Connect"


def default_data_dir(local_appdata: Optional[Path] = None) -> Path:
    """Connect 로컬 설정·기기 상태 폴더 (`%LOCALAPPDATA%\\RD-AX\\Connect`)."""
    base = Path(local_appdata) if local_appdata else Path(
        os.environ.get("LOCALAPPDATA") or (Path.home() / "AppData" / "Local")
    )
    return base / "RD-AX" / "Connect"


def pythonw_executable(py_exe: Optional[str] = None) -> str:
    exe = Path(py_exe or sys.executable)
    if sys.platform == "win32" and exe.name.lower() == "python.exe":
        cand = exe.with_name("pythonw.exe")
        if cand.is_file():
            return str(cand)
    return str(exe)


def resolve_launch_target(install_dir: Path, python_exe: Optional[str] = None) -> tuple[str, str]:
    """패키징된 독립 실행 파일(`RD-AX-Connect.exe`)이 있으면 그것을, 개발 모드면 `pythonw.exe -m connect.tray`를 반환."""
    install_dir = Path(install_dir).resolve()
    exe_cand = install_dir / CONNECT_EXE_NAME
    if exe_cand.is_file():
        return str(exe_cand), "--background"
    tray_py = install_dir / "tray.py"
    pyw = pythonw_executable(python_exe)
    if tray_py.is_file():
        return pyw, f'"{tray_py}" --background'
    return pyw, "-m connect.tray --background"


def autostart_command(install_dir: Path, python_exe: Optional[str] = None) -> str:
    """HKCU Run 에 등록할 창 없는 Connect 시작 명령줄."""
    target, args = resolve_launch_target(install_dir, python_exe)
    return f'"{target}" {args}'.strip()


def desktop_dir(home: Optional[Path] = None) -> Path:
    if home:
        return Path(home) / "Desktop"
    if sys.platform == "win32":
        userprofile = os.environ.get("USERPROFILE")
        if userprofile:
            return Path(userprofile) / "Desktop"
    return Path.home() / "Desktop"


def start_menu_dir(appdata: Optional[Path] = None) -> Path:
    base = Path(appdata) if appdata else Path(
        os.environ.get("APPDATA") or (Path.home() / "AppData" / "Roaming")
    )
    return base / "Microsoft" / "Windows" / "Start Menu" / "Programs" / "RD-AX"


def write_url_shortcut(dest_dir: Path, name: str, url: str, icon_path: Optional[Path] = None) -> Path:
    """Windows 표준 인터넷 바로가기(`.url`) 파일을 생성한다 (더블클릭 시 기본 브라우저로 대시보드 열림)."""
    target = validate_dashboard_url(url)
    dest_dir = Path(dest_dir)
    dest_dir.mkdir(parents=True, exist_ok=True)
    safe = name.replace("/", "_").replace("\\", "_").strip()
    out = dest_dir / f"{safe}.url"
    lines = ["[InternetShortcut]", f"URL={target}"]
    if icon_path and Path(icon_path).is_file():
        lines.append(f"IconFile={Path(icon_path).resolve()}")
        lines.append("IconIndex=0")
    out.write_text("\r\n".join(lines) + "\r\n", encoding="utf-8")
    return out


def _ps_quote(value: str) -> str:
    return "'" + value.replace("'", "''") + "'"


def create_lnk_shortcut(
    lnk_path: Path,
    *,
    target_path: str,
    arguments: str = "",
    working_dir: str = "",
    description: str = "",
    icon_path: Optional[Path] = None,
) -> Path:
    """Windows `WScript.Shell` COM 으로 `.lnk` 바로가기를 만든다. 비-Windows 환경에서는 메타 파일을 기록한다."""
    lnk_path = Path(lnk_path)
    lnk_path.parent.mkdir(parents=True, exist_ok=True)
    if sys.platform != "win32":
        lnk_path.write_text(
            f"Target={target_path}\nArguments={arguments}\nWorkingDirectory={working_dir}\n"
            f"Description={description}\nIcon={icon_path or ''}\n",
            encoding="utf-8",
        )
        return lnk_path

    icon_loc = f"{Path(icon_path).resolve()},0" if icon_path and Path(icon_path).is_file() else f"{target_path},0"
    script = (
        "$ws = New-Object -ComObject WScript.Shell; "
        f"$s = $ws.CreateShortcut({_ps_quote(str(lnk_path.resolve()))}); "
        f"$s.TargetPath = {_ps_quote(target_path)}; "
        f"$s.Arguments = {_ps_quote(arguments)}; "
        f"$s.WorkingDirectory = {_ps_quote(working_dir)}; "
        f"$s.Description = {_ps_quote(description)}; "
        f"$s.IconLocation = {_ps_quote(icon_loc)}; "
        "$s.Save()"
    )
    subprocess.run(
        ["powershell.exe", "-NoProfile", "-NonInteractive", "-Command", script],
        check=True,
        capture_output=True,
        timeout=15,
        creationflags=CREATE_NO_WINDOW,
    )
    return lnk_path


def set_autostart(enabled: bool, command: str = "", *, reg_module: Optional[object] = None) -> bool:
    """Windows 로그인 시 자동 실행(`HKCU\\Software\\Microsoft\\Windows\\CurrentVersion\\Run`)을 켜거나 끈다."""
    winreg = reg_module
    if winreg is None:
        if sys.platform != "win32":
            return False
        import winreg as _winreg  # type: ignore[import-not-found]
        winreg = _winreg

    key = winreg.CreateKey(winreg.HKEY_CURRENT_USER, RUN_KEY_PATH)  # type: ignore[attr-defined]
    try:
        if enabled:
            if not command.strip():
                raise ValueError("자동 실행 명령이 비어 있습니다.")
            winreg.SetValueEx(key, RUN_VALUE_NAME, 0, winreg.REG_SZ, command)  # type: ignore[attr-defined]
        else:
            try:
                winreg.DeleteValue(key, RUN_VALUE_NAME)  # type: ignore[attr-defined]
            except FileNotFoundError:
                pass
    finally:
        winreg.CloseKey(key)  # type: ignore[attr-defined]
    return enabled


def get_autostart(*, reg_module: Optional[object] = None) -> Optional[str]:
    winreg = reg_module
    if winreg is None:
        if sys.platform != "win32":
            return None
        import winreg as _winreg  # type: ignore[import-not-found]
        winreg = _winreg

    try:
        key = winreg.OpenKey(winreg.HKEY_CURRENT_USER, RUN_KEY_PATH, 0, winreg.KEY_READ)  # type: ignore[attr-defined]
    except FileNotFoundError:
        return None
    try:
        val, _kind = winreg.QueryValueEx(key, RUN_VALUE_NAME)  # type: ignore[attr-defined]
        return str(val) if val else None
    except FileNotFoundError:
        return None
    finally:
        winreg.CloseKey(key)  # type: ignore[attr-defined]


@dataclass
class ShortcutBundle:
    desktop_dashboard: Optional[Path] = None
    start_menu_connect: Optional[Path] = None
    start_menu_dashboard: Optional[Path] = None


def install_shortcuts(
    *,
    install_dir: Path,
    dashboard_url: str,
    icon_path: Optional[Path] = None,
    create_desktop_dashboard: bool = True,
    create_start_menu: bool = True,
    desktop_override: Optional[Path] = None,
    start_menu_override: Optional[Path] = None,
    python_exe: Optional[str] = None,
) -> ShortcutBundle:
    """설치 4단계 선택 항목에 맞춰 바탕화면('RD-AX 대시보드') 및 시작 메뉴 바로가기를 생성한다."""
    install_dir = Path(install_dir).resolve()
    url = validate_dashboard_url(dashboard_url)
    out = ShortcutBundle()

    if create_desktop_dashboard:
        desk = Path(desktop_override) if desktop_override else desktop_dir()
        out.desktop_dashboard = write_url_shortcut(desk, DASHBOARD_SHORTCUT_NAME, url, icon_path)

    if create_start_menu:
        smenu = Path(start_menu_override) if start_menu_override else start_menu_dir()
        smenu.mkdir(parents=True, exist_ok=True)
        out.start_menu_dashboard = write_url_shortcut(smenu, DASHBOARD_SHORTCUT_NAME, url, icon_path)
        target, args = resolve_launch_target(install_dir, python_exe)
        out.start_menu_connect = create_lnk_shortcut(
            smenu / f"{CONNECT_SHORTCUT_NAME}.lnk",
            target_path=target,
            arguments=args.replace(" --background", ""),
            working_dir=str(install_dir),
            description="RD-AX Connect — 내 PC AI 도구 연결 및 실행 승인",
            icon_path=icon_path,
        )
    return out


def remove_shortcuts(
    *,
    desktop_override: Optional[Path] = None,
    start_menu_override: Optional[Path] = None,
) -> list[Path]:
    removed: list[Path] = []
    desk = Path(desktop_override) if desktop_override else desktop_dir()
    smenu = Path(start_menu_override) if start_menu_override else start_menu_dir()
    for p in (
        desk / f"{DASHBOARD_SHORTCUT_NAME}.url",
        smenu / f"{DASHBOARD_SHORTCUT_NAME}.url",
        smenu / f"{CONNECT_SHORTCUT_NAME}.lnk",
    ):
        if p.exists():
            try:
                p.unlink()
                removed.append(p)
            except OSError:
                pass
    if smenu.exists():
        try:
            smenu.rmdir()
        except OSError:
            pass
    return removed
