//! Режим наблюдения (--watch): помощник не выходит после первого результата, а ловит каждый вход в мир.
//!
//! Главная опасность - принять посреди игры какой-нибудь короткий список предметов (награды, крафт)
//! за склад, и тогда Vesper обнулит всё остальное. Поэтому данные берём только в окне чтения сразу
//! после входа. Если за это окно данные так и не пришли, пропускаем всё до следующего рукопожатия
//! с сервером.
//!
//! После результата начинается живая фаза: снимок входа становится моделью (live.rs), и изменения
//! от сервера применяются к ней по строгим правилам, а не как новый склад. Изменения одного действия
//! собираются в пачку, и помощник отдаёт её Vesper целиком.

use std::time::{Duration, Instant};

use auto_artifactarium::r#gen::protos::{AvatarInfo, Item};
use auto_artifactarium::{ConnectionPacket, GameCommand, GamePacket, PacketDirection};
use serde_json::{Value, json};

use crate::live::{Applied, Model, mismatches};
use crate::session::Session;

/// Сколько после входа ждём склад и персонажей. Обычно они приходят за несколько секунд.
pub const DATA_WAIT: Duration = Duration::from_secs(120);
/// Игра запущена столько, а ни одного её пакета не видно: скорее всего, VPN.
pub const NO_TRAFFIC_WAIT: Duration = Duration::from_secs(300);
/// Пачку отдаём, когда изменений не было столько...
pub const BATCH_QUIET: Duration = Duration::from_secs(1);
/// ...но не позже этого с её начала, даже если изменения идут непрерывно.
pub const BATCH_MAX: Duration = Duration::from_secs(5);
/// Сервер шлёт команды постоянно, около 10 в секунду: в записи разведки самая долгая пауза - 2,4 с.
/// Если кадры с данными от сервера идут, а команд нет столько, KCP ждёт потерянный сегмент, и до
/// следующего входа от сервера ничего не придёт.
pub const LOST_WAIT: Duration = Duration::from_secs(10);
/// И кадров с данными за это время хотя бы столько. При перезаходе через меню Паймон за 11 с тишины
/// пришло 7 кадров, и все служебные: их не считаем вовсе.
pub const LOST_FRAMES: u32 = 20;
/// Сколько расхождений сверки показывать в событии live_check.
const CHECK_EXAMPLES: usize = 10;
/// Игра шлёт рукопожатие пачкой, вживую - десять раз за одну десятую секунды. Повтор раньше этого и без
/// расшифрованных команд между ними - тот же вход.
const HANDSHAKE_REPEAT: Duration = Duration::from_secs(5);

/// Результат входа и, если была живая модель прошлого входа, сверка с ней.
pub struct Done {
    pub session: Session,
    pub check: Option<Value>,
}

/// Состояние модели для записи в GOOD после пачки изменений.
pub struct LiveState {
    pub items: Vec<Item>,
    pub avatars: Vec<AvatarInfo>,
    pub mora: Option<i64>,
}

struct Live {
    model: Model,
    /// первое и последнее изменение пачки, которую ещё не отдали
    batch: Option<(Instant, Instant)>,
    /// поток от сервера оборвался: до следующего входа изменения не применяем
    lost: bool,
    /// соединение закрыто (перезаход, выход): кадры сервера после этого - не потеря пакета, а модель
    /// годится для сверки на следующем входе. Если команды пойдут снова, разрыв был ложным.
    closed: bool,
    last_command: Instant,
    /// кадры с данными от сервера с последней его команды
    frames: u32,
}

pub struct Watch {
    session: Session,
    /// false - ждём нового рукопожатия, остальные пакеты пропускаем
    listening: bool,
    /// с какого момента идёт чтение: рукопожатие или первая расшифрованная команда
    reading_since: Option<Instant>,
    captures: u32,
    game_since: Option<Instant>,
    game_packets: u64,
    no_traffic_reported: bool,
    /// команды сервера в окне чтения после первого списка снимка: при результате они применяются к модели
    buffer: Vec<Vec<u8>>,
    live: Option<Live>,
    /// живая модель прошлого входа, дожившая без обрыва: её сверим со свежим снимком
    previous: Option<Model>,
}

