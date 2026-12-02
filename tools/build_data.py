"""Обновить игровую базу (то же, что кнопка «Обновить базу» в приложении).

    python tools/build_data.py           # релиз из genshin-db (если вышла новая версия) + бета с nanoka.cc
    python tools/build_data.py --force   # перекачать genshin-db в любом случае
"""

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from vesper.updater import main  # noqa: E402

if __name__ == "__main__":
    sys.exit(main())
