//! Отладочный режим --dump-live: разведка «живого склада».
//!
//! Обычный --watch после входа в мир перестаёт слушать. Здесь помощник до самого выхода пишет в папку
//! дампа каждую расшифрованную команду, чтобы потом офлайн понять, какие пакеты игра шлёт, когда
//! посреди игры меняются склад, мора, уровни и таланты:
//!
//! - live.jsonl - по строке на команду: время, направление, id, размер и что удалось узнать в теле
//!   (Item с guid из снимка, списки guid, карты свойств, ссылки на guid с соседними полями), плюс всё
//!   тело деревом полей protobuf. Ещё там строки login, snapshot и mark;
//! - raw/<id команды>/<номер>-<recv|sent>.bin - сырые тела команд;
//! - snapshot-N.json - склад и персонажи при N-м входе, с ними сравниваются изменения;
//! - frames.bin - сырые кадры PktMon с номером компонента, на котором пакет пойман: их можно
//!   прогнать заново без игры (--replay) и проверить другой разбор, например с VPN.
//!
//! Файл mark в папке дампа - отметка шага: помощник раз в секунду переносит его текст в live.jsonl
//! и удаляет файл. Vesper этот режим не использует, он только для разбора.

use std::collections::{BTreeMap, HashMap, HashSet};
use std::fmt::Write as _;
use std::fs::{self, File};
use std::io::{self, BufWriter, Write};
use std::path::{Path, PathBuf};
use std::time::{Instant, SystemTime, UNIX_EPOCH};

use anime_game_data::AnimeGameData;
use auto_artifactarium::r#gen::protos::{AvatarInfo, Item, PacketHead, PropValue};
use auto_artifactarium::{ConnectionPacket, GameCommand, GamePacket, PacketDirection};
use protobuf::Message;
use serde_json::{Map, Value, json};

use crate::matchers::{AVATAR_IDS, PROP_LEVEL, PROP_MORA, find_avatars, find_player_props, parse_item, read_varint};
use crate::session::Session;
use crate::watch::DATA_WAIT;

/// Порты сервера игры: пакет с них - ответ сервера, на них - от игры.
const PORTS: [u16; 2] = [22101, 22102];
/// Свойства персонажа: PROP_EXP и PROP_BREAK_LEVEL (возвышение).
const PROP_EXP: u32 = 1001;
const PROP_BREAK_LEVEL: u32 = 1002;
/// Тела больше этого деревом не раскладываем: это снимки при входе, они и так лежат в raw/.
const TREE_MAX: usize = 64 * 1024;
const TREE_DEPTH: u32 = 12;
/// Сколько элементов одного повторяющегося поля показывать в дереве.
const TREE_LIST: usize = 50;
/// Соседние поля для ссылки на guid пишем, только если сообщение небольшое.
const REF_MSG_MAX: usize = 4096;

/// Поле protobuf вместе со значением (в matchers::Wire значения fixed не нужны, а здесь нужны).
#[derive(Clone, Copy)]
enum Field<'a> {
    Varint(u64),
    Fixed64(u64),
    Fixed32(u32),
    Bytes(&'a [u8]),
}

/// Что нашлось в одной команде.
#[derive(Default)]
struct Findings {
    items: Vec<(String, Item)>,
    guid_lists: Vec<Value>,
    refs: Vec<Value>,
    props: Vec<Value>,
}

pub struct LiveDump<'a> {
    db: &'a AnimeGameData,
    dir: PathBuf,
    out: BufWriter<File>,
    frames: BufWriter<File>,
    /// при повторном прогоне - время кадра из frames.bin, а не текущее
    pub replay_ms: Option<u64>,
    start: Instant,
    seq: u64,
    raw_dirs: HashSet<u16>,
    login: u32,
    login_at: Option<Instant>,
    /// Some - идёт вход и собирается снимок, None - снимок есть, дальше живые изменения
    session: Option<Session>,
    login_props: BTreeMap<u32, i64>,
    snapshot: HashMap<u64, Item>,
    avatars: HashMap<u64, AvatarInfo>,
    /// последнее, что видели по guid посреди игры
    model: HashMap<u64, Item>,
    mora: Option<i64>,
    /// Старшие 32 бита guid предметов игрока (это его UID). Item с другими guid - не со склада:
    /// например, добыча на земле в описании объектов сцены.
    guid_prefix: Option<u64>,
}

