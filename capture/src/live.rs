//! Живой склад: модель склада и персонажей после входа и изменения, которые сервер шлёт посреди игры.
//!
//! После снимка при входе сервер присылает изменения отдельными сообщениями: с guid из снимка и с итоговыми
//! значениями, а не «+N». id команд и номера полей в корне игра перемешивает каждый патч, поэтому, как и снимок
//! (matchers.rs), такие сообщения узнаём по форме. Признаки и как их проверяли - в docs/live-store-findings.md.
//! Что не проходит все правила, не применяется: склад может отстать до следующего входа, но не испортится.
//! Сообщения от игры сюда не попадают, их отсекает направление ещё в watch.rs.

use std::collections::{BTreeMap, BTreeSet, HashMap};
use std::fmt::Debug;

use auto_artifactarium::r#gen::protos::{AvatarInfo, Item, PropValue};

use crate::matchers::{PROP_LEVEL, PROP_MORA, Wire, fields, find_player_props, parse_item, read_varint};

/// Свойства персонажа: опыт и возвышение (уровень - PROP_LEVEL).
pub(crate) const PROP_EXP: u32 = 1001;
pub(crate) const PROP_ASCENSION: u32 = 1002;
/// Склад рюкзака. У чайника свой тип склада, его не трогаем.
const STORE_PACK: u64 = 1;
/// Уровни талантов. В сообщении о таланте всё, что больше, - guid, id навыка и служебные номера.
const TALENT_LEVELS: std::ops::RangeInclusive<u64> = 1..=15;

#[derive(Debug, PartialEq)]
pub enum Applied {
    /// модель поменялась
    Changed,
    /// правило сработало, но значения те же
    Same,
    /// это не изменение
    NotChange,
    /// похоже на изменение, но не все правила сошлись, поэтому не применяем. Текст без id:
    /// журнал схлопывает одинаковые строки
    Doubt(&'static str),
}

/// Снимок входа плюс принятые изменения.
pub struct Model {
    items: BTreeMap<u64, Item>,
    avatars: BTreeMap<u64, AvatarInfo>,
    mora: Option<i64>,
    /// старшие 32 бита guid предметов игрока (его UID). У объектов сцены, похожих на предметы, там 0
    uid: u64,
}

impl Model {
    pub fn new(items: &[Item], avatars: &[AvatarInfo], mora: Option<i64>) -> Self {
        let mut uids: HashMap<u64, usize> = HashMap::new();
        for item in items {
            *uids.entry(item.guid >> 32).or_default() += 1;
        }
        let uid = uids.into_iter().max_by_key(|&(_, n)| n).map_or(0, |(uid, _)| uid);
        Model {
            items: items.iter().map(|item| (item.guid, item.clone())).collect(),
            avatars: avatars.iter().map(|avatar| (avatar.guid, avatar.clone())).collect(),
            mora,
            uid,
        }
    }

    pub fn items(&self) -> Vec<Item> {
        self.items.values().cloned().collect()
    }

    pub fn avatars(&self) -> Vec<AvatarInfo> {
        self.avatars.values().cloned().collect()
    }

    pub fn mora(&self) -> Option<i64> {
        self.mora
    }

    /// Тело команды от сервера (без заголовка). Применяется, только если сошлись все правила.
    pub fn apply(&mut self, body: &[u8]) -> Applied {
        let Some(root) = fields(body) else { return Applied::NotChange };
        let fixed = root.iter().any(|(_, wire)| matches!(wire, Wire::Fixed));
        let varints: Vec<u64> =
            root.iter().filter_map(|(_, wire)| if let Wire::Varint(v) = wire { Some(*v) } else { None }).collect();
        let bytes: Vec<(u32, &[u8])> =
            root.iter().filter_map(|(n, wire)| if let Wire::Bytes(b) = wire { Some((*n, *b)) } else { None }).collect();
        let one_field = !bytes.is_empty() && bytes.iter().all(|(n, _)| *n == bytes[0].0);

        if !fixed && varints == [STORE_PACK] && one_field {
            if let Some(applied) = self.store_change(&bytes) {
                return applied;
            }
            if let Some(applied) = self.store_delete(&bytes) {
                return applied;
            }
        }
        if let Some(props) = find_player_props(body) {
            return self.set_mora(props[&PROP_MORA]);
        }
        if !fixed
            && varints.len() == 1
            && one_field
            && let Some(applied) = self.avatar_props(varints[0], &bytes)
        {
            return applied;
        }
        if !fixed
            && bytes.is_empty()
            && let Some(applied) = self.talent(&varints)
        {
            return applied;
        }
        Applied::NotChange
    }

