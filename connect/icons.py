"""RD-AX Connect 4상태 트레이 아이콘(16·20·24·32px) 및 Windows `.ico`·SVG 글리프 생성기.

기준 문서: docs/CONNECT_UX_PROPOSAL.md (① 트레이 아이콘 4상태, 6장 Antigravity 합의 항목)
- 대시보드 hairline 모노크롬 토큰 + 상태색 4개:
  - connected    (#10B981, 에메랄드 점 + 실선 사각 글리프)
  - running      (#3B82F6, 블루 점 + 실선 사각 글리프; 2.4s 호흡 프레임 지원)
  - needs_action (#F59E0B, 앰버 점 + 실선 사각 글리프: 로그인 만료·실행 승인 대기·한도 80%↑)
  - error        (#EF4444, 레드 점 + 실선 사각 글리프)
  - disconnected (점선 회색 #71717A 외곽 글리프 — 색만으로 구분하지 않도록 모양 변경)

외부 이미지 라이브러리 없이 Python 표준 라이브러리(`zlib`, `struct`)만으로
PNG 프레임과 다중 해상도(16·20·24·32px) Windows `.ico` 바이너리 및 SVG 시트를 생성한다.
"""
from __future__ import annotations

import math
import struct
import zlib
from pathlib import Path
from typing import Iterable, Literal

TrayState = Literal["connected", "running", "needs_action", "error", "disconnected"]

TRAY_SIZES: tuple[int, ...] = (16, 20, 24, 32)
TRAY_STATES: tuple[TrayState, ...] = ("connected", "running", "needs_action", "error", "disconnected")

STATE_LABELS: dict[TrayState, str] = {
    "connected": "연결됨",
    "running": "작업 중",
    "needs_action": "확인 필요",
    "error": "오류",
    "disconnected": "끊김",
}

GLYPH_LIGHT = (0xE4, 0xE4, 0xE7, 0xFF)   # #E4E4E7
GLYPH_MUTED = (0x71, 0x71, 0x7A, 0xFF)   # #71717A
TRAY_BG_RING = (0x1C, 0x1C, 0x1F, 0xFF)  # #1C1C1F

DOT_COLORS: dict[str, tuple[int, int, int]] = {
    "connected": (0x10, 0xB9, 0x81),     # #10B981
    "running": (0x3B, 0x82, 0xF6),       # #3B82F6
    "needs_action": (0xF5, 0x9E, 0x0B),  # #F59E0B
    "error": (0xEF, 0x44, 0x44),         # #EF4444
}


def resolve_tray_state(
    *,
    server_online: bool = True,
    paused: bool = False,
    account_suspended: bool = False,
    running_jobs: int = 0,
    pending_approvals: int = 0,
    providers: Iterable[dict] = (),
) -> TrayState:
    """계약안(docs/CONNECT_UX_PROPOSAL.md 3장) 규칙에 따라 공급자·연결 상태를 트레이 상태로 합산한다."""
    if not server_online or paused or account_suspended:
        return "disconnected"
    if running_jobs > 0:
        return "running"

    prov_list = list(providers)
    has_usable = False
    has_warn = pending_approvals > 0
    has_error = False

    for p in prov_list:
        allowed = p.get("allowed", True)
        installed = bool(p.get("installed"))
        auth_state = str((p.get("auth") or {}).get("state") or p.get("auth_state") or "unknown")
        usable = p.get("usable")
        if usable is None:
            usable = bool(allowed and installed and auth_state == "signed_in")
        if usable:
            has_usable = True
        if allowed and installed and auth_state in ("expired", "signed_out"):
            has_warn = True
        if allowed and auth_state in ("unsupported_account", "error"):
            has_error = True
        for lim in p.get("limits") or ():
            used = lim.get("used_percent")
            if isinstance(used, (int, float)) and used >= 80:
                has_warn = True

    if has_warn:
        return "needs_action"
    if has_error and not has_usable:
        return "error"
    if has_usable:
        return "connected"
    return "disconnected"


def tray_tooltip(state: TrayState, *, device_name: str = "", summary: str = "") -> str:
    """Windows NOTIFYICONDATAW szTip (최대 127자) 용 한글 상태 요약 문장."""
    head = f"RD-AX Connect — {STATE_LABELS[state]}"
    parts = [head]
    if device_name:
        parts.append(device_name.strip())
    if summary:
        parts.append(summary.strip())
    return " · ".join(parts)[:120]


