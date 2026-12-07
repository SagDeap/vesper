"""Обновление игровой базы.

Три источника:

* **genshin-db** (npm, https://github.com/theBowja/genshin-db) - вышедший контент на русском
  и английском: стоимость возвышения и талантов, рецепты алхимии, источники добычи, враги и их дроп.
  Названия, таланты и источники хранятся на обоих языках (name/name_en и т.п.), язык выбирает GameData.
  Сохраняется в data/released.json; качается только если на npm вышла новая версия.
* **nanoka.cc** (бывший hakush.in) - данные последней беты: ещё не вышедшие персонажи,
  оружие и новые материалы (только en/zh/ja/ko). Сохраняется в data/beta.json.
* **gi.yatta.moe** (Project Amber) - русские имена для того, что nanoka отдаёт по-английски.
  Беты там нет, зато вышедшее в игре появляется раньше, чем в genshin-db. Найденные имена
  копятся в data/beta_names_ru.json и не пропадают, даже если сайт потом недоступен.
  Ручной словарь BETA_NAMES_RU главнее.

Запуск из консоли: python -m vesper.updater [--force]
"""

from __future__ import annotations

import argparse
import io
import json
import re
import sys
import tarfile
import time
import urllib.request
from collections import Counter, defaultdict
from datetime import date
from pathlib import Path
from typing import Any, Callable

from .gamedata import RELEASED_SCHEMA, WEAPON_EN
from .i18n import fmt_float, tr
from .paths import DATA_DIR, data_file  # noqa: E402

RELEASED_FILE = DATA_DIR / "released.json"
BETA_FILE = DATA_DIR / "beta.json"
BETA_NAMES_FILE = DATA_DIR / "beta_names_ru.json"

NPM = "https://registry.npmjs.org/genshin-db/"
NANOKA = "https://static.nanoka.cc"
YATTA = "https://gi.yatta.moe/api/v2/ru"
USER_AGENT = "Mozilla/5.0 (vesper)"

MORA = 202
CHAR_EXP_BOOKS = (104001, 104002, 104003)
WEAPON_ORES = (104011, 104012, 104013)
CROWN = 104319

ASC_KEYS = [f"ascend{i}" for i in range(1, 7)]
TALENT_KEYS = [f"lvl{i}" for i in range(2, 11)]

# Путешественник хранится как aether/lumine + таланты по стихиям; манекены не качаются материалами.
SKIP_CHARACTERS = {"aether", "lumine", "manekin", "manekina"}
SKIP_CHARACTER_IDS = {10000005, 10000007, 10000117, 10000118}
TRAVELER_ELEMENTS = ["anemo", "geo", "electro", "dendro", "hydro", "pyro", "cryo"]
TIERED_GROUPS = {"gem", "book", "common", "elite", "weapon"}
# Подземелья открыты Пн/Чт, Вт/Пт или Ср/Сб (и все - в воскресенье): группа по первому дню
WEEK_GROUPS = {"Monday": 1, "Tuesday": 2, "Wednesday": 3}

# В бета-данных нет русского языка. Ручные имена по английскому (персонажа, оружия, материала или таланта):
# главнее автоматических с gi.yatta.moe, так можно поправить перевод или назвать то, что известно по утечкам.
BETA_NAMES_RU = {
    "Danica": "Даника",
    "Anastasya": "Царица (Анастасия)",
}

Progress = Callable[[str, float | None], None]


def _print_progress(text: str, fraction: float | None = None) -> None:
    if fraction is None:
        print(text, flush=True)


# ---------------------------------------------------------------- сеть и файлы

def http_get(url: str, progress: Progress | None = None, label: str = "") -> bytes:
    req = urllib.request.Request(url, headers={"User-Agent": USER_AGENT})
    with urllib.request.urlopen(req, timeout=60) as resp:
        total = int(resp.headers.get("Content-Length") or 0)
        buf = io.BytesIO()
        while chunk := resp.read(1 << 18):
            buf.write(chunk)
            if progress and total:
                progress(tr("{label} {done} / {total} МБ", label=label, done=fmt_float(buf.tell() / 1e6),
                            total=fmt_float(total / 1e6)), buf.tell() / total)
        return buf.getvalue()


def http_json(url: str) -> Any:
    return json.loads(http_get(url))


def read_json(path: Path) -> dict | None:
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None


_DASHES = str.maketrans({"\u2014": "-", "\u2013": "-"})


