//! vesper-capture: ждёт входа в Genshin Impact, читает из трафика склад, персонажей и мору и пишет
//! их в формате GOOD. С --watch не выходит, а пишет новый результат после каждого входа в мир.
//! Захват пассивный: помощник только слушает копию пакетов через встроенный в Windows PktMon
//! и ничего не отправляет ни игре, ни серверу. Нужны права администратора.
//!
//! Основа - Irminsul (github.com/konkers/irminsul) и auto-artifactarium, обе под MIT.
//! Коды выхода - в session::Outcome, события - строки JSON (см. status.rs и vesper/capture.py).

mod export;
#[cfg_attr(not(windows), allow(dead_code))]
mod live;
mod live_dump;
mod logging;
mod matchers;
mod session;
mod status;
mod watch;

#[cfg(windows)]
mod rsc;
#[cfg(windows)]
mod win;

use std::fs::{self, File};
use std::io::Write;
use std::path::{Path, PathBuf};
use std::process::ExitCode;
use std::time::Duration;

use auto_artifactarium::r#gen::protos::{AvatarInfo, Item};
use serde_json::{Value, json};

use crate::logging::Logger;
use crate::session::Outcome;
use crate::status::Status;
use crate::watch::LiveState;

const USAGE: &str = "\
vesper-capture - импорт склада Genshin Impact для Vesper (нужны права администратора)

  --out FILE         куда записать GOOD JSON (по умолчанию stdout)
  --status FILE      куда писать события по строке JSON (по умолчанию stderr)
  --log FILE         подробный журнал для разбора проблем
  --stop-file FILE   выйти, когда появится этот файл
  --parent-pid PID   выйти, когда закроется этот процесс
  --timeout SEC      сколько ждать входа в игру (по умолчанию 600)
  --watch            не выходить после результата, а ловить каждый вход в мир
                     (до stop-файла или закрытия Vesper, --timeout не действует)
  --disable-rsc      на время захвата выключить RSC на сетевой карте
  --dump-live DIR    отладка «живого склада»: как --watch, но ещё пишет в DIR каждую команду игры
                     (live.jsonl, сырые тела в raw/, снимок при входе в snapshot-N.json, кадры frames.bin)
  --replay FILE      отладка: прогнать frames.bin из прошлого --dump-live заново в --dump-live DIR,
                     без PktMon и прав администратора
  --component N      при --replay брать только кадры с этого компонента PktMon

Запустите помощник, потом игру, и войдите в мир. Ключ шифрования ловится только при первом
входе после запуска игры: если вы уже в мире, закройте игру целиком и запустите снова
(перезаход через меню Паймон не поможет).";

struct Args {
    out: Option<PathBuf>,
    status: Option<PathBuf>,
    log: Option<PathBuf>,
    stop_file: Option<PathBuf>,
    parent_pid: Option<u32>,
    timeout: Duration,
    watch: bool,
    disable_rsc: bool,
    dump_live: Option<PathBuf>,
    replay: Option<PathBuf>,
    component: Option<u16>,
}

fn parse_args(mut it: impl Iterator<Item = String>) -> Result<Args, String> {
    let mut args = Args {
        out: None,
        status: None,
        log: None,
        stop_file: None,
        parent_pid: None,
        timeout: Duration::from_secs(600),
        watch: false,
        disable_rsc: false,
        dump_live: None,
        replay: None,
        component: None,
    };
    while let Some(arg) = it.next() {
        let mut value = || it.next().ok_or_else(|| format!("после {arg} нужно значение"));
        match arg.as_str() {
            "--out" => args.out = Some(value()?.into()),
            "--status" => args.status = Some(value()?.into()),
            "--log" => args.log = Some(value()?.into()),
            "--stop-file" => args.stop_file = Some(value()?.into()),
            "--parent-pid" => args.parent_pid = Some(value()?.parse().map_err(|_| "--parent-pid: нужно число")?),
            "--timeout" => {
                let secs: u64 = value()?.parse().map_err(|_| "--timeout: нужно число секунд")?;
                args.timeout = Duration::from_secs(secs);
            }
            "--watch" => args.watch = true,
            "--disable-rsc" => args.disable_rsc = true,
            "--dump-live" => args.dump_live = Some(value()?.into()),
            "--replay" => args.replay = Some(value()?.into()),
            "--component" => args.component = Some(value()?.parse().map_err(|_| "--component: нужно число")?),
            "-h" | "--help" => return Err(String::new()),
            other => return Err(format!("непонятный аргумент: {other}")),
        }
    }
    if args.replay.is_some() && args.dump_live.is_none() {
        return Err("--replay пишет результат в папку --dump-live".into());
    }
    // дамп пишется до выхода, а результат после каждого входа - как в режиме наблюдения
    args.watch |= args.dump_live.is_some();
    Ok(args)
}

