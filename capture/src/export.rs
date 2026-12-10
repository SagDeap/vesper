//! Экспорт в GOOD: персонажи, оружие, материалы и мора.
//!
//! Перенесено из Irminsul (src/player_data.rs и src/good.rs, MIT, Copyright (c) 2025 Erik Gilling).
//! Артефакты Vesper не нужны, поэтому их не выгружаем. Мору кладём в materials под ключом "Mora".
//! Дополнительно пишем materialIds: те же количества по игровым id. У некоторых предметов совпадают
//! английские имена, а id однозначны, и Vesper знает их для всех своих материалов.

use std::collections::{BTreeMap, HashMap};

use anime_game_data::{AnimeGameData, SkillType};
use auto_artifactarium::r#gen::protos::{AvatarInfo, Item};
use serde::Serialize;
use serde_json::{Map, Value, json};

#[derive(Debug, Clone, PartialEq, Serialize)]
pub struct TalentLevel {
    pub auto: u32,
    pub skill: u32,
    pub burst: u32,
}

#[derive(Debug, Clone, PartialEq, Serialize)]
pub struct Character {
    pub key: String,
    pub level: u32,
    pub constellation: u32,
    pub ascension: u32,
    pub talent: TalentLevel,
}

#[derive(Debug, Clone, PartialEq, Serialize)]
pub struct Weapon {
    pub key: String,
    pub level: u32,
    pub ascension: u32,
    pub refinement: u32,
    pub location: String,
    pub lock: bool,
}

#[derive(Debug, Clone, PartialEq, Serialize)]
pub struct Good {
    pub format: &'static str,
    pub version: u32,
    pub source: &'static str,
    pub characters: Vec<Character>,
    pub weapons: Vec<Weapon>,
    pub materials: BTreeMap<String, u64>,
    #[serde(rename = "materialIds")]
    pub material_ids: BTreeMap<u32, u64>,
}

/// GOOD-ключ Путешественника до того, как к нему допишут стихию.
const TRAVELER_KEY: &str = "Traveler";
pub const MORA_KEY: &str = "Mora";
pub const MORA_ID: u32 = 202;

/// «Hero's Wit» -> «HerosWit», как в Irminsul и Genshin Optimizer.
pub fn to_good_key(value: &str) -> String {
    let mut result = String::new();
    let mut capitalize_next = true;
    for c in value.chars() {
        if c.is_ascii_alphanumeric() {
            if capitalize_next {
                result.extend(c.to_uppercase());
                capitalize_next = false;
            } else {
                result.push(c);
            }
        } else if c == ' ' {
            capitalize_next = true;
        }
    }
    result
}

pub fn export(
    db: &AnimeGameData,
    items: &[Item],
    avatars: &[AvatarInfo],
    mora: Option<i64>,
) -> Good {
    let mut equip_owner = HashMap::new();
    for avatar in avatars {
        for guid in &avatar.equip_guid_list {
            equip_owner.insert(*guid, avatar.avatar_id);
        }
    }
    let mut materials = export_materials(db, items);
    let mut material_ids: BTreeMap<u32, u64> = items
        .iter()
        .filter(|item| item.has_material())
        .map(|item| (item.item_id, u64::from(item.material().count)))
        .collect();
    if let Some(mora) = mora {
        let mora = u64::try_from(mora).unwrap_or(0);
        materials.insert(MORA_KEY.to_string(), mora);
        material_ids.insert(MORA_ID, mora);
    }
    Good {
        format: "GOOD",
        version: 3,
        source: "Vesper",
        characters: export_characters(db, avatars),
        weapons: export_weapons(db, items, &equip_owner),
        materials,
        material_ids,
    }
}

/// Что поменялось между двумя записями GOOD, для события live и журнала. Пропавший материал - 0.
pub fn changes(old: Option<&Good>, new: &Good) -> Value {
    let empty = BTreeMap::new();
    let old_ids = old.map_or(&empty, |g| &g.material_ids);
    let mut materials = Map::new();
    for (id, count) in &new.material_ids {
        if old_ids.get(id) != Some(count) {
            materials.insert(id.to_string(), json!(count));
        }
    }
    for id in old_ids.keys().filter(|id| !new.material_ids.contains_key(id)) {
        materials.insert(id.to_string(), json!(0));
    }
    let characters: Vec<&str> = new
        .characters
        .iter()
        .filter(|c| !old.is_some_and(|o| o.characters.contains(c)))
        .map(|c| c.key.as_str())
        .collect();
    let weapons: Vec<&str> =
        new.weapons.iter().filter(|w| !old.is_some_and(|o| o.weapons.contains(w))).map(|w| w.key.as_str()).collect();
    json!({"materials": materials, "characters": characters, "weapons": weapons})
}

