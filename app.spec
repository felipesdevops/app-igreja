# -*- mode: python ; coding: utf-8 -*-

from PyInstaller.utils.hooks import collect_data_files, collect_submodules, copy_metadata


streamlit_datas = collect_data_files("streamlit")
streamlit_metadata = copy_metadata("streamlit")
streamlit_hiddenimports = collect_submodules("streamlit")
reportlab_datas = collect_data_files("reportlab")
reportlab_hiddenimports = collect_submodules("reportlab")


a = Analysis(
    ["run_app.py"],
    pathex=[],
    binaries=[],
    datas=[("app.py", ".")] + streamlit_datas + streamlit_metadata + reportlab_datas,
    hiddenimports=streamlit_hiddenimports + reportlab_hiddenimports,
    hookspath=[],
    hooksconfig={},
    runtime_hooks=["pyi_rth_streamlit_metadata.py"],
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
    name="app",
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
    name="app",
)