fn main() -> ExitCode {
    let args = match parse_args(std::env::args().skip(1)) {
        Ok(args) => args,
        Err(message) => {
            if !message.is_empty() {
                eprintln!("{message}\n");
            }
            eprintln!("{USAGE}");
            return ExitCode::from(Outcome::Usage as u8);
        }
    };
    let logger = logging::init(args.log.as_deref().and_then(|p| File::create(p).ok()));
    std::panic::set_hook(Box::new(|info| tracing::error!("panic: {info}")));

    let mut status = match Status::new(args.status.as_deref()) {
        Ok(status) => status,
        Err(e) => {
            eprintln!("не могу открыть файл событий: {e}");
            return ExitCode::from(Outcome::Usage as u8);
        }
    };
    status.emit(json!({"event": "started", "version": env!("CARGO_PKG_VERSION")}));
    let outcome = run(&args, &mut status, &logger);
    logger.info(&format!("выход: {}", outcome.name()));
    status.emit(json!({"event": "exit", "code": outcome as u8, "reason": outcome.name()}));
    ExitCode::from(outcome as u8)
}

fn load_db() -> anyhow::Result<anime_game_data::AnimeGameData> {
    static DATABASE: &[u8] = include_bytes!(concat!(env!("OUT_DIR"), "/game_data.gz"));
    anime_game_data::AnimeGameData::new_from_reader(flate2::read::GzDecoder::new(DATABASE))
}

fn load_keys() -> anyhow::Result<std::collections::HashMap<u16, Vec<u8>>> {
    use base64::prelude::*;
    let keys: std::collections::HashMap<u16, String> = serde_json::from_slice(include_bytes!("../keys/gi.json"))?;
    keys.into_iter().map(|(id, key)| Ok((id, BASE64_STANDARD.decode(key)?))).collect()
}

fn write_result(path: Option<&Path>, json: &[u8]) -> std::io::Result<()> {
    let Some(path) = path else {
        let mut stdout = std::io::stdout().lock();
        stdout.write_all(json)?;
        return stdout.flush();
    };
    let tmp = path.with_extension("tmp");
    fs::write(&tmp, json)?;
    fs::rename(&tmp, path) // окно Vesper не должно увидеть недописанный файл
}

/// Пишет собранное в GOOD и возвращает событие done. Ошибка - текст для события error.
fn save_result(
    args: &Args,
    db: &anime_game_data::AnimeGameData,
    session: &session::Session,
) -> Result<Value, String> {
    let (_, json, event) = build_result(db, session)?;
    write_result(args.out.as_deref(), &json).map_err(|e| format!("не удалось записать результат: {e}"))?;
    Ok(event)
}

/// GOOD из собранного, его JSON и событие done (без номера).
fn build_result(
    db: &anime_game_data::AnimeGameData,
    session: &session::Session,
) -> Result<(export::Good, Vec<u8>, Value), String> {
    let (items, avatars) = (session.items.as_deref().unwrap_or_default(), session.avatars.as_deref().unwrap_or_default());
    let (good, json) = good_json(db, items, avatars, session.mora)?;
    let event = json!({
        "event": "done",
        "characters": good.characters.len(),
        "weapons": good.weapons.len(),
        "materials": good.materials.len(),
        "mora": session.mora.is_some(),
    });
    Ok((good, json, event))
}

fn good_json(
    db: &anime_game_data::AnimeGameData,
    items: &[Item],
    avatars: &[AvatarInfo],
    mora: Option<i64>,
) -> Result<(export::Good, Vec<u8>), String> {
    let good = export::export(db, items, avatars, mora);
    let json = serde_json::to_vec(&good).map_err(|e| format!("не удалось собрать JSON: {e}"))?;
    Ok((good, json))
}

/// Результаты режима наблюдения по порядку: номер `n` общий для входов (done) и живых пачек (live),
/// Vesper читает файл, когда видит новый номер.
#[derive(Default)]
struct Results {
    n: u32,
    last: Option<export::Good>,
}

impl Results {
    fn done(&mut self, db: &anime_game_data::AnimeGameData, session: &session::Session) -> Result<(Vec<u8>, Value), String> {
        let (good, json, mut event) = build_result(db, session)?;
        self.n += 1;
        event["n"] = json!(self.n);
        self.last = Some(good);
        Ok((json, event))
    }