impl Watch {
    pub fn new() -> Self {
        Watch {
            session: Session::default(),
            listening: true, // помощник запущен до входа: первый же вход - наш
            reading_since: None,
            captures: 0,
            game_since: None,
            game_packets: 0,
            no_traffic_reported: false,
            buffer: Vec::new(),
            live: None,
            previous: None,
        }
    }

    /// Сколько результатов уже отдали.
    pub fn captures(&self) -> u32 {
        self.captures
    }

    /// `direction` - откуда кадр, из которого получен пакет. Изменения берём только от сервера:
    /// запросы игры тоже несут guid предметов и персонажей.
    pub fn feed(&mut self, packet: GamePacket, direction: Option<PacketDirection>, now: Instant) -> Vec<Value> {
        self.game_packets += 1;
        let from_server = direction == Some(PacketDirection::Received);
        if matches!(packet, GamePacket::Connection(ConnectionPacket::HandshakeRequested)) {
            // сверять есть смысл только с моделью прямо перед этим входом и только без обрыва,
            // а повтор рукопожатия того же входа её не трогает
            let repeat = self.live.is_none()
                && self.session.commands == 0
                && self.reading_since.is_some_and(|since| now.duration_since(since) < HANDSHAKE_REPEAT);
            if !repeat {
                self.previous = self.live.take().filter(|live| !live.lost).map(|live| live.model);
            }
            self.session = Session::default();
            self.listening = true;
            self.reading_since = Some(now);
            self.buffer.clear();
        }
        if matches!(packet, GamePacket::Connection(ConnectionPacket::Disconnected))
            && let Some(live) = self.live.as_mut()
        {
            live.closed = true; // разрыв шлёт и игра, и сервер
        }
        if from_server && let Some(live) = self.live.as_mut() {
            live.feed(&packet, now);
        }
        if !self.listening {
            return Vec::new();
        }
        let bodies = match &packet {
            GamePacket::Commands(commands) if from_server => commands.iter().map(|c| body(c).to_vec()).collect(),
            _ => Vec::new(),
        };
        let events = self.session.feed(packet, now);
        if self.session.items.is_some() || self.session.avatars.is_some() {
            self.buffer.extend(bodies);
        }
        if self.reading_since.is_none() && self.session.commands > 0 {
            self.reading_since = Some(now); // вход поймали без рукопожатия, но расшифровка уже идёт
        }
        events
    }

    /// Пачка изменений готова: с последнего прошло BATCH_QUIET или с первого - BATCH_MAX.
    pub fn take_live(&mut self, now: Instant) -> Option<LiveState> {
        let live = self.live.as_mut()?;
        let (first, last) = live.batch?;
        if now.duration_since(last) < BATCH_QUIET && now.duration_since(first) < BATCH_MAX {
            return None;
        }
        live.batch = None;
        Some(LiveState { items: live.model.items(), avatars: live.model.avatars(), mora: live.model.mora() })
    }

    /// Ключ после входа не подобрался, а запуск игры помощник не застал: до следующего входа читать нечего,
    /// и no_data по окончании окна не нужен, он бы заслонил просьбу перезапустить игру.
    pub fn missed_launch(&mut self) -> Vec<Value> {
        if !self.listening {
            return Vec::new();
        }
        self.listening = false;
        self.reading_since = None;
        self.session.missed_launch()
    }

