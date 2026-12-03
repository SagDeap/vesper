//! События для окна Vesper: по одному JSON на строку, в файл или в stderr.

use std::fs::File;
use std::io::{self, Write};
use std::path::Path;
use std::time::Instant;

use serde_json::{Value, json};

use crate::session::Outcome;

pub struct Status {
    out: Box<dyn Write>,
    start: Instant,
}

impl Status {
    pub fn new(path: Option<&Path>) -> io::Result<Self> {
        let out: Box<dyn Write> = match path {
            Some(path) => Box::new(File::create(path)?),
            None => Box::new(io::stderr()),
        };
        Ok(Self { out, start: Instant::now() })
    }

    pub fn emit(&mut self, mut event: Value) {
        if let Value::Object(map) = &mut event {
            let t = (self.start.elapsed().as_secs_f64() * 10.0).round() / 10.0;
            map.insert("t".into(), json!(t));
        }
        let _ = writeln!(self.out, "{event}");
        let _ = self.out.flush();
    }

    pub fn error(&mut self, outcome: Outcome, message: &str) {
        self.emit(json!({"event": "error", "code": outcome.name(), "message": message}));
    }
}