impl<'a> LiveDump<'a> {
    pub fn create(dir: &Path, db: &'a AnimeGameData) -> io::Result<Self> {
        fs::create_dir_all(dir.join("raw"))?;
        let out = BufWriter::new(File::create(dir.join("live.jsonl"))?);
        let frames = BufWriter::new(File::create(dir.join("frames.bin"))?);
        Ok(LiveDump {
            db,
            dir: dir.to_path_buf(),
            out,
            frames,
            replay_ms: None,
            start: Instant::now(),
            seq: 0,
            raw_dirs: HashSet::new(),
            login: 0,
            login_at: None,
            session: Some(Session::default()), // помощник запущен до входа: первый же вход - наш
            login_props: BTreeMap::new(),
            snapshot: HashMap::new(),
            avatars: HashMap::new(),
            model: HashMap::new(),
            mora: None,
            guid_prefix: None,
        })
    }

    pub fn observe(&mut self, packet: &GamePacket, direction: Option<PacketDirection>, now: Instant) {
        match packet {
            GamePacket::Connection(ConnectionPacket::HandshakeRequested) => {
                self.login += 1;
                self.login_at = Some(now);
                self.session = Some(Session::default());
                self.login_props.clear();
                self.line(json!({"event": "login", "n": self.login}));
            }
            GamePacket::Connection(ConnectionPacket::Disconnected) => self.line(json!({"event": "disconnected"})),
            GamePacket::Connection(_) => {}
            GamePacket::Commands(commands) => {
                for command in commands {
                    self.command(command, direction);
                }
            }
        }
        if let Some(session) = self.session.as_mut() {
            session.feed(copy_packet(packet), now);
        }
        self.check_snapshot(now);
    }

    /// Раз в секунду: снимок по времени, отметки шагов, запись на диск.
    pub fn tick(&mut self, now: Instant) {
        self.check_snapshot(now);
        let mark = self.dir.join("mark");
        if let Ok(text) = fs::read_to_string(&mark) {
            let _ = fs::remove_file(&mark);
            self.line(json!({"event": "mark", "text": text.trim()}));
        }
        self.flush();
    }

    pub fn flush(&mut self) {
        let _ = self.out.flush();
        let _ = self.frames.flush();
    }

    /// Кадр как его отдал PktMon: время, компонент, длина, байты.
    pub fn frame(&mut self, component: u16, frame: &[u8]) {
        let mut head = Vec::with_capacity(14);
        head.extend(unix_ms().to_le_bytes());
        head.extend(component.to_le_bytes());
        head.extend((frame.len() as u32).to_le_bytes());
        let _ = self.frames.write_all(&head);
        let _ = self.frames.write_all(frame);
    }

    fn command(&mut self, command: &GameCommand, direction: Option<PacketDirection>) {
        self.seq += 1;
        let header_len = usize::from(command.header_len);
        let body = command.proto_data.get(header_len..).unwrap_or_default();
        let dir = match direction {
            Some(PacketDirection::Received) => "recv",
            Some(PacketDirection::Sent) => "sent",
            None => "unk",
        };
        let raw = self.save_raw(command.command_id, dir, body);
        let live = self.session.is_none();
        let mut record = json!({
            "event": "cmd", "seq": self.seq, "dir": dir, "phase": if live { "live" } else { "login" },
            "cmd": command.command_id, "len": body.len(), "raw": raw, "shape": shape(body),
        });
        // по client_sequence_id ответ сервера находится к запросу игры
        if let Some(head) = command.proto_data.get(..header_len).and_then(|h| PacketHead::parse_from_bytes(h).ok()) {
            if head.client_sequence_id != 0 {
                record["cseq"] = json!(head.client_sequence_id);
            }
            if head.rpc_id != 0 {
                record["rpc"] = json!(head.rpc_id);
            }
        }
        if live {
            self.analyze(body, &mut record);
        } else if let Some(props) = find_player_props(body) {
            self.login_props.extend(props);
        }
        if body.len() <= TREE_MAX
            && let Some(tree) = self.tree(body, 0)
        {
            record["tree"] = tree;
        }
        self.line(record);
    }

    fn save_raw(&mut self, command_id: u16, dir: &str, body: &[u8]) -> String {
        let folder = self.dir.join("raw").join(command_id.to_string());
        if self.raw_dirs.insert(command_id) {
            let _ = fs::create_dir_all(&folder);
        }
        let name = format!("{:07}-{dir}.bin", self.seq);
        let _ = fs::write(folder.join(&name), body);
        format!("raw/{command_id}/{name}")
    }