    /// Готовый результат: склад и персонажи собраны. Дальше живая фаза до следующего входа.
    pub fn take_complete(&mut self, now: Instant) -> Option<Done> {
        if !self.listening {
            return None;
        }
        let has_both = self.session.items.is_some() && self.session.avatars.is_some();
        if !(self.session.is_complete(now) || has_both && self.window_over(now)) {
            return None;
        }
        self.listening = false;
        self.reading_since = None;
        self.captures += 1;
        let mut session = std::mem::take(&mut self.session);
        let mut model = Model::new(
            session.items.as_deref().unwrap_or_default(),
            session.avatars.as_deref().unwrap_or_default(),
            session.mora,
        );
        for body in self.buffer.drain(..) {
            log_doubt(model.apply(&body));
        }
        session.items = Some(model.items());
        session.avatars = Some(model.avatars());
        session.mora = model.mora();
        let check = self.previous.take().map(|previous| {
            let found = mismatches(&previous, &model);
            let examples: Vec<&String> = found.iter().take(CHECK_EXAMPLES).collect();
            json!({"event": "live_check", "mismatch": found.len(), "examples": examples})
        });
        self.live = Some(Live { model, batch: None, lost: false, closed: false, last_command: now, frames: 0 });
        Some(Done { session, check })
    }

    /// Раз в секунду: следим, запущена ли игра, и сообщаем о проблемах, но не чаще раза на вход
    /// или на запуск игры.
    pub fn tick(&mut self, now: Instant, game_running: bool, packet_loss: u64) -> Vec<Value> {
        let mut events = Vec::new();
        match (game_running, self.game_since) {
            (true, None) => {
                self.game_since = Some(now);
                self.game_packets = 0;
                self.no_traffic_reported = false;
            }
            (false, Some(_)) => self.game_since = None,
            _ => {}
        }
        if let Some(since) = self.game_since
            && !self.no_traffic_reported
            && self.game_packets == 0
            && now.duration_since(since) >= NO_TRAFFIC_WAIT
        {
            self.no_traffic_reported = true;
            events.push(json!({"event": "no_traffic"}));
        }
        let has_both = self.session.items.is_some() && self.session.avatars.is_some();
        if self.listening && !has_both && self.window_over(now) {
            self.listening = false;
            self.reading_since = None;
            events.push(json!({"event": "no_data", "packet_loss": packet_loss > 0}));
        }
        if let Some(live) = self.live.as_mut()
            && !live.lost
            && !live.closed
            && live.frames >= LOST_FRAMES
            && now.duration_since(live.last_command) >= LOST_WAIT
        {
            live.lost = true;
            events.push(json!({"event": "live_lost"}));
        }
        events
    }

    fn window_over(&self, now: Instant) -> bool {
        self.reading_since.is_some_and(|t| now.duration_since(t) >= DATA_WAIT)
    }
}

impl Live {
    /// Пакет от сервера в живой фазе. Служебные пакеты рукопожатия и разрыва детектор не считает.
    fn feed(&mut self, packet: &GamePacket, now: Instant) {
        match packet {
            GamePacket::Commands(commands) => {
                self.frames += 1;
                if commands.is_empty() {
                    return;
                }
                self.frames = 0;
                self.last_command = now;
                self.closed = false;
                if self.lost {
                    return;
                }
                for command in commands {
                    match self.model.apply(body(command)) {
                        Applied::Changed => {
                            self.batch = Some(self.batch.map_or((now, now), |(first, _)| (first, now)));
                        }
                        applied => log_doubt(applied),
                    }
                }
            }
            GamePacket::Connection(ConnectionPacket::SegmentData(..)) => self.frames += 1,
            GamePacket::Connection(_) => {}
        }
    }
}

fn body(command: &GameCommand) -> &[u8] {
    command.proto_data.get(usize::from(command.header_len)..).unwrap_or_default()
}

fn log_doubt(applied: Applied) {
    if let Applied::Doubt(why) = applied {
        tracing::info!("живое изменение не применено: {why}");
    }
}

#[cfg(test)]
mod tests {
    use auto_artifactarium::PacketDirection;

    use super::*;
    use crate::session::fixtures::{avatars, command, field_bytes, field_varint, material_item, store};