    /// Пачка живых изменений. None - в GOOD ничего не поменялось (например, поменялся артефакт).
    fn live(&mut self, db: &anime_game_data::AnimeGameData, state: &LiveState) -> Result<Option<(Vec<u8>, Value)>, String> {
        let (good, json) = good_json(db, &state.items, &state.avatars, state.mora)?;
        if self.last.as_ref() == Some(&good) {
            return Ok(None);
        }
        self.n += 1;
        let event = json!({"event": "live", "n": self.n, "changed": export::changes(self.last.as_ref(), &good)});
        self.last = Some(good);
        Ok(Some((json, event)))
    }
}

/// Результат для Vesper в режиме наблюдения. Теперь он переписывается раз в несколько секунд, а Vesper в это
/// время может держать файл открытым, и на Windows переименование поверх него не проходит. Тогда пробуем
/// снова на следующем круге, а события отдаём, только когда файл на месте.
struct Output {
    path: Option<PathBuf>,
    pending: Option<(Vec<u8>, Vec<Value>)>,
}

impl Output {
    fn new(path: Option<PathBuf>) -> Self {
        Output { path, pending: None }
    }

    /// Новый результат вместо ещё не записанного: в файл пойдёт последний, события - все по порядку.
    fn submit(&mut self, json: Vec<u8>, event: Value) -> Vec<Value> {
        let mut events = self.pending.take().map(|(_, events)| events).unwrap_or_default();
        events.push(event);
        self.pending = Some((json, events));
        self.retry()
    }

    fn retry(&mut self) -> Vec<Value> {
        let Some((json, _)) = &self.pending else { return Vec::new() };
        if let Err(e) = write_result(self.path.as_deref(), json) {
            tracing::info!("результат пока не записан, попробуем ещё: {e}");
            return Vec::new();
        }
        self.pending.take().map(|(_, events)| events).unwrap_or_default()
    }
}

fn log_check(logger: &Logger, check: &Value) {
    logger.info(&format!("сверка живой модели со снимком входа: расхождений {}", check["mismatch"]));
    for example in check["examples"].as_array().into_iter().flatten() {
        logger.info(&format!("  {}", example.as_str().unwrap_or_default()));
    }
}

fn log_session(logger: &Logger, session: &session::Session) {
    logger.info(&format!(
        "пакетов: {}, входов: {}, команд: {}, потерь: {}, id команд: {:?}",
        session.packets,
        session.handshakes,
        session.commands,
        logging::packet_loss(),
        session.command_ids
    ));
}

#[cfg(not(windows))]
fn run(args: &Args, status: &mut Status, logger: &Logger) -> Outcome {
    if let Some(frames) = &args.replay {
        return replay(args, frames, status, logger);
    }
    status.error(Outcome::CaptureFailed, "захват работает только в Windows");
    Outcome::CaptureFailed
}

#[cfg(windows)]
fn run(args: &Args, status: &mut Status, logger: &Logger) -> Outcome {
    if let Some(frames) = &args.replay {
        return replay(args, frames, status, logger);
    }
    if !win::is_admin() {
        status.error(Outcome::NotAdmin, "нужны права администратора: без них Windows не даёт слушать сеть");
        return Outcome::NotAdmin;
    }
    let (db, keys) = match (load_db(), load_keys()) {
        (Ok(db), Ok(keys)) => (db, keys),
        (Err(e), _) | (_, Err(e)) => {
            status.error(Outcome::Internal, &format!("не загрузились таблицы игры: {e}"));
            return Outcome::Internal;
        }
    };

    rsc::restore_pending(win::game_running(), logger);
    let rsc_state = if args.disable_rsc { rsc::disable(logger) } else { None };
    if let Some(state) = &rsc_state {
        status.emit(json!({"event": "rsc_disabled", "adapter": state.name}));
    }

    let outcome = capture(args, status, logger, &db, keys);

    if let Some(state) = &rsc_state {
        rsc::restore(state, win::game_running(), logger);
    }
    outcome
}