def _plain_dashes(obj):
    """Длинные тире из игровых текстов меняем на обычный дефис, как во всём проекте."""
    if isinstance(obj, str):
        return obj.translate(_DASHES)
    if isinstance(obj, list):
        return [_plain_dashes(x) for x in obj]
    if isinstance(obj, dict):
        return {k: _plain_dashes(v) for k, v in obj.items()}
    return obj


def write_json(path: Path, data: dict) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(".tmp")
    tmp.write_text(json.dumps(_plain_dashes(data), ensure_ascii=False, separators=(",", ":")), encoding="utf-8")
    tmp.replace(path)


def slug(name: str) -> str:
    return re.sub(r"[^a-z0-9]", "", name.lower())


# ---------------------------------------------------------------- общая классификация

def material_group(mid: int, type_text: str, usage: set[str], base_rarity: int) -> str:
    prefix = mid // 1000
    if mid == MORA or mid in CHAR_EXP_BOOKS or mid in WEAPON_ORES:
        return "mora_exp"
    if mid == CROWN:
        return "crown"
    if type_text == "Character Ascension Material" or 104100 <= mid < 104200:
        return "gem"
    if prefix == 104:
        return "book"
    if prefix == 113:
        return "weekly" if "talent" in usage else "boss"
    if prefix in (100, 101) or type_text.startswith("Local Specialty"):
        return "local"
    if prefix == 114 or type_text == "Weapon Ascension Material":
        return "weapon"
    if prefix == 112:
        # обычные дропы начинаются с 1★, элитные - с 2★
        return "common" if base_rarity <= 1 else "elite"
    return "other"


# ---------------------------------------------------------------- genshin-db

def _read_tgz(blob: bytes) -> tuple[dict, dict]:
    with tarfile.open(fileobj=io.BytesIO(blob), mode="r:gz") as tf:
        pkg = json.load(tf.extractfile("package/package.json"))
        data = json.load(tf.extractfile("package/src/min/data.min.json"))
    return data, pkg


def _norm_costs(costs: dict, keys: list[str]) -> list[list[list[int]]]:
    return [[[x["id"], x["count"]] for x in costs[k] if x.get("count")] for k in keys if k in costs]


def _sources(m: dict) -> list[str]:
    """Где добыть. Заглушки игры («Можно создать: {0}») выкидываем: показать их нечем."""
    return [s for s in m.get("sources", []) if "{" not in s]