    /// Живая команда: что в ней похоже на изменения склада, моры и персонажей.
    fn analyze(&mut self, body: &[u8], record: &mut Value) {
        let mut found = Findings::default();
        self.walk(body, "", 0, &mut found);
        if !found.items.is_empty() {
            let items: Vec<Value> = found.items.iter().map(|(path, item)| self.item_change(path, item)).collect();
            for (_, item) in found.items {
                self.model.insert(item.guid, item);
            }
            record["items"] = json!(items);
        }
        if !found.guid_lists.is_empty() {
            record["guid_lists"] = json!(found.guid_lists);
        }
        if !found.refs.is_empty() {
            record["refs"] = json!(found.refs);
        }
        if !found.props.is_empty() {
            for props in &mut found.props {
                if let Some(mora) = props["map"].get(PROP_MORA.to_string()).and_then(Value::as_i64) {
                    props["mora_prev"] = json!(self.mora);
                    self.mora = Some(mora);
                }
            }
            record["props"] = json!(found.props);
        }
        if let Some(avatars) = find_avatars(body) {
            let avatars: Vec<Value> = avatars
                .iter()
                .map(|a| {
                    let mut v = self.avatar_summary(a);
                    if let Some(old) = self.avatars.get(&a.guid) {
                        v["snap"] = self.avatar_summary(old);
                    }
                    v
                })
                .collect();
            record["avatars"] = json!(avatars);
        }
    }

    /// Обходит сообщение на любую глубину: Item, записи карт свойств, упакованные списки guid
    /// и отдельные поля, равные guid из снимка (с соседними полями).
    fn walk(&self, data: &[u8], path: &str, depth: u32, found: &mut Findings) {
        let Some(fields) = decode(data) else { return };
        let mut props = Map::new();
        let mut props_path = String::new();
        for (number, field) in fields {
            let path = if path.is_empty() { number.to_string() } else { format!("{path}.{number}") };
            match field {
                Field::Varint(v) => {
                    if let Some(what) = self.known_guid(v) {
                        let msg = if data.len() <= REF_MSG_MAX { self.tree(data, 0) } else { None };
                        found.refs.push(json!({"path": path, "guid": v, "what": what, "msg": msg}));
                    }
                }
                Field::Bytes(b) => {
                    if let Some(item) = parse_item(b)
                        && self.guid_prefix == Some(item.guid >> 32)
                    {
                        found.items.push((path, item));
                        continue;
                    }
                    if let Some((key, value)) = prop_entry(b) {
                        props.insert(key.to_string(), value);
                        props_path = path;
                        continue;
                    }
                    if let Some(list) = packed(b) {
                        let known: Vec<Value> = list
                            .iter()
                            .filter_map(|&g| self.known_guid(g).map(|what| json!({"guid": g, "what": what})))
                            .collect();
                        if !known.is_empty() {
                            found.guid_lists.push(json!({"path": path, "total": list.len(), "known": known}));
                            continue;
                        }
                    }
                    if depth < TREE_DEPTH {
                        self.walk(b, &path, depth + 1, found);
                    }
                }
                Field::Fixed32(_) | Field::Fixed64(_) => {}
            }
        }
        if !props.is_empty() {
            found.props.push(json!({"path": props_path, "map": props}));
        }
    }

    fn item_change(&self, path: &str, item: &Item) -> Value {
        let snap = self.snapshot.get(&item.guid);
        let prev = self.model.get(&item.guid).or(snap);
        let mut v = json!({
            "path": path, "guid": item.guid, "id": item.item_id, "name": self.name(item.item_id),
            "now": item_summary(item), "snap": snap.map(item_summary), "prev": prev.map(item_summary),
        });
        if let (Some(now), Some(before)) = (item_count(item), prev.and_then(item_count)) {
            v["delta"] = json!(now - before);
        }
        if prev.is_none() {
            v["new"] = json!(true);
        }
        v
    }

    fn known_guid(&self, value: u64) -> Option<String> {
        if let Some(a) = self.avatars.get(&value) {
            return Some(format!("avatar {} {}", a.avatar_id, self.name(a.avatar_id).unwrap_or("?")));
        }
        let item = self.model.get(&value).or_else(|| self.snapshot.get(&value))?;
        Some(format!("item {} {}", item.item_id, self.name(item.item_id).unwrap_or("?")))
    }

