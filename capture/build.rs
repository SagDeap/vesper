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
        // Версия продукта - как у самого Vesper: при подписи у всех exe одной сборки она должна совпадать.
        // Версия файла остаётся своей, из Cargo.toml.
        println!("cargo::rerun-if-changed=../vesper/__init__.py");
        let version = app_version()?;
        let mut res = winresource::WindowsResource::new();
        res.set_icon("../assets/icon.ico")
            .set("FileDescription", "Vesper: импорт из игры")
            .set("ProductName", "Vesper")
            .set("ProductVersion", &version)
            .set_version_info(winresource::VersionInfo::PRODUCTVERSION, packed_version(&version))
            .set("LegalCopyright", "MIT, github.com/SagDeap/vesper-app");
        res.compile()?;
    }
    Ok(())
}

/// `__version__` из vesper/__init__.py.
fn app_version() -> io::Result<String> {
    let text = fs::read_to_string("../vesper/__init__.py")?;
    text.lines()
        .find_map(|line| line.strip_prefix("__version__ = \"")?.split('"').next())
        .map(str::to_owned)
        .ok_or_else(|| io::Error::other("в vesper/__init__.py нет __version__"))
}

/// "2.0.0" -> 0x0002_0000_0000_0000 и т.д.: так версию хранит VS_FIXEDFILEINFO.
fn packed_version(version: &str) -> u64 {
    version
        .split('.')
        .take(4)
        .enumerate()
        .map(|(i, part)| part.parse::<u64>().unwrap_or(0) << (48 - 16 * i))
        .sum()
}
