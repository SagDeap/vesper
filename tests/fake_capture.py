"""Поддельный vesper-capture для тестов: те же аргументы и файлы, но без сети и игры.

Сценарий задаёт переменная окружения FAKE_CAPTURE: ok, relogin, wait_stop, crash. С --watch, как
настоящий помощник в режиме наблюдения, после результатов ждёт stop-файла: watch (два входа подряд),
watch_relogin (игра уже в мире, потом перезашли), watch_no_data (вход есть, данных нет), watch_crash,
watch_live (вход, через полсекунды живая пачка, потом обрыв потока).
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
# второй вход: Гань Юй подняли до 90, книг стало меньше, моры больше
GOOD_2 = {
    **GOOD,
    "characters": [{**GOOD["characters"][0], "level": 90}],
    "materials": {"HerosWit": 20, "Mora": 4320000},
    "materialIds": {"104003": 20, "202": 4320000, "999999": 3},
}
# живая пачка после первого входа: подобрали книги
GOOD_LIVE = {
    **GOOD,
    "materials": {"HerosWit": 150, "Mora": 4200000},
    "materialIds": {"104003": 150, "202": 4200000, "999999": 3},
}


def main() -> int:
    import os
    argv = [a for a in sys.argv[1:] if a not in ("--watch", "--disable-rsc")]
    args = dict(zip(argv[0::2], argv[1::2]))
    watch = "--watch" in sys.argv
    status = open(args["--status"], "w", encoding="utf-8")
    t0 = time.monotonic()

    def emit(event, **data):
        data = {"event": event, **data, "t": round(time.monotonic() - t0, 1)}
        status.write(json.dumps(data) + "\n")
        status.flush()

    def write_result(good):
        out = Path(args["--out"])
        tmp = out.with_suffix(".tmp")
        tmp.write_text(json.dumps(good), encoding="utf-8")
        os.replace(tmp, out)

    def wait_stop():
        stop = Path(args["--stop-file"])
        while not stop.exists():
            time.sleep(0.05)
        emit("cancelled")
        emit("exit", code=23, reason="cancelled")
        return 23

    def login(good, n):
        for event, data in (("traffic", {}), ("login", {}), ("decrypted", {}), ("items", {"count": 2}),
                            ("characters", {"count": 1}), ("mora", {"count": 4200000})):
            emit(event, **data)
        write_result(good)
        emit("done", n=n, characters=1, weapons=1, materials=2, mora=True)

    mode = os.environ.get("FAKE_CAPTURE", "watch" if watch else "ok")
    emit("started", version="test")
    emit("capturing", game_running=mode in ("relogin", "watch_relogin"))
    if watch:
        if mode == "watch_crash":
            emit("error", code="capture_failed", message="PktMon перестал отдавать пакеты")
            emit("exit", code=11, reason="capture_failed")
            return 11
        if mode == "watch_relogin":
            emit("traffic")
            emit("need_relogin")
            time.sleep(0.3)
            login(GOOD, 1)
        elif mode == "watch_live":
            login(GOOD, 1)
            time.sleep(0.5)
            write_result(GOOD_LIVE)
            emit("live", n=2, changed={"materials": {"104003": 150}, "characters": [], "weapons": []})
            time.sleep(0.5)
            emit("live_lost")
        elif mode == "watch_no_data":
            emit("traffic")
            emit("login")
            emit("no_data", packet_loss=False)
        else:
            login(GOOD, 1)
            time.sleep(0.3)
            emit("game_closed")
            emit("game_started")
            login(GOOD_2, 2)
        return wait_stop()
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
        return wait_stop()
    for event, data in (("traffic", {}), ("login", {}), ("decrypted", {}), ("items", {"count": 2}),
                        ("characters", {"count": 1}), ("mora", {"count": 4200000})):
        emit(event, **data)
    Path(args["--out"]).write_text(json.dumps(GOOD), encoding="utf-8")
    emit("done", characters=1, weapons=1, materials=2, mora=True)
    emit("exit", code=0, reason="done")
    return 0


if __name__ == "__main__":
    sys.exit(main())