    /// Английское имя по id: персонаж, материал или оружие.
    fn name(&self, id: u32) -> Option<&'a str> {
        let db = self.db;
        if AVATAR_IDS.contains(&id) {
            return db.get_character(id).ok().map(String::as_str);
        }
        db.get_material(id).ok().map(String::as_str).or_else(|| db.get_weapon(id).ok().map(|w| w.name.as_str()))
    }

    fn avatar_summary(&self, a: &AvatarInfo) -> Value {
        let prop = |key: u32| a.prop_map.get(&key).map(|p| if p.val != 0 { p.val } else { p.ival() });
        let skills: BTreeMap<u32, u32> = a.skill_level_map.iter().map(|(k, v)| (*k, *v)).collect();
        let extra: BTreeMap<u32, u32> = a.proud_skill_extra_level_map.iter().map(|(k, v)| (*k, *v)).collect();
        json!({
            "guid": a.guid, "id": a.avatar_id, "name": self.name(a.avatar_id), "type": a.avatar_type,
            "level": prop(PROP_LEVEL), "exp": prop(PROP_EXP), "asc": prop(PROP_BREAK_LEVEL),
            "skills": skills, "extra": extra, "cons": a.talent_id_list.len(), "equip": a.equip_guid_list,
        })
    }

    fn check_snapshot(&mut self, now: Instant) {
        let Some(session) = &self.session else { return };
        let window_over = self.login_at.is_some_and(|t| now.duration_since(t) >= DATA_WAIT);
        let has_any = session.items.is_some() || session.avatars.is_some();
        if !(session.is_complete(now) || window_over && has_any) {
            return;
        }
        let Some(session) = self.session.take() else { return };
        self.snapshot = session.items.unwrap_or_default().into_iter().map(|i| (i.guid, i)).collect();
        self.avatars = session.avatars.unwrap_or_default().into_iter().map(|a| (a.guid, a)).collect();
        self.model.clear();
        self.mora = session.mora;
        let mut prefixes: HashMap<u64, usize> = HashMap::new();
        for guid in self.snapshot.keys() {
            *prefixes.entry(guid >> 32).or_default() += 1;
        }
        self.guid_prefix = prefixes.into_iter().max_by_key(|&(_, n)| n).map(|(prefix, _)| prefix);

        let mut items: Vec<&Item> = self.snapshot.values().collect();
        items.sort_by_key(|i| (i.item_id, i.guid));
        let items: Vec<Value> = items
            .into_iter()
            .map(|i| {
                let mut v = item_summary(i);
                v["guid"] = json!(i.guid);
                v["id"] = json!(i.item_id);
                v["name"] = json!(self.name(i.item_id));
                v
            })
            .collect();
        let mut avatars: Vec<&AvatarInfo> = self.avatars.values().collect();
        avatars.sort_by_key(|a| a.avatar_id);
        let avatars: Vec<Value> = avatars.into_iter().map(|a| self.avatar_summary(a)).collect();
        let snapshot = json!({
            "login": self.login, "mora": self.mora, "props": self.login_props, "items": items, "avatars": avatars,
        });
        let name = format!("snapshot-{}.json", self.login);
        let _ = fs::write(self.dir.join(&name), serde_json::to_vec_pretty(&snapshot).unwrap_or_default());
        self.line(json!({
            "event": "snapshot", "file": name, "items": self.snapshot.len(), "avatars": self.avatars.len(),
            "mora": self.mora,
        }));
    }

    /// Тело деревом: ключи - номера полей, повторы - массивом. Varint, равный guid из снимка или id
    /// материала, подписан. None - байты не похожи на protobuf.
    fn tree(&self, data: &[u8], depth: u32) -> Option<Value> {
        let fields = decode(data)?;
        let mut out = Map::new();
        let mut counts: BTreeMap<u32, usize> = BTreeMap::new();
        for (number, field) in fields {
            let n = counts.entry(number).or_default();
            *n += 1;
            if *n > TREE_LIST {
                continue;
            }
            let value = match field {
                Field::Varint(v) => self.annotate(v),
                Field::Fixed32(v) => json!({"f32": f32::from_bits(v), "u32": v}),
                Field::Fixed64(v) => json!({"f64": f64::from_bits(v), "u64": v}),
                Field::Bytes(b) => self.bytes_value(b, depth),
            };
            let key = number.to_string();
            // значения в дереве сами массивами не бывают (упакованный список - объект), так что
            // массив здесь всегда значит повтор поля
            if *n == 1 {
                out.insert(key, value);
            } else if let Some(existing) = out.get_mut(&key) {
                if *n == 2 {
                    *existing = json!([existing.take(), value]);
                } else if let Value::Array(list) = existing {
                    list.push(value);
                }
            }
        }
        for (number, n) in counts {
            if n > TREE_LIST {
                out.insert(format!("{number}+"), json!(n - TREE_LIST));
            }
        }
        Some(Value::Object(out))
    }

    fn bytes_value(&self, b: &[u8], depth: u32) -> Value {
        if b.is_empty() {
            return json!("");
        }
        if let Some(list) = packed(b)
            && list.iter().any(|&v| self.known_guid(v).is_some())
        {
            return json!({"packed": list.into_iter().map(|v| self.annotate(v)).collect::<Vec<_>>()});
        }
        if let Ok(text) = std::str::from_utf8(b)
            && !text.chars().any(char::is_control)
            && text.chars().any(char::is_alphabetic)
        {
            return json!(text);
        }
        if depth < TREE_DEPTH
            && let Some(tree) = self.tree(b, depth + 1)
        {
            return tree;
        }
        if let Some(list) = packed(b) {
            return json!({"packed": list.into_iter().map(|v| self.annotate(v)).collect::<Vec<_>>()});
        }
        json!({"hex": hex(&b[..b.len().min(64)]), "len": b.len()})
    }

    fn annotate(&self, v: u64) -> Value {
        if let Some(what) = self.known_guid(v) {
            return json!({"v": v, "guid": what});
        }
        // id материалов и персонажей шестизначные и больше; меньшие числа подписывать - только путать
        if let Ok(id) = u32::try_from(v)
            && id >= 100_000
            && let Some(name) = self.name(id)
        {
            return json!({"v": v, "id": name});
        }
        json!(v)
    }

    fn line(&mut self, mut event: Value) {
        if let Value::Object(map) = &mut event {
            map.insert("t".into(), json!((self.start.elapsed().as_secs_f64() * 1000.0).round() / 1000.0));
            map.insert("ms".into(), json!(self.replay_ms.unwrap_or_else(unix_ms)));
        }
        let _ = writeln!(self.out, "{event}");
    }
}