/// Пакет из PktMon в виде Ethernet-кадра. На VPN-адаптерах (TUN) заголовка Ethernet нет,
/// а разборщик ждёт его, поэтому подставляем пустой.
#[cfg(windows)]
fn ethernet_frame(payload: &pktmon::PacketPayload) -> Vec<u8> {
    match payload {
        pktmon::PacketPayload::IP(ip) => {
            let ethertype: [u8; 2] = if ip.first().map(|b| b >> 4) == Some(6) { [0x86, 0xDD] } else { [0x08, 0x00] };
            let mut frame = vec![0u8; 12];
            frame.extend_from_slice(&ethertype);
            frame.extend_from_slice(ip);
            frame
        }
        other => other.to_vec().clone(),
    }
}

#[cfg(windows)]
fn start_pktmon() -> std::io::Result<pktmon::Capture> {
    use pktmon::filter::{PktMonFilter, TransportProtocol};
    let mut capture = pktmon::Capture::new()?;
    for port in [22101u16, 22102] {
        capture.add_filter(PktMonFilter {
            name: format!("Vesper UDP {port}"),
            transport_protocol: Some(TransportProtocol::UDP),
            port: port.into(),
            ..PktMonFilter::default()
        })?;
    }
    capture.start()?;
    Ok(capture)
}

#[cfg(windows)]
fn capture(
    args: &Args,
    status: &mut Status,
    logger: &Logger,
    db: &anime_game_data::AnimeGameData,
    keys: std::collections::HashMap<u16, Vec<u8>>,
) -> Outcome {
    use std::panic::{AssertUnwindSafe, catch_unwind};
    use std::sync::mpsc::RecvTimeoutError;
    use std::time::Instant;

    use auto_artifactarium::GameSniffer;

    use crate::live_dump::{self, LiveDump};
    use crate::session::Session;
    use crate::watch::Watch;

    let mut dump = match args.dump_live.as_deref().map(|dir| LiveDump::create(dir, db)).transpose() {
        Ok(dump) => dump,
        Err(e) => {
            status.error(Outcome::Usage, &format!("не могу писать дамп: {e}"));
            return Outcome::Usage;
        }
    };
    let mut pktmon = match start_pktmon() {
        Ok(capture) => capture,
        Err(e) => {
            status.error(Outcome::CaptureFailed, &format!("PktMon не запустился: {e}"));
            return Outcome::CaptureFailed;
        }
    };
    let mut game_now = win::game_running();
    let mut game_seen = game_now;
    // застали ли мы запуск игры, которая сейчас идёт: если нет, ключ при входе может не подобраться
    let mut launch_seen = !game_now;
    status.emit(json!({"event": "capturing", "game_running": game_now}));

    let mut sniffer = GameSniffer::new().set_initial_keys(keys);
    let mut session = Session::default(); // разовый режим
    let mut watch = args.watch.then(Watch::new);
    let mut results = Results::default();
    let mut output = Output::new(args.out.clone());
    let mut packets = 0u64;
    let parent = args.parent_pid.and_then(win::Parent::open);
    let started = Instant::now();
    let mut last_check = started;
    let mut loss_reported = false;

    let outcome = loop {
        let now = Instant::now();
        if now.duration_since(last_check) >= Duration::from_secs(1) {
            last_check = now;
            let stop_requested = args.stop_file.as_deref().is_some_and(Path::exists);
            if stop_requested || parent.as_ref().is_some_and(|p| !p.alive()) {
                break Outcome::Cancelled;
            }
            let running = win::game_running();
            if running != game_now {
                game_now = running;
                game_seen |= running;
                launch_seen = true;
                status.emit(json!({"event": if running { "game_started" } else { "game_closed" }}));
            }
            if !loss_reported && logging::packet_loss() > 0 && packets > 0 {
                loss_reported = true;
                status.emit(json!({"event": "packet_loss", "count": logging::packet_loss()}));
            }
            if let Some(watch) = watch.as_mut() {
                for event in watch.tick(now, running, logging::packet_loss()) {
                    status.emit(event);
                }
            }
            if let Some(dump) = dump.as_mut() {
                dump.tick(now);
            }
        }
        if let Some(watch) = watch.as_mut() {
            if let Some(done) = watch.take_complete(now) {
                log_session(logger, &done.session);
                if let Some(check) = done.check {
                    log_check(logger, &check);
                    status.emit(check);
                }
                match results.done(db, &done.session) {
                    Ok((json, event)) => output.submit(json, event).into_iter().for_each(|e| status.emit(e)),
                    Err(message) => status.error(Outcome::Internal, &message), // слушаем дальше
                }
            }
            if let Some(state) = watch.take_live(now) {
                match results.live(db, &state) {
                    Ok(Some((json, event))) => output.submit(json, event).into_iter().for_each(|e| status.emit(e)),
                    Ok(None) => {}
                    Err(message) => status.error(Outcome::Internal, &message),
                }
            }
            output.retry().into_iter().for_each(|e| status.emit(e));
        } else if session.is_complete(now) {
            break Outcome::Done;
        } else if now.duration_since(started) >= args.timeout {
            break session.timeout_outcome(game_seen, logging::packet_loss());
        }
        match pktmon.next_packet_timeout(Duration::from_millis(200)) {
            Ok(packet) => {
                let frame = ethernet_frame(&packet.payload);
                let direction = live_dump::direction(&frame);
                if let Some(dump) = dump.as_mut() {
                    dump.frame(packet.component_id, &frame);
                }
                match catch_unwind(AssertUnwindSafe(|| sniffer.receive_packet(frame))) {
                    Ok(Some(game_packet)) => {
                        packets += 1;
                        if let Some(dump) = dump.as_mut()
                            && catch_unwind(AssertUnwindSafe(|| dump.observe(&game_packet, direction, now))).is_err()
                        {
                            logger.info("дамп упал на одной команде, пропускаем её");
                        }
                        let mut events = match watch.as_mut() {
                            Some(watch) => watch.feed(game_packet, direction, now),
                            None => session.feed(game_packet, now),
                        };
                        if sniffer.key_search_failed() && !launch_seen {
                            events.extend(match watch.as_mut() {
                                Some(watch) => watch.missed_launch(),
                                None => session.missed_launch(),
                            });
                        }
                        for event in events {
                            status.emit(event);
                        }
                    }
                    Ok(None) => {}
                    Err(_) => logger.info("разборщик пакетов упал на одном пакете, пропускаем его"),
                }
            }
            Err(RecvTimeoutError::Timeout) => {}
            Err(RecvTimeoutError::Disconnected) => {
                status.error(Outcome::CaptureFailed, "PktMon перестал отдавать пакеты");
                break Outcome::CaptureFailed;
            }
        }
    };

    if let Some(dump) = dump.as_mut() {
        dump.flush();
    }
    let _ = pktmon.stop();
    if let Err(e) = pktmon.unload() {
        logger.info(&format!("PktMon не выгрузился: {e}"));
    }
    match &watch {
        Some(watch) => logger.info(&format!("результатов: {}, потерь: {}", watch.captures(), logging::packet_loss())),
        None => log_session(logger, &session),
    }

    if outcome != Outcome::Done {
        if outcome == Outcome::Cancelled {
            status.emit(json!({"event": "cancelled"}));
        }
        return outcome;
    }
    match save_result(args, db, &session) {
        Ok(event) => {
            status.emit(event);
            Outcome::Done
        }
        Err(message) => {
            status.error(Outcome::Internal, &message);
            Outcome::Internal
        }
    }
}

