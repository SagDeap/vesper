//! Что уже поймали и чем закончить: состояние захвата без привязки к сети и Windows.

use std::collections::HashMap;
use std::time::{Duration, Instant};

use auto_artifactarium::r#gen::protos::{AvatarInfo, Item};
use auto_artifactarium::{ConnectionPacket, GameCommand, GamePacket};
use serde_json::{Value, json};

use crate::matchers::{PROP_MORA, find_avatars, find_items, find_player_props};

/// Ждём ещё немного после последних новых данных: вдруг придёт список побольше.
const SETTLE: Duration = Duration::from_secs(3);
/// Если склад и персонажи есть, а моры всё нет, дольше не ждём.
const MORA_WAIT: Duration = Duration::from_secs(15);
/// Столько пакетов игры без входа и без расшифровки - значит, вход был до начала захвата.
const RELOGIN_PACKETS: u64 = 300;

/// Коды выхода помощника. Те же числа в vesper/capture.py.
#[derive(Debug, Clone, Copy, PartialEq, Eq)]
pub enum Outcome {
    Done = 0,
    Internal = 1,
    Usage = 2,
    NotAdmin = 10,
    CaptureFailed = 11,
    NoGame = 20,
    NeedRelogin = 21,
    NoData = 22,
    Cancelled = 23,
    NoTraffic = 24,
    PacketLoss = 25,
}

impl Outcome {
    pub fn name(self) -> &'static str {
        match self {
            Outcome::Done => "done",
            Outcome::Internal => "internal",
            Outcome::Usage => "usage",
            Outcome::NotAdmin => "not_admin",
            Outcome::CaptureFailed => "capture_failed",
            Outcome::NoGame => "no_game",
            Outcome::NeedRelogin => "need_relogin",
            Outcome::NoData => "no_data",
            Outcome::Cancelled => "cancelled",
            Outcome::NoTraffic => "no_traffic",
            Outcome::PacketLoss => "packet_loss",
        }
    }
}

#[derive(Default)]
pub struct Session {
    pub packets: u64,
    pub handshakes: u64,
    pub commands: u64,
    pub items: Option<Vec<Item>>,
    pub avatars: Option<Vec<AvatarInfo>>,
    pub mora: Option<i64>,
    /// когда впервые были и склад, и персонажи
    both_at: Option<Instant>,
    last_new_data: Option<Instant>,
    relogin_reported: bool,
    /// ключ после входа не подобрался, а запуск игры помощник не застал
    missed_launch: bool,
    /// id команд, в которых нашлись данные: пригодится, если после патча что-то сломается
    pub command_ids: HashMap<&'static str, u16>,
}

impl Session {
    /// Разбирает очередной результат снифера. Возвращает события для окна Vesper.
    pub fn feed(&mut self, packet: GamePacket, now: Instant) -> Vec<Value> {
        let mut events = Vec::new();
        self.packets += 1;
        if self.packets == 1 {
            events.push(json!({"event": "traffic"}));
        }
        match packet {
            GamePacket::Connection(ConnectionPacket::HandshakeRequested) => {
                self.handshakes += 1;
                events.push(json!({"event": "login"}));
            }
            GamePacket::Connection(ConnectionPacket::Disconnected) => {
                events.push(json!({"event": "disconnected"}));
            }
            GamePacket::Connection(_) => {}
            GamePacket::Commands(commands) => {
                for command in commands {
                    self.commands += 1;
                    if self.commands == 1 {
                        events.push(json!({"event": "decrypted"}));
                    }
                    events.extend(self.command(&command, now));
                }
            }
        }
        if !self.relogin_reported && self.handshakes == 0 && self.commands == 0 && self.packets >= RELOGIN_PACKETS {
            self.relogin_reported = true;
            events.push(json!({"event": "need_relogin", "reason": "in_world"}));
        }
        events
    }

    /// Ключ после входа не подобрался, а запуск игры помощник не застал. Игра выводит ключ из числа,
    /// которое получает при первом входе после запуска, так что поможет только её перезапуск, а не
    /// перезаход через меню Паймон. Если запуск видели, сюда не зовут: тогда дело скорее в патче игры.
    pub fn missed_launch(&mut self) -> Vec<Value> {
        self.missed_launch = true;
        if self.relogin_reported {
            return Vec::new();
        }
        self.relogin_reported = true;
        vec![json!({"event": "need_relogin", "reason": "no_key"})]
    }