def render_svg(state: TrayState, size: int = 16, *, dot_opacity: float = 1.0) -> str:
    """시안(docs/mockups/connect_ux.html)과 1:1 일치하는 크기별(16·20·24·32px) SVG 글리프."""
    if size not in TRAY_SIZES:
        raise ValueError(f"지원 크기는 {TRAY_SIZES} 입니다: {size}")
    scale = size / 16.0
    ox = round(2 * scale, 2)
    ow = round(12 * scale, 2)
    sw = round(max(1.5, 1.5 * scale), 2)
    if state == "disconnected":
        dash_on = round(2.0 * scale, 2)
        dash_off = round(1.5 * scale, 2)
        return (
            f'<svg xmlns="http://www.w3.org/2000/svg" width="{size}" height="{size}" viewBox="0 0 {size} {size}">'
            f'<rect x="{ox}" y="{ox}" width="{ow}" height="{ow}" fill="none" stroke="#71717A" '
            f'stroke-width="{sw}" stroke-dasharray="{dash_on} {dash_off}"/>'
            f"</svg>"
        )
    ix = round(5 * scale, 2)
    iw = round(6 * scale, 2)
    cx = round(13 * scale, 2)
    r = round(2.6 * scale, 2)
    ring_w = round(max(1.0, 1.0 * scale), 2)
    r_c, g_c, b_c = DOT_COLORS[state]
    hex_color = f"#{r_c:02X}{g_c:02X}{b_c:02X}"
    op_attr = f' fill-opacity="{max(0.2, min(1.0, dot_opacity)):.2f}"' if dot_opacity < 0.995 else ""
    return (
        f'<svg xmlns="http://www.w3.org/2000/svg" width="{size}" height="{size}" viewBox="0 0 {size} {size}">'
        f'<rect x="{ox}" y="{ox}" width="{ow}" height="{ow}" fill="none" stroke="#E4E4E7" stroke-width="{sw}"/>'
        f'<rect x="{ix}" y="{ix}" width="{iw}" height="{iw}" fill="#E4E4E7"/>'
        f'<circle cx="{cx}" cy="{cx}" r="{r}" fill="{hex_color}"{op_attr} stroke="#1C1C1F" stroke-width="{ring_w}"/>'
        f"</svg>"
    )


def _blend(dst: list[int], src: tuple[int, int, int, int], alpha_scale: float = 1.0) -> None:
    sa = (src[3] / 255.0) * max(0.0, min(1.0, alpha_scale))
    if sa <= 0.0:
        return
    da = dst[3] / 255.0
    out_a = sa + da * (1.0 - sa)
    if out_a <= 0.0:
        return
    for i in range(3):
        sc = src[i] / 255.0
        dc = dst[i] / 255.0
        dst[i] = int(round(((sc * sa + dc * da * (1.0 - sa)) / out_a) * 255.0))
    dst[3] = int(round(out_a * 255.0))


def render_rgba(state: TrayState, size: int = 16, *, dot_opacity: float = 1.0) -> bytes:
    """크기별(16·20·24·32px) 픽셀 정렬 RGBA 비트맵 생성."""
    if size not in TRAY_SIZES:
        raise ValueError(f"지원 크기는 {TRAY_SIZES} 입니다: {size}")
    scale = size / 16.0
    buf = [[[0, 0, 0, 0] for _ in range(size)] for _ in range(size)]

    pad = max(1, int(round(1.5 * scale)))
    stroke = max(1, int(round(1.5 * scale)))
    x0, y0 = pad, pad
    x1, y1 = size - pad - 1, size - pad - 1
    dash_period = max(3, int(round(3.5 * scale)))
    dash_on = max(2, int(round(2.0 * scale)))

    for y in range(y0, y1 + 1):
        for x in range(x0, x1 + 1):
            on_border = (
                (x - x0 < stroke)
                or (x1 - x < stroke)
                or (y - y0 < stroke)
                or (y1 - y < stroke)
            )
            if not on_border:
                continue
            if state == "disconnected":
                perim = (x - x0) + (y - y0)
                if (perim % dash_period) >= dash_on:
                    continue
                _blend(buf[y][x], GLYPH_MUTED)
            else:
                _blend(buf[y][x], GLYPH_LIGHT)

    if state != "disconnected":
        c0 = int(round(5.0 * scale))
        c1 = size - c0 - 1
        for y in range(c0, c1 + 1):
            for x in range(c0, c1 + 1):
                _blend(buf[y][x], GLYPH_LIGHT)

        cx = 12.8 * scale
        cy = 12.8 * scale
        r_dot = 2.65 * scale
        r_ring = r_dot + max(0.9, 0.9 * scale)
        dr, dg, db = DOT_COLORS[state]
        dot_rgba = (dr, dg, db, int(round(255 * max(0.25, min(1.0, dot_opacity)))))

        min_px = max(0, int(math.floor(cx - r_ring - 1)))
        max_px = min(size - 1, int(math.ceil(cx + r_ring + 1)))
        for y in range(min_px, max_px + 1):
            for x in range(min_px, max_px + 1):
                dist = math.hypot((x + 0.5) - cx, (y + 0.5) - cy)
                if dist <= r_ring + 0.5:
                    ring_cov = max(0.0, min(1.0, r_ring + 0.5 - dist))
                    if ring_cov >= 0.85:
                        buf[y][x] = list(TRAY_BG_RING)
                    else:
                        _blend(buf[y][x], TRAY_BG_RING, ring_cov)
                if dist <= r_dot + 0.5:
                    dot_cov = max(0.0, min(1.0, r_dot + 0.5 - dist))
                    _blend(buf[y][x], dot_rgba, dot_cov)

    raw = bytearray()
    for row in buf:
        for px in row:
            raw.extend(px)
    return bytes(raw)