    const RECV: Option<PacketDirection> = Some(PacketDirection::Received);
    const SENT: Option<PacketDirection> = Some(PacketDirection::Sent);

    fn handshake() -> GamePacket {
        GamePacket::Connection(ConnectionPacket::HandshakeRequested)
    }

    /// Изменение склада: у предмета с guid 50 (первый в store()) стало `count`.
    fn change(count: u32) -> GamePacket {
        let mut body = Vec::new();
        field_varint(7, 1, &mut body);
        field_bytes(3, &material_item(104001, 50, count), &mut body);
        GamePacket::Commands(vec![command(7608, body)])
    }

    fn server_segment() -> GamePacket {
        GamePacket::Connection(ConnectionPacket::SegmentData(PacketDirection::Received, vec![0; 40]))
    }

    fn count_of_50(items: &[Item]) -> u32 {
        items.iter().find(|i| i.guid == 50).unwrap().material().count
    }

    /// Вход со снимком склада и персонажей; возвращает время, когда готов done.
    fn login(w: &mut Watch, t: Instant) -> Done {
        w.feed(handshake(), RECV, t);
        w.feed(GamePacket::Commands(vec![command(1, store(30)), command(2, avatars(12))]), RECV, t);
        w.take_complete(t + Duration::from_secs(16)).expect("результат")
    }

    #[test]
    fn changes_between_snapshot_and_done_are_kept() {
        let t0 = Instant::now();
        let mut w = Watch::new();
        w.feed(handshake(), RECV, t0);
        w.feed(GamePacket::Commands(vec![command(1, store(30)), command(2, avatars(12))]), RECV, t0);
        w.feed(change(9), RECV, t0 + Duration::from_secs(2));
        let done = w.take_complete(t0 + Duration::from_secs(16)).expect("результат");
        assert_eq!(count_of_50(done.session.items.as_deref().unwrap()), 9);
        assert!(done.check.is_none(), "сверять не с чем");
    }

    #[test]
    fn live_batch_waits_for_quiet_then_flushes_once() {
        let t0 = Instant::now();
        let mut w = Watch::new();
        login(&mut w, t0);
        let t1 = t0 + Duration::from_secs(30);
        assert!(w.feed(change(9), RECV, t1).is_empty(), "живые изменения тихие");
        assert!(w.take_live(t1 + Duration::from_millis(500)).is_none());
        let state = w.take_live(t1 + BATCH_QUIET).expect("пачка");
        assert_eq!(count_of_50(&state.items), 9);
        assert!(w.take_live(t1 + BATCH_QUIET * 3).is_none());
    }

    #[test]
    fn continuous_changes_flush_after_batch_max() {
        let t0 = Instant::now();
        let mut w = Watch::new();
        login(&mut w, t0);
        let t1 = t0 + Duration::from_secs(30);
        for i in 0..=10u32 {
            let t = t1 + Duration::from_millis(u64::from(i) * 500);
            w.feed(change(10 + i), RECV, t);
            if t < t1 + BATCH_MAX {
                assert!(w.take_live(t).is_none(), "шаг {i}");
            } else {
                assert!(w.take_live(t).is_some(), "шаг {i}");
                return;
            }
        }
        panic!("пачка так и не сброшена");
    }

    #[test]
    fn client_messages_are_not_applied() {
        let t0 = Instant::now();
        let mut w = Watch::new();
        login(&mut w, t0);
        let t1 = t0 + Duration::from_secs(30);
        w.feed(change(9), SENT, t1);
        assert!(w.take_live(t1 + BATCH_MAX).is_none());
    }