/// Отладка: прогнать кадры из frames.bin заново, как будто они пришли из PktMon. Время берётся из
/// кадров, так что окна входа и ожидания моры работают как вживую.
fn replay(args: &Args, path: &Path, status: &mut Status, logger: &Logger) -> Outcome {
    use std::panic::{AssertUnwindSafe, catch_unwind};
    use std::time::Instant;

    use auto_artifactarium::GameSniffer;

    use crate::live_dump::{self, LiveDump};
    use crate::watch::Watch;

    let (db, keys) = match (load_db(), load_keys()) {
        (Ok(db), Ok(keys)) => (db, keys),
        (Err(e), _) | (_, Err(e)) => {
            status.error(Outcome::Internal, &format!("не загрузились таблицы игры: {e}"));
            return Outcome::Internal;
        }
    };
    let frames = match live_dump::read_frames(path) {
        Ok(frames) => frames,
        Err(e) => {
            status.error(Outcome::Usage, &format!("не читается {}: {e}", path.display()));
            return Outcome::Usage;
        }
    };
    let dir = args.dump_live.as_deref().unwrap_or(Path::new("."));
    let mut dump = match LiveDump::create(dir, &db) {
        Ok(dump) => dump,
        Err(e) => {
            status.error(Outcome::Usage, &format!("не могу писать дамп: {e}"));
            return Outcome::Usage;
        }
    };
    let mut sniffer = GameSniffer::new().set_initial_keys(keys);
    let mut watch = Watch::new();
    let mut results = Results::default();
    let start = Instant::now();
    let first = frames.first().map_or(0, |f| f.ms);
    let mut next_tick = first;
    let mut used = 0u64;
    for frame in frames {
        if args.component.is_some_and(|c| c != frame.component) {
            continue;
        }
        used += 1;
        let now = start + Duration::from_millis(frame.ms.saturating_sub(first));
        while next_tick <= frame.ms {
            dump.replay_ms = Some(next_tick);
            let tick = start + Duration::from_millis(next_tick - first);
            dump.tick(tick);
            watch.tick(tick, true, 0).into_iter().for_each(|e| status.emit(e));
            next_tick += 1000;
        }
        dump.replay_ms = Some(frame.ms);
        let direction = live_dump::direction(&frame.bytes);
        let bytes = frame.bytes;
        match catch_unwind(AssertUnwindSafe(|| sniffer.receive_packet(bytes))) {
            Ok(Some(packet)) => {
                dump.observe(&packet, direction, now);
                let mut events = watch.feed(packet, direction, now);
                if sniffer.key_search_failed() {
                    events.extend(watch.missed_launch()); // запуск игры в записи не виден, считаем, что не застали
                }
                for event in events {
                    status.emit(event);
                }
                if let Some(done) = watch.take_complete(now) {
                    log_session(logger, &done.session);
                    if let Some(check) = done.check {
                        log_check(logger, &check);
                        status.emit(check);
                    }
                    if let Ok((_, event)) = results.done(&db, &done.session) {
                        status.emit(event);
                    }
                }
                if let Some(state) = watch.take_live(now)
                    && let Ok(Some((_, event))) = results.live(&db, &state)
                {
                    status.emit(event); // файл результата при прогоне не пишем
                }
            }
            Ok(None) => {}
            Err(_) => logger.info("разборщик пакетов упал на одном пакете, пропускаем его"),
        }
    }
    dump.tick(start + Duration::from_millis(next_tick.saturating_sub(first) + 60_000));
    dump.flush();
    status.emit(json!({"event": "replayed", "frames": used}));
    Outcome::Done
}