fn export_characters(db: &AnimeGameData, avatars: &[AvatarInfo]) -> Vec<Character> {
    // Манекены (TPS) - не настоящие персонажи
    let tps: Vec<u32> = [db.get_tps_avatar_id_female(), db.get_tps_avatar_id_male()]
        .into_iter()
        .filter_map(Result::ok)
        .collect();

    avatars
        .iter()
        .filter_map(|avatar| {
            if avatar.avatar_type != 1 || tps.contains(&avatar.avatar_id) {
                return None; // пробные персонажи из событий и манекены
            }
            let name = db.get_character(avatar.avatar_id).ok()?;
            let level = avatar.prop_map.get(&4001).map(|p| p.val as u32)?;
            let ascension = avatar.prop_map.get(&1002).map(|p| p.val as u32)?;

            let (mut auto, mut skill, mut burst, mut element) = (1, 1, 1, None);
            for (id, level) in &avatar.skill_level_map {
                match db.get_skill_type(*id) {
                    Ok(SkillType::Auto) => auto = *level,
                    Ok(SkillType::Skill) => skill = *level,
                    Ok(SkillType::Burst) => {
                        burst = *level;
                        element = db.get_skill_element(*id).ok().copied();
                    }
                    Err(_) => {}
                }
            }

            // Стихию в GOOD дописывают только Путешественнику: TravelerAnemo и т.п.
            let mut key = to_good_key(name);
            if key == TRAVELER_KEY
                && let Some(element) = element
            {
                key.push_str(element.as_ref());
            }
            Some(Character {
                key,
                level,
                constellation: avatar.talent_id_list.len() as u32,
                ascension,
                talent: TalentLevel { auto, skill, burst },
            })
        })
        .collect()
}

fn export_weapons(db: &AnimeGameData, items: &[Item], owner: &HashMap<u64, u32>) -> Vec<Weapon> {
    items
        .iter()
        .filter(|item| item.has_equip() && item.equip().has_weapon())
        .filter_map(|item| {
            let data = db.get_weapon(item.item_id).ok()?;
            let equip = item.equip();
            let weapon = equip.weapon();
            let location = owner
                .get(&item.guid)
                .and_then(|id| db.get_character(*id).ok())
                .map(|name| to_good_key(name))
                .unwrap_or_default();
            Some(Weapon {
                key: to_good_key(&data.name),
                level: weapon.level,
                ascension: weapon.promote_level,
                refinement: weapon.affix_map.values().next().copied().unwrap_or_default() + 1,
                location,
                lock: equip.is_locked,
            })
        })
        .collect()
}

fn export_materials(db: &AnimeGameData, items: &[Item]) -> BTreeMap<String, u64> {
    let mut out: BTreeMap<String, u64> = BTreeMap::new();
    for item in items.iter().filter(|item| item.has_material()) {
        if let Ok(name) = db.get_material(item.item_id) {
            // у разных предметов бывают одинаковые имена: берём большее, а не случайное
            let count = out.entry(to_good_key(name)).or_default();
            *count = (*count).max(u64::from(item.material().count));
        }
    }
    out
}

#[cfg(test)]
mod tests {
    use super::*;

    fn good(materials: &[(u32, u64)], level: u32) -> Good {
        Good {
            format: "GOOD",
            version: 3,
            source: "Vesper",
            characters: vec![Character {
                key: "Nahida".into(),
                level,
                constellation: 0,
                ascension: 2,
                talent: TalentLevel { auto: 1, skill: 2, burst: 1 },
            }],
            weapons: vec![],
            materials: BTreeMap::new(),
            material_ids: materials.iter().copied().collect(),
        }
    }

    #[test]
    fn changes_lists_only_what_differs() {
        let old = good(&[(104003, 447), (104002, 10), (202, 1000)], 50);
        let new = good(&[(104003, 443), (202, 1000)], 51);
        let changed = changes(Some(&old), &new);
        assert_eq!(changed["materials"], serde_json::json!({"104003": 443, "104002": 0}));
        assert_eq!(changed["characters"], serde_json::json!(["Nahida"]));
        assert_eq!(changed["weapons"], serde_json::json!([]));
        assert_eq!(changes(Some(&new), &new)["materials"], serde_json::json!({}));
    }

    #[test]
    fn good_keys() {
        assert_eq!(to_good_key("Hero's Wit"), "HerosWit");
        assert_eq!(to_good_key("\"Mistsplitter Reforged\""), "MistsplitterReforged");
        assert_eq!(to_good_key("Philosophies of Diligence"), "PhilosophiesOfDiligence");
    }
}