def build_released(raw: dict, pkg: dict) -> dict:
    en = raw["data"]["English"]
    ru = raw["data"]["Russian"]
    images = raw["image"]

    def img(folder: str, key: str) -> dict:
        return images.get(folder, {}).get(key, {})

    characters = []

    def make_character(key, c_en, c_ru, t_key, img_key):
        t_en, t_ru = en["talents"][t_key], ru["talents"][t_key]
        t_img = img("talents", t_key)
        return {
            "key": key,
            "id": c_en["id"],
            "name": c_ru["name"],
            "name_en": c_en["name"],
            "rarity": c_en["rarity"],
            "element": c_ru["elementText"],
            "element_en": c_en["elementText"],
            "weapon": c_ru["weaponText"],
            "weapon_en": c_en["weaponText"],
            "weapon_type": c_en["weaponType"],
            "icon": img("characters", img_key).get("filename_icon", ""),
            "ascension": _norm_costs(c_en["costs"], ASC_KEYS),
            "talents": _norm_costs(t_en["costs"], TALENT_KEYS),
            "talent_names": [t_ru[f"combat{i}"]["name"] for i in (1, 2, 3)],
            "talent_names_en": [t_en[f"combat{i}"]["name"] for i in (1, 2, 3)],
            "talent_icons": [t_img.get(f"filename_combat{i}", "") for i in (1, 2, 3)],
        }

    for key, c in en["characters"].items():
        if key in SKIP_CHARACTERS or key not in en["talents"] or not c.get("costs"):
            continue
        characters.append(make_character(key, c, ru["characters"][key], key, key))

    element_ru = {c["element_en"].lower(): c["element"] for c in characters}
    for el in TRAVELER_ELEMENTS:
        t_key = f"traveler{el}"
        if t_key not in en["talents"]:
            continue
        ch = make_character(f"traveler_{el}", en["characters"]["aether"], ru["characters"]["aether"], t_key, "aether")
        ch["id"] = f"10000005-{el}"
        ch["name"] = f"Путешественник ({element_ru.get(el, el.title())})"
        ch["name_en"] = f"Traveler ({el.title()})"
        ch["element"] = element_ru.get(el, el.title())
        ch["element_en"] = el.title()
        characters.append(ch)

    weapons = []
    for key, w in en["weapons"].items():
        if not w.get("costs"):
            continue
        weapons.append({
            "key": key,
            "id": w["id"],
            "name": ru["weapons"][key]["name"],
            "name_en": w["name"],
            "rarity": w["rarity"],
            "weapon": ru["weapons"][key]["weaponText"],
            "weapon_en": w["weaponText"],
            "weapon_type": w["weaponType"],
            "icon": img("weapons", key).get("filename_icon", ""),
            "ascension": _norm_costs(w["costs"], ASC_KEYS),
        })

    usage: dict[int, set[str]] = defaultdict(set)
    cost_names: dict[int, dict[str, str]] = {}
    for folder, ctx in (("characters", "character"), ("talents", "talent"), ("weapons", "weapon")):
        for key in en[folder]:
            for lang, data in (("en", en), ("ru", ru)):
                for lst in data[folder][key].get("costs", {}).values():
                    for x in lst:
                        cost_names.setdefault(x["id"], {})[lang] = x["name"]
                        if lang == "en":
                            usage[x["id"]].add(ctx)

    materials_en = {m["id"]: m for m in en["materials"].values()}
    materials_ru = {m["id"]: m for m in ru["materials"].values()}
    material_img = {m["id"]: img("materials", key) for key, m in en["materials"].items()}

    # алхимия: только «3 предмета -> 1 предмет следующего уровня»
    name_to_id = {names["en"]: mid for mid, names in cost_names.items() if "en" in names}
    name_to_id.update({m["name"]: mid for mid, m in materials_en.items() if m.get("category") == "AVATAR_MATERIAL"})
    recipes = {}
    for c in en["crafts"].values():
        recipe = c.get("recipe") or []
        if len(recipe) != 1 or recipe[0].get("count") != 3 or c.get("resultCount") != 1:
            continue
        dst, src = name_to_id.get(c["name"]), recipe[0]["id"]
        if dst is None or dst == src or src == MORA:
            continue
        recipes[dst] = {"from": src, "count": 3, "mora": c.get("moraCost", 0)}

    used = set(usage) | {MORA, *CHAR_EXP_BOOKS, *WEAPON_ORES}
    changed = True
    while changed:
        changed = False
        for dst, r in recipes.items():
            if dst in used and r["from"] not in used:
                used.add(r["from"])
                changed = True
    recipes = {dst: r for dst, r in recipes.items() if dst in used}

    def chain_base(mid: int) -> tuple[int, int]:
        depth = 0
        while mid in recipes:
            mid = recipes[mid]["from"]
            depth += 1
        return mid, depth

    family_usage: dict[int, set[str]] = defaultdict(set)
    family_rarity: dict[int, int] = {}
    for mid in used:
        base, depth = chain_base(mid)
        family_usage[base] |= usage.get(mid, set())
        if materials_en.get(mid, {}).get("rarity"):
            family_rarity.setdefault(base, materials_en[mid]["rarity"] - depth)

    materials = {}
    for mid in sorted(used):
        m_en, m_ru = materials_en.get(mid, {}), materials_ru.get(mid, {})
        names = cost_names.get(mid, {})
        base, depth = chain_base(mid)
        base_rarity = family_rarity.get(base, 1)
        group = material_group(mid, m_en.get("typeText") or "", family_usage[base], base_rarity)
        rarity = m_en.get("rarity") or (family_rarity.get(base, {"boss": 4, "weekly": 5}.get(group, 1)) + depth)
        materials[str(mid)] = {
            "name": m_ru.get("name") or names.get("ru") or names.get("en") or str(mid),
            "name_en": m_en.get("name") or names.get("en") or str(mid),
            "rarity": rarity,
            "icon": material_img.get(mid, {}).get("filename_icon") or f"UI_ItemIcon_{mid}",
            "group": group,
            "sort": [base, depth],
            "sources": _sources(m_ru),
            "sources_en": _sources(m_en),
        }
        if m_en.get("daysOfWeek") and m_en.get("dropDomainName"):
            materials[str(mid)]["week"] = WEEK_GROUPS.get(m_en["daysOfWeek"][0], 0)
            materials[str(mid)]["domain"] = slug(m_en["dropDomainName"])

    domains = build_domains(en, ru)
    bosses = build_bosses(en, ru, materials)
    enemies = build_enemies(en, ru, images.get("enemies", {}), materials)

    # типичная мора за крафт по (группа, редкость результата) - для новых материалов из беты
    mora_votes: dict[str, Counter] = defaultdict(Counter)
    for dst, r in recipes.items():
        m = materials[str(dst)]
        mora_votes[f"{m['group']}:{m['rarity']}"][r["mora"]] += 1
    craft_mora = {k: v.most_common(1)[0][0] for k, v in mora_votes.items()}

    game_version = ""
    if m := re.search(r"v(\d+\.\d+)", pkg.get("description", "")):
        game_version = m.group(1)

    return {
        "meta": {"genshin_db": pkg.get("version", ""), "game_version": game_version, "built": date.today().isoformat(),
                 "schema": RELEASED_SCHEMA},
        "materials": materials,
        "crafts": {str(k): v for k, v in sorted(recipes.items())},
        "craft_mora": craft_mora,
        "domains": domains,
        "bosses": bosses,
        "enemies": enemies,
        "characters": characters,
        "weapons": weapons,
    }


