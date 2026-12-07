"""События, молитвы и новости игры для вкладки «События»: откуда качать, как разбирать, где хранить.

Модуль без Qt: вкладка (ui/timeline_tab.py) зовёт fetch() в фоновом потоке и рисует то, что он вернул.

Источники:
* Объявления игры - то же окно, что открывается в самой игре (sg-hk4e-api.hoyoverse.com, getAnnList
  и getAnnContent, так их берёт Snap Hutao). Входа не нужно, язык и сервер - параметры запроса. Отсюда
  события и молитвы текущей версии с картинками. Время в списке зависит от языка запроса и у молитв
  означает публикацию, поэтому даты берём из текста: <t class="t_lc"> - время сервера,
  <t class="t_gl"> - пекинское (UTC+8).
* HoYoLAB (bbs-api-os.hoyolab.com, getNewsList) - три ленты новостей: уведомления, события, информация.
  Сразу после стрима там выходит «Version X.Y Event Calendar» - картинка из конца стрима. Других
  официальных данных о следующей версии до её выхода нет.
* nanoka.cc - сливы: что появилось в бете. Качаем, только если пользователь включил сливы.

Если источник сломается или поменяет формат: без объявлений fetch() бросает FetchError и вкладка
показывает последний удачный ответ из кэша с датой; новости и бета без сети берутся из кэша.
"""

from __future__ import annotations

import http.client
import json
import re
import urllib.parse
import urllib.request
from dataclasses import asdict, dataclass, field
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any, Callable

from .farming import DEFAULT_SERVER, SERVERS
from .gamedata import GameData
from .updater import NANOKA, USER_AGENT, _plain_dashes, write_json

WISH, EVENT = "wish", "event"  # полоски
NOTICE, NEWS_EVENT, INFO = "notice", "events", "info"  # ленты HoYoLAB

ANN = "https://sg-hk4e-api.hoyoverse.com/common/hk4e_global/announcement/api/"
NEWS = "https://bbs-api-os.hoyolab.com/community/post/wapi/getNewsList"
ARTICLE = "https://www.hoyolab.com/article/{}"
REGIONS = {"eu": "os_euro", "asia": "os_asia", "america": "os_usa", "tw": "os_cht"}
ANN_LANGS = {"ru": "ru", "en": "en"}
HOYOLAB_LANGS = {"ru": "ru-ru", "en": "en-us"}
NEWS_TYPES = {NOTICE: 1, NEWS_EVENT: 2, INFO: 3}
NEWS_SIZE = {NOTICE: 10, NEWS_EVENT: 10, INFO: 20}  # в «информации» ищем календарь: он может уйти вниз

EVENTS_TYPE = 1  # раздел «Мероприятия»; в «Игре» служебное, 26 - «Астральный предел»
WISH_TAG = "2"
BEIJING = timezone(timedelta(hours=8))
UTC = timezone.utc

SCHEMA = 1  # формат кэша: поменяли поля - подняли, старый кэш просто не прочитается
STALE = timedelta(hours=1)
TIMEOUT = 15
WINDOW_DAYS, WINDOW_BEFORE = 31, 4  # полоски: месяц вперёд и несколько прошедших дней
LONG = timedelta(days=100)  # дольше - события для новичков и бессрочные задания, полоской не рисуем
MIN_EVENT = timedelta(days=1)  # дата ближе к концу - не начало (у боевого пропуска две даты в конце)
UPDATE_SNAP = timedelta(days=4)  # объявления новой версии появляются за пару дней до обновления
MIN_VERSION = timedelta(days=20)
BETA_KINDS = ("character", "weapon", "artifact", "monster")
BETA_HISTORY = 12

_TIME = re.compile(r'&lt;t class="t_(gl|lc)".*?&gt;(?:<span[^>]*>)?(.*?)(?:</span>)?&lt;/t&gt;', re.S)
_VERSION = re.compile(r"(\d+)\.(\d+)")
_CALENDAR = re.compile(r"Version (\d+\.\d+) Event Calendar", re.I)
_JS_LINK = re.compile(r"""href="javascript:[^"(]*\(\s*'([^']*)'[^"]*\"""")
_HEADING = re.compile(r"〓\s*([^〓<]*?)\s*〓")

Get = Callable[..., Any]


class FetchError(Exception):
    """Источник не ответил или ответил не тем."""


