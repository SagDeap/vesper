//! RSC (Receive Segment Coalescing) на сетевой карте склеивает входящие пакеты в куски больше 9000
//! байт, а PktMon такие отдать не может и теряет их (irminsul#163). С версии 7.1 из-за этого захват
//! не работает. Если Vesper попросил, на время захвата выключаем RSC на карте, через которую идёт
//! трафик, а потом возвращаем как было. Что выключили, записываем в файл: если помощник упадёт,
//! следующий запуск вернёт настройку.

use std::fs;
use std::os::windows::process::CommandExt;
use std::path::PathBuf;
use std::process::Command;

use serde::{Deserialize, Serialize};

use crate::logging::Logger;

const CREATE_NO_WINDOW: u32 = 0x0800_0000;

const DISABLE: &str = r#"
$ErrorActionPreference = 'Stop'
$r = Find-NetRoute -RemoteIPAddress 8.8.8.8 | Where-Object { $_.InterfaceIndex } | Select-Object -First 1
$a = Get-NetAdapter -InterfaceIndex $r.InterfaceIndex
$s = Get-NetAdapterRsc -Name $a.Name -ErrorAction SilentlyContinue
$o = [pscustomobject]@{ name = [string]$a.Name; ipv4 = [bool]$s.IPv4Enabled; ipv6 = [bool]$s.IPv6Enabled }
if ($o.ipv4 -or $o.ipv6) { Disable-NetAdapterRsc -Name $a.Name -Confirm:$false }
$o | ConvertTo-Json -Compress
"#;

#[derive(Debug, Clone, Serialize, Deserialize)]
pub struct RscState {
    pub name: String,
    pub ipv4: bool,
    pub ipv6: bool,
}

fn restore_file() -> PathBuf {
    let base = std::env::var_os("ProgramData").map(PathBuf::from).unwrap_or_else(std::env::temp_dir);
    base.join("Vesper").join("rsc-restore.json")
}

fn powershell(script: &str) -> Option<String> {
    let out = Command::new("powershell")
        .args(["-NoProfile", "-NonInteractive", "-ExecutionPolicy", "Bypass", "-Command", script])
        .creation_flags(CREATE_NO_WINDOW)
        .output()
        .ok()?;
    if !out.status.success() {
        return None;
    }
    Some(String::from_utf8_lossy(&out.stdout).trim().to_string())
}

/// Выключает RSC, если он включён. None - если выключать нечего или не получилось.
pub fn disable(logger: &Logger) -> Option<RscState> {
    let out = powershell(DISABLE)?;
    let state: RscState = serde_json::from_str(out.lines().last()?).ok()?;
    logger.info(&format!("RSC на «{}»: IPv4={}, IPv6={}", state.name, state.ipv4, state.ipv6));
    if !(state.ipv4 || state.ipv6) {
        return None;
    }
    let path = restore_file();
    if let Some(dir) = path.parent() {
        let _ = fs::create_dir_all(dir);
    }
    let _ = fs::write(&path, serde_json::to_vec(&state).unwrap_or_default());
    Some(state)
}

/// Возвращает RSC. Пока игра запущена, карту не перезапускаем, чтобы не оборвать связь:
/// тогда настройка вернётся после перезагрузки ПК.
pub fn restore(state: &RscState, game_running: bool, logger: &Logger) {
    let which = match (state.ipv4, state.ipv6) {
        (true, true) => "",
        (true, false) => "-IPv4",
        (false, true) => "-IPv6",
        (false, false) => return,
    };
    let no_restart = if game_running { "-NoRestart" } else { "" };
    let name = state.name.replace('\'', "''");
    let script = format!("Enable-NetAdapterRsc -Name '{name}' {which} {no_restart} -Confirm:$false");
    let ok = powershell(&script).is_some();
    logger.info(&format!("RSC на «{}» возвращён: {ok}, без перезапуска карты: {game_running}", state.name));
    if ok {
        let _ = fs::remove_file(restore_file());
    }
}

/// Если прошлый запуск не успел вернуть RSC, возвращаем сейчас.
pub fn restore_pending(game_running: bool, logger: &Logger) {
    let Ok(data) = fs::read(restore_file()) else { return };
    match serde_json::from_slice::<RscState>(&data) {
        Ok(state) => restore(&state, game_running, logger),
        Err(_) => {
            let _ = fs::remove_file(restore_file());
        }
    }
}