/// Откуда кадр: от сервера (Received) или от игры (Sent). В GameCommand направления нет,
/// поэтому смотрим порты UDP до того, как кадр уйдёт в разборщик.
pub fn direction(frame: &[u8]) -> Option<PacketDirection> {
    let ethertype = u16::from_be_bytes(frame.get(12..14)?.try_into().ok()?);
    let udp = match ethertype {
        0x0800 => {
            if *frame.get(14 + 9)? != 17 {
                return None;
            }
            14 + usize::from(frame.get(14)? & 0x0f) * 4
        }
        0x86DD => {
            if *frame.get(14 + 6)? != 17 {
                return None;
            }
            14 + 40
        }
        _ => return None,
    };
    let src = u16::from_be_bytes(frame.get(udp..udp + 2)?.try_into().ok()?);
    let dst = u16::from_be_bytes(frame.get(udp + 2..udp + 4)?.try_into().ok()?);
    if PORTS.contains(&src) {
        Some(PacketDirection::Received)
    } else if PORTS.contains(&dst) {
        Some(PacketDirection::Sent)
    } else {
        None
    }
}

/// Один кадр из frames.bin.
pub struct Frame {
    pub ms: u64,
    pub component: u16,
    pub bytes: Vec<u8>,
}

pub fn read_frames(path: &Path) -> io::Result<Vec<Frame>> {
    let data = fs::read(path)?;
    let mut frames = Vec::new();
    let mut rest = data.as_slice();
    while let Some((head, tail)) = rest.split_at_checked(14) {
        let ms = u64::from_le_bytes(head[..8].try_into().unwrap());
        let component = u16::from_le_bytes(head[8..10].try_into().unwrap());
        let len = u32::from_le_bytes(head[10..14].try_into().unwrap()) as usize;
        let Some((bytes, tail)) = tail.split_at_checked(len) else { break }; // недописанный хвост
        frames.push(Frame { ms, component, bytes: bytes.to_vec() });
        rest = tail;
    }
    Ok(frames)
}