    #[test]
    fn live_lost_when_server_frames_flow_without_commands() {
        let t0 = Instant::now();
        let mut w = Watch::new();
        login(&mut w, t0);
        let t1 = t0 + Duration::from_secs(16);
        for i in 0..25u64 {
            w.feed(server_segment(), RECV, t1 + Duration::from_millis(i * 300));
        }
        assert!(w.tick(t1 + LOST_WAIT - Duration::from_secs(1), true, 0).is_empty());
        assert_eq!(names(&w.tick(t1 + LOST_WAIT, true, 0)), ["live_lost"]);
        assert!(w.tick(t1 + LOST_WAIT * 2, true, 0).is_empty(), "один раз на вход");
        let t2 = t1 + LOST_WAIT * 2;
        w.feed(change(9), RECV, t2);
        assert!(w.take_live(t2 + BATCH_MAX).is_none(), "после обрыва изменения не верны");
    }

    #[test]
    fn handshake_packets_and_silence_do_not_count_as_lost() {
        let t0 = Instant::now();
        let mut w = Watch::new();
        login(&mut w, t0);
        let t1 = t0 + Duration::from_secs(16);
        assert!(w.tick(t1 + Duration::from_secs(60), false, 0).is_empty(), "игру закрыли: кадров нет");
        for _ in 0..30 {
            w.feed(GamePacket::Connection(ConnectionPacket::Disconnected), RECV, t1);
            w.feed(GamePacket::Connection(ConnectionPacket::HandshakeEstablished), RECV, t1);
        }
        assert!(w.tick(t1 + Duration::from_secs(120), true, 0).is_empty(), "служебные пакеты не считаются");
    }

    #[test]
    fn disconnect_ends_the_stream_without_live_lost() {
        let t0 = Instant::now();
        let mut w = Watch::new();
        login(&mut w, t0);
        let t1 = t0 + Duration::from_secs(30);
        // так было вживую при перезаходе через меню Паймон: разрыв, потом кадры сервера без команд
        w.feed(GamePacket::Connection(ConnectionPacket::Disconnected), SENT, t1);
        for i in 0..40u64 {
            w.feed(server_segment(), RECV, t1 + Duration::from_millis(i * 250));
        }
        assert!(w.tick(t1 + LOST_WAIT * 2, true, 0).is_empty(), "разрыв - не потеря пакета");
        let check = login(&mut w, t1 + LOST_WAIT * 3).check.expect("модель до разрыва годится для сверки");
        assert_eq!(check["mismatch"], 0);
    }

    #[test]
    fn commands_after_a_disconnect_bring_the_detector_back() {
        let t0 = Instant::now();
        let mut w = Watch::new();
        login(&mut w, t0);
        let t1 = t0 + Duration::from_secs(30);
        w.feed(GamePacket::Connection(ConnectionPacket::Disconnected), RECV, t1);
        w.feed(change(9), RECV, t1); // поток жив: разрыв был ложным
        for _ in 0..LOST_FRAMES {
            w.feed(server_segment(), RECV, t1);
        }
        assert_eq!(names(&w.tick(t1 + LOST_WAIT, true, 0)), ["live_lost"]);
    }

    #[test]
    fn relogin_checks_previous_live_model() {
        let t0 = Instant::now();
        let mut w = Watch::new();
        login(&mut w, t0);
        let t1 = t0 + Duration::from_secs(100);
        assert_eq!(login(&mut w, t1).check.unwrap()["mismatch"], 0);

        let t2 = t1 + Duration::from_secs(100);
        w.feed(change(9), RECV, t2);
        let check = login(&mut w, t2 + Duration::from_secs(10)).check.unwrap();
        assert_eq!(check["event"], "live_check");
        assert_eq!(check["mismatch"], 1, "в модели 9, а свежий снимок говорит 5");
        assert_eq!(check["examples"].as_array().unwrap().len(), 1);
    }

    #[test]
    fn repeated_handshakes_of_one_relogin_keep_the_model_for_the_check() {
        let t0 = Instant::now();
        let mut w = Watch::new();
        login(&mut w, t0);
        let t1 = t0 + Duration::from_secs(100);
        for _ in 0..9 {
            w.feed(handshake(), RECV, t1); // так было вживую: десять рукопожатий на один вход
        }
        let check = login(&mut w, t1).check.expect("сверка с моделью до перезахода");
        assert_eq!(check["mismatch"], 0);
    }