@dataclass
class Event:
    id: int
    kind: str  # WISH | EVENT
    title: str  # полное название из объявления
    name: str  # короткое, из подзаголовка
    start: datetime  # все времена - в UTC
    end: datetime
    banner: str = ""
    content: str = ""  # текст объявления, HTML уже почищен для QTextBrowser
    from_update: bool = False  # в тексте только конец: начало - время обновления версии


@dataclass
class Version:
    name: str  # "7.2"
    start: datetime  # время обновления
    end: datetime  # когда пропадает объявление о версии, примерно её конец


@dataclass
class NewsItem:
    id: str
    kind: str  # NOTICE | NEWS_EVENT | INFO
    title: str
    date: datetime
    url: str
    cover: str = ""
    text: str = ""


@dataclass
class Calendar:
    """Картинка «Календарь событий версии» со стрима."""

    version: str
    image: str
    url: str
    date: datetime


@dataclass
class Feed:
    lang: str
    server: str
    fetched: datetime
    versions: list[Version]
    events: list[Event]
    news: list[NewsItem]
    calendar: Calendar | None = None


@dataclass
class BetaItem:
    id: int
    name: str  # английское из nanoka; по-русски вкладка берёт имя из базы Vesper, если там уже есть
    rarity: int


@dataclass
class BetaBuild:
    """Что нового появилось в сборке беты по сравнению с предыдущей виденной."""

    build: str  # "7.2.54"
    live: str  # версия на серверах в это время
    seen: datetime  # когда Vesper впервые увидел сборку: своих дат у nanoka нет
    characters: list[BetaItem]
    weapons: list[BetaItem]
    artifacts: int = 0
    monsters: int = 0
    known: dict[str, list[int]] = field(default_factory=dict)  # все новинки сборки, с ними сравним следующую


# ---------------------------------------------------------------- сеть

def get_json(url: str, headers: dict | None = None) -> Any:
    req = urllib.request.Request(url, headers={"User-Agent": USER_AGENT, **(headers or {})})
    with urllib.request.urlopen(req, timeout=TIMEOUT) as resp:
        return json.loads(resp.read())


def _call(get: Get, url: str, headers: dict | None = None) -> Any:
    try:
        return get(url, headers)
    except (OSError, ValueError, http.client.HTTPException) as exc:  # нет сети, таймаут, не JSON
        raise FetchError(str(exc) or type(exc).__name__) from exc


def ann_url(method: str, lang: str, server: str) -> str:
    query = urllib.parse.urlencode({
        "game": "hk4e", "game_biz": "hk4e_global", "lang": ANN_LANGS.get(lang, "en"), "bundle_id": "hk4e_global",
        "platform": "pc", "region": REGIONS.get(server, REGIONS[DEFAULT_SERVER]), "level": 55, "uid": 100000000,
    })
    return f"{ANN}{method}?{query}"


def news_url(kind: str) -> str:
    return f"{NEWS}?gids=2&page_size={NEWS_SIZE[kind]}&type={NEWS_TYPES[kind]}"


def _ok(resp: Any) -> dict:
    """data из ответа HoYoverse (длинные тире уже заменены); retcode не 0 - FetchError."""
    if not isinstance(resp, dict) or resp.get("retcode") != 0 or not isinstance(resp.get("data"), dict):
        code, message = (resp.get("retcode"), resp.get("message")) if isinstance(resp, dict) else ("?", "")
        raise FetchError(f"retcode {code}: {message}")
    return _plain_dashes(resp["data"])


# ---------------------------------------------------------------- время

def server_tz(server: str) -> timezone:
    return timezone(timedelta(hours=SERVERS.get(server, SERVERS[DEFAULT_SERVER])[1]))


def local(dt: datetime, server: str) -> datetime:
    return dt.astimezone(server_tz(server))


def _list_time(text: str, tz: timezone) -> datetime:
    return datetime.strptime(text, "%Y-%m-%d %H:%M:%S").replace(tzinfo=tz).astimezone(UTC)


def text_times(content: str, server: str) -> list[datetime]:
    """Даты из тегов <t> в тексте объявления, в UTC."""
    out = []
    for kind, value in _TIME.findall(content):
        try:
            naive = datetime.strptime(re.sub(r"<[^>]+>", "", value).strip(), "%Y/%m/%d %H:%M")
        except ValueError:
            continue
        out.append(naive.replace(tzinfo=BEIJING if kind == "gl" else server_tz(server)).astimezone(UTC))
    return out