#[cfg(test)]
mod tests {
    use super::*;

    fn parse(args: &[&str]) -> Result<Args, String> {
        parse_args(args.iter().map(|s| s.to_string()))
    }

    #[test]
    fn args() {
        let a = parse(&["--out", "r.json", "--timeout", "30", "--disable-rsc", "--parent-pid", "42"]).unwrap();
        assert_eq!(a.out.unwrap(), PathBuf::from("r.json"));
        assert_eq!(a.timeout, Duration::from_secs(30));
        assert!(a.disable_rsc);
        assert!(!a.watch);
        assert_eq!(a.parent_pid, Some(42));
        assert!(parse(&["--watch", "--out", "r.json"]).unwrap().watch);
        let d = parse(&["--dump-live", "dump"]).unwrap();
        assert!(d.watch, "дамп работает как режим наблюдения");
        assert_eq!(d.dump_live.unwrap(), PathBuf::from("dump"));
        assert!(parse(&["--replay", "frames.bin"]).is_err(), "без --dump-live писать некуда");
        let r = parse(&["--replay", "f.bin", "--dump-live", "out", "--component", "12"]).unwrap();
        assert_eq!(r.component, Some(12));
        assert!(parse(&["--timeout"]).is_err());
        assert!(parse(&["--what"]).is_err());
    }

    #[test]
    fn output_retries_until_rename_succeeds() {
        let dir = std::env::temp_dir().join(format!("vesper-output-{}", std::process::id()));
        let _ = fs::remove_dir_all(&dir);
        let path = dir.join("result.json");
        fs::create_dir_all(&path).unwrap(); // на месте файла папка: переименование не пройдёт, как с занятым файлом
        let mut output = Output::new(Some(path.clone()));
        assert!(output.submit(b"{\"n\":1}".to_vec(), json!({"event": "done", "n": 1})).is_empty());
        assert!(output.submit(b"{\"n\":2}".to_vec(), json!({"event": "live", "n": 2})).is_empty());
        assert!(output.retry().is_empty());
        fs::remove_dir(&path).unwrap();
        let events = output.retry();
        assert_eq!(events.iter().map(|e| e["n"].as_u64().unwrap()).collect::<Vec<_>>(), [1, 2], "оба события, по порядку");
        assert_eq!(fs::read(&path).unwrap(), b"{\"n\":2}", "в файле последнее");
        assert!(output.retry().is_empty());
        fs::remove_dir_all(dir).unwrap();
    }

    #[test]
    fn embedded_tables_and_keys_load() {
        let db = load_db().unwrap();
        assert!(db.get_character(10000002).is_ok()); // Аяка
        assert!(!load_keys().unwrap().is_empty());
    }
}