def _domain_title(name: str) -> str:
    """«Domain of Mastery: Frosted Altar» -> «Frosted Altar»: в русских данных приставки разные."""
    return name.split(": ", 1)[-1]


def build_domains(en: dict, ru: dict) -> dict:
    """Подземелья книг и материалов оружия: название, где вход и регион. Дни - у материалов (поле week)."""
    domains_en = {d["id"]: d for d in en["domains"].values()}
    domains_ru = {d["id"]: d for d in ru["domains"].values()}
    materials_ru = {m["id"]: m for m in ru["materials"].values()}
    domains = {}
    for m in en["materials"].values():
        if not (m.get("dropDomainName") and m.get("daysOfWeek")):
            continue
        key = slug(m["dropDomainName"])
        if key in domains:
            continue
        d_en, d_ru = domains_en.get(m.get("dropDomainId"), {}), domains_ru.get(m.get("dropDomainId"), {})
        domains[key] = {
            "name": _domain_title(materials_ru.get(m["id"], {}).get("dropDomainName") or m["dropDomainName"]),
            "name_en": _domain_title(m["dropDomainName"]),
            "place": d_ru.get("entranceName") or d_en.get("entranceName", ""),
            "place_en": d_en.get("entranceName", ""),
            "region": d_ru.get("regionName") or d_en.get("regionName", ""),
            "region_en": d_en.get("regionName", ""),
            "kind": "talent" if d_en.get("domainType") == "UI_ABYSSUS_AVATAR_PROUD" else "weapon",
        }
    return dict(sorted(domains.items()))


def build_bosses(en: dict, ru: dict, materials: dict) -> dict:
    """Боссы и еженедельные боссы с их материалами. Враги с одинаковым дропом (два вишапа) - одна запись."""
    enemies_ru = {e["id"]: e for e in ru["enemies"].values()}
    bosses: dict[str, dict] = {}
    by_drops: dict[tuple, str] = {}
    for e in en["enemies"].values():
        drops = [r["id"] for r in e.get("rewardPreview", [])
                 if materials.get(str(r["id"]), {}).get("group") in ("boss", "weekly")]
        if not drops:
            continue
        name_ru = enemies_ru.get(e["id"], {}).get("name") or e["name"]
        if (key := by_drops.get(tuple(drops))) is not None:
            bosses[key]["name"] += f" / {name_ru}"
            bosses[key]["name_en"] += f" / {e['name']}"
            continue
        key = by_drops[tuple(drops)] = slug(e["name"])
        bosses[key] = {
            "name": name_ru,
            "name_en": e["name"],
            "weekly": materials[str(drops[0])]["group"] == "weekly",
            "drops": drops,
        }
    return dict(sorted(bosses.items()))


def _dropped_by(source: str) -> str:
    """«Dropped by Lv. 40+ Tenebrous Mimiflora» -> «tenebrousmimiflora»."""
    return slug(re.sub(r"^Dropped by (Lv\. \d+\+ )?", "", source))