    fn command(&mut self, command: &GameCommand, now: Instant) -> Vec<Value> {
        let body = command.proto_data.get(usize::from(command.header_len)..).unwrap_or_default();
        let mut events = Vec::new();
        if let Some(items) = find_items(body)
            && items.len() > self.items.as_ref().map_or(0, Vec::len)
        {
            self.command_ids.insert("items", command.command_id);
            events.push(json!({"event": "items", "count": items.len(), "command": command.command_id}));
            self.items = Some(items);
            self.last_new_data = Some(now);
        } else if let Some(avatars) = find_avatars(body)
            && avatars.len() > self.avatars.as_ref().map_or(0, Vec::len)
        {
            self.command_ids.insert("characters", command.command_id);
            events.push(json!({"event": "characters", "count": avatars.len(), "command": command.command_id}));
            self.avatars = Some(avatars);
            self.last_new_data = Some(now);
        } else if let Some(props) = find_player_props(body) {
            let mora = props[&PROP_MORA];
            if self.mora != Some(mora) {
                self.command_ids.insert("mora", command.command_id);
                events.push(json!({"event": "mora", "count": mora, "command": command.command_id}));
                self.mora = Some(mora);
                self.last_new_data = Some(now);
            }
        }
        if self.both_at.is_none() && self.items.is_some() && self.avatars.is_some() {
            self.both_at = Some(now);
        }
        events
    }

    /// Всё нужное собрано и новые данные уже не приходят.
    pub fn is_complete(&self, now: Instant) -> bool {
        let Some(both_at) = self.both_at else { return false };
        let settled = self.last_new_data.is_none_or(|t| now.duration_since(t) >= SETTLE);
        settled && (self.mora.is_some() || now.duration_since(both_at) >= MORA_WAIT)
    }

    /// Почему ничего не вышло, если время кончилось.
    pub fn timeout_outcome(&self, game_seen: bool, packet_loss: u64) -> Outcome {
        if self.packets == 0 {
            if game_seen { Outcome::NoTraffic } else { Outcome::NoGame }
        } else if self.missed_launch || self.commands == 0 && self.handshakes == 0 {
            Outcome::NeedRelogin
        } else if packet_loss > 0 {
            Outcome::PacketLoss
        } else {
            Outcome::NoData
        }
    }
}

/// Поддельные команды игры для тестов: склад и персонажи в том же виде, что присылает сервер.
#[cfg(test)]
pub(crate) mod fixtures {
    use auto_artifactarium::GameCommand;
    use auto_artifactarium::r#gen::protos::{AvatarInfo, Item};
    use protobuf::Message;

    pub fn command(id: u16, body: Vec<u8>) -> GameCommand {
        let header = vec![0x08, 0x01]; // PacketHead { packet_id: 1 }
        let mut proto_data = header.clone();
        proto_data.extend_from_slice(&body);
        GameCommand { command_id: id, header_len: header.len() as u16, data_len: body.len() as u32, proto_data }
    }

    pub fn varint(mut v: u64, out: &mut Vec<u8>) {
        while v >= 0x80 {
            out.push((v as u8) | 0x80);
            v >>= 7;
        }
        out.push(v as u8);
    }

    pub fn field_varint(number: u32, value: u64, out: &mut Vec<u8>) {
        varint(u64::from(number) << 3, out);
        varint(value, out);
    }

    pub fn field_bytes(number: u32, bytes: &[u8], out: &mut Vec<u8>) {
        varint(u64::from(number) << 3 | 2, out);
        varint(bytes.len() as u64, out);
        out.extend_from_slice(bytes);
    }

    /// Предмет склада с Material, как в изменениях склада.
    pub fn material_item(id: u32, guid: u64, count: u32) -> Vec<u8> {
        use auto_artifactarium::r#gen::protos::Material;
        let mut item = Item::new();
        item.item_id = id;
        item.guid = guid;
        let mut m = Material::new();
        m.count = count;
        item.set_material(m);
        item.write_to_bytes().unwrap()
    }

    /// Оружие целиком, как оно приходит после улучшения.
    pub fn weapon_item(id: u32, guid: u64, level: u32, promote: u32) -> Vec<u8> {
        use auto_artifactarium::r#gen::protos::{Equip, Weapon};
        let mut weapon = Weapon::new();
        weapon.level = level;
        weapon.promote_level = promote;
        let mut equip = Equip::new();
        equip.set_weapon(weapon);
        let mut item = Item::new();
        item.item_id = id;
        item.guid = guid;
        item.set_equip(equip);
        item.write_to_bytes().unwrap()
    }