    /// Изменение склада: каждый элемент - Item игрока. Итоговое значение заменяет ячейку целиком.
    fn store_change(&mut self, bytes: &[(u32, &[u8])]) -> Option<Applied> {
        let items: Vec<Item> = bytes.iter().map(|(_, b)| parse_item(b)).collect::<Option<_>>()?;
        let ours = items.iter().filter(|item| item.guid >> 32 == self.uid).count();
        if ours == 0 {
            return None; // объекты сцены и чужие предметы: похожи на Item, но не наши
        }
        if ours < items.len() {
            return Some(Applied::Doubt("изменение склада, где guid игрока вперемешку с чужими"));
        }
        let mut changed = false;
        for item in items {
            if item.has_material() {
                // израсходованная ячейка удаляется раньше, чем появится новая: два guid у материала - сбой
                let old: Vec<u64> = self
                    .items
                    .values()
                    .filter(|i| i.guid != item.guid && i.item_id == item.item_id && i.has_material())
                    .map(|i| i.guid)
                    .collect();
                if !old.is_empty() {
                    tracing::info!("у материала {} новая ячейка вместо прежней, прежнюю убираем", item.item_id);
                    for guid in old {
                        self.items.remove(&guid);
                    }
                    changed = true;
                }
            }
            if self.items.get(&item.guid) != Some(&item) {
                self.items.insert(item.guid, item);
                changed = true;
            }
        }
        Some(if changed { Applied::Changed } else { Applied::Same })
    }

    /// Удаление ячеек: упакованный список guid игрока.
    fn store_delete(&mut self, bytes: &[(u32, &[u8])]) -> Option<Applied> {
        let [(_, list)] = bytes else { return None };
        let guids = packed(list)?;
        if guids.iter().any(|guid| guid >> 32 != self.uid) || guids.iter().all(|g| self.avatars.contains_key(g)) {
            return None; // не предметы игрока или список персонажей (например, отряд)
        }
        if !guids.iter().all(|guid| self.items.contains_key(guid)) {
            return Some(Applied::Doubt("удаление ячейки, которой нет на складе"));
        }
        for guid in guids {
            self.items.remove(&guid);
        }
        Some(Applied::Changed)
    }

    fn set_mora(&mut self, mora: i64) -> Applied {
        if self.mora == Some(mora) {
            return Applied::Same;
        }
        self.mora = Some(mora);
        Applied::Changed
    }

    /// Свойства персонажа: guid и записи карты {1: ключ, 2: число}. Без guid неизвестно, чьи они.
    fn avatar_props(&mut self, guid: u64, bytes: &[(u32, &[u8])]) -> Option<Applied> {
        if !self.avatars.contains_key(&guid) {
            return None;
        }
        let mut entries = Vec::new();
        for (_, entry) in bytes {
            let (mut key, mut value) = (None, 0);
            for (number, wire) in fields(entry)? {
                match (number, wire) {
                    (1, Wire::Varint(k)) => key = u32::try_from(k).ok(),
                    (2, Wire::Varint(v)) => value = v as i64,
                    _ => return None,
                }
            }
            entries.push((key?, value));
        }
        let avatar = self.avatars.get_mut(&guid)?;
        let mut changed = false;
        for (key, value) in entries {
            if ![PROP_LEVEL, PROP_ASCENSION, PROP_EXP].contains(&key) {
                continue; // сытость и прочее нам не нужно
            }
            let prop = avatar.prop_map.entry(key).or_insert_with(PropValue::new);
            if prop.type_ != key || prop.val != value {
                prop.type_ = key;
                prop.val = value;
                changed = true;
            }
        }
        Some(if changed { Applied::Changed } else { Applied::Same })
    }

