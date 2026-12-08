# yt-dlp-gui

yt-dlp frontend for Termux/Android — a curses TUI and a Tkinter GUI.  
Search a channel by name, search videos by title/words, or paste a URL; pick a video and download it.

## Features
- **Channel search** — type a channel name, `@handle`, or paste a channel/playlist/video URL.
- **Video search** — second field “Video ara” (GUI) or <kbd>Tab</kbd> toggle (TUI) to search by title/keywords (`ytsearchN:`).
- **Per-row download buttons** — each video in the list has its own **İndir**.
- **Progress bar** with speed/ETA, cancel button (**İptal et**) under the bar.
- **Settings dialog** — choose download folder and player (`vlc` default, `mpv`, `termux-open`, or `yok` to disable). Persisted to `~/.config/yt-dlp-gui/settings.json`.
- **Post-download playback prompt** — “İndirme bitti. VLC ile oynatılsın mi?” → opens VLC in the download folder; a 5 s toast says “Buradan indirdiginiz dosyayi bulun”.
- **Fixed output template** — `%(title).120B [%(id)s].%(ext)s` into `./yt-downloads` (changeable via Settings).
- **Single concurrent job** — one search/download at a time; busy state disables relevant buttons.
- **Headless core** — all extraction/download logic in `ytdlp_core.py` (no curses/tkinter imports).

## Requirements (Termux)
```bash
pkg install python python-yt-dlp ffmpeg tkinter termux-api
# X11 for GUI:
pkg install termux-x11
# Players (at least one):
pkg install vlc      # recommended, works out of the box
# pkg install mpv     # this build lacks X11/Wayland VO; use with --vo=gpu if you have Wayland
```
`termux-open` is already available (opens Android default video player via intent).

## Usage
```bash
# Auto: GUI if $DISPLAY set, else TUI
python main.py

# Force TUI
python main.py --tui "Rick Astley"

# Force GUI (needs DISPLAY)
python main.py --gui "Rick Astley"

# Set custom DISPLAY before launching GUI
python main.py -dis :1 --gui "Rick Astley"

# Limit results (0 = unlimited for channel, 50 for video search)
python main.py -l 50 "channel name"
```

### TUI controls
| Key | Action |
|-----|--------|
| <kbd>Tab</kbd> | Switch channel ↔ video search mode |
| <kbd>Enter</kbd> | Start search / download selected |
| <kbd>↑/↓</kbd> / <kbd>j/k</kbd> | Navigate results |
| <kbd>b</kbd> | Back to input |
| <kbd>Esc</kbd> | Quit (input screen) / quit (results/done) |
| <kbd>Ctrl-C</kbd> | Cancel download |

### GUI controls
- **Kanal adı/URL** — channel search field + **Ara**
- **Video ara** — video title/keywords field + **Ara**
- **İndir** (per row) — start download
- **İptal et** — cancel in-progress download
- **Ayarlar** — download folder + player
- After download → “İndirme bitti. VLC ile oynatılsın mi?” → **Evet** → VLC opens folder + toast

## Configuration
Settings file: `~/.config/yt-dlp-gui/settings.json` (override with `YTDLP_GUI_SETTINGS` env).

```json
{
  "download_dir": "yt-downloads",
  "player": "vlc"
}
```
- `download_dir` — relative or absolute (`~` expands). Created on save.
- `player` — `vlc`, `mpv`, `termux-open`, `yok` (empty = disabled). Custom command allowed (e.g. `mpv --fs`).

## Project Structure
```
yt-dlp-gui/
├── main.py          # argparse entrypoint, auto GUI/TUI, -dis/--display
├── ytdlp_core.py    # headless core: search, fetch, download, progress fmt
├── tui.py           # curses TUI
├── gui.py           # Tkinter GUI
├── gui_jobs.py      # threaded worker jobs (queue + events)
├── settings.py      # JSON settings + player launch helpers
└── tests/           # unittest (no network, no UI windows)
```

## Testing
```bash
python -m unittest discover -s tests -v
```
All tests run headless (fake ydl_factory, no network, no Tk/curses windows).

## License
MIT — do whatever you want.