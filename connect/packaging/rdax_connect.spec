# -*- mode: python ; coding: utf-8 -*-
"""PyInstaller 스펙 — 팀원 PC 에 Python 설치가 없어도 실행되는 독립 `RD-AX-Connect.exe` 번들 생성."""
from pathlib import Path

ROOT = Path(SPECPATH).resolve().parents[1]
ICON = ROOT / "connect" / "packaging" / "icons" / "rdax_connect_app.ico"

a = Analysis(
    [str(ROOT / "connect" / "tray.py")],
    pathex=[str(ROOT)],
    binaries=[],
    datas=[
        (str(ROOT / "connect" / "packaging" / "icons"), "icons"),
    ],
    hiddenimports=["worker.provider_status", "connect.icons", "connect.shortcuts", "connect.installer"],
    hookspath=[],
    runtime_hooks=[],
    excludes=["matplotlib", "qdrant_client", "pymupdf", "fastapi", "uvicorn", "openai", "anthropic", "google"],
    noarchive=False,
)
pyz = PYZ(a.pure)
exe = EXE(
    pyz,
    a.scripts,
    [],
    exclude_binaries=True,
    name="RD-AX-Connect",
    debug=False,
    bootloader_ignore_signals=False,
    strip=False,
    upx=False,
    console=False,  # 창 없는 Windows 트레이 전용 서브시스템
    icon=str(ICON) if ICON.exists() else None,
)
coll = COLLECT(
    exe,
    a.binaries,
    a.datas,
    strip=False,
    upx=False,
    name="RD-AX-Connect",
)