    /// Талант: guid персонажа, id навыка и два уровня, прежний и новый. Какое поле новое, по номеру не узнать,
    /// но уровни только растут: если одно число совпало с известным, новое - большее.
    fn talent(&mut self, varints: &[u64]) -> Option<Applied> {
        let guids: Vec<u64> = varints.iter().copied().filter(|v| self.avatars.contains_key(v)).collect();
        let [guid] = guids[..] else { return None };
        let avatar = self.avatars.get_mut(&guid)?;
        let skills: Vec<u32> = varints
            .iter()
            .filter_map(|&v| u32::try_from(v).ok())
            .filter(|v| avatar.skill_level_map.contains_key(v))
            .collect();
        let [skill] = skills[..] else { return None };
        let small: Vec<u32> = varints.iter().filter(|v| TALENT_LEVELS.contains(v)).map(|&v| v as u32).collect();
        let [a, b] = small[..] else { return None };
        let known = avatar.skill_level_map[&skill];
        if a != known && b != known {
            return Some(Applied::Doubt("уровень таланта не сходится с известным"));
        }
        let level = a.max(b);
        if level == known {
            return Some(Applied::Same);
        }
        avatar.skill_level_map.insert(skill, level);
        Some(Applied::Changed)
    }
}

/// Упакованный список varint (repeated uint64).
fn packed(mut data: &[u8]) -> Option<Vec<u64>> {
    let mut out = Vec::new();
    while !data.is_empty() {
        out.push(read_varint(&mut data)?);
    }
    (!out.is_empty()).then_some(out)
}

/// Чем модель расходится со свежим снимком. Только то, что попадает в GOOD: артефакты и опыт не сравниваем.
pub fn mismatches(old: &Model, new: &Model) -> Vec<String> {
    fn materials(m: &Model) -> BTreeMap<u32, u32> {
        m.items.values().filter(|i| i.has_material()).map(|i| (i.item_id, i.material().count)).collect()
    }
    fn weapons(m: &Model) -> BTreeMap<u64, (u32, u32, u32, u32)> {
        m.items
            .values()
            .filter(|i| i.has_equip() && i.equip().has_weapon())
            .map(|i| {
                let w = i.equip().weapon();
                let refine = w.affix_map.values().next().copied().unwrap_or_default();
                (i.guid, (i.item_id, w.level, w.promote_level, refine))
            })
            .collect()
    }
    type Avatar = (u32, i64, i64, BTreeMap<u32, u32>);
    fn avatars(m: &Model) -> BTreeMap<u64, Avatar> {
        let prop = |a: &AvatarInfo, key: u32| a.prop_map.get(&key).map_or(0, |p| p.val);
        m.avatars
            .values()
            .map(|a| {
                let skills = a.skill_level_map.iter().map(|(k, v)| (*k, *v)).collect();
                (a.guid, (a.avatar_id, prop(a, PROP_LEVEL), prop(a, PROP_ASCENSION), skills))
            })
            .collect()
    }
    fn diff<K: Ord + Copy + Debug, V: PartialEq + Debug>(
        what: &str,
        old: &BTreeMap<K, V>,
        new: &BTreeMap<K, V>,
        out: &mut Vec<String>,
    ) {
        let keys: BTreeSet<K> = old.keys().chain(new.keys()).copied().collect();
        for key in keys {
            let (a, b) = (old.get(&key), new.get(&key));
            if a != b {
                out.push(format!("{what} {key:?}: модель {a:?}, снимок {b:?}"));
            }
        }
    }
    let mut out = Vec::new();
    diff("материал", &materials(old), &materials(new), &mut out);
    diff("оружие", &weapons(old), &weapons(new), &mut out);
    diff("персонаж", &avatars(old), &avatars(new), &mut out);
    if old.mora != new.mora {
        out.push(format!("мора: модель {:?}, снимок {:?}", old.mora, new.mora));
    }
    out
}

#[cfg(test)]
mod tests {
    use auto_artifactarium::r#gen::protos::{AvatarInfo, Equip, Item, Material, PropValue, Reliquary, Weapon};

    use super::*;
    use crate::session::fixtures::{field_bytes, field_varint, material_item, player_prop, varint, weapon_item};

    const UID: u64 = 700_000_001;
    const NAHIDA: u64 = UID << 32 | 100;
    const SKILL: u32 = 10024;

    fn g(n: u64) -> u64 {
        UID << 32 | n
    }

    fn material(id: u32, guid: u64, count: u32) -> Item {
        let mut item = Item::new();
        item.item_id = id;
        item.guid = guid;
        let mut m = Material::new();
        m.count = count;
        item.set_material(m);
        item
    }

    fn weapon(id: u32, guid: u64, level: u32, promote: u32) -> Item {
        let mut w = Weapon::new();
        w.level = level;
        w.promote_level = promote;
        let mut equip = Equip::new();
        equip.set_weapon(w);
        let mut item = Item::new();
        item.item_id = id;
        item.guid = guid;
        item.set_equip(equip);
        item
    }

    fn artifact(guid: u64, level: u32) -> Item {
        let mut r = Reliquary::new();
        r.level = level;
        let mut equip = Equip::new();
        equip.set_reliquary(r);
        let mut item = Item::new();
        item.item_id = 77544;
        item.guid = guid;
        item.set_equip(equip);
        item
    }