# ---------------------------------------------------------------- объявления игры

def _plain(text: str) -> str:
    """Одна строка без тегов и без «〓», которыми игра обрамляет заголовки разделов."""
    return " ".join(re.sub(r"<[^>]+>", " ", text or "").replace("〓", " ").split())


def clean_html(content: str) -> str:
    """Текст объявления для QTextBrowser: без тегов времени, картинок, инлайн-стилей и ссылок на JS игры."""
    text = _TIME.sub(lambda m: m.group(2), content)
    text = re.sub(r"<img[^>]*>", "", text)
    text = re.sub(r"""\s(?:style|class|contenteditable)=("[^"]*"|'[^']*')""", "", text)
    text = _JS_LINK.sub(r'href="\1"', text)
    text = _HEADING.sub(r"<b>\1</b>", text)
    return text.replace("〓", "")


def parse_announcements(ann_list: Any, ann_content: Any, server: str) -> tuple[list[Version], list[Event]]:
    data, contents = _ok(ann_list), _ok(ann_content)
    texts = {c.get("ann_id"): c.get("content") or "" for c in contents.get("list") or []}
    list_tz = timezone(timedelta(hours=data.get("timezone", SERVERS.get(server, SERVERS[DEFAULT_SERVER])[1])))
    items = [a for group in data.get("list") or [] for a in group.get("list") or []]

    versions: dict[str, Version] = {}
    for a in items:
        m = _VERSION.search(a.get("title") or "")
        if a.get("type") == EVENTS_TYPE or not m:
            continue
        start, end = _list_time(a["start_time"], list_tz), _list_time(a["end_time"], list_tz)
        if end - start < MIN_VERSION:
            continue
        start = min(text_times(texts.get(a["ann_id"], ""), server), default=start)  # время обновления - t_gl
        name = f"{m[1]}.{m[2]}"
        if name not in versions or start < versions[name].start:
            versions[name] = Version(name, start, end)
    updates = sorted(v.start for v in versions.values())

    events = []
    for a in items:
        if a.get("type") != EVENTS_TYPE:
            continue
        content = texts.get(a["ann_id"], "")
        end = _list_time(a["end_time"], list_tz)
        starts = [t for t in text_times(content, server) if t <= end - MIN_EVENT]
        start, from_update = (min(starts), False) if starts else (_list_time(a["start_time"], list_tz), False)
        if not starts:  # «после обновления до версии X»: начало - само обновление
            snap = next((u for u in updates if start <= u <= start + UPDATE_SNAP), None)
            start, from_update = (snap, True) if snap else (start, False)
        title = _plain(a.get("title"))
        events.append(Event(int(a["ann_id"]), WISH if str(a.get("tag_label")) == WISH_TAG else EVENT, title,
                            _plain(a.get("subtitle")) or title, start, end, a.get("banner") or "",
                            clean_html(content), from_update))
    return sorted(versions.values(), key=lambda v: v.start), events


def current_version(versions: list[Version], now: datetime) -> Version | None:
    return next((v for v in reversed(versions) if v.start <= now), None)


def next_version(versions: list[Version], now: datetime) -> Version | None:
    return next((v for v in versions if v.start > now), None)


def version_key(name: str) -> tuple[int, int]:
    m = _VERSION.search(name or "")
    return (int(m[1]), int(m[2])) if m else (0, 0)


# ---------------------------------------------------------------- новости HoYoLAB

def _post_date(post: dict) -> datetime:
    return datetime.fromtimestamp(int(post.get("created_at") or 0), UTC)


def parse_news(resp: Any, kind: str) -> list[NewsItem]:
    out = []
    for entry in _ok(resp).get("list") or []:
        post = entry.get("post") or {}
        pid = str(post.get("post_id") or "")
        if not pid:
            continue
        covers = entry.get("cover_list") or []
        cover = (covers[0].get("url") if covers else "") or post.get("cover") or ""
        out.append(NewsItem(pid, kind, _plain(post.get("subject")), _post_date(post), ARTICLE.format(pid), cover,
                            _plain(post.get("desc"))))
    return out


