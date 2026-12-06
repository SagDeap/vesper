"""Сборка релиза: dist/Vesper.exe, переносная копия и установщик.

    python tools/build.py                   # помощник захвата, .exe и установщик (если найден Inno Setup)
    python tools/build.py --no-installer
    python tools/build.py --capture-only    # только помощник capture/ (vesper-capture.exe)

Нужны pyinstaller (requirements-dev.txt) и для установщика - Inno Setup 7 (https://jrsoftware.org).
Для импорта из игры нужен Rust (https://rustup.rs) с MSVC Build Tools: если cargo не найден,
Vesper соберётся без помощника, и в окне импорта останется только загрузка файла GOOD.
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
    """Сначала Inno Setup 7: на раннерах GitHub в PATH лежит iscc от предустановленного Inno Setup 6,
    а установщик на нём не собирается (Pascal-код мастера пишется под 7)."""
    roots = [os.environ.get("LOCALAPPDATA", "") + r"\Programs", os.environ.get("ProgramFiles(x86)", ""),
             os.environ.get("ProgramFiles", "")]
    for root in roots:
        path = Path(root) / "Inno Setup 7" / "ISCC.exe"
        if root and path.exists():
            return str(path)
    return shutil.which("iscc")


CAPTURE_DIR = ROOT / "capture"
HELPER = CAPTURE_DIR / "target" / "release" / "vesper-capture.exe"


def find_cargo() -> str | None:
    if found := shutil.which("cargo"):
        return found
    path = Path.home() / ".cargo" / "bin" / "cargo.exe"
    return str(path) if path.exists() else None


def build_capture(required: bool) -> bool:
    """Собирает capture/. Готовый exe Vesper.spec кладёт внутрь Vesper.exe, а установщик - рядом с ним."""
    cargo = find_cargo()
    if cargo is None:
        if required:
            raise SystemExit("cargo не найден, а помощник захвата обязателен (--require-capture).")
        print("cargo не найден - помощник импорта из игры не собран (Rust: https://rustup.rs).")
        return False
    subprocess.run([cargo, "build", "--release", "--locked"], cwd=CAPTURE_DIR, check=True)
    print(f"Помощник захвата: {HELPER}")
    return True


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--no-installer", action="store_true", help="собрать только .exe")
    parser.add_argument("--capture-only", action="store_true", help="собрать только помощник захвата")
    parser.add_argument("--require-capture", action="store_true", help="ошибка, если помощник не собрать (для CI)")
    args = parser.parse_args()

    build_capture(args.require_capture or args.capture_only)
    if args.capture_only:
        return 0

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
