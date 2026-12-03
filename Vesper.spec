# -*- mode: python ; coding: utf-8 -*-
# Сборка одного Vesper.exe (обычно через python tools/build.py, он же собирает установщик).
# Внутрь кладётся только релизная база (released.json); бета скачивается кнопкой «Обновить базу».
# Помощник импорта из игры (capture/, собирает tools/build.py) тоже едет внутри: так переносная
# версия остаётся одним файлом. Установщик дополнительно кладёт его рядом с Vesper.exe.
import os

HELPER = "capture/target/release/vesper-capture.exe"
helper = [(HELPER, "."), ("capture/THIRD_PARTY_LICENSES.txt", ".")] if os.path.exists(HELPER) else []

a = Analysis(
    ["main.py"],
    binaries=helper[:1],
    datas=[("vesper/data/released.json", "vesper/data")] + helper[1:],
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
