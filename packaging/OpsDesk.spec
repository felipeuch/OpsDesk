# -*- mode: python ; coding: utf-8 -*-

from pathlib import Path

import playwright


playwright_root = Path(playwright.__file__).resolve().parent
browser_root = playwright_root / "driver" / "package" / ".local-browsers"
project_root = Path(SPECPATH).resolve().parent
room_schedules_resources = (
    project_root
    / "src"
    / "opsdesk"
    / "modules"
    / "room_schedules"
    / "resources"
)

a = Analysis(
    ['../src/opsdesk/main.py'],
    pathex=['src/opsdesk'],
    binaries=[],
    datas=[
        (
            str(browser_root),
            "playwright/driver/package/.local-browsers",
        ),
        (
            str(room_schedules_resources / "procesar_horarios.ps1"),
            "modules/room_schedules/resources",
        ),
        (
            str(room_schedules_resources / "Plantilla_Horarios.xlsx"),
            "modules/room_schedules/resources",
        ),
    ],
    hiddenimports=[],
    hookspath=[],
    hooksconfig={},
    runtime_hooks=[],
    excludes=[],
    noarchive=False,
    optimize=0,
)
pyz = PYZ(a.pure)

exe = EXE(
    pyz,
    a.scripts,
    [],
    exclude_binaries=True,
    name="OpsDesk",
    debug=False,
    bootloader_ignore_signals=False,
    strip=False,
    upx=True,
    console=False,
    disable_windowed_traceback=False,
    argv_emulation=False,
    target_arch=None,
    codesign_identity=None,
    entitlements_file=None,
)
coll = COLLECT(
    exe,
    a.binaries,
    a.datas,
    strip=False,
    upx=True,
    upx_exclude=[],
    name="OpsDesk",
)