def _png_chunk(tag: bytes, data: bytes) -> bytes:
    crc = zlib.crc32(tag + data) & 0xFFFFFFFF
    return struct.pack(">I", len(data)) + tag + data + struct.pack(">I", crc)


def encode_png(rgba: bytes, width: int, height: int) -> bytes:
    stride = width * 4
    if len(rgba) != stride * height:
        raise ValueError("RGBA 버퍼 크기가 일치하지 않습니다.")
    scanlines = bytearray()
    for y in range(height):
        scanlines.append(0)
        scanlines.extend(rgba[y * stride:(y + 1) * stride])
    ihdr = struct.pack(">IIBBBBB", width, height, 8, 6, 0, 0, 0)
    idat = zlib.compress(bytes(scanlines), level=9)
    return (
        b"\x89PNG\r\n\x1a\n"
        + _png_chunk(b"IHDR", ihdr)
        + _png_chunk(b"IDAT", idat)
        + _png_chunk(b"IEND", b"")
    )


def render_png(state: TrayState, size: int = 16, *, dot_opacity: float = 1.0) -> bytes:
    return encode_png(render_rgba(state, size, dot_opacity=dot_opacity), size, size)


def build_ico(state: TrayState, sizes: Iterable[int] = TRAY_SIZES, *, dot_opacity: float = 1.0) -> bytes:
    """16·20·24·32px 다중 프레임을 담은 표준 Windows `.ico` (PNG-in-ICO)."""
    sz_list = list(sizes)
    if not sz_list:
        raise ValueError("최소 1개 이상의 아이콘 크기가 필요합니다.")
    frames = [(s, render_png(state, s, dot_opacity=dot_opacity)) for s in sz_list]
    header = struct.pack("<HHH", 0, 1, len(frames))
    offset = 6 + 16 * len(frames)
    entries = bytearray()
    payload = bytearray()
    for s, png in frames:
        dim = 0 if s >= 256 else s
        entries.extend(struct.pack("<BBBBHHII", dim, dim, 0, 0, 1, 32, len(png), offset))
        payload.extend(png)
        offset += len(png)
    return header + bytes(entries) + bytes(payload)


def export_icon_pack(out_dir: Path) -> dict[str, Path]:
    """지정한 폴더에 상태별 다중 해상도 `.ico` 5종, 대표 앱 아이콘, 크기별 `.svg` 20종을 생성한다."""
    out_dir = Path(out_dir)
    out_dir.mkdir(parents=True, exist_ok=True)
    written: dict[str, Path] = {}
    for st in TRAY_STATES:
        ico_path = out_dir / f"rdax_connect_{st}.ico"
        ico_path.write_bytes(build_ico(st))
        written[f"ico:{st}"] = ico_path
        for sz in TRAY_SIZES:
            svg_path = out_dir / f"rdax_connect_{st}_{sz}.svg"
            svg_path.write_text(render_svg(st, sz), encoding="utf-8")
            written[f"svg:{st}:{sz}"] = svg_path
    app_ico = out_dir / "rdax_connect_app.ico"
    app_ico.write_bytes(build_ico("connected"))
    written["ico:app"] = app_ico
    return written
