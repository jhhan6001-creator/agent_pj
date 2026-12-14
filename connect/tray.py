"""RD-AX Connect 독립 클라이언트 — Windows 시스템 트레이(① 4상태 아이콘 · ② 우클릭 메뉴 · 진단 내보내기).

기준 문서:
- PROJECT_CONTEXT.md:
  - "웹 대시보드가 가입, 회사 로그인, 관리자 승인, 계정과 권한, 설치 파일 배포의 출발점이다."
  - "승인받은 사용자가 개인 PC 연동을 원할 때 Connect를 설치한다. 이후 웹, Slack, PC 바로가기로 접근한다."
  - "Connect에서도 기본 브라우저로 대시보드를 연다."
  - "개인 AI 인증은 PC에서 관리한다."
- docs/CONNECT_UX_PROPOSAL.md:
  - ① 트레이 아이콘 4상태 (16·20·24·32px 단색 글리프 + 상태 점, '작업 중' 명도 호흡 2.4s,
    Windows `SPI_GETCLIENTAREAANIMATION` 꺼짐 시 애니메이션 중지)
  - ② 트레이 우클릭 메뉴:
      1줄 상태 요약 (`연결됨 · 김연구 · 개발PC-01 · 2분 전 확인` 형태)
      ───────────────
      대시보드 열기 (기본 브라우저)
      연결 상태 보기…
      실행 승인 요청 (N건)
      ───────────────
      일시 중지 › 1시간 · 오늘 · 다시 켤 때까지 / 다시 켜기
      설정…
      도움말과 진단 기록 내보내기
      ───────────────
      Connect <버전> · 최신
      종료

* 주의: 웹에서 AI 구독을 연결하는 경로를 사용하지 않는다. 모든 AI 도구 설치·로그인 상태는
  이 PC에서 공식 명령(`worker/provider_status.py`)으로만 점검한다.
"""
from __future__ import annotations

import argparse
import json
import math
import os
import platform
import sys
import tempfile
import threading
import time
from dataclasses import dataclass, field
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any, Callable, Optional

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from connect import CONNECT_VERSION  # noqa: E402
from connect.icons import (  # noqa: E402
    STATE_LABELS,
    TrayState,
    build_ico,
    export_icon_pack,
    resolve_tray_state,
    tray_tooltip,
)
from connect.shortcuts import (  # noqa: E402
    autostart_command,
    default_data_dir,
    default_install_dir,
    get_autostart,
    open_dashboard,
    set_autostart,
)
from worker.provider_status import build_report, check_all, scrub  # noqa: E402

PASSIVE_INTERVAL_S = 1800.0   # 계약안 4장: passive 점검 30분마다 (모델 호출 없음)
ACTIVE_COOLDOWN_S = 60.0      # 계약안 4장: active '다시 확인' 1분에 1회 제한
BREATHE_PERIOD_S = 2.4        # 모션 기준 5장: '작업 중' 2.4초 호흡 (1 → 0.35 → 1)

CMD_STATUS_SUMMARY = 1000
CMD_OPEN_DASHBOARD = 1001
CMD_OPEN_STATUS = 1002
CMD_OPEN_APPROVALS = 1003
CMD_PAUSE_1H = 1011
CMD_PAUSE_TODAY = 1012
CMD_PAUSE_UNTIL_RESUME = 1013
CMD_RESUME = 1014
CMD_RECHECK_ACTIVE = 1015
CMD_TOGGLE_AUTOSTART = 1020
CMD_OPEN_SETTINGS = 1021
CMD_EXPORT_DIAG = 1022
CMD_VERSION_INFO = 1030
CMD_EXIT = 1099


@dataclass
class MenuItemSpec:
    id: int
    label: str
    enabled: bool = True
    checked: bool = False
    separator_before: bool = False
    children: list["MenuItemSpec"] = field(default_factory=list)


