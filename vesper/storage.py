"""Состояние пользователя (план и инвентарь) и его сохранение в JSON."""

from __future__ import annotations

import json
import os
import uuid
from dataclasses import asdict, dataclass, field
from pathlib import Path

from .calc import Requirements, character_requirements, max_level, weapon_requirements
from .farming import CONDENSED_RESIN, FRAGILE_RESIN
from .gamedata import GameData

STATE_VERSION = 1


@dataclass
class PlanEntry:
    kind: str  # "character" | "weapon"
    key: str
    uid: str = field(default_factory=lambda: uuid.uuid4().hex[:12])
    enabled: bool = True
    cur_level: int = 1
    cur_ascended: bool = False
    tgt_level: int = 90
    tgt_ascended: bool = False
    talents: list[list[int]] = field(default_factory=lambda: [[1, 10], [1, 10], [1, 10]])
    owner: str | None = None  # uid персонажа, для которого оружие
    gid: int | str | None = None  # игровой id: по нему цель находится, если ключ сменился (бета -> релиз)

    @classmethod
    def from_dict(cls, d: dict) -> "PlanEntry":
        known = {f for f in cls.__dataclass_fields__}
        return cls(**{k: v for k, v in d.items() if k in known})


@dataclass
class UserState:
    inventory: dict[int, int] = field(default_factory=dict)
    plan: list[PlanEntry] = field(default_factory=list)
    allow_craft: bool = True
    onboarded: bool = False  # видел ли окно знакомства
    skip_version: str = ""  # тег релиза, о котором просили больше не напоминать
    server: str = "eu"  # от сервера зависит, когда в игре начинается новый день
    resin_per_day: int = 200
    resin_now: int = 0  # запас смолы: оригинальная на счётчике сейчас, хрупкая и мимолётная - в штуках
    fragile_resin: int = 0
    transient_resin: int = 0
    language: str = ""  # "ru" или "en"; пусто - ещё не выбран, возьмётся из языка системы
    show_leaks: bool = False  # вкладка «События»: показывать бету и сборки из утечек
    auto_import: bool = False  # помощник захвата слушает игру, пока открыт Vesper

    def to_json(self) -> dict:
        return {
            "version": STATE_VERSION,
            "language": self.language,
            "allow_craft": self.allow_craft,
            "onboarded": self.onboarded,
            "skip_version": self.skip_version,
            "server": self.server,
            "resin_per_day": self.resin_per_day,
            "resin_now": self.resin_now,
            "fragile_resin": self.fragile_resin,
            "transient_resin": self.transient_resin,
            "show_leaks": self.show_leaks,
            "auto_import": self.auto_import,
            "inventory": {str(k): v for k, v in sorted(self.inventory.items()) if v},
            "plan": [asdict(e) for e in self.plan],
        }

    @classmethod
    def from_json(cls, d: dict) -> "UserState":
        return cls(
            inventory={int(k): int(v) for k, v in d.get("inventory", {}).items()},
            plan=[PlanEntry.from_dict(e) for e in d.get("plan", [])],
            allow_craft=bool(d.get("allow_craft", True)),
            onboarded=bool(d.get("onboarded", False)),
            skip_version=str(d.get("skip_version", "")),
            server=str(d.get("server", "eu")),
            resin_per_day=int(d.get("resin_per_day", 200)),
            # густую до 2.1 вводили руками, теперь её считает план: сделанную добавляем к запасу по 60 за штуку
            resin_now=int(d.get("resin_now", 0)) + int(d.get("condensed_resin", 0)) * CONDENSED_RESIN,
            fragile_resin=int(d.get("fragile_resin", 0)),
            transient_resin=int(d.get("transient_resin", 0)),
            language=str(d.get("language", "ru")),  # сохранения до 2.0 - из русской версии, её и оставляем
            show_leaks=bool(d.get("show_leaks", False)),
            auto_import=bool(d.get("auto_import", False)),
        )

    def entry(self, uid: str | None) -> PlanEntry | None:
        return next((e for e in self.plan if e.uid == uid), None)

    @property
    def resin_stock(self) -> int:
        """Вся смола в запасе: оригинальная сейчас, хрупкая и мимолётная (каждая восполняет 60)."""
        return self.resin_now + (self.fragile_resin + self.transient_resin) * FRAGILE_RESIN


def load_state(path: Path) -> UserState:
    if not path.exists():
        return UserState()
    return UserState.from_json(json.loads(path.read_text(encoding="utf-8")))


def save_state(state: UserState, path: Path) -> None:
    tmp = path.with_suffix(".tmp")
    tmp.write_text(json.dumps(state.to_json(), ensure_ascii=False, indent=1), encoding="utf-8")
    os.replace(tmp, path)


def new_entry(gd: GameData, kind: str, key: str) -> PlanEntry:
    entry = PlanEntry(kind=kind, key=key)
    entry.gid = (gd.characters if kind == "character" else gd.weapons)[key].id
    if kind == "weapon":
        entry.tgt_level = max_level(gd.weapons[key].max_phase)
        entry.talents = []
    return entry


def planned(state: UserState, kind: str, key: str) -> PlanEntry | None:
    return next((e for e in state.plan if e.kind == kind and e.key == key), None)


def add_to_plan(gd: GameData, state: UserState, kind: str, key: str) -> tuple[PlanEntry, bool]:
    """Новая цель с целями по умолчанию в конец плана. Если она уже в плане - та, что есть, и False."""
    if (entry := planned(state, kind, key)) is not None:
        return entry, False
    entry = new_entry(gd, kind, key)
    state.plan.append(entry)
    return entry, True


def resolve_entry(gd: GameData, entry: PlanEntry) -> bool:
    """Есть ли цель в базе. Если ключ поменялся, но id тот же - чинит ключ."""
    table = gd.characters if entry.kind == "character" else gd.weapons
    if entry.key in table:
        entry.gid = table[entry.key].id
        return True
    obj = (gd.character_by_id if entry.kind == "character" else gd.weapon_by_id)(entry.gid)
    if obj is None:
        return False
    entry.key = obj.key
    return True


def requirements_for(gd: GameData, entry: PlanEntry) -> Requirements:
    if entry.kind == "character":
        return character_requirements(
            gd.characters[entry.key],
            entry.cur_level,
            entry.cur_ascended,
            entry.tgt_level,
            entry.tgt_ascended,
            [tuple(t) for t in entry.talents],
        )
    return weapon_requirements(
        gd.weapons[entry.key],
        entry.cur_level,
        entry.cur_ascended,
        entry.tgt_level,
        entry.tgt_ascended,
    )