/// Копия пакета для Session снимка: сам пакет дальше уходит в обычный --watch.
fn copy_packet(packet: &GamePacket) -> GamePacket {
    match packet {
        GamePacket::Commands(commands) => GamePacket::Commands(commands.clone()),
        GamePacket::Connection(connection) => GamePacket::Connection(match connection {
            ConnectionPacket::HandshakeRequested => ConnectionPacket::HandshakeRequested,
            ConnectionPacket::Disconnected => ConnectionPacket::Disconnected,
            ConnectionPacket::HandshakeEstablished => ConnectionPacket::HandshakeEstablished,
            ConnectionPacket::SegmentData(direction, _) => ConnectionPacket::SegmentData(*direction, Vec::new()),
        }),
    }
}

fn decode(mut data: &[u8]) -> Option<Vec<(u32, Field<'_>)>> {
    let mut out = Vec::new();
    while !data.is_empty() {
        let tag = read_varint(&mut data)?;
        let number = u32::try_from(tag >> 3).ok().filter(|&n| n > 0 && n < 1 << 29)?;
        let field = match tag & 7 {
            0 => Field::Varint(read_varint(&mut data)?),
            1 => {
                let (bytes, rest) = data.split_at_checked(8)?;
                data = rest;
                Field::Fixed64(u64::from_le_bytes(bytes.try_into().ok()?))
            }
            5 => {
                let (bytes, rest) = data.split_at_checked(4)?;
                data = rest;
                Field::Fixed32(u32::from_le_bytes(bytes.try_into().ok()?))
            }
            2 => {
                let len = usize::try_from(read_varint(&mut data)?).ok()?;
                let (bytes, rest) = data.split_at_checked(len)?;
                data = rest;
                Field::Bytes(bytes)
            }
            _ => return None,
        };
        out.push((number, field));
    }
    Some(out)
}

/// Упакованный список varint (repeated uint64 и т.п.).
fn packed(mut data: &[u8]) -> Option<Vec<u64>> {
    let mut out = Vec::new();
    while !data.is_empty() {
        out.push(read_varint(&mut data)?);
    }
    (!out.is_empty()).then_some(out)
}

/// Запись карты map<uint32, PropValue>: {1: ключ, 2: PropValue}, у настоящих записей type повторяет ключ.
fn prop_entry(entry: &[u8]) -> Option<(u32, Value)> {
    let (mut key, mut value) = (None, None);
    for (number, field) in decode(entry)? {
        match (number, field) {
            (1, Field::Varint(k)) => key = u32::try_from(k).ok(),
            (2, Field::Bytes(v)) => value = Some(v),
            _ => return None,
        }
    }
    let key = key.filter(|&k| k != 0)?;
    let prop = PropValue::parse_from_bytes(value?).ok()?;
    if prop.type_ != key {
        return None;
    }
    let value = if prop.has_fval() {
        json!(prop.fval())
    } else if prop.val != 0 {
        json!(prop.val)
    } else {
        json!(prop.ival())
    };
    Some((key, value))
}

/// Верхний уровень тела коротко: «1v 2bx30 3v». По нему видно, какие команды устроены одинаково.
fn shape(body: &[u8]) -> String {
    let Some(fields) = decode(body) else { return "?".into() };
    let mut seen: BTreeMap<(u32, char), usize> = BTreeMap::new();
    for (number, field) in fields {
        let kind = match field {
            Field::Varint(_) => 'v',
            Field::Fixed64(_) => 'd',
            Field::Fixed32(_) => 'f',
            Field::Bytes(_) => 'b',
        };
        *seen.entry((number, kind)).or_default() += 1;
    }
    let parts: Vec<String> = seen
        .into_iter()
        .map(|((number, kind), n)| if n > 1 { format!("{number}{kind}x{n}") } else { format!("{number}{kind}") })
        .collect();
    parts.join(" ")
}