def windows_animations_enabled() -> bool:
    """Windows '애니메이션 효과'(`SPI_GETCLIENTAREAANIMATION = 0x1042`) 확인."""
    if sys.platform != "win32":
        return True
    try:
        import ctypes
        val = ctypes.c_int(1)
        ok = ctypes.windll.user32.SystemParametersInfoW(0x1042, 0, ctypes.byref(val), 0)
        return bool(val.value) if ok else True
    except Exception:  # noqa: BLE001
        return True


def breathe_opacity(elapsed_s: float, *, animations_enabled: bool = True) -> float:
    """모션 기준(docs/CONNECT_UX_PROPOSAL.md 5장): 2.4s 주기 명도 호흡(1.0 → 0.35 → 1.0), 깜빡임 금지."""
    if not animations_enabled:
        return 1.0
    phase = (elapsed_s % BREATHE_PERIOD_S) / BREATHE_PERIOD_S
    wave = 0.5 * (1.0 + math.cos(2.0 * math.pi * phase))
    return round(0.35 + 0.65 * wave, 3)


def _ago_short(ts_epoch: Optional[float], now_epoch: Optional[float] = None) -> str:
    if not ts_epoch:
        return "미확인"
    now_v = now_epoch if now_epoch is not None else time.time()
    diff = max(0, int(now_v - ts_epoch))
    if diff < 60:
        return "방금 확인"
    if diff < 3600:
        return f"{diff // 60}분 전 확인"
    return f"{diff // 3600}시간 전 확인"


