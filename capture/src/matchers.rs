//! Узнаём нужные пакеты по содержимому, а не по id команды.
//!
//! Каждый патч игра перемешивает id команд и номер поля со списком (в auto-artifactarium это две
//! строчки на версию), а сами Item и AvatarInfo годами не меняются. Поэтому разбираем верхний
//! уровень сообщения вручную и пробуем каждое повторяющееся поле как список предметов, персонажей
//! или свойств игрока. Так помощник переживает обычный патч без обновления.

use std::collections::HashMap;

use auto_artifactarium::r#gen::protos::{AvatarInfo, Item, PropValue};
use protobuf::Message;

/// PROP_PLAYER_SCOIN: мора игрока.
pub const PROP_MORA: u32 = 10016;
/// Свойства игрока (PROP_PLAYER_*) лежат в диапазоне 10000-10999.
const PLAYER_PROPS: std::ops::Range<u32> = 10000..11000;
/// Свойство персонажа PROP_LEVEL.
pub(crate) const PROP_LEVEL: u32 = 4001;
/// id персонажей начинаются с 10000002 (Аяка) и пока не дошли до 10001000.
pub(crate) const AVATAR_IDS: std::ops::Range<u32> = 10_000_000..11_000_000;
/// В пакете склада сотни предметов, а в мелких уведомлениях об изменениях - единицы.
const MIN_ITEMS: usize = 10;

/// Одно поле protobuf на верхнем уровне.
#[derive(Debug, Clone, Copy, PartialEq)]
pub enum Wire<'a> {
    Varint(u64),
    Bytes(&'a [u8]),
    Fixed,
}

pub(crate) fn read_varint(data: &mut &[u8]) -> Option<u64> {
    let mut value = 0u64;
    for shift in (0..64).step_by(7) {
        let (&byte, rest) = data.split_first()?;
        *data = rest;
        value |= u64::from(byte & 0x7f) << shift;
        if byte & 0x80 == 0 {
            return Some(value);
        }
    }
    None
}

/// Поля сообщения по порядку или None, если байты не похожи на protobuf.
pub fn fields(mut data: &[u8]) -> Option<Vec<(u32, Wire<'_>)>> {
    let mut out = Vec::new();
    while !data.is_empty() {
        let tag = read_varint(&mut data)?;
        let number = u32::try_from(tag >> 3).ok().filter(|&n| n > 0)?;
        let value = match tag & 7 {
            0 => Wire::Varint(read_varint(&mut data)?),
            1 | 5 => {
                let len = if tag & 7 == 1 { 8 } else { 4 };
                data = data.get(len..)?;
                Wire::Fixed
            }
            2 => {
                let len = usize::try_from(read_varint(&mut data)?).ok()?;
                let (bytes, rest) = (data.get(..len)?, data.get(len..)?);
                data = rest;
                Wire::Bytes(bytes)
            }
            _ => return None,
        };
        out.push((number, value));
    }
    Some(out)
}

/// Вложенные сообщения, сгруппированные по номеру поля.
fn repeated_messages(data: &[u8]) -> Vec<Vec<&[u8]>> {
    let mut groups: HashMap<u32, Vec<&[u8]>> = HashMap::new();
    for (number, value) in fields(data).unwrap_or_default() {
        if let Wire::Bytes(bytes) = value {
            groups.entry(number).or_default().push(bytes);
        }
    }
    groups.into_values().collect()
}

/// Самый длинный список, в котором почти все элементы проходят проверку.
fn best_list<T>(data: &[u8], min_len: usize, parse: impl Fn(&[u8]) -> Option<T>) -> Option<Vec<T>> {
    repeated_messages(data)
        .into_iter()
        .filter(|group| group.len() >= min_len)
        .filter_map(|group| {
            let total = group.len();
            let valid: Vec<T> = group.into_iter().filter_map(&parse).collect();
            (valid.len() >= min_len && valid.len() * 10 >= total * 9).then_some(valid)
        })
        .max_by_key(Vec::len)
}

pub(crate) fn parse_item(bytes: &[u8]) -> Option<Item> {
    let item = Item::parse_from_bytes(bytes).ok()?;
    let plausible = (1..AVATAR_IDS.start).contains(&item.item_id)
        && item.guid != 0
        && (item.has_material() || item.has_equip() || item.has_furniture());
    plausible.then_some(item)
}

fn parse_avatar(bytes: &[u8]) -> Option<AvatarInfo> {
    let avatar = AvatarInfo::parse_from_bytes(bytes).ok()?;
    let plausible =
        AVATAR_IDS.contains(&avatar.avatar_id) && avatar.guid != 0 && avatar.prop_map.contains_key(&PROP_LEVEL);
    plausible.then_some(avatar)
}

/// Склад (PlayerStoreNotify): предметы, оружие, артефакты.
pub fn find_items(body: &[u8]) -> Option<Vec<Item>> {
    best_list(body, MIN_ITEMS, parse_item)
}

/// Персонажи (AvatarDataNotify и уведомления поменьше, из них берём самый длинный список).
pub fn find_avatars(body: &[u8]) -> Option<Vec<AvatarInfo>> {
    best_list(body, 1, parse_avatar)
}

/// Свойства игрока из PlayerDataNotify (при входе) или PlayerPropNotify (при изменении).
/// Запись map<uint32, PropValue> - это сообщение {1: ключ, 2: PropValue}, и у настоящих записей
/// PropValue.type повторяет ключ. Возвращаем только карты, где есть мора.
pub fn find_player_props(body: &[u8]) -> Option<HashMap<u32, i64>> {
    let mut props = HashMap::new();
    let mut map_field = None;
    for (number, value) in fields(body)? {
        let Wire::Bytes(entry) = value else { continue };
        let Some((key, prop)) = parse_prop_entry(entry) else { continue };
        if *map_field.get_or_insert(number) != number {
            return None; // у одной карты все записи в одном поле
        }
        let amount = if prop.val != 0 { prop.val } else { prop.ival() };
        props.insert(key, amount);
    }
    props.contains_key(&PROP_MORA).then_some(props)
}