    /// Запись карты свойств игрока {1: ключ, 2: PropValue}.
    pub fn player_prop(key: u32, value: i64) -> Vec<u8> {
        use auto_artifactarium::r#gen::protos::PropValue;
        let mut p = PropValue::new();
        p.type_ = key;
        p.val = value;
        let mut entry = Vec::new();
        field_varint(1, u64::from(key), &mut entry);
        field_bytes(2, &p.write_to_bytes().unwrap(), &mut entry);
        entry
    }

    pub fn store(count: u32) -> Vec<u8> {
        use auto_artifactarium::r#gen::protos::Material;
        let mut body = Vec::new();
        for i in 0..count {
            let mut item = Item::new();
            item.item_id = 104001 + i;
            item.guid = 50 + u64::from(i);
            let mut m = Material::new();
            m.count = 5;
            item.set_material(m);
            field_bytes(2, &item.write_to_bytes().unwrap(), &mut body);
        }
        body
    }

    pub fn avatars(count: u32) -> Vec<u8> {
        use auto_artifactarium::r#gen::protos::PropValue;
        let mut body = Vec::new();
        for i in 0..count {
            let mut a = AvatarInfo::new();
            a.avatar_id = 10000002 + i;
            a.guid = 900 + u64::from(i);
            let mut p = PropValue::new();
            p.type_ = 4001;
            p.val = 80;
            a.prop_map.insert(4001, p);
            field_bytes(6, &a.write_to_bytes().unwrap(), &mut body);
        }
        body
    }
}

#[cfg(test)]
mod tests {
    use super::fixtures::{avatars, command, store};
    use super::*;

    #[test]
    fn completes_after_items_avatars_and_settle() {
        let t0 = Instant::now();
        let mut s = Session::default();
        let ev = s.feed(GamePacket::Connection(ConnectionPacket::HandshakeRequested), t0);
        assert_eq!(ev[0]["event"], "traffic");
        assert_eq!(ev[1]["event"], "login");
        let ev = s.feed(GamePacket::Commands(vec![command(20892, store(30)), command(20143, avatars(12))]), t0);
        let names: Vec<_> = ev.iter().map(|e| e["event"].as_str().unwrap()).collect();
        assert_eq!(names, ["decrypted", "items", "characters"]);
        assert!(!s.is_complete(t0 + Duration::from_secs(5)), "мору ждём ещё немного");
        assert!(s.is_complete(t0 + MORA_WAIT));
        assert_eq!(s.command_ids["items"], 20892);
    }

    #[test]
    fn smaller_lists_do_not_replace_bigger() {
        let t0 = Instant::now();
        let mut s = Session::default();
        s.feed(GamePacket::Commands(vec![command(1, avatars(40))]), t0);
        let ev = s.feed(GamePacket::Commands(vec![command(2, avatars(4))]), t0);
        assert!(ev.is_empty());
        assert_eq!(s.avatars.as_ref().unwrap().len(), 40);
    }

    #[test]
    fn timeout_reasons() {
        let s = Session::default();
        assert_eq!(s.timeout_outcome(false, 0), Outcome::NoGame);
        assert_eq!(s.timeout_outcome(true, 0), Outcome::NoTraffic);

        let mut s = Session::default();
        let t0 = Instant::now();
        let mut relogin = false;
        for _ in 0..RELOGIN_PACKETS {
            let ev = s.feed(GamePacket::Connection(ConnectionPacket::SegmentData(
                auto_artifactarium::PacketDirection::Received,
                vec![0; 40],
            )), t0);
            relogin |= ev.iter().any(|e| e["event"] == "need_relogin");
        }
        assert!(relogin);
        assert_eq!(s.timeout_outcome(true, 0), Outcome::NeedRelogin);

        s.feed(GamePacket::Connection(ConnectionPacket::HandshakeRequested), t0);
        assert_eq!(s.timeout_outcome(true, 0), Outcome::NoData);
        assert_eq!(s.timeout_outcome(true, 12), Outcome::PacketLoss);
    }

    #[test]
    fn key_not_found_after_login_asks_to_restart_the_game() {
        let t0 = Instant::now();
        let mut s = Session::default();
        s.feed(GamePacket::Connection(ConnectionPacket::HandshakeRequested), t0);
        s.feed(GamePacket::Commands(vec![command(1, vec![])]), t0); // ответ на вход ещё расшифрован
        assert_eq!(s.timeout_outcome(true, 0), Outcome::NoData);
        let ev = s.missed_launch();
        assert_eq!(ev.len(), 1);
        assert_eq!(ev[0]["event"], "need_relogin");
        assert_eq!(ev[0]["reason"], "no_key");
        assert!(s.missed_launch().is_empty(), "один раз");
        assert_eq!(s.timeout_outcome(true, 3), Outcome::NeedRelogin);
    }
}