def find_calendar(resp: Any) -> Calendar | None:
    """Самый свежий «Календарь событий версии» в ленте. Ищем по английскому заголовку: он есть всегда."""
    best = None
    for entry in _ok(resp).get("list") or []:
        post = entry.get("post") or {}
        subjects = (post.get("multi_language_info") or {}).get("lang_subject") or {}
        m = _CALENDAR.search(subjects.get("en-us") or post.get("subject") or "")
        images = entry.get("image_list") or entry.get("cover_list") or []
        image = (images[0].get("url") if images else "") or post.get("cover")
        if not m or not image:
            continue
        cal = Calendar(m[1], image, ARTICLE.format(post.get("post_id")), _post_date(post))
        if best is None or version_key(cal.version) > version_key(best.version):
            best = cal
    return best


def useful_calendar(feed: Feed, now: datetime) -> Calendar | None:
    """Календарь со стрима нужен, пока его версия не вышла: потом её события уже в объявлениях игры."""
    cal = feed.calendar
    if cal is None:
        return None
    current = current_version(feed.versions, now)
    if current is None:
        return cal if now - cal.date < timedelta(days=21) else None
    return cal if version_key(cal.version) > version_key(current.name) else None


# ---------------------------------------------------------------- бета (сливы)

def _rarity(entry: dict) -> int:
    rank = entry.get("rank")
    if isinstance(rank, int):
        return rank
    return 5 if "ORANGE" in str(rank) else 4


def update_beta(history: list[BetaBuild], manifest: dict, characters: dict, weapons: dict,
                now: datetime) -> list[BetaBuild]:
    """Добавляет в историю (новые сверху) свежую сборку беты, если в ней есть что-то новое."""
    gi = manifest["gi"]
    build, new = gi["latest"], gi.get("new") or {}
    if any(b.build == build for b in history):
        return history
    known = {k: [int(i) for i in new.get(k) or []] for k in BETA_KINDS}
    before = history[0].known if history else {}
    added = {k: [i for i in ids if i not in set(before.get(k, []))] for k, ids in known.items()}
    if not any(added.values()):
        return history

    def items(ids: list[int], table: dict) -> list[BetaItem]:
        return [BetaItem(i, (table.get(str(i)) or {}).get("en") or str(i), _rarity(table.get(str(i)) or {}))
                for i in ids]

    record = BetaBuild(build, str(gi.get("live", "")), now, items(added["character"], characters),
                       items(added["weapon"], weapons), len(added["artifact"]), len(added["monster"]), known)
    return [record, *history][:BETA_HISTORY]


# ---------------------------------------------------------------- всё вместе

def fetch(lang: str, server: str, leaks: bool, cached: Feed | None, beta: list[BetaBuild],
          get: Get = get_json, now: datetime | None = None) -> tuple[Feed, list[BetaBuild]]:
    """Скачать всё для вкладки. Без объявлений - FetchError; новости и бета без сети берутся из кэша."""
    now = now or datetime.now(UTC)
    versions, events = parse_announcements(_call(get, ann_url("getAnnList", lang, server)),
                                           _call(get, ann_url("getAnnContent", lang, server)), server)

    news: list[NewsItem] = []
    calendar = None
    try:
        for kind in NEWS_TYPES:
            resp = _call(get, news_url(kind), {"x-rpc-language": HOYOLAB_LANGS.get(lang, "en-us")})
            news += parse_news(resp, kind)
            if kind == INFO:
                calendar = find_calendar(resp)
    except FetchError:
        news, calendar = (cached.news, cached.calendar) if cached else ([], None)
    else:
        seen: set[str] = set()
        news = [n for n in sorted(news, key=lambda n: n.date, reverse=True) if not (n.id in seen or seen.add(n.id))]
        old = cached.calendar if cached else None
        if old and (calendar is None or version_key(old.version) > version_key(calendar.version)):
            calendar = old  # пост мог уйти ниже первой страницы ленты

    if leaks:
        try:
            manifest = _call(get, f"{NANOKA}/manifest.json")
            build = manifest["gi"]["latest"]
            if not any(b.build == build for b in beta):
                beta = update_beta(beta, manifest, _call(get, f"{NANOKA}/gi/{build}/character.json"),
                                   _call(get, f"{NANOKA}/gi/{build}/weapon.json"), now)
        except (FetchError, KeyError, TypeError, ValueError):
            pass  # без беты вкладка покажет прошлую историю
    return Feed(lang, server, now, versions, events, news, calendar), beta


def is_stale(feed: Feed | None, now: datetime) -> bool:
    return feed is None or now - feed.fetched > STALE


