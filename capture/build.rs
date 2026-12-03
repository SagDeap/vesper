//! Скачивает таблицы игры (id -> английские имена, типы талантов) и вшивает их в exe.
//! Источник тот же, что у Irminsul: anime-game-data (выгрузка Dimbreath/animegamedata2).
//! Без сети можно подложить готовый файл: VESPER_GAME_DATA=путь\к\game_data.gz

use std::env;
use std::fs::{self, File};
use std::io;
use std::path::Path;

use flate2::Compression;
use flate2::write::GzEncoder;

#[tokio::main(flavor = "current_thread")]
async fn main() -> io::Result<()> {
    println!("cargo::rerun-if-changed=build.rs");
    println!("cargo::rerun-if-env-changed=VESPER_GAME_DATA");

    let out_dir = env::var_os("OUT_DIR").unwrap();
    let out_path = Path::new(&out_dir).join("game_data.gz");

    if let Some(prebuilt) = env::var_os("VESPER_GAME_DATA") {
        fs::copy(prebuilt, &out_path)?;
    } else if !out_path.exists() {
        let mut db = anime_game_data::AnimeGameData::new();
        db.update().await.map_err(io::Error::other)?;
        let writer = GzEncoder::new(File::create(&out_path)?, Compression::best());
        db.save_to_writer(writer).map_err(io::Error::other)?;
    }

    if env::var_os("CARGO_CFG_WINDOWS").is_some() {
        let mut res = winresource::WindowsResource::new();
        res.set_icon("../assets/icon.ico")
            .set("FileDescription", "Vesper: импорт из игры")
            .set("ProductName", "Vesper")
            .set("LegalCopyright", "MIT, github.com/SagDeap/vesper");
        res.compile()?;
    }
    Ok(())
}
