"""Сборка релиза: dist/Vesper.exe, переносная копия и установщик.

    python tools/build.py            # .exe + установщик (если найден Inno Setup)
    python tools/build.py --no-installer

Нужны pyinstaller (requirements-dev.txt) и для установщика - Inno Setup 6/7 (https://jrsoftware.org).
"""

import argparse
import os
import shutil
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from vesper import __version__  # noqa: E402

if hasattr(sys.stdout, "reconfigure"):  # консоль может быть не в UTF-8 (например, cp1252 на GitHub)
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")


def find_iscc() -> str | None:
    if found := shutil.which("iscc"):
        return found
    roots = [os.environ.get("LOCALAPPDATA", "") + r"\Programs", os.environ.get("ProgramFiles(x86)", ""),
             os.environ.get("ProgramFiles", "")]
    for root in roots:
        for ver in ("7", "6"):
            path = Path(root) / f"Inno Setup {ver}" / "ISCC.exe"
            if root and path.exists():
                return str(path)
    return None


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--no-installer", action="store_true", help="собрать только .exe")
    args = parser.parse_args()

    subprocess.run([sys.executable, "-m", "PyInstaller", "Vesper.spec", "--noconfirm", "--clean"],
                   cwd=ROOT, check=True)
    exe = ROOT / "dist" / "Vesper.exe"
    portable = ROOT / "dist" / f"Vesper-{__version__}-portable.exe"
    shutil.copy2(exe, portable)
    print(f"Готово: {exe}\nПереносная версия: {portable}")

    if args.no_installer:
        return 0
    iscc = find_iscc()
    if iscc is None:
        print("Inno Setup не найден - установщик не собран (python tools/build.py --no-installer, чтобы не искать).")
        return 1
    subprocess.run([iscc, f"/DAppVersion={__version__}", str(ROOT / "installer" / "Vesper.iss")], check=True)
    print(f"Установщик: {ROOT / 'dist' / f'VesperSetup-{__version__}.exe'}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