# ---------------------------------------------------------------- кэш

def feed_path(folder: Path, lang: str, server: str) -> Path:
    return folder / f"feed_{lang}_{server}.json"


def _dump(value: Any) -> Any:
    if isinstance(value, datetime):
        return value.isoformat()
    if isinstance(value, dict):
        return {k: _dump(v) for k, v in value.items()}
    if isinstance(value, list):
        return [_dump(v) for v in value]
    return value


def _time(text: str) -> datetime:
    return datetime.fromisoformat(text)


def _read(path: Path) -> dict | None:
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None
    return data if isinstance(data, dict) and data.get("schema") == SCHEMA else None


def save_feed(path: Path, feed: Feed) -> None:
    write_json(path, {"schema": SCHEMA, **_dump(asdict(feed))})


def load_feed(path: Path) -> Feed | None:
    if (d := _read(path)) is None:
        return None
    try:
        cal = d.get("calendar")
        return Feed(
            d["lang"], d["server"], _time(d["fetched"]),
            [Version(v["name"], _time(v["start"]), _time(v["end"])) for v in d["versions"]],
            [Event(**{**e, "start": _time(e["start"]), "end": _time(e["end"])}) for e in d["events"]],
            [NewsItem(**{**n, "date": _time(n["date"])}) for n in d["news"]],
            Calendar(**{**cal, "date": _time(cal["date"])}) if cal else None,
        )
    except (KeyError, TypeError, ValueError):
        return None


_FEEDS: dict[Path, tuple[float, Feed | None]] = {}


def cached_feed(folder: Path, lang: str, server: str) -> Feed | None:
    """Лента, которую последней скачала вкладка «События», без сети: для своего сервера, иначе для любого
    (молитвы на серверах сдвинуты на часы). Язык - интерфейса: героев ищем по названиям из базы."""
    own = feed_path(folder, lang, server)
    others = sorted(p for p in folder.glob(f"feed_{lang}_*.json") if p != own) if folder.is_dir() else []
    for path in (own, *others):
        try:
            mtime = path.stat().st_mtime
        except OSError:
            continue
        hit = _FEEDS.get(path)
        if hit is None or hit[0] != mtime:  # файл перечитываем, только если вкладка его обновила
            hit = _FEEDS[path] = (mtime, load_feed(path))
        if hit[1] is not None:
            return hit[1]
    return None


def save_beta(path: Path, history: list[BetaBuild]) -> None:
    write_json(path, {"schema": SCHEMA, "builds": _dump([asdict(b) for b in history])})


def load_beta(path: Path) -> list[BetaBuild]:
    if (d := _read(path)) is None:
        return []
    try:
        return [BetaBuild(**{**b, "seen": _time(b["seen"]),
                             "characters": [BetaItem(**i) for i in b["characters"]],
                             "weapons": [BetaItem(**i) for i in b["weapons"]]}) for b in d["builds"]]
    except (KeyError, TypeError, ValueError):
        return []


# ---------------------------------------------------------------- раскладка полосок

def window(now: datetime, server: str) -> tuple[datetime, datetime]:
    """Что показывать на полосках: с полуночи по серверу за несколько дней до сегодня и на месяц вперёд."""
    tz = server_tz(server)
    day = now.astimezone(tz).date() - timedelta(days=WINDOW_BEFORE)
    start = datetime(day.year, day.month, day.day, tzinfo=tz).astimezone(UTC)
    return start, start + timedelta(days=WINDOW_DAYS)


def visible(events: list[Event], start: datetime, end: datetime) -> list[Event]:
    """Попадающие в окно события: молитвы первыми в порядке объявлений, потом остальные по началу."""
    shown = [e for e in events if e.end > start and e.start < end and e.end - e.start <= LONG]
    return [e for e in shown if e.kind == WISH] + sorted((e for e in shown if e.kind != WISH), key=lambda e: e.start)


def pack(events: list[Event]) -> list[list[Event]]:
    """Раскладывает события по строкам так, чтобы полоски не налезали друг на друга."""
    rows: list[list[Event]] = []
    for e in sorted(events, key=lambda e: e.start):
        row = next((r for r in rows if r[-1].end <= e.start), None)
        if row is None:
            rows.append([e])
        else:
            row.append(e)
    return rows


