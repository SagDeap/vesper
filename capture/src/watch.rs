//! Режим наблюдения (--watch): помощник не выходит после первого результата, а ловит каждый вход в мир.
//!
//! Главная опасность - принять посреди игры какой-нибудь короткий список предметов (награды, крафт)
//! за склад, и тогда Vesper обнулит всё остальное. Поэтому данные берём только в окне чтения сразу
//! после входа. После результата, или если за это окно данные так и не пришли, пропускаем всё до
//! следующего рукопожатия с сервером.

use std::time::{Duration, Instant};

use auto_artifactarium::{ConnectionPacket, GamePacket};
use serde_json::{Value, json};

use crate::session::Session;

/// Сколько после входа ждём склад и персонажей. Обычно они приходят за несколько секунд.
pub const DATA_WAIT: Duration = Duration::from_secs(120);
/// Игра запущена столько, а ни одного её пакета не видно: скорее всего, VPN.
pub const NO_TRAFFIC_WAIT: Duration = Duration::from_secs(300);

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
        }
    }

    /// Сколько результатов уже отдали.
    pub fn captures(&self) -> u32 {
        self.captures
    }

    pub fn feed(&mut self, packet: GamePacket, now: Instant) -> Vec<Value> {
        self.game_packets += 1;
        if matches!(packet, GamePacket::Connection(ConnectionPacket::HandshakeRequested)) {
            self.session = Session::default();
            self.listening = true;
            self.reading_since = Some(now);
        }
        if !self.listening {
            return Vec::new();
        }
        let events = self.session.feed(packet, now);
        if self.reading_since.is_none() && self.session.commands > 0 {
            self.reading_since = Some(now); // вход поймали без рукопожатия, но расшифровка уже идёт
        }
        events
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

    /// Готовый результат: склад и персонажи собраны. После него ждём следующего входа.
    pub fn take_complete(&mut self, now: Instant) -> Option<Session> {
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
        Some(std::mem::take(&mut self.session))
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
        events
    }

    fn window_over(&self, now: Instant) -> bool {
        self.reading_since.is_some_and(|t| now.duration_since(t) >= DATA_WAIT)
    }
}

#[cfg(test)]
mod tests {
    use super::*;
    use crate::session::fixtures::{avatars, command, store};

    fn handshake() -> GamePacket {
        GamePacket::Connection(ConnectionPacket::HandshakeRequested)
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
        w.feed(handshake(), t0);
        let ev = w.feed(GamePacket::Commands(vec![command(1, store(30)), command(2, avatars(12))]), t0);
        assert_eq!(names(&ev), ["decrypted", "items", "characters"]);
        assert!(w.take_complete(t0 + Duration::from_secs(5)).is_none(), "мору ещё ждём");
        let done = w.take_complete(t0 + Duration::from_secs(16)).expect("результат");
        assert_eq!(done.items.unwrap().len(), 30);
        assert_eq!(w.captures(), 1);

        // посреди игры прилетел список предметов, похожий на склад (награды, крафт): это не вход
        let later = t0 + Duration::from_secs(20);
        assert!(w.feed(GamePacket::Commands(vec![command(1, store(12)), command(2, avatars(4))]), later).is_empty());
        for _ in 0..400 {
            assert!(w.feed(noise(), later).is_empty(), "и не просьба перезайти");
        }
        assert!(w.take_complete(t0 + DATA_WAIT * 2).is_none());
        assert!(w.tick(t0 + DATA_WAIT * 2, true, 0).is_empty());
        assert_eq!(w.captures(), 1);
    }

    #[test]
    fn new_handshake_rearms_and_counts_captures() {
        let t0 = Instant::now();
        let mut w = Watch::new();
        for (i, n) in [(0u64, 30u32), (100, 31)] {
            let t = t0 + Duration::from_secs(i);
            assert_eq!(names(&w.feed(handshake(), t)), ["traffic", "login"]);
            w.feed(GamePacket::Commands(vec![command(1, store(n)), command(2, avatars(12))]), t);
            let done = w.take_complete(t + Duration::from_secs(16)).expect("результат");
            assert_eq!(done.items.unwrap().len(), n as usize);
        }
        assert_eq!(w.captures(), 2);
    }

    #[test]
    fn no_data_after_window_then_idle() {
        let t0 = Instant::now();
        let mut w = Watch::new();
        w.feed(handshake(), t0);
        w.feed(GamePacket::Commands(vec![command(2, avatars(12))]), t0);
        assert!(w.tick(t0 + DATA_WAIT - Duration::from_secs(1), true, 3).is_empty());
        let ev = w.tick(t0 + DATA_WAIT, true, 3);
        assert_eq!(names(&ev), ["no_data"]);
        assert_eq!(ev[0]["packet_loss"], true);
        assert!(w.tick(t0 + DATA_WAIT * 2, true, 3).is_empty(), "один раз на вход");
        let late = t0 + DATA_WAIT * 2;
        assert!(w.feed(GamePacket::Commands(vec![command(1, store(30))]), late).is_empty());
        assert!(w.take_complete(late + DATA_WAIT).is_none());
    }

    #[test]
    fn both_lists_at_window_end_still_count() {
        let t0 = Instant::now();
        let mut w = Watch::new();
        w.feed(handshake(), t0);
        let t1 = t0 + DATA_WAIT - Duration::from_secs(1);
        w.feed(GamePacket::Commands(vec![command(1, store(30)), command(2, avatars(12))]), t1);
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
        w.feed(noise(), t1 + Duration::from_secs(2));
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
        let relogin = (0..400).flat_map(|_| w.feed(noise(), t0)).filter(|e| e["event"] == "need_relogin").count();
        assert_eq!(relogin, 1);
        assert_eq!(names(&w.feed(handshake(), t0)), ["traffic", "login"]);
    }

    #[test]
    fn key_not_found_asks_to_restart_then_next_login_works() {
        let t0 = Instant::now();
        let mut w = Watch::new();
        w.feed(handshake(), t0);
        assert_eq!(names(&w.feed(GamePacket::Commands(vec![command(5, vec![])]), t0)), ["decrypted"]);
        assert_eq!(names(&w.missed_launch()), ["need_relogin"]);
        assert!(w.missed_launch().is_empty(), "один раз на вход");
        assert!(w.tick(t0 + DATA_WAIT * 2, true, 0).is_empty(), "без no_data");

        // игру перезапустили, ключ подобрался
        let t1 = t0 + DATA_WAIT * 3;
        w.feed(handshake(), t1);
        w.feed(GamePacket::Commands(vec![command(1, store(30)), command(2, avatars(12))]), t1);
        assert!(w.take_complete(t1 + Duration::from_secs(16)).is_some());
    }
}