class ConnectTrayController:
    """트레이 상태·우클릭 메뉴·일시 중지·PC 공급자 점검·진단 내보내기 상태 머신.

    Codex가 구현하는 ③ 상태 창(400×560, 탭: 연결 상태·승인·기록·설정)과 `on_open_window(tab)` 콜백으로 결합한다.
    """

    def __init__(
        self,
        *,
        dashboard_url: str = "http://127.0.0.1:8000",
        device_name: str = "",
        user_label: str = "",
        install_dir: Optional[Path] = None,
        data_dir: Optional[Path] = None,
        state_file: Optional[Path] = None,
        probe_fn: Optional[Callable[..., list[dict[str, Any]]]] = None,
        browser_opener: Optional[Callable[[str], bool]] = None,
        on_open_window: Optional[Callable[[str], None]] = None,
    ) -> None:
        self.dashboard_url = dashboard_url.rstrip("/")
        self.device_name = device_name or platform.node()[:40] or "내 PC"
        self.user_label = user_label
        self.install_dir = Path(install_dir or default_install_dir()).resolve()
        self.data_dir = Path(data_dir or default_data_dir()).resolve()
        self.state_file = Path(state_file) if state_file else (self.data_dir / "connect_state.json")
        self._probe_fn = probe_fn or check_all
        self._browser_opener = browser_opener
        self._on_open_window = on_open_window

        self.server_online: bool = True
        self.account_suspended: bool = False
        self.running_jobs: int = 0
        self.pending_approvals: int = 0
        self.pause_until: Optional[float] = None
        self.providers: list[dict[str, Any]] = []
        self.last_checked_epoch: Optional[float] = None
        self.last_active_epoch: float = 0.0
        self._lock = threading.RLock()
        self.load_local_state()

    def load_local_state(self) -> None:
        if not self.state_file.is_file():
            return
        try:
            data = json.loads(self.state_file.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            return
        if isinstance(data.get("dashboard_url"), str) and data["dashboard_url"].strip():
            self.dashboard_url = data["dashboard_url"].strip().rstrip("/")
        if isinstance(data.get("device_name"), str) and data["device_name"].strip():
            self.device_name = data["device_name"].strip()[:40]
        if isinstance(data.get("user_label"), str):
            self.user_label = data["user_label"].strip()[:40]
        pu = data.get("pause_until")
        if pu == "inf":
            self.pause_until = float("inf")
        elif isinstance(pu, (int, float)) and pu > time.time():
            self.pause_until = float(pu)

    def save_local_state(self) -> None:
        try:
            self.state_file.parent.mkdir(parents=True, exist_ok=True)
            pu: Any = None
            if self.pause_until is not None:
                pu = "inf" if math.isinf(self.pause_until) else self.pause_until
            payload = {
                "dashboard_url": self.dashboard_url,
                "device_name": self.device_name,
                "user_label": self.user_label,
                "pause_until": pu,
                "updated_at": datetime.now(timezone.utc).replace(microsecond=0).isoformat(),
            }
            self.state_file.write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")
        except OSError:
            pass

    def is_paused(self, now_epoch: Optional[float] = None) -> bool:
        with self._lock:
            if self.pause_until is None:
                return False
            if math.isinf(self.pause_until):
                return True
            now_v = now_epoch if now_epoch is not None else time.time()
            if now_v >= self.pause_until:
                self.pause_until = None
                return False
            return True

    def pause(self, mode: str, *, now_dt: Optional[datetime] = None) -> None:
        now_local = now_dt or datetime.now().astimezone()
        with self._lock:
            if mode == "1h":
                self.pause_until = (now_local + timedelta(hours=1)).timestamp()
            elif mode == "today":
                tomorrow = (now_local + timedelta(days=1)).replace(hour=0, minute=0, second=0, microsecond=0)
                self.pause_until = tomorrow.timestamp()
            elif mode == "until_resume":
                self.pause_until = float("inf")
            elif mode == "off":
                self.pause_until = None
            else:
                raise ValueError(f"알 수 없는 일시 중지 모드: {mode}")
            self.save_local_state()

    @property
    def tray_state(self) -> TrayState:
        return resolve_tray_state(
            server_online=self.server_online,
            paused=self.is_paused(),
            account_suspended=self.account_suspended,
            running_jobs=self.running_jobs,
            pending_approvals=self.pending_approvals,
            providers=self.providers,
        )

    def status_headline(self, now_epoch: Optional[float] = None) -> str:
        st = self.tray_state
        label = "일시 중지됨" if self.is_paused(now_epoch) else STATE_LABELS[st]
        meta = [p for p in (self.user_label, self.device_name, _ago_short(self.last_checked_epoch, now_epoch)) if p]
        return f"{label} · " + " · ".join(meta) if meta else label

    def tooltip(self, now_epoch: Optional[float] = None) -> str:
        st = self.tray_state
        extra = "일시 중지" if self.is_paused(now_epoch) else _ago_short(self.last_checked_epoch, now_epoch)
        if self.pending_approvals > 0:
            extra = f"승인 대기 {self.pending_approvals}건 · {extra}"
        return tray_tooltip(st, device_name=self.device_name, summary=extra)

    def refresh_providers(self, *, active: bool = False, now_mono: Optional[float] = None) -> tuple[bool, str]:
        """PC 로컬 AI 공급자 상태 점검. active=True('다시 확인')는 1분 1회로 제한한다."""
        mono = now_mono if now_mono is not None else time.monotonic()
        with self._lock:
            if active and self.last_active_epoch > 0 and (mono - self.last_active_epoch) < ACTIVE_COOLDOWN_S:
                remain = int(math.ceil(ACTIVE_COOLDOWN_S - (mono - self.last_active_epoch)))
                return False, f"다시 확인은 1분에 한 번만 실행할 수 있습니다. ({remain}초 후 재시도)"
            if active:
                self.last_active_epoch = mono
        rows = self._probe_fn(active=active)
        with self._lock:
            self.providers = rows
            self.last_checked_epoch = time.time()
        return True, "이 PC의 AI 도구 연결 상태를 갱신했습니다."

    def build_menu(self, *, autostart_on: Optional[bool] = None, now_epoch: Optional[float] = None) -> list[MenuItemSpec]:
        """시안 ②(docs/mockups/connect_ux.html) 트레이 우클릭 메뉴."""
        paused = self.is_paused(now_epoch)
        auto_checked = bool(get_autostart()) if autostart_on is None else autostart_on
        approval_label = (
            f"실행 승인 요청 ({self.pending_approvals}건)"
            if self.pending_approvals > 0
            else "실행 승인 요청 (0건)"
        )
        pause_children = [
            MenuItemSpec(CMD_PAUSE_1H, "1시간"),
            MenuItemSpec(CMD_PAUSE_TODAY, "오늘"),
            MenuItemSpec(CMD_PAUSE_UNTIL_RESUME, "다시 켤 때까지"),
        ]
        if paused:
            pause_children.insert(0, MenuItemSpec(CMD_RESUME, "지금 다시 켜기", checked=True))

        return [
            MenuItemSpec(CMD_STATUS_SUMMARY, self.status_headline(now_epoch), enabled=False),
            MenuItemSpec(CMD_OPEN_DASHBOARD, "대시보드 열기\t기본 브라우저", separator_before=True),
            MenuItemSpec(CMD_OPEN_STATUS, "연결 상태 보기…"),
            MenuItemSpec(CMD_OPEN_APPROVALS, approval_label, enabled=self.pending_approvals > 0),
            MenuItemSpec(
                0,
                "일시 중지 (켜짐)" if paused else "일시 중지",
                separator_before=True,
                checked=paused,
                children=pause_children,
            ),
            MenuItemSpec(
                0,
                "설정…",
                children=[
                    MenuItemSpec(CMD_TOGGLE_AUTOSTART, "Windows 시작 시 Connect 자동 실행", checked=auto_checked),
                    MenuItemSpec(CMD_RECHECK_ACTIVE, "AI 도구 상태 지금 다시 확인"),
                    MenuItemSpec(CMD_OPEN_SETTINGS, "Connect 설정 창 열기…"),
                ],
            ),
            MenuItemSpec(CMD_EXPORT_DIAG, "도움말과 진단 기록 내보내기"),
            MenuItemSpec(CMD_VERSION_INFO, f"Connect {CONNECT_VERSION} · 최신", enabled=False, separator_before=True),
            MenuItemSpec(CMD_EXIT, "종료"),
        ]

    def export_diagnostics(self, out_dir: Optional[Path] = None) -> Path:
        """이메일·토큰·개인 대화를 제거한 진단 JSON 파일을 내보낸다 (계약안 5장 개인정보 규칙 준수)."""
        target_dir = Path(out_dir) if out_dir else (self.data_dir / "diagnostics")
        target_dir.mkdir(parents=True, exist_ok=True)
        stamp = datetime.now().strftime("%Y%m%d_%H%M%S")
        out_path = target_dir / f"rdax_connect_diag_{stamp}.json"

        rows = self.providers or self._probe_fn(active=False)
        report = build_report(rows, device_id=scrub(self.device_name, 40), connect_version=CONNECT_VERSION)
        safe_payload = {
            "exported_at": datetime.now(timezone.utc).replace(microsecond=0).isoformat(),
            "connect_version": CONNECT_VERSION,
            "tray_state": self.tray_state,
            "paused": self.is_paused(),
            "server_online": self.server_online,
            "dashboard_origin": scrub(self.dashboard_url, 120),
            "autostart_enabled": bool(get_autostart()),
            "report": json.loads(scrub(json.dumps(report, ensure_ascii=False), limit=20000)),
        }
        out_path.write_text(json.dumps(safe_payload, ensure_ascii=False, indent=2), encoding="utf-8")
        return out_path

    def handle_command(self, cmd_id: int) -> dict[str, Any]:
        if cmd_id == CMD_OPEN_DASHBOARD:
            open_dashboard(self.dashboard_url, opener=self._browser_opener)
            return {"ok": True, "action": "open_dashboard", "url": self.dashboard_url}
        if cmd_id in (CMD_OPEN_STATUS, CMD_OPEN_APPROVALS, CMD_OPEN_SETTINGS):
            tab = {CMD_OPEN_STATUS: "status", CMD_OPEN_APPROVALS: "approvals", CMD_OPEN_SETTINGS: "settings"}[cmd_id]
            if self._on_open_window is not None:
                self._on_open_window(tab)
            return {"ok": True, "action": f"open_{tab}", "tab": tab}
        if cmd_id == CMD_PAUSE_1H:
            self.pause("1h")
            return {"ok": True, "action": "pause_1h"}
        if cmd_id == CMD_PAUSE_TODAY:
            self.pause("today")
            return {"ok": True, "action": "pause_today"}
        if cmd_id == CMD_PAUSE_UNTIL_RESUME:
            self.pause("until_resume")
            return {"ok": True, "action": "pause_until_resume"}
        if cmd_id == CMD_RESUME:
            self.pause("off")
            return {"ok": True, "action": "resume"}
        if cmd_id == CMD_RECHECK_ACTIVE:
            ok, msg = self.refresh_providers(active=True)
            return {"ok": ok, "action": "recheck", "message": msg}
        if cmd_id == CMD_TOGGLE_AUTOSTART:
            cur = bool(get_autostart())
            cmd = autostart_command(self.install_dir)
            set_autostart(not cur, cmd)
            return {"ok": True, "action": "toggle_autostart", "enabled": not cur}
        if cmd_id == CMD_EXPORT_DIAG:
            path = self.export_diagnostics()
            return {"ok": True, "action": "export_diag", "path": str(path)}
        if cmd_id == CMD_EXIT:
            return {"ok": True, "action": "exit"}
        return {"ok": False, "action": "noop"}


class Win32TrayHost:  # pragma: no cover - 실 Windows GUI 세션 전용
    WM_DESTROY = 0x0002
    WM_TIMER = 0x0113
    WM_USER = 0x0400
    WM_TRAY = WM_USER + 20
    WM_LBUTTONUP = 0x0202
    WM_RBUTTONUP = 0x0205
    WM_CONTEXTMENU = 0x007B

    NIM_ADD = 0x00000000
    NIM_MODIFY = 0x00000001
    NIM_DELETE = 0x00000002
    NIF_MESSAGE = 0x00000001
    NIF_ICON = 0x00000002
    NIF_TIP = 0x00000004

    IMAGE_ICON = 1
    LR_LOADFROMFILE = 0x0010
    LR_DEFAULTSIZE = 0x0040

    MF_STRING = 0x0000
    MF_GRAYED = 0x0001
    MF_CHECKED = 0x0008
    MF_POPUP = 0x0010
    MF_SEPARATOR = 0x0800
    TPM_RIGHTBUTTON = 0x0002
    TPM_RETURNCMD = 0x0100

    TIMER_PASSIVE = 1
    TIMER_BREATHE = 2

    def __init__(self, controller: ConnectTrayController) -> None:
        if sys.platform != "win32":
            raise RuntimeError("Win32TrayHost 는 Windows 에서만 실행할 수 있습니다.")
        self.ctrl = controller
        self.icon_dir = Path(tempfile.gettempdir()) / "rdax_connect_icons"
        export_icon_pack(self.icon_dir)
        self._breathe_frames: list[Path] = []
        for idx in range(8):
            op = breathe_opacity(idx * (BREATHE_PERIOD_S / 8.0), animations_enabled=True)
            fp = self.icon_dir / f"rdax_connect_running_f{idx}.ico"
            fp.write_bytes(build_ico("running", dot_opacity=op))
            self._breathe_frames.append(fp)
        self._started = time.monotonic()
        self.hwnd: Any = None
        self._hicon_cache: dict[str, Any] = {}

    def _load_hicon(self, path: Path) -> Any:
        import ctypes
        key = str(path)
        if key not in self._hicon_cache:
            self._hicon_cache[key] = ctypes.windll.user32.LoadImageW(
                None, key, self.IMAGE_ICON, 0, 0, self.LR_LOADFROMFILE | self.LR_DEFAULTSIZE
            )
        return self._hicon_cache[key]

    def _current_icon_path(self) -> Path:
        st = self.ctrl.tray_state
        if st == "running" and windows_animations_enabled():
            idx = int(((time.monotonic() - self._started) % BREATHE_PERIOD_S) / (BREATHE_PERIOD_S / 8.0)) % 8
            return self._breathe_frames[idx]
        return self.icon_dir / f"rdax_connect_{st}.ico"

    def _notify_icon(self, action: int) -> None:
        import ctypes
        from ctypes import wintypes

        class NOTIFYICONDATAW(ctypes.Structure):
            _fields_ = [
                ("cbSize", wintypes.DWORD),
                ("hWnd", wintypes.HWND),
                ("uID", wintypes.UINT),
                ("uFlags", wintypes.UINT),
                ("uCallbackMessage", wintypes.UINT),
                ("hIcon", wintypes.HICON),
                ("szTip", wintypes.WCHAR * 128),
            ]

        nid = NOTIFYICONDATAW()
        nid.cbSize = ctypes.sizeof(NOTIFYICONDATAW)
        nid.hWnd = self.hwnd
        nid.uID = 1
        nid.uFlags = self.NIF_MESSAGE | self.NIF_ICON | self.NIF_TIP
        nid.uCallbackMessage = self.WM_TRAY
        nid.hIcon = self._load_hicon(self._current_icon_path())
        nid.szTip = self.ctrl.tooltip()[:127]
        ctypes.windll.shell32.Shell_NotifyIconW(action, ctypes.byref(nid))

    def _build_hmenu(self, specs: list[MenuItemSpec]) -> Any:
        import ctypes
        user32 = ctypes.windll.user32
        menu = user32.CreatePopupMenu()
        for item in specs:
            if item.separator_before:
                user32.AppendMenuW(menu, self.MF_SEPARATOR, 0, None)
            flags = self.MF_STRING
            if not item.enabled:
                flags |= self.MF_GRAYED
            if item.checked:
                flags |= self.MF_CHECKED
            if item.children:
                sub = self._build_hmenu(item.children)
                user32.AppendMenuW(menu, flags | self.MF_POPUP, sub, item.label)
            else:
                user32.AppendMenuW(menu, flags, item.id, item.label)
        return menu

    def _show_context_menu(self) -> None:
        import ctypes
        from ctypes import wintypes
        user32 = ctypes.windll.user32
        pt = wintypes.POINT()
        user32.GetCursorPos(ctypes.byref(pt))
        user32.SetForegroundWindow(self.hwnd)
        menu = self._build_hmenu(self.ctrl.build_menu())
        try:
            cmd = user32.TrackPopupMenu(menu, self.TPM_RIGHTBUTTON | self.TPM_RETURNCMD, pt.x, pt.y, 0, self.hwnd, None)
            if cmd:
                res = self.ctrl.handle_command(int(cmd))
                if res.get("action") == "exit":
                    user32.DestroyWindow(self.hwnd)
                else:
                    self._notify_icon(self.NIM_MODIFY)
        finally:
            user32.DestroyMenu(menu)

    def run(self) -> int:
        import ctypes
        from ctypes import wintypes

        user32 = ctypes.windll.user32
        kernel32 = ctypes.windll.kernel32
        WNDPROC = ctypes.WINFUNCTYPE(ctypes.c_longlong, wintypes.HWND, wintypes.UINT, wintypes.WPARAM, wintypes.LPARAM)

        def wnd_proc(hwnd: Any, msg: int, wparam: int, lparam: int) -> int:
            if msg == self.WM_TRAY:
                ev = lparam & 0xFFFF
                if ev == self.WM_LBUTTONUP:
                    self.ctrl.handle_command(CMD_OPEN_STATUS)
                    return 0
                if ev in (self.WM_RBUTTONUP, self.WM_CONTEXTMENU):
                    self._show_context_menu()
                    return 0
            elif msg == self.WM_TIMER:
                if wparam == self.TIMER_PASSIVE:
                    threading.Thread(target=self._bg_probe, daemon=True).start()
                elif wparam == self.TIMER_BREATHE and self.ctrl.tray_state == "running":
                    self._notify_icon(self.NIM_MODIFY)
                return 0
            elif msg == self.WM_DESTROY:
                self._notify_icon(self.NIM_DELETE)
                user32.PostQuitMessage(0)
                return 0
            return user32.DefWindowProcW(hwnd, msg, wparam, lparam)

        self._wnd_proc_ref = WNDPROC(wnd_proc)

        class WNDCLASSW(ctypes.Structure):
            _fields_ = [
                ("style", wintypes.UINT),
                ("lpfnWndProc", WNDPROC),
                ("cbClsExtra", ctypes.c_int),
                ("cbWndExtra", ctypes.c_int),
                ("hInstance", wintypes.HINSTANCE),
                ("hIcon", wintypes.HICON),
                ("hCursor", wintypes.HANDLE),
                ("hbrBackground", wintypes.HBRUSH),
                ("lpszMenuName", wintypes.LPCWSTR),
                ("lpszClassName", wintypes.LPCWSTR),
            ]

        hinst = kernel32.GetModuleHandleW(None)
        cls_name = "RDAXConnectTrayWindow"
        wc = WNDCLASSW(0, self._wnd_proc_ref, 0, 0, hinst, None, None, None, None, cls_name)
        user32.RegisterClassW(ctypes.byref(wc))
        self.hwnd = user32.CreateWindowExW(0, cls_name, "RD-AX Connect", 0, 0, 0, 0, 0, None, None, hinst, None)

        threading.Thread(target=self._bg_probe, daemon=True).start()
        self._notify_icon(self.NIM_ADD)
        user32.SetTimer(self.hwnd, self.TIMER_PASSIVE, int(PASSIVE_INTERVAL_S * 1000), None)
        user32.SetTimer(self.hwnd, self.TIMER_BREATHE, 300, None)

        msg = wintypes.MSG()
        while user32.GetMessageW(ctypes.byref(msg), None, 0, 0) > 0:
            user32.TranslateMessage(ctypes.byref(msg))
            user32.DispatchMessageW(ctypes.byref(msg))
        return 0

    def _bg_probe(self) -> None:
        try:
            self.ctrl.refresh_providers(active=False)
            if self.hwnd:
                self._notify_icon(self.NIM_MODIFY)
        except Exception:  # noqa: BLE001
            pass


def main(argv: Optional[list[str]] = None) -> int:
    ap = argparse.ArgumentParser(description="RD-AX Connect 독립 클라이언트 시스템 트레이")
    ap.add_argument("--dashboard", default=os.getenv("RDAX_DASHBOARD_URL", "http://127.0.0.1:8000"))
    ap.add_argument("--device-name", default=os.getenv("RDAX_DEVICE_NAME", ""))
    ap.add_argument("--user-label", default=os.getenv("RDAX_USER_LABEL", ""))
    ap.add_argument("--background", action="store_true", help="로그인 시 창 없는 자동 실행 모드")
    ap.add_argument("--export-icons", default="", help="아이콘 팩(.ico/.svg)만 지정 폴더에 생성하고 종료")
    ap.add_argument("--export-diag", action="store_true", help="진단 기록 JSON만 내보내고 종료")
    args = ap.parse_args(argv)

    if args.export_icons:
        written = export_icon_pack(Path(args.export_icons))
        print(f"아이콘 {len(written)}개 생성 완료: {args.export_icons}")
        return 0

    ctrl = ConnectTrayController(
        dashboard_url=args.dashboard,
        device_name=args.device_name,
        user_label=args.user_label,
    )
    if args.export_diag:
        out = ctrl.export_diagnostics()
        print(str(out))
        return 0

    host = Win32TrayHost(ctrl)
    return host.run()


if __name__ == "__main__":
    sys.exit(main())
