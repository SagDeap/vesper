"""Поддельный vesper-capture для тестов: те же аргументы и файлы, но без сети и игры.

Сценарий задаёт переменная окружения FAKE_CAPTURE: ok, relogin, wait_stop, crash.
"""

import json
import sys
import time
from pathlib import Path

GOOD = {
    "format": "GOOD", "version": 3, "source": "Vesper",
    "characters": [{"key": "Ganyu", "level": 80, "constellation": 1, "ascension": 6,
                    "talent": {"auto": 6, "skill": 8, "burst": 9}}],
    "weapons": [{"key": "AmosBow", "level": 70, "ascension": 4, "refinement": 1, "location": "Ganyu", "lock": True}],
    "materials": {"HerosWit": 120, "Mora": 4200000},
    "materialIds": {"104003": 120, "202": 4200000, "999999": 3},
}


def main() -> int:
    import os
    args = dict(zip(sys.argv[1::2], sys.argv[2::2]))
    status = open(args["--status"], "w", encoding="utf-8")
    t0 = time.monotonic()

    def emit(event, **data):
        data = {"event": event, **data, "t": round(time.monotonic() - t0, 1)}
        status.write(json.dumps(data) + "\n")
        status.flush()

    mode = os.environ.get("FAKE_CAPTURE", "ok")
    emit("started", version="test")
    emit("capturing", game_running=mode == "relogin")
    if mode == "crash":
        status.write('{"event": "broken')  # недописанная строка
        status.flush()
        return 1
    if mode == "relogin":
        emit("traffic")
        emit("need_relogin")
        emit("exit", code=21, reason="need_relogin")
        return 21
    if mode == "wait_stop":
        stop = Path(args["--stop-file"])
        while not stop.exists():
            time.sleep(0.05)
        emit("cancelled")
        emit("exit", code=23, reason="cancelled")
        return 23
    for event, data in (("traffic", {}), ("login", {}), ("decrypted", {}), ("items", {"count": 2}),
                        ("characters", {"count": 1}), ("mora", {"count": 4200000})):
        emit(event, **data)
    Path(args["--out"]).write_text(json.dumps(GOOD), encoding="utf-8")
    emit("done", characters=1, weapons=1, materials=2, mora=True)
    emit("exit", code=0, reason="done")
    return 0


if __name__ == "__main__":
    sys.exit(main())