    #[test]
    fn failed_login_between_drops_the_old_model() {
        let t0 = Instant::now();
        let mut w = Watch::new();
        login(&mut w, t0);
        let t1 = t0 + Duration::from_secs(100);
        w.feed(handshake(), RECV, t1); // перезаход, но снимок так и не пришёл
        assert_eq!(names(&w.tick(t1 + DATA_WAIT, true, 0)), ["no_data"]);
        let t2 = t1 + DATA_WAIT * 2;
        assert!(login(&mut w, t2).check.is_none(), "между моделью и снимком был непойманный вход");
    }

    #[test]
    fn no_check_after_live_lost() {
        let t0 = Instant::now();
        let mut w = Watch::new();
        login(&mut w, t0);
        let t1 = t0 + Duration::from_secs(16);
        for _ in 0..LOST_FRAMES {
            w.feed(server_segment(), RECV, t1);
        }
        assert_eq!(names(&w.tick(t1 + LOST_WAIT, true, 0)), ["live_lost"]);
        assert!(login(&mut w, t1 + LOST_WAIT * 2).check.is_none());
    }

    fn names(events: &[Value]) -> Vec<&str> {
        events.iter().map(|e| e["event"].as_str().unwrap()).collect()
    }

    fn noise() -> GamePacket {
        GamePacket::Connection(ConnectionPacket::SegmentData(
            auto_artifactarium::PacketDirection::Received,
            vec![0; 40],
        ))
    }

    #[test]
    fn takes_first_login_then_ignores_game_traffic() {
        let t0 = Instant::now();
        let mut w = Watch::new();
        w.feed(handshake(), RECV, t0);
        let ev = w.feed(GamePacket::Commands(vec![command(1, store(30)), command(2, avatars(12))]), RECV, t0);
        assert_eq!(names(&ev), ["decrypted", "items", "characters"]);
        assert!(w.take_complete(t0 + Duration::from_secs(5)).is_none(), "мору ещё ждём");
        let done = w.take_complete(t0 + Duration::from_secs(16)).expect("результат");
        assert_eq!(done.session.items.unwrap().len(), 30);
        assert_eq!(w.captures(), 1);

        // посреди игры прилетел список предметов, похожий на склад (награды, крафт): это не вход
        let later = t0 + Duration::from_secs(20);
        assert!(w.feed(GamePacket::Commands(vec![command(1, store(12)), command(2, avatars(4))]), RECV, later).is_empty());
        for _ in 0..400 {
            assert!(w.feed(noise(), RECV, later).is_empty(), "и не просьба перезайти");
        }
        assert!(w.take_complete(t0 + DATA_WAIT * 2).is_none());
        // кадры сервера без единой команды - это обрыв живого потока, но не новый вход и не просьба перезайти
        assert_eq!(names(&w.tick(t0 + DATA_WAIT * 2, true, 0)), ["live_lost"]);
        assert_eq!(w.captures(), 1);
    }

    #[test]
    fn new_handshake_rearms_and_counts_captures() {
        let t0 = Instant::now();
        let mut w = Watch::new();
        for (i, n) in [(0u64, 30u32), (100, 31)] {
            let t = t0 + Duration::from_secs(i);
            assert_eq!(names(&w.feed(handshake(), RECV, t)), ["traffic", "login"]);
            w.feed(GamePacket::Commands(vec![command(1, store(n)), command(2, avatars(12))]), RECV, t);
            let done = w.take_complete(t + Duration::from_secs(16)).expect("результат");
            assert_eq!(done.session.items.unwrap().len(), n as usize);
        }
        assert_eq!(w.captures(), 2);
    }

