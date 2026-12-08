"""Persistent app settings and media-player helpers (headless).

The GUI stores its download directory and preferred player here; importing
this module must not touch Tk or the network.
"""

from __future__ import annotations

import json
import os
import shlex
import subprocess
from dataclasses import dataclass
from pathlib import Path

import ytdlp_core as core

DEFAULT_PLAYER = "vlc"
DISABLED_PLAYERS = {"", "yok", "none", "hayir", "kapali"}


def settings_path() -> Path:
    override = os.environ.get("YTDLP_GUI_SETTINGS")
    if override:
        return Path(override).expanduser()
    return Path.home() / ".config" / "yt-dlp-gui" / "settings.json"


@dataclass(frozen=True)
class Settings:
    download_dir: str = str(core.DEFAULT_OUTPUT_DIR)
    player: str = DEFAULT_PLAYER

    def download_path(self) -> Path:
        return Path(self.download_dir).expanduser()

    def player_enabled(self) -> bool:
        return player_enabled(self.player)

    def player_name(self) -> str:
        return player_name(self.player)


def _clean_download_dir(value: object) -> str:
    if isinstance(value, str) and value.strip():
        return value.strip()
    return str(core.DEFAULT_OUTPUT_DIR)


def _clean_player(value: object) -> str:
    if isinstance(value, str) and value.strip():
        return value.strip()
    return DEFAULT_PLAYER


def load(path: Path | str | None = None) -> Settings:
    target = Path(path).expanduser() if path is not None else settings_path()
    try:
        raw = json.loads(target.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return Settings()
    if not isinstance(raw, dict):
        return Settings()
    return Settings(
        download_dir=_clean_download_dir(raw.get("download_dir")),
        player=_clean_player(raw.get("player")),
    )


def save(settings: Settings, path: Path | str | None = None) -> Path:
    target = Path(path).expanduser() if path is not None else settings_path()
    target.parent.mkdir(parents=True, exist_ok=True)
    payload = {
        "download_dir": settings.download_dir,
        "player": settings.player,
    }
    target.write_text(
        json.dumps(payload, ensure_ascii=False, indent=2) + "\n",
        encoding="utf-8",
    )
    return target


def _split_player(player: str) -> list[str]:
    try:
        return shlex.split(player or "")
    except ValueError:
        return []


def player_name(player: str) -> str:
    command = _split_player(player)
    return command[0] if command else ""


def player_enabled(player: str) -> bool:
    return player_name(player).lower() not in DISABLED_PLAYERS


def player_command(player: str, media_path: Path | str) -> list[str]:
    command = _split_player(player)
    if not command:
        return []
    return [*command, str(media_path)]


def launch_player(
    player: str, media_path: Path | str
) -> subprocess.Popen | None:
    if not player_enabled(player):
        return None
    command = player_command(player, media_path)
    if not command:
        return None
    env = os.environ.copy()
    # VLC'yi klasörde aç (dosyayı direkt oynatma)
    if command[0].endswith("vlc") or command[0] == "vlc":
        folder = str(Path(media_path).parent)
        command = [command[0], folder]
    return subprocess.Popen(
        command,
        stdin=subprocess.DEVNULL,
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
        env=env,
    )
