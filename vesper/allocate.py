"""Распределение инвентаря по целям в порядке приоритета с учётом алхимии.

Цели обрабатываются строго по очереди: первая забирает со склада всё, что ей
нужно, остаток достаётся следующей и т.д. Внутри одной цели:

1. Каждый материал сначала берётся со склада напрямую.
2. Нехватка закрывается крафтом из младших ступеней той же цепочки
   (3 младших -> 1 старший, рекурсивно), от младших ступеней к старшим,
   чтобы крафт старших не съедал то, что нужно на младшие ступени.
3. Книги опыта / руда выдаются как опыт: крупные - пока не превышают
   потребность, затем добивается минимальной книгой.
4. Мора списывается последней: прокачка + стоимость крафта.
"""

from __future__ import annotations

from collections import Counter
from dataclasses import dataclass, field

from .calc import Requirements
from .gamedata import CHARACTER_EXP_ITEMS, MORA, WEAPON_EXP_ITEMS, GameData


@dataclass
class Line:
    material: int
    need: int
    from_stock: int = 0
    crafted: int = 0

    @property
    def missing(self) -> int:
        return max(0, self.need - self.from_stock - self.crafted)


@dataclass
class ExpLine:
    kind: str  # "character" | "weapon"
    need: int
    items_used: dict[int, int] = field(default_factory=dict)
    covered: int = 0  # опыт выданных книг/руды (может немного превышать need)

    @property
    def missing(self) -> int:
        return max(0, self.need - self.covered)


@dataclass
class CraftStep:
    source: int
    result: int
    count: int  # сколько result получено
    source_used: int
    mora: int


@dataclass
class EntryAllocation:
    uid: str
    lines: list[Line]
    exp: ExpLine | None
    crafts: list[CraftStep]
    craft_mora: int

    def line(self, material: int) -> Line | None:
        return next((ln for ln in self.lines if ln.material == material), None)

    @property
    def missing_count(self) -> int:
        return sum(1 for ln in self.lines if ln.missing) + (1 if self.exp and self.exp.missing else 0)

    @property
    def complete(self) -> bool:
        return self.missing_count == 0


def coverage(alloc: EntryAllocation | None) -> float:
    """Доля обеспеченности цели: среднее по позициям (опыт - одна позиция)."""
    if alloc is None:
        return 0.0
    parts = [min(1.0, (ln.from_stock + ln.crafted) / ln.need) for ln in alloc.lines if ln.need]
    if alloc.exp and alloc.exp.need:
        parts.append(min(1.0, alloc.exp.covered / alloc.exp.need))
    return sum(parts) / len(parts) if parts else 1.0


@dataclass
class AllocationResult:
    entries: list[EntryAllocation]
    crafts: list[CraftStep]  # суммарно по всем целям, в порядке выполнения
    missing: dict[int, int]  # материал -> сколько не хватает
    missing_exp: dict[str, int]  # "character"/"weapon" -> сколько опыта не хватает
    leftover: dict[int, int]  # что останется на складе

    def entry(self, uid: str) -> EntryAllocation | None:
        return next((e for e in self.entries if e.uid == uid), None)