    #[test]
    fn no_data_after_window_then_idle() {
        let t0 = Instant::now();
        let mut w = Watch::new();
        w.feed(handshake(), RECV, t0);
        w.feed(GamePacket::Commands(vec![command(2, avatars(12))]), RECV, t0);
        assert!(w.tick(t0 + DATA_WAIT - Duration::from_secs(1), true, 3).is_empty());
        let ev = w.tick(t0 + DATA_WAIT, true, 3);
        assert_eq!(names(&ev), ["no_data"]);
        assert_eq!(ev[0]["packet_loss"], true);
        assert!(w.tick(t0 + DATA_WAIT * 2, true, 3).is_empty(), "один раз на вход");
        let late = t0 + DATA_WAIT * 2;
        assert!(w.feed(GamePacket::Commands(vec![command(1, store(30))]), RECV, late).is_empty());
        assert!(w.take_complete(late + DATA_WAIT).is_none());
    }

    #[test]
    fn both_lists_at_window_end_still_count() {
        let t0 = Instant::now();
        let mut w = Watch::new();
        w.feed(handshake(), RECV, t0);
        let t1 = t0 + DATA_WAIT - Duration::from_secs(1);
        w.feed(GamePacket::Commands(vec![command(1, store(30)), command(2, avatars(12))]), RECV, t1);
        assert!(w.tick(t0 + DATA_WAIT, true, 0).is_empty());
        assert!(w.take_complete(t0 + DATA_WAIT).is_some());
    }

    #[test]
    fn no_traffic_once_per_game_run() {
        let t0 = Instant::now();
        let mut w = Watch::new();
        assert!(w.tick(t0, true, 0).is_empty());
        assert_eq!(names(&w.tick(t0 + NO_TRAFFIC_WAIT, true, 0)), ["no_traffic"]);
        assert!(w.tick(t0 + NO_TRAFFIC_WAIT * 2, true, 0).is_empty());

        // игру перезапустили, и на этот раз пакеты пошли
        let t1 = t0 + NO_TRAFFIC_WAIT * 3;
        assert!(w.tick(t1, false, 0).is_empty());
        assert!(w.tick(t1 + Duration::from_secs(1), true, 0).is_empty());
        w.feed(noise(), RECV, t1 + Duration::from_secs(2));
        assert!(w.tick(t1 + NO_TRAFFIC_WAIT * 2, true, 0).is_empty());

        // и ещё раз без пакетов
        let t2 = t1 + NO_TRAFFIC_WAIT * 3;
        w.tick(t2, false, 0);
        w.tick(t2, true, 0);
        assert_eq!(names(&w.tick(t2 + NO_TRAFFIC_WAIT, true, 0)), ["no_traffic"]);
    }

    #[test]
    fn game_already_in_world_asks_to_relogin_once() {
        let t0 = Instant::now();
        let mut w = Watch::new();
        let relogin = (0..400).flat_map(|_| w.feed(noise(), RECV, t0)).filter(|e| e["event"] == "need_relogin").count();
        assert_eq!(relogin, 1);
        assert_eq!(names(&w.feed(handshake(), RECV, t0)), ["traffic", "login"]);
    }

    #[test]
    fn key_not_found_asks_to_restart_then_next_login_works() {
        let t0 = Instant::now();
        let mut w = Watch::new();
        w.feed(handshake(), RECV, t0);
        assert_eq!(names(&w.feed(GamePacket::Commands(vec![command(5, vec![])]), RECV, t0)), ["decrypted"]);
        assert_eq!(names(&w.missed_launch()), ["need_relogin"]);
        assert!(w.missed_launch().is_empty(), "один раз на вход");
        assert!(w.tick(t0 + DATA_WAIT * 2, true, 0).is_empty(), "без no_data");

        // игру перезапустили, ключ подобрался
        let t1 = t0 + DATA_WAIT * 3;
        w.feed(handshake(), RECV, t1);
        w.feed(GamePacket::Commands(vec![command(1, store(30)), command(2, avatars(12))]), RECV, t1);
        assert!(w.take_complete(t1 + Duration::from_secs(16)).is_some());
    }
}