fn item_summary(item: &Item) -> Value {
    if item.has_material() {
        json!({"kind": "material", "count": item.material().count})
    } else if item.has_furniture() {
        json!({"kind": "furniture", "count": item.furniture().count})
    } else if item.has_equip() && item.equip().has_weapon() {
        let weapon = item.equip().weapon();
        json!({
            "kind": "weapon", "level": weapon.level, "exp": weapon.exp, "promote": weapon.promote_level,
            "refine": weapon.affix_map.values().next().map(|r| r + 1), "locked": item.equip().is_locked,
        })
    } else if item.has_equip() && item.equip().has_reliquary() {
        let artifact = item.equip().reliquary();
        json!({"kind": "artifact", "level": artifact.level, "exp": artifact.exp})
    } else {
        json!({"kind": "?"})
    }
}

fn item_count(item: &Item) -> Option<i64> {
    if item.has_material() {
        Some(i64::from(item.material().count))
    } else if item.has_furniture() {
        Some(i64::from(item.furniture().count))
    } else {
        None
    }
}

fn hex(bytes: &[u8]) -> String {
    bytes.iter().fold(String::new(), |mut out, b| {
        let _ = write!(out, "{b:02x}");
        out
    })
}

fn unix_ms() -> u64 {
    SystemTime::now().duration_since(UNIX_EPOCH).map_or(0, |d| d.as_millis() as u64)
}

#[cfg(test)]
mod tests {
    use std::time::Duration;

    use auto_artifactarium::r#gen::protos::Material;

    use super::*;
    use crate::session::fixtures::{avatars, command, store};

    fn varint(mut v: u64, out: &mut Vec<u8>) {
        while v >= 0x80 {
            out.push((v as u8) | 0x80);
            v >>= 7;
        }
        out.push(v as u8);
    }

    fn field_varint(number: u32, value: u64, out: &mut Vec<u8>) {
        varint(u64::from(number) << 3, out);
        varint(value, out);
    }