def build_enemies(en: dict, ru: dict, icons: dict, materials: dict) -> dict:
    """Обычные враги и элитки, с которых падают материалы 112xxx. Одна запись на запись архива: разновидности
    (хиличурл-боец, гренадёр…) роняют одно и то же. drops - сколько в среднем за победу (rewardPreview)."""
    enemies_ru = {e["id"]: e for e in ru["enemies"].values()}
    enemies: dict[str, dict] = {}

    def add(key: str, e: dict, drops: dict[int, float]) -> None:
        e_ru = enemies_ru.get(e["id"], {})
        inv, inv_ru = e.get("investigation") or {}, e_ru.get("investigation") or {}
        name_en = inv.get("name") or e["name"]
        img = icons.get(key, {})
        icon = (img.get("filename_investigationIcon") if inv else "") or img.get("filename_icon", "")
        entry = enemies.setdefault(slug(name_en), {
            "name": inv_ru.get("name") or e_ru.get("name") or name_en,
            "name_en": name_en,
            "icon": icon,
            # раздел архива («Элитные враги») точнее enemyType: маги Бездны там элитные, а enemyType у них COMMON
            "elite": (inv.get("categoryType") or e.get("enemyType", "")).lower() == "elite",
            "family": e_ru.get("categoryText") or e.get("categoryText", ""),
            "family_en": e.get("categoryText", ""),
            "ids": [], "members": [], "members_en": [], "drops": {},
        })
        entry["icon"] = entry["icon"] or icon
        if e["id"] not in entry["ids"]:
            entry["ids"].append(e["id"])
            entry["members"].append(e_ru.get("name") or e["name"])
            entry["members_en"].append(e["name"])
        for mid, n in drops.items():
            entry["drops"][mid] = max(n, entry["drops"].get(mid, 0))

    for key, e in en["enemies"].items():
        drops = {r["id"]: r.get("count") or 0 for r in e.get("rewardPreview", []) if r["id"] // 1000 == 112}
        if drops:
            add(key, e, drops)

    # у кого-то genshin-db не знает наград (мимифлора): ищем по «Dropped by …» в источниках материала
    dropped = {mid for entry in enemies.values() for mid in entry["drops"]}
    by_name = {slug(e["name"]): key for key, e in en["enemies"].items()}
    for mid, m in materials.items():
        if int(mid) // 1000 != 112 or int(mid) in dropped:
            continue
        for source in m.get("sources_en", []):
            if (key := by_name.get(_dropped_by(source))) is not None:
                add(key, en["enemies"][key], {int(mid): 0})

    for entry in enemies.values():
        entry["drops"] = [[mid, n] for mid, n in sorted(entry["drops"].items())]
    return dict(sorted(enemies.items()))


def update_released(progress: Progress, force: bool = False) -> dict:
    progress(tr("Проверяю версию genshin-db…"), None)
    meta = http_json(NPM + "latest")
    current = read_json(data_file("released.json"))
    current_meta = (current or {}).get("meta", {})
    # база старого формата перекачивается, даже если версия та же: в ней нет английских талантов и источников
    if (current and not force and current_meta.get("genshin_db") == meta["version"]
            and current_meta.get("schema", 1) >= RELEASED_SCHEMA):
        progress(tr("genshin-db {version} уже актуален", version=meta["version"]), None)
        return current
    progress(tr("Скачиваю genshin-db {version}…", version=meta["version"]), None)
    blob = http_get(meta["dist"]["tarball"], progress, "genshin-db:")
    progress(tr("Разбираю данные genshin-db…"), None)
    raw, pkg = _read_tgz(blob)
    data = build_released(raw, pkg)
    write_json(RELEASED_FILE, data)
    progress(tr("Релиз: {characters} персонажей, {weapons} оружий (игра {game})", characters=len(data["characters"]),
                weapons=len(data["weapons"]), game=data["meta"]["game_version"]), None)
    return data


# ---------------------------------------------------------------- бета (nanoka.cc)

def _cost(mats: list[dict], mora: int) -> list[list[int]]:
    cost = [[m["id"], m["count"]] for m in mats if m.get("count")]
    if mora:
        cost.insert(0, [MORA, mora])
    return cost


def build_beta(released: dict, progress: Progress) -> dict:
    progress(tr("Загружаю манифест беты (nanoka.cc)…"), None)
    manifest = http_json(f"{NANOKA}/manifest.json")["gi"]
    version = manifest["latest"]
    base = f"{NANOKA}/gi/{version}"
    char_list = http_json(f"{base}/character.json")
    weapon_list = http_json(f"{base}/weapon.json")
    items = http_json(f"{base}/en/item.json")

    known_chars = {c["id"] for c in released["characters"]}
    known_weapons = {w["id"] for w in released["weapons"]}
    known_keys = {c["key"] for c in released["characters"]} | {w["key"] for w in released["weapons"]}
    element_ru = {c["element_en"]: c["element"] for c in released["characters"]}
    weapon_ru = {w["weapon_type"]: w["weapon"] for w in released["weapons"]}
    weapon_en = WEAPON_EN | {w["weapon_type"]: w["weapon_en"] for w in released["weapons"] if w.get("weapon_en")}

    def is_beta(entry: dict) -> bool:
        return (entry.get("release") or "").startswith("1970") or (entry.get("release") or "") > date.today().isoformat()

    def make_key(name_en: str) -> str:
        key = slug(name_en)
        return key if key and key not in known_keys else f"beta_{key}"

    usage: dict[int, set[str]] = defaultdict(set)
    characters, weapons = [], []

    new_chars = [cid for cid in char_list if cid.isdigit() and int(cid) not in known_chars and int(cid) not in SKIP_CHARACTER_IDS]
    for i, cid in enumerate(new_chars):
        progress(tr("Бета-персонаж {name}…", name=char_list[cid].get("en", cid)), None)
        d = http_json(f"{base}/en/character/{cid}.json")
        mats = d.get("materials") or {}
        if len(mats.get("ascensions") or []) != 6 or len(mats.get("talents") or []) < 3:
            continue
        skills = [s for s in d.get("skills", []) if len(s.get("promote", {})) > 1][:3]
        asc = [_cost(a["mats"], a.get("cost", 0)) for a in mats["ascensions"]]
        talents = [[_cost(lv["mats"], lv.get("cost", 0)) for lv in t] for t in mats["talents"][:3]]
        for phase in asc:
            for mid, _ in phase:
                usage[mid].add("character")
        for t in talents:
            for lv in t:
                for mid, _ in lv:
                    usage[mid].add("talent")
        name_en = d.get("name") or char_list[cid].get("en", cid)
        element_en = d.get("element") or char_list[cid].get("element", "")
        weapon_type = d.get("weapon") or char_list[cid].get("weapon", "")
        rarity = 5 if "ORANGE" in str(d.get("rarity", char_list[cid].get("rank", ""))) else 4
        characters.append({
            "key": make_key(name_en),
            "id": int(cid),
            "name": name_en,  # русское подставит localize_beta
            "name_en": name_en,
            "rarity": rarity,
            "element": element_ru.get(element_en, element_en),
            "element_en": element_en,
            "weapon": weapon_ru.get(weapon_type, weapon_type),
            "weapon_en": weapon_en.get(weapon_type, weapon_type),
            "weapon_type": weapon_type,
            "icon": d.get("icon") or char_list[cid].get("icon", ""),
            "ascension": asc,
            "talents_per": talents,
            "talent_names": [s.get("name", "") for s in skills] + [""] * (3 - len(skills)),  # русские - в localize_beta
            "talent_names_en": [s.get("name", "") for s in skills] + [""] * (3 - len(skills)),
            "talent_ids": [s.get("id", 0) for s in skills] + [0] * (3 - len(skills)),
            "talent_icons": [s["promote"].get("0", {}).get("icon", "") for s in skills] + [""] * (3 - len(skills)),
            "beta": is_beta(char_list[cid]),
        })

    # обычное оружие - id 11xxx..15xxx; остальное (224xxx, 3x0xxx…) - предметы режима Miliastra
    new_weapons = [wid for wid in weapon_list
                   if wid.isdigit() and 10000 <= int(wid) < 20000 and int(wid) not in known_weapons]
    for wid in new_weapons:
        info = weapon_list[wid]
        progress(tr("Бета-оружие {name}…", name=info.get("en", wid)), None)
        d = http_json(f"{base}/en/weapon/{wid}.json")
        mats = d.get("materials") or {}
        phases = [mats[k] for k in sorted(mats, key=int)]
        if len(phases) not in (4, 6):
            continue
        asc = [_cost(p["mats"], p.get("cost", 0)) for p in phases]
        for phase in asc:
            for mid, _ in phase:
                usage[mid].add("weapon")
        name_en = d.get("name") or info.get("en", wid)
        weapon_type = d.get("weapon_type") or info.get("type", "")
        weapons.append({
            "key": make_key(name_en),
            "id": int(wid),
            "name": name_en,
            "name_en": name_en,
            "rarity": int(d.get("rarity") or info.get("rank") or 1),
            "weapon": weapon_ru.get(weapon_type, weapon_type),
            "weapon_en": weapon_en.get(weapon_type, weapon_type),
            "weapon_type": weapon_type,
            "icon": d.get("icon") or info.get("icon", ""),
            "ascension": asc,
            "beta": True,  # в genshin-db его ещё нет
        })

    # новые материалы и их цепочки крафта (3 -> 1 с соседним id и редкостью на 1 выше)
    known_mats = {int(k) for k in released["materials"]}
    materials, crafts = {}, {}

    def item(mid: int) -> dict | None:
        return items.get(str(mid))

    def chain_down(mid: int) -> list[int]:
        chain = [mid]
        while True:
            cur, prev = item(chain[-1]), item(chain[-1] - 1)
            if not (cur and prev and prev.get("type") == cur.get("type") and prev.get("rank") == cur.get("rank", 0) - 1):
                return chain
            chain.append(chain[-1] - 1)

    pending = [mid for mid in usage if mid not in known_mats]
    for mid in pending:
        info = item(mid)
        if not info:
            continue
        chain = chain_down(mid)  # [mid, mid-1, ...]
        base_id, depth = chain[-1], len(chain) - 1
        base_rarity = (item(base_id) or {}).get("rank", 1)
        family_usage = set().union(*(usage.get(x, set()) for x in chain))
        group = material_group(mid, info.get("type", ""), family_usage, base_rarity)
        if group not in TIERED_GROUPS:
            chain, base_id, depth = [mid], mid, 0
        for tier_from_top, x in enumerate(chain):
            if x in known_mats or str(x) in materials:
                continue
            xi = item(x)
            materials[str(x)] = {
                "name": xi["name"],
                "name_en": xi["name"],
                "rarity": xi.get("rank", 1),
                "icon": xi.get("icon") or f"UI_ItemIcon_{x}",
                "group": group,
                "sort": [base_id, depth - tier_from_top],
                "sources": [],
                "sources_en": [],
                "beta": True,
            }
        for upper, lower in zip(chain, chain[1:]):
            if upper not in known_mats:
                rarity = (item(upper) or {}).get("rank", 1)
                mora = released.get("craft_mora", {}).get(f"{group}:{rarity}", 0)
                crafts[str(upper)] = {"from": lower, "count": 3, "mora": mora}

    weekdays = {k: v["week"] for k, v in items.items() if v.get("week")}
    progress(tr("Бета {version}: {characters} персонажей, {weapons} оружий, {materials} новых материалов",
                version=version, characters=len(characters), weapons=len(weapons), materials=len(materials)), None)
    return {
        "meta": {"version": version, "live": manifest.get("live", ""), "built": date.today().isoformat()},
        "characters": characters,
        "weapons": weapons,
        "materials": materials,
        "crafts": crafts,
        "weekdays": weekdays,
    }


# ---------------------------------------------------------------- русские имена для беты (gi.yatta.moe)

NAME_KINDS = ("characters", "weapons", "materials", "talents")


def load_names_ru() -> dict[str, dict[str, str]]:
    """Накопленный словарь {вид: {id: имя}}, таланты по id умения. Битый файл считаем пустым."""
    raw = read_json(BETA_NAMES_FILE)
    raw = raw if isinstance(raw, dict) else {}
    names = {}
    for kind in NAME_KINDS:
        section = raw.get(kind)
        names[kind] = {str(k): v for k, v in section.items() if isinstance(v, str) and v} if isinstance(section, dict) else {}
    return names


def fetch_names_ru(wanted: dict[str, set[str]], progress: Progress) -> dict[str, dict[str, str]]:
    """Русские имена с gi.yatta.moe для нужных id. После первой ошибки сайт больше не дёргаем:
    возвращаем то, что успели найти, остальное возьмётся из словаря."""
    found: dict[str, dict[str, str]] = {kind: {} for kind in NAME_KINDS}
    try:
        for kind, path in (("characters", "avatar"), ("weapons", "weapon"), ("materials", "material")):
            if wanted[kind]:
                items = http_json(f"{YATTA}/{path}")["data"]["items"]
                found[kind] = {i: items[i]["name"] for i in wanted[kind] if items.get(i, {}).get("name")}
        for cid in found["characters"]:
            for t in (http_json(f"{YATTA}/avatar/{cid}")["data"].get("talent") or {}).values():
                if str(t.get("skillId")) in wanted["talents"] and t.get("name"):
                    found["talents"][str(t["skillId"])] = t["name"]
    except Exception as exc:  # имена - бонус: сайт может лечь или поменять формат
        progress(tr("Русские имена с gi.yatta.moe недоступны: {error}", error=exc), None)
    return found


def localize_beta(beta: dict, progress: Progress) -> dict[str, dict[str, str]]:
    """Подставляет в бету русские имена и возвращает пополненный словарь.
    Порядок: ручной BETA_NAMES_RU, свежее с gi.yatta.moe, найденное раньше, английское."""
    names = load_names_ru()
    wanted = {
        "characters": {str(c["id"]) for c in beta["characters"]},
        "weapons": {str(w["id"]) for w in beta["weapons"]},
        "materials": set(beta["materials"]),
        "talents": {str(sid) for c in beta["characters"] for sid in c["talent_ids"] if sid},
    }
    if any(wanted.values()):
        progress(tr("Ищу русские имена (gi.yatta.moe)…"), None)
        for kind, found in fetch_names_ru(wanted, progress).items():
            names[kind].update(found)

    def ru(kind: str, key, name_en: str) -> str:
        return BETA_NAMES_RU.get(name_en) or names[kind].get(str(key)) or name_en

    for c in beta["characters"]:
        c["name"] = ru("characters", c["id"], c["name_en"])
        c["talent_names"] = [ru("talents", sid, en) for sid, en in zip(c["talent_ids"], c["talent_names"])]
    for w in beta["weapons"]:
        w["name"] = ru("weapons", w["id"], w["name_en"])
    for mid, m in beta["materials"].items():
        m["name"] = ru("materials", mid, m["name_en"])

    entries = [*beta["characters"], *beta["weapons"], *beta["materials"].values()]
    if entries:
        progress(tr("Русские имена: {found} из {total}", found=sum(e["name"] != e["name_en"] for e in entries),
                    total=len(entries)), None)
    return names


def beta_is_stale(max_age_hours: float = 24) -> bool:
    """Беты нет или она скачана давно - пора тихо обновить при запуске."""
    path = data_file("beta.json")
    return not path.exists() or time.time() - path.stat().st_mtime > max_age_hours * 3600


def update_beta(progress: Progress = _print_progress) -> dict:
    """Обновить только бету (несколько сотен КБ) по текущей релизной базе."""
    released = read_json(data_file("released.json"))
    if released is None:
        raise RuntimeError(tr("нет релизной базы"))
    beta = build_beta(released, progress)
    write_json(BETA_NAMES_FILE, localize_beta(beta, progress))
    write_json(BETA_FILE, beta)
    return beta["meta"] | {
        "characters": [c["name"] for c in beta["characters"]],
        "weapons": [w["name"] for w in beta["weapons"]],
        "characters_en": [c["name_en"] for c in beta["characters"]],
        "weapons_en": [w["name_en"] for w in beta["weapons"]],
    }


def update_all(progress: Progress = _print_progress, force: bool = False) -> dict:
    """Обновляет обе части базы. Ошибка беты не мешает обновлению релиза."""
    update_released(progress, force)
    result = {"released": read_json(data_file("released.json"))["meta"], "beta": None, "beta_error": None}
    try:
        result["beta"] = update_beta(progress)
    except Exception as exc:  # бета - бонус, сеть/формат могут меняться
        result["beta_error"] = str(exc)
        progress(tr("Бета-данные недоступны: {error}", error=exc), None)
    return result


def main() -> int:
    parser = argparse.ArgumentParser(description="Обновить игровую базу Vesper")
    parser.add_argument("--force", action="store_true", help="перекачать genshin-db, даже если версия та же")
    args = parser.parse_args()
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    result = update_all(force=args.force)
    if result["beta"]:
        print("Бета-персонажи:", ", ".join(result["beta"]["characters"]) or "-")
        print("Бета-оружие:", ", ".join(result["beta"]["weapons"]) or "-")
    return 0


if __name__ == "__main__":
    sys.exit(main())
