"""Рисует assets/icon.ico (иконка .exe) из того же логотипа, что в приложении."""

import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from PySide6.QtGui import QGuiApplication  # noqa: E402

from vesper.ui.icons import logo_pixmap  # noqa: E402

if __name__ == "__main__":
    app = QGuiApplication(sys.argv)
    out = ROOT / "assets" / "icon.ico"
    out.parent.mkdir(exist_ok=True)
    if not logo_pixmap(256).toImage().save(str(out), "ICO"):
        sys.exit(f"не удалось сохранить {out}")
    print(out)
