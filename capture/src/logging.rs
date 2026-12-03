//! Журнал для разбора проблем (helper.log) и счётчик потерянных пакетов.
//!
//! auto-artifactarium пишет через tracing, pktmon - через log. Одинаковые сообщения повторяются
//! тысячами (например, на каждый нерасшифрованный пакет), поэтому каждое пишем не больше трёх раз.

use std::collections::HashMap;
use std::fmt::Write as _;
use std::fs::File;
use std::io::Write;
use std::sync::atomic::{AtomicU64, Ordering};
use std::sync::{Arc, Mutex};
use std::time::Instant;

use tracing::field::{Field, Visit};
use tracing::{Event, Level, Subscriber};
use tracing_subscriber::filter::LevelFilter;
use tracing_subscriber::layer::{Context, Layer};
use tracing_subscriber::prelude::*;

/// Сколько раз pktmon пожаловался на потерю пакетов (обычно из-за RSC на сетевой карте).
pub static PACKET_LOSS: AtomicU64 = AtomicU64::new(0);

const REPEATS: u32 = 3;

struct Sink {
    file: Option<File>,
    start: Instant,
    seen: HashMap<String, u32>,
}

impl Sink {
    fn write(&mut self, level: &str, target: &str, message: &str) {
        let Some(file) = self.file.as_mut() else { return };
        let key = format!("{target}: {message}");
        let count = self.seen.entry(key).or_default();
        *count += 1;
        if *count > REPEATS {
            return;
        }
        let tail = if *count == REPEATS { " (дальше не повторяем)" } else { "" };
        let t = self.start.elapsed().as_secs_f32();
        let _ = writeln!(file, "[{t:8.2}] {level:5} {target}: {message}{tail}");
    }
}

#[derive(Clone)]
pub struct Logger(Arc<Mutex<Sink>>);

impl Logger {
    pub fn info(&self, message: &str) {
        self.write("INFO", "vesper_capture", message);
    }

    fn write(&self, level: &str, target: &str, message: &str) {
        if let Ok(mut sink) = self.0.lock() {
            sink.write(level, target, message);
        }
    }
}

/// Включает журнал. Без файла сообщения никуда не пишутся, но потери пакетов всё равно считаются.
pub fn init(file: Option<File>) -> Logger {
    let logger = Logger(Arc::new(Mutex::new(Sink { file, start: Instant::now(), seen: HashMap::new() })));
    // trace и debug выключаем совсем: auto-artifactarium на них печатает каждый пакет в hex
    let layer = TracingLayer(logger.clone()).with_filter(LevelFilter::INFO);
    let _ = tracing_subscriber::registry().with(layer).try_init();
    let _ = log::set_boxed_logger(Box::new(LogBridge(logger.clone())));
    log::set_max_level(log::LevelFilter::Info);
    logger
}

struct TracingLayer(Logger);

#[derive(Default)]
struct Message(String);

impl Visit for Message {
    fn record_debug(&mut self, field: &Field, value: &dyn std::fmt::Debug) {
        if field.name() == "message" {
            let _ = write!(self.0, "{value:?} ");
        } else {
            let _ = write!(self.0, "{}={value:?} ", field.name());
        }
    }
}

impl<S: Subscriber> Layer<S> for TracingLayer {
    fn on_event(&self, event: &Event<'_>, _ctx: Context<'_, S>) {
        let meta = event.metadata();
        let ours = meta.target().starts_with("vesper_capture");
        if *meta.level() > Level::WARN && !(ours && *meta.level() <= Level::INFO) {
            return;
        }
        let mut message = Message::default();
        event.record(&mut message);
        self.0.write(meta.level().as_str(), meta.target(), message.0.trim_end());
    }
}

struct LogBridge(Logger);

impl log::Log for LogBridge {
    fn enabled(&self, metadata: &log::Metadata) -> bool {
        metadata.level() <= log::Level::Info
    }

    fn log(&self, record: &log::Record) {
        if !self.enabled(record.metadata()) {
            return;
        }
        let message = record.args().to_string();
        if record.target().starts_with("pktmon")
            && (message.contains("missed reading packets") || message.contains("stream warning reason"))
        {
            PACKET_LOSS.fetch_add(1, Ordering::Relaxed);
        }
        if record.level() <= log::Level::Warn || record.target().starts_with("pktmon") {
            self.0.write(record.level().as_str(), record.target(), &message);
        }
    }

    fn flush(&self) {}
}

pub fn packet_loss() -> u64 {
    PACKET_LOSS.load(Ordering::Relaxed)
}
