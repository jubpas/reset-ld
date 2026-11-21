# -*- mode: python ; coding: utf-8 -*-
block_cipher = None

a = Analysis(
    ["reset_ld/__main__.py"],
    pathex=["."],
    binaries=[],
    datas=[],
    hiddenimports=[],
    hookspath=[],
    runtime_hooks=[],
    excludes=[],
    cipher=block_cipher,
)
pyz = PYZ(a.pure, a.zipped_data, cipher=block_cipher)
exe = EXE(
    pyz,
    a.scripts,
    a.binaries,
    a.datas,
    [],
    name="reset-ld",
    debug=False,
    strip=False,
    upx=False,
    console=False,   # --windowed
    disable_windowed_traceback=False,
)