    fn nahida(level: i64, talent: u32) -> AvatarInfo {
        let mut a = AvatarInfo::new();
        a.avatar_id = 10000073;
        a.guid = NAHIDA;
        for (key, value) in [(4001, level), (1002, 2)] {
            let mut p = PropValue::new();
            p.type_ = key;
            p.val = value;
            a.prop_map.insert(key, p);
        }
        a.skill_level_map.insert(SKILL, talent);
        a.skill_level_map.insert(10018, 1);
        a
    }

    fn items() -> Vec<Item> {
        vec![
            material(104003, g(1), 447),
            material(104002, g(2), 10),
            material(104001, g(3), 5),
            weapon(11501, g(5), 80, 4),
            artifact(g(6), 4),
        ]
    }

    fn model() -> Model {
        Model::new(&items(), &[nahida(50, 2)], Some(1000))
    }

    fn count(model: &Model, id: u32) -> Option<u32> {
        let found: Vec<u32> =
            model.items().iter().filter(|i| i.item_id == id && i.has_material()).map(|i| i.material().count).collect();
        assert!(found.len() <= 1, "у материала {id} несколько ячеек: {found:?}");
        found.first().copied()
    }

    /// Изменение склада: тип склада и предметы в одном поле.
    fn store_change(store_type: u64, items: &[Vec<u8>]) -> Vec<u8> {
        let mut body = Vec::new();
        field_varint(7, store_type, &mut body);
        for item in items {
            field_bytes(3, item, &mut body);
        }
        body
    }

    fn packed(guids: &[u64]) -> Vec<u8> {
        let mut out = Vec::new();
        for &guid in guids {
            varint(guid, &mut out);
        }
        out
    }

    fn talent(levels: [u64; 2]) -> Vec<u8> {
        let mut body = Vec::new();
        field_varint(1, NAHIDA, &mut body);
        field_varint(2, u64::from(SKILL), &mut body);
        field_varint(3, levels[0], &mut body);
        field_varint(4, levels[1], &mut body);
        field_varint(5, 16_777_222, &mut body); // id сущности
        field_varint(6, 7301, &mut body); // набор навыков
        body
    }

    #[test]
    fn store_change_sets_count_and_adds_new_guid() {
        let mut m = model();
        let body = store_change(1, &[material_item(104003, g(1), 443), material_item(104500, g(99), 1)]);
        assert_eq!(m.apply(&body), Applied::Changed);
        assert_eq!(count(&m, 104003), Some(443));
        assert_eq!(count(&m, 104500), Some(1));
        assert_eq!(m.apply(&body), Applied::Same);
    }

    #[test]
    fn store_snapshot_and_other_store_types_are_not_changes() {
        let mut m = model();
        let mut snapshot = store_change(1, &[material_item(104003, g(1), 1)]);
        field_varint(4, 2000, &mut snapshot); // у снимка склада ещё и лимит веса
        assert_eq!(m.apply(&snapshot), Applied::NotChange);
        assert_eq!(m.apply(&store_change(2, &[material_item(104003, g(1), 1)])), Applied::NotChange);
        assert_eq!(count(&m, 104003), Some(447));
    }

    #[test]
    fn foreign_guids_are_not_ours_and_a_mix_is_a_doubt() {
        let mut m = model();
        // объекты сцены с типом появления 1: похожи на изменение склада, но guid не игрока
        let scene = store_change(1, &[material_item(3, 0x0100_0000 | 5, 1), material_item(2, 5 << 32 | 1, 9)]);
        assert_eq!(m.apply(&scene), Applied::NotChange);
        assert_eq!(m.apply(&store_change(1, &[material_item(104003, 0, 9)])), Applied::NotChange);
        let mixed = store_change(1, &[material_item(104003, g(1), 9), material_item(104002, 5 << 32 | 1, 9)]);
        assert!(matches!(m.apply(&mixed), Applied::Doubt(_)));
        assert_eq!(count(&m, 104003), Some(447));
    }

    #[test]
    fn reward_list_and_ground_drop_are_ignored() {
        let mut m = model();
        let mut rewards = Vec::new();
        field_bytes(4, &material_item(104003, g(1), 4), &mut rewards);
        field_bytes(4, &material_item(104002, g(2), 2), &mut rewards);
        assert_eq!(m.apply(&rewards), Applied::NotChange);
        let mut entity = Vec::new();
        field_bytes(67, &material_item(104003, g(1), 200), &mut entity);
        let mut ground = Vec::new();
        field_bytes(13, &entity, &mut ground);
        assert_eq!(m.apply(&ground), Applied::NotChange);
        assert_eq!(count(&m, 104003), Some(447));
    }

