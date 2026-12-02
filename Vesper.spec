# -*- mode: python ; coding: utf-8 -*-
# Сборка одного Vesper.exe (обычно через python tools/build.py, он же собирает установщик).
# Внутрь кладётся только релизная база (released.json); бета скачивается кнопкой «Обновить базу».

a = Analysis(
    ["main.py"],
    datas=[("vesper/data/released.json", "vesper/data")],
    excludes=["tkinter"],
)
pyz = PYZ(a.pure)
exe = EXE(
    pyz,
    a.scripts,
    a.binaries,
    a.datas,
    [],
    name="Vesper",
    console=False,
    upx=False,
    icon="assets/icon.ico",
)