def find_names(text: str, names: list[str]) -> list[str]:
    """Какие из имён (персонажей, оружия) целиком встречаются в тексте, в порядке появления."""
    found = []
    for name in set(names):
        if name and (m := re.search(rf"(?<!\w){re.escape(name)}(?!\w)", text)):
            found.append((m.start(), name))
    return [name for _, name in sorted(found)]


# ---------------------------------------------------------------- кто на молитве и когда

@dataclass
class Banner:
    """Кто на баннере молитвы: персонажи и оружие из базы (Character, Weapon) в порядке упоминания."""

    main: list  # 5★ из заголовка: персонажи, а если их нет - оружие. У молитвы хроник пусто
    five: list  # все 5★ из заголовка и текста
    four: list  # 4★ из текста: персонажи, на молитве оружия - и оружие

    @property
    def featured(self) -> list:
        """Все с баннера: сначала 5★, потом 4★."""
        return self.five + [o for o in self.four if o not in self.five]

    @property
    def weapons(self) -> bool:
        return bool(self.main) and all(o.kind == "weapon" for o in self.main)


def banner(ev: Event, gd: GameData) -> Banner:
    """Ищет в объявлении молитвы героев по названиям из базы, бету тоже: её могут объявить до обновления базы."""
    if ev.kind != WISH:
        return Banner([], [], [])
    body = re.sub(r"<[^>]+>", " ", ev.content)

    def table(items, rarity: int) -> dict:
        return {o.name: o for o in items if o.rarity == rarity}

    def found(text: str, by_name: dict) -> list:
        return [by_name[n] for n in find_names(text, list(by_name))]

    chars5, weapons5 = table(gd.characters.values(), 5), table(gd.weapons.values(), 5)
    main = found(ev.title, chars5) or found(ev.title, weapons5)
    five = main + [o for o in found(body, chars5) + found(body, weapons5) if o not in main]
    four = found(body, table(gd.characters.values(), 4))
    if main and all(o.kind == "weapon" for o in main):
        four += found(body, table(gd.weapons.values(), 4))
    return Banner(main, five, four)


@dataclass
class BannerDate:
    """Когда цель плана появится на молитве."""

    start: datetime
    end: datetime | None = None  # у примерной даты конца нет
    wish: str = ""  # короткое название молитвы; пусто - дата примерная, по графику версий (бета)
    version: str = ""  # у примерной даты: какая версия ожидается, если известно

    @property
    def approx(self) -> bool:
        return not self.wish


VERSION_LENGTH = timedelta(days=42)  # версии выходят раз в 6 недель


def beta_release(feed: Feed, live: str, now: datetime) -> BannerDate | None:
    """Примерно когда выйдет бета: с обновлением до версии, следующей за той, что была на серверах, когда
    собрали бету. В какой половине версии будет молитва, до объявлений неизвестно - берём начало версии."""
    if not live or not any(v.name == live for v in feed.versions):
        return None  # бета старше ленты или лента старше беты: не угадать
    base = next(v for v in feed.versions if v.name == live)
    nxt = next((v for v in feed.versions if version_key(v.name) > version_key(live)), None)
    start = nxt.start if nxt else base.start + VERSION_LENGTH
    if start <= now:
        return None  # версия уже вышла, а база ещё старая: дата есть только в объявлениях молитв
    name = nxt.name if nxt else ""
    if not name and feed.calendar and version_key(feed.calendar.version) > version_key(live):
        name = feed.calendar.version
    return BannerDate(start, version=name)


def banner_dates(feed: Feed, gd: GameData, now: datetime) -> dict[tuple[str, str], BannerDate]:
    """Даты молитв для целей плана: (kind, key) -> дата. Берутся 5★ из заголовков текущих и объявленных молитв
    (у молитвы хроник старые герои - не в счёт) и всё новое из беты: на молитве, иначе примерно по версии."""
    out: dict[tuple[str, str], BannerDate] = {}
    for ev in sorted((e for e in feed.events if e.kind == WISH and e.end > now), key=lambda e: e.start):
        b = banner(ev, gd)
        for obj in b.main + [o for o in b.featured if o.beta]:
            out.setdefault((obj.kind, obj.key), BannerDate(ev.start, ev.end, ev.name))
    if (guess := beta_release(feed, gd.beta_meta.get("live", ""), now)) is not None:
        for obj in [*gd.characters.values(), *gd.weapons.values()]:
            if obj.beta:
                out.setdefault((obj.kind, obj.key), guess)
    return out
