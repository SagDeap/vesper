"""Проверка, увидит ли Irminsul трафик игры.

Irminsul слушает пакеты на сетевой карте. Если игра ходит через VPN-туннель (Happ/Xray, WireGuard,
Tailscale и т.п.), на карте видно только зашифрованный трафик VPN, и захват ничего не находит.
Смотрим, через какой адаптер идёт соединение игры (или маршрут по умолчанию, если игра не запущена).
"""

from __future__ import annotations

import json
import subprocess
import sys
from dataclasses import dataclass

_SCRIPT = r"""
$ErrorActionPreference = 'SilentlyContinue'
$p = Get-Process GenshinImpact, YuanShen -ErrorAction SilentlyContinue | Select-Object -First 1
$ip = '8.8.8.8'
if ($p) {
  $c = Get-NetTCPConnection -OwningProcess $p.Id -State Established |
       Where-Object { $_.RemoteAddress -notmatch '^(127\.|0\.|::)' } | Select-Object -First 1
  if ($c) { $ip = $c.RemoteAddress }
}
$r = Find-NetRoute -RemoteIPAddress $ip | Where-Object { $_.InterfaceIndex } | Select-Object -First 1
$a = Get-NetAdapter -InterfaceIndex $r.InterfaceIndex
[pscustomobject]@{ game = [bool]$p; alias = [string]$r.InterfaceAlias;
                   description = [string]$a.InterfaceDescription; hardware = [bool]$a.HardwareInterface } |
  ConvertTo-Json -Compress
"""


@dataclass
class RouteInfo:
    game_running: bool
    adapter: str
    description: str
    hardware: bool

    @property
    def through_vpn(self) -> bool:
        return bool(self.adapter) and not self.hardware


def check_game_route(timeout: float = 20) -> RouteInfo | None:
    """None - если проверить не удалось (не Windows, нет PowerShell и т.п.)."""
    if sys.platform != "win32":
        return None
    try:
        out = subprocess.run(
            ["powershell", "-NoProfile", "-NonInteractive", "-ExecutionPolicy", "Bypass", "-Command", _SCRIPT],
            capture_output=True, text=True, timeout=timeout,
            creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
        ).stdout.strip()
        data = json.loads(out.splitlines()[-1])
    except (OSError, subprocess.SubprocessError, ValueError, IndexError):
        return None
    return RouteInfo(bool(data.get("game")), data.get("alias") or "", data.get("description") or "", bool(data.get("hardware")))