    #[test]
    fn delete_removes_known_guids_and_doubts_unknown() {
        let mut m = model();
        let mut del = Vec::new();
        field_varint(1, 1, &mut del);
        field_bytes(2, &packed(&[g(1), g(2)]), &mut del);
        assert_eq!(m.apply(&del), Applied::Changed);
        assert_eq!(count(&m, 104003), None);
        assert_eq!(count(&m, 104002), None);

        let mut unknown = Vec::new();
        field_varint(1, 1, &mut unknown);
        field_bytes(2, &packed(&[g(3), g(777)]), &mut unknown);
        assert!(matches!(m.apply(&unknown), Applied::Doubt(_)));
        assert_eq!(count(&m, 104001), Some(5));
    }

    #[test]
    fn mora_from_player_props() {
        let mut m = model();
        let mut body = Vec::new();
        field_bytes(5, &player_prop(10016, 123_456), &mut body);
        assert_eq!(m.apply(&body), Applied::Changed);
        assert_eq!(m.mora(), Some(123_456));
    }

    #[test]
    fn avatar_level_and_ascension() {
        let mut m = model();
        let entry = |key: u64, value: u64| {
            let mut e = Vec::new();
            field_varint(1, key, &mut e);
            field_varint(2, value, &mut e);
            e
        };
        let mut body = Vec::new();
        field_varint(3, NAHIDA, &mut body);
        field_bytes(7, &entry(4001, 51), &mut body);
        field_bytes(7, &entry(1002, 3), &mut body);
        assert_eq!(m.apply(&body), Applied::Changed);
        let props = &m.avatars()[0].prop_map;
        assert_eq!((props[&4001].val, props[&1002].val), (51, 3));

        let mut no_guid = Vec::new();
        field_bytes(7, &entry(4001, 60), &mut no_guid);
        assert_eq!(m.apply(&no_guid), Applied::NotChange);

        let mut fight = Vec::new(); // боевые свойства: значение float
        field_varint(3, NAHIDA, &mut fight);
        let mut e = Vec::new();
        field_varint(1, 4001, &mut e);
        e.push(2 << 3 | 5);
        e.extend_from_slice(&60f32.to_le_bytes());
        field_bytes(7, &e, &mut fight);
        assert_eq!(m.apply(&fight), Applied::NotChange);
        assert_eq!(m.avatars()[0].prop_map[&4001].val, 51);
    }

    #[test]
    fn talent_takes_bigger_level_in_either_order() {
        let mut m = model();
        assert_eq!(m.apply(&talent([2, 3])), Applied::Changed);
        assert_eq!(m.avatars()[0].skill_level_map[&SKILL], 3);
        assert_eq!(m.apply(&talent([3, 2])), Applied::Same);
        assert_eq!(m.avatars()[0].skill_level_map[&SKILL], 3);
    }

    #[test]
    fn talent_without_known_level_is_a_doubt() {
        let mut m = model();
        assert!(matches!(m.apply(&talent([5, 6])), Applied::Doubt(_)));
        assert_eq!(m.avatars()[0].skill_level_map[&SKILL], 2);
    }

    #[test]
    fn same_material_under_new_guid_replaces_old_cell() {
        let mut m = model();
        assert_eq!(m.apply(&store_change(1, &[material_item(104003, g(50), 7)])), Applied::Changed);
        assert_eq!(count(&m, 104003), Some(7));
    }

    #[test]
    fn weapon_upgrade_replaces_whole_item() {
        let mut m = model();
        assert_eq!(m.apply(&store_change(1, &[weapon_item(11501, g(5), 81, 5)])), Applied::Changed);
        let w = m.items().into_iter().find(|i| i.guid == g(5)).unwrap();
        assert_eq!((w.equip().weapon().level, w.equip().weapon().promote_level), (81, 5));
    }

    #[test]
    fn mismatches_only_in_good_fields() {
        let base = model();
        assert!(mismatches(&base, &model()).is_empty());

        let mut other = items();
        other[0] = material(104003, g(1), 446);
        assert_eq!(mismatches(&base, &Model::new(&other, &[nahida(50, 2)], Some(1000))).len(), 1);

        let mut other = items();
        other[4] = artifact(g(6), 20);
        assert!(mismatches(&base, &Model::new(&other, &[nahida(50, 2)], Some(1000))).is_empty());

        assert_eq!(mismatches(&base, &Model::new(&items(), &[nahida(50, 3)], Some(1000))).len(), 1);
        assert_eq!(mismatches(&base, &Model::new(&items(), &[nahida(50, 2)], Some(999))).len(), 1);
    }
}
