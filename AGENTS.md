# AGENTS.md

`yt-dlp-gui` — yt-dlp frontend for Termux: a curses TUI and a Tkinter GUI.
Search a channel by name, search videos by title/words, or paste a URL; pick a
video and download it. The core must stay UI-agnostic.

## Project rules (from `../INFORMATION.md`)
- Every project folder must contain an `AGENTS.md` (this file).
- Every project must have a main entrypoint: `main.py`..
- Update this file whenever the project changes.

Do not follow `/projem/AGENTS.md`: it documents the unrelated `labirent` maze
game, not this project.

## Layout
- `ytdlp_core.py` — headless logic: URL normalization, channel-name resolution,
  video-title search (`ytsearchN:`), entry parsing, yt-dlp calls, progress
  formatting. Must not import `curses`/`tkinter`.
- `tui.py` — curses frontend. Importing it is headless-safe; only `run()`
  enters the terminal.
- `gui.py` — Tkinter frontend. Importing it must not open a window; only
  `run()` creates `Tk`. Tk widgets are touched only on the main thread.
- `gui_jobs.py` — headless worker jobs for the GUI; they talk through a
  `queue.Queue` and must never import `tkinter` or touch widgets.
- `settings.py` — headless JSON settings (`download_dir`, `player`) and player
  command/launch helpers. Stored at `~/.config/yt-dlp-gui/settings.json`;
  override the path with `YTDLP_GUI_SETTINGS`. Must not import `tkinter`.
- `main.py` — argparse entrypoint. `-dis`/`--display` sets `DISPLAY` first.
  Auto-selects GUI when `DISPLAY` is set, otherwise TUI; `--gui` / `--tui`
  override. Auto mode falls back to TUI if the GUI cannot start and a TTY is
  available.
- `tests/` — `unittest`; inject fake `ydl_factory` / fetch / download functions
  so tests never hit the network or open a window.

## Environment (verified)
- Termux aarch64, Python 3.14.6. Install system packages with `pkg install`,
  never `apt`.
- `yt-dlp` 2026.08.19 is importable (`import yt_dlp`) and on PATH; ffmpeg 8.1.2
  installed via `pkg` (`python-yt-dlp`, `ffmpeg`).
- `curses` works in a real TTY. The TUI rejects redirected stdin/stdout; use
  `script -qec` for TUI smoke tests.
- Tkinter 8.6 + ttk are installed. The GUI needs an X server:
  `termux-x11 :0 -ac &`, `export DISPLAY=:0`, then open the Termux:X11 app
  (optionally `openbox &`). `DISPLAY` is normally unset, so bare
  `python main.py` opens the TUI.
- There is no Xvfb, so GUI widget code cannot be automatically exercised
  headless. Tests cover `gui_jobs` and headless `import gui`; window behaviour
  needs a real `DISPLAY`.
- `mpv` 0.41 and `vlc` 3.0 are on PATH; `termux-open` is available. The GUI's
  **Ayarlar** offers these players and also accepts a custom command such as
  `mpv --fs`.
- `pytest` is NOT installed. Do not use pygame: `pygame.font`/`freetype` are
  broken on this build.
- `ripgrep` is not installed; use `grep` or `pkg install ripgrep`.

## Conventions
- Keep extraction/download logic in `ytdlp_core.py`; the TUI/GUI only draw and
  route input.
- Plain text input is a channel search: core takes the first YouTube channel
  result and extracts its `/videos` tab (`@handle` also works). Channel root
  URLs are rewritten to `/videos`; playlist/video URLs pass through unchanged.
- Video search is separate: `core.search_videos()` builds
  `ytsearchN:<query>` (50 results when no limit) and lists matching videos.
  The GUI has a second **Video ara** field; the TUI toggles channel/video mode
  with Tab.
- Downloads default to `./yt-downloads`; change it in GUI **Ayarlar**
  (persisted, and the TUI reads the same setting). Output template is
  `%(title).120B [%(id)s].%(ext)s`; the list caps at 200 entries (`-l 0` = all;
  unlimited video search still uses 50).
- GUI: each video row has its own **Indir** button. Only one search/download
  runs at a time; the relevant buttons are disabled while busy. Network work
  runs in daemon threads and reports through `gui_jobs` events; never update Tk
  widgets from a worker thread.
- GUI **Iptal et** sits under the progress bar and sets a `threading.Event`.
  `core.download` polls it from the yt-dlp progress hook, raises
  `core.DownloadCancelled`, and `gui_jobs` reports `download_cancelled`.
  Partial `.part` files may remain and yt-dlp can resume them.
- After a GUI download, if a player is configured (default `mpv`), ask
  "Indirme bitti. <player> ile oynatilsin mi?" and launch it detached. A player
  of `yok`/blank disables the prompt. The folder is created when saved.
- TUI: on the input screen `q` is a normal character (URLs contain it); only
  Esc quits. Tab switches channel/video search mode. In the results/done
  screens `q` quits. Ctrl-C aborts a download; there is no settings menu but
  downloads honour the GUI's saved folder.
- UI strings are Turkish ASCII (no diacritics) for terminal compatibility.
- `format: bv*+ba/b` needs ffmpeg for merging; it is installed.

## Commands
```sh
python main.py                         # auto: GUI if DISPLAY, else TUI
python main.py --tui "Rick Astley"
python main.py --gui "Rick Astley"
python main.py -dis :1 --gui "Rick Astley"   # sets DISPLAY=:1
python -m unittest discover -s tests -v
python -c "import gui"                 # headless import check
termux-x11 :0 -ac & export DISPLAY=:0  # then: python main.py --gui
printf '\033' | TERM=xterm-256color script -qec "python main.py --tui" /dev/null
```
The last command is a TUI smoke test (sends Esc to quit); it needs a real
pseudo-TTY and must not be used to test download behavior. Use `--tui` there so
a set `DISPLAY` does not select the GUI.