fn parse_prop_entry(entry: &[u8]) -> Option<(u32, PropValue)> {
    let mut key = None;
    let mut value = None;
    for (number, wire) in fields(entry)? {
        match (number, wire) {
            (1, Wire::Varint(k)) => key = u32::try_from(k).ok(),
            (2, Wire::Bytes(v)) => value = Some(v),
            _ => return None,
        }
    }
    let key = key.filter(|k| PLAYER_PROPS.contains(k))?;
    let prop = PropValue::parse_from_bytes(value?).ok()?;
    (prop.type_ == key).then_some((key, prop))
}

#[cfg(test)]
mod tests {
    use super::*;
    use auto_artifactarium::r#gen::protos::{Material, PropValue};

    fn varint(mut v: u64, out: &mut Vec<u8>) {
        while v >= 0x80 {
            out.push((v as u8) | 0x80);
            v >>= 7;
        }
        out.push(v as u8);
    }

    fn field_bytes(number: u32, bytes: &[u8], out: &mut Vec<u8>) {
        varint(u64::from(number) << 3 | 2, out);
        varint(bytes.len() as u64, out);
        out.extend_from_slice(bytes);
    }

    fn field_varint(number: u32, value: u64, out: &mut Vec<u8>) {
        varint(u64::from(number) << 3, out);
        varint(value, out);
    }

    fn material(id: u32, guid: u64, count: u32) -> Vec<u8> {
        let mut item = Item::new();
        item.item_id = id;
        item.guid = guid;
        let mut m = Material::new();
        m.count = count;
        item.set_material(m);
        item.write_to_bytes().unwrap()
    }

    fn avatar(id: u32, level: i64) -> Vec<u8> {
        let mut a = AvatarInfo::new();
        a.avatar_id = id;
        a.guid = u64::from(id) * 7;
        let mut p = PropValue::new();
        p.type_ = PROP_LEVEL;
        p.val = level;
        p.set_ival(level);
        a.prop_map.insert(PROP_LEVEL, p);
        a.write_to_bytes().unwrap()
    }

    fn prop_entry(key: u32, value: i64) -> Vec<u8> {
        let mut p = PropValue::new();
        p.type_ = key;
        p.val = value;
        p.set_ival(value);
        let mut out = Vec::new();
        field_varint(1, u64::from(key), &mut out);
        field_bytes(2, &p.write_to_bytes().unwrap(), &mut out);
        out
    }

    fn store_packet(field: u32, count: u32) -> Vec<u8> {
        let mut body = Vec::new();
        field_varint(1, 1, &mut body); // store_type
        for i in 0..count {
            field_bytes(field, &material(104001 + i, 1000 + u64::from(i), i + 1), &mut body);
        }
        field_varint(3, 2000, &mut body); // weight_limit
        body
    }

    #[test]
    fn finds_items_under_any_field_number() {
        for field in [2, 6, 13] {
            let items = find_items(&store_packet(field, 25)).expect("склад не найден");
            assert_eq!(items.len(), 25);
            assert_eq!(items[3].material().count, 4);
        }
    }

    #[test]
    fn ignores_small_item_lists() {
        assert!(find_items(&store_packet(2, 3)).is_none());
    }

    #[test]
    fn avatars_are_not_items_and_back() {
        let mut body = Vec::new();
        for id in 10000002..10000040 {
            field_bytes(9, &avatar(id, 90), &mut body);
        }
        assert!(find_items(&body).is_none());
        let avatars = find_avatars(&body).expect("персонажи не найдены");
        assert_eq!(avatars.len(), 38);
        assert!(find_avatars(&store_packet(2, 40)).is_none());
    }

    #[test]
    fn picks_longest_avatar_list() {
        let mut body = Vec::new();
        field_bytes(4, &avatar(10000002, 1), &mut body);
        for id in 10000020..10000025 {
            field_bytes(11, &avatar(id, 80), &mut body);
        }
        assert_eq!(find_avatars(&body).unwrap().len(), 5);
    }

    #[test]
    fn finds_mora_in_player_props() {
        let mut body = Vec::new();
        field_bytes(1, b"Nickname", &mut body);
        for (key, value) in [(10013, 60), (PROP_MORA, 12_345_678), (10015, 1600)] {
            field_bytes(14, &prop_entry(key, value), &mut body);
        }
        let props = find_player_props(&body).expect("мора не найдена");
        assert_eq!(props[&PROP_MORA], 12_345_678);
        assert_eq!(props[&10013], 60);
    }

    #[test]
    fn player_props_without_mora_are_skipped() {
        let mut body = Vec::new();
        field_bytes(7, &prop_entry(10010, 240), &mut body); // выносливость
        assert!(find_player_props(&body).is_none());
    }

    #[test]
    fn avatar_props_are_not_player_props() {
        let mut body = Vec::new();
        field_bytes(3, &prop_entry(4001, 90), &mut body);
        assert!(find_player_props(&body).is_none());
    }

    #[test]
    fn garbage_is_ignored() {
        for data in [&b""[..], b"\xff\xff\xff", b"\x0a\x10short", &[0x12, 0x05, 1, 2]] {
            assert!(find_items(data).is_none());
            assert!(find_avatars(data).is_none());
            assert!(find_player_props(data).is_none());
        }
    }
}