class _Allocator:
    def __init__(self, gd: GameData, inventory: dict[int, int], allow_craft: bool):
        self.gd = gd
        self.stock: Counter = Counter({mid: n for mid, n in inventory.items() if n > 0})
        self.allow_craft = allow_craft

    # --- крафт

    def obtainable(self, mid: int) -> int:
        """Сколько единиц материала можно иметь на руках с учётом крафта из младших."""
        n = self.stock[mid]
        craft = self.gd.crafts.get(mid)
        if craft:
            n += self.obtainable(craft.source) // craft.count
        return n

    def craft(self, mid: int, qty: int, steps: list[CraftStep]) -> None:
        """Скрафтить ровно qty единиц mid (вызывающий проверил, что это возможно)."""
        craft = self.gd.crafts[mid]
        need_src = qty * craft.count
        have = self.stock[craft.source]
        if have < need_src:
            self.craft(craft.source, need_src - have, steps)
        self.stock[craft.source] -= need_src
        self.stock[mid] += qty
        steps.append(CraftStep(craft.source, mid, qty, need_src, qty * craft.mora))

    # --- опыт

    def take_exp(self, kind: str, need: int) -> ExpLine:
        items = CHARACTER_EXP_ITEMS if kind == "character" else WEAPON_EXP_ITEMS
        line = ExpLine(kind, need)
        used: Counter = Counter()
        remaining = need
        for mid, value in items:  # от крупных к мелким, не превышая потребность
            n = min(self.stock[mid], remaining // value)
            used[mid] += n
            remaining -= n * value
        if remaining > 0:  # остаток - одной минимальной подходящей книгой
            for mid, value in reversed(items):
                if self.stock[mid] - used[mid] > 0 and value >= remaining:
                    used[mid] += 1
                    remaining -= value
                    break
        for mid, value in reversed(items):  # если и так не хватило - всё, что осталось
            while remaining > 0 and self.stock[mid] - used[mid] > 0:
                used[mid] += 1
                remaining -= value
        for mid, n in used.items():
            self.stock[mid] -= n
        line.items_used = {mid: n for mid, n in used.items() if n}
        line.covered = need - remaining
        return line

    # --- одна цель

    def process(self, uid: str, req: Requirements) -> EntryAllocation:
        lines = {
            mid: Line(mid, cnt)
            for mid, cnt in req.materials.items()
            if cnt > 0 and mid != MORA
        }
        for ln in lines.values():
            take = min(self.stock[ln.material], ln.need)
            self.stock[ln.material] -= take
            ln.from_stock = take

        steps: list[CraftStep] = []
        if self.allow_craft:
            for ln in sorted(lines.values(), key=lambda l: self.gd.craft_depth(l.material)):
                craft = self.gd.crafts.get(ln.material)
                if not ln.missing or craft is None:
                    continue
                n = min(ln.missing, self.obtainable(craft.source) // craft.count)
                if n:
                    self.craft(ln.material, n, steps)
                    self.stock[ln.material] -= n
                    ln.crafted = n

        exp_line = self.take_exp(req.exp_kind, req.exp) if req.exp > 0 else None

        craft_mora = sum(s.mora for s in steps)
        mora_need = req.materials.get(MORA, 0) + craft_mora
        if mora_need:
            mora = Line(MORA, mora_need)
            mora.from_stock = min(self.stock[MORA], mora_need)
            self.stock[MORA] -= mora.from_stock
            lines[MORA] = mora

        ordered = sorted(lines.values(), key=lambda l: self.gd.material(l.material).sort_key)
        return EntryAllocation(uid, ordered, exp_line, steps, craft_mora)


def allocate(
    gd: GameData,
    inventory: dict[int, int],
    entries: list[tuple[str, Requirements]],
    allow_craft: bool = True,
) -> AllocationResult:
    alloc = _Allocator(gd, inventory, allow_craft)
    results = [alloc.process(uid, req) for uid, req in entries]

    missing: Counter = Counter()
    missing_exp: Counter = Counter()
    merged: dict[tuple[int, int], CraftStep] = {}
    for res in results:
        for ln in res.lines:
            if ln.missing:
                missing[ln.material] += ln.missing
        if res.exp and res.exp.missing:
            missing_exp[res.exp.kind] += res.exp.missing
        for s in res.crafts:
            key = (s.source, s.result)
            if key in merged:
                m = merged[key]
                merged[key] = CraftStep(s.source, s.result, m.count + s.count, m.source_used + s.source_used, m.mora + s.mora)
            else:
                merged[key] = s

    crafts = sorted(merged.values(), key=lambda s: (gd.craft_depth(s.result), gd.material(s.result).sort_key))
    leftover = {mid: n for mid, n in alloc.stock.items() if n > 0}
    return AllocationResult(results, crafts, dict(missing), dict(missing_exp), leftover)