    fn field_bytes(number: u32, bytes: &[u8], out: &mut Vec<u8>) {
        varint(u64::from(number) << 3 | 2, out);
        varint(bytes.len() as u64, out);
        out.extend_from_slice(bytes);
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

    fn prop(key: u32, value: i64) -> Vec<u8> {
        let mut p = PropValue::new();
        p.type_ = key;
        p.val = value;
        p.set_ival(value);
        let mut entry = Vec::new();
        field_varint(1, u64::from(key), &mut entry);
        field_bytes(2, &p.write_to_bytes().unwrap(), &mut entry);
        entry
    }

    fn temp_dir(name: &str) -> PathBuf {
        let dir = std::env::temp_dir().join(format!("vesper-live-{}-{name}", std::process::id()));
        let _ = fs::remove_dir_all(&dir);
        dir
    }

    fn lines(dir: &Path) -> Vec<Value> {
        let text = fs::read_to_string(dir.join("live.jsonl")).unwrap();
        text.lines().map(|line| serde_json::from_str(line).unwrap()).collect()
    }

    fn udp_frame(src: u16, dst: u16) -> Vec<u8> {
        let mut frame = vec![0u8; 12];
        frame.extend([0x08, 0x00]);
        let mut ip = vec![0u8; 20];
        ip[0] = 0x45;
        ip[9] = 17;
        frame.extend(ip);
        frame.extend(src.to_be_bytes());
        frame.extend(dst.to_be_bytes());
        frame.extend([0; 4]);
        frame
    }

    #[test]
    fn direction_by_server_port() {
        assert_eq!(direction(&udp_frame(22101, 50000)), Some(PacketDirection::Received));
        assert_eq!(direction(&udp_frame(50000, 22102)), Some(PacketDirection::Sent));
        assert_eq!(direction(&udp_frame(50000, 443)), None);
        assert_eq!(direction(&udp_frame(22101, 50000)[..20]), None);
    }

    #[test]
    fn tree_and_shape() {
        let db = crate::load_db().unwrap();
        let dir = temp_dir("tree");
        let dump = LiveDump::create(&dir, &db).unwrap();
        let mut inner = Vec::new();
        field_varint(1, 7, &mut inner);
        field_bytes(2, b"Hello", &mut inner);
        let mut body = Vec::new();
        field_varint(1, 3, &mut body);
        field_bytes(4, &inner, &mut body);
        field_bytes(4, &inner, &mut body);
        let tree = dump.tree(&body, 0).unwrap();
        assert_eq!(tree["1"], 3);
        assert_eq!(tree["4"][1]["1"], 7);
        assert_eq!(tree["4"][1]["2"], "Hello");
        assert_eq!(shape(&body), "1v 4bx2");
        drop(dump);
        fs::remove_dir_all(dir).unwrap();
    }

    #[test]
    fn live_changes_are_compared_with_login_snapshot() {
        let db = crate::load_db().unwrap();
        let dir = temp_dir("flow");
        let mut dump = LiveDump::create(&dir, &db).unwrap();
        let t0 = Instant::now();
        let recv = Some(PacketDirection::Received);
        dump.observe(&GamePacket::Connection(ConnectionPacket::HandshakeRequested), None, t0);
        dump.observe(&GamePacket::Commands(vec![command(1, store(30)), command(2, avatars(12))]), recv, t0);
        dump.tick(t0 + Duration::from_secs(20)); // мору не дождались, снимок всё равно есть
        assert!(dir.join("snapshot-1.json").exists());

        // склад: у guid 50 стало 9 вместо 5, и появился новый предмет
        let mut change = Vec::new();
        field_varint(1, 1, &mut change);
        field_bytes(2, &material(104001, 50, 9), &mut change);
        field_bytes(2, &material(104500, 7777, 1), &mut change);
        // добыча на земле: Item с guid не из склада игрока
        let mut ground = Vec::new();
        field_bytes(67, &material(202, 5 << 32 | 1, 200), &mut ground);
        field_bytes(13, &ground, &mut change);
        // удаление: guid 51 и 52 упакованным списком
        let mut del = Vec::new();
        field_varint(1, 1, &mut del);
        let mut guids = Vec::new();
        varint(51, &mut guids);
        varint(52, &mut guids);
        field_bytes(2, &guids, &mut del);
        // персонаж с guid 900 и запись {4001: 81} рядом
        let mut level = Vec::new();
        field_varint(3, 900, &mut level);
        let mut entry = Vec::new();
        field_varint(1, 4001, &mut entry);
        field_varint(2, 81, &mut entry);
        field_bytes(7, &entry, &mut level);
        // мора в карте свойств игрока
        let mut mora = Vec::new();
        field_bytes(5, &prop(PROP_MORA, 123_456), &mut mora);

        let t1 = t0 + Duration::from_secs(21);
        let live = vec![command(11, change), command(12, del), command(13, level), command(14, mora)];
        dump.observe(&GamePacket::Commands(live), recv, t1);
        let mark = dir.join("mark");
        fs::write(&mark, "шаг 1\n").unwrap();
        dump.tick(t1);
        assert!(!mark.exists());

        let lines = lines(&dir);
        let cmd = |id: u64| lines.iter().find(|l| l["cmd"] == id).unwrap();
        assert_eq!(cmd(1)["phase"], "login");
        assert_eq!(cmd(11)["phase"], "live");
        assert_eq!(cmd(11)["dir"], "recv");
        let items = &cmd(11)["items"];
        assert_eq!(items[0]["snap"]["count"], 5);
        assert_eq!(items[0]["delta"], 4);
        assert_eq!(items[1]["new"], true);
        assert_eq!(items.as_array().unwrap().len(), 2, "добыча на земле - не склад");
        assert_eq!(cmd(12)["guid_lists"][0]["known"].as_array().unwrap().len(), 2);
        let what = cmd(13)["refs"][0]["what"].as_str().unwrap();
        assert!(what.starts_with("avatar 10000002"), "{what}");
        assert_eq!(cmd(13)["refs"][0]["msg"]["7"]["1"], 4001);
        assert_eq!(cmd(14)["props"][0]["map"]["10016"], 123_456);
        assert!(lines.iter().any(|l| l["event"] == "mark" && l["text"] == "шаг 1"));
        assert!(dir.join(cmd(11)["raw"].as_str().unwrap()).is_file());
        drop(dump);
        fs::remove_dir_all(dir).unwrap();
    }

    #[test]
    fn frames_round_trip() {
        let db = crate::load_db().unwrap();
        let dir = temp_dir("frames");
        let mut dump = LiveDump::create(&dir, &db).unwrap();
        dump.frame(7, &udp_frame(22101, 50000));
        dump.frame(9, b"x");
        dump.flush();
        let frames = read_frames(&dir.join("frames.bin")).unwrap();
        assert_eq!(frames.len(), 2);
        assert_eq!(frames[0].component, 7);
        assert_eq!(direction(&frames[0].bytes), Some(PacketDirection::Received));
        assert_eq!(frames[1].bytes, b"x");
        drop(dump);
        fs::remove_dir_all(dir).unwrap();
    }
}
