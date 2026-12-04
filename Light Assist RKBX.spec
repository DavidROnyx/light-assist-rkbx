# -*- mode: python ; coding: utf-8 -*-
from PyInstaller.utils.hooks import collect_all, copy_metadata

datas = [
    ("simulator/frontend", "simulator/frontend"),
    ("images", "images"),
    ("Gobos", "Gobos"),
    ("3D models", "3D models"),
    ("simulator/assets", "simulator/assets"),
]
binaries = []
hiddenimports = []
datas += copy_metadata("light-assist-rkbx")
webview = collect_all("webview")
datas += webview[0]
binaries += webview[1]
hiddenimports += webview[2]

a = Analysis(
    ["simulator/desktop.py"],
    binaries=binaries,
    datas=datas,
    hiddenimports=hiddenimports,
    noarchive=False,
)
pyz = PYZ(a.pure)
exe = EXE(
    pyz,
    a.scripts,
    a.binaries,
    a.datas,
    name="Light Assist RKBX",
    console=False,
    icon="images/RekordLight.icns",
)
