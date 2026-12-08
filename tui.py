"""Curses TUI: search a channel or video title, pick one, download it.

Importing this module is safe on a headless machine; only ``run()`` touches the
terminal. Keep download logic in ``ytdlp_core``.
"""

from __future__ import annotations

import curses
import locale
from pathlib import Path

import settings as app_settings
import ytdlp_core as core

LIST_TOP = 2


def fit(text: str, width: int) -> str:
    text = str(text).replace("\t", " ").replace("\n", " ")
    if width <= 0:
        return ""
    if len(text) <= width:
        return text
    if width == 1:
        return text[:1]
    return text[: width - 1] + "~"


def progress_bar(fraction: float | None, width: int) -> str:
    width = max(1, int(width))
    if fraction is None:
        return "[" + " " * width + "]"
    fraction = max(0.0, min(1.0, float(fraction)))
    filled = int(round(fraction * width))
    return "[" + "#" * filled + "-" * (width - filled) + "]"


class App:
    def __init__(
        self,
        stdscr,
        *,
        start_url: str | None = None,
        output_dir: Path | str = core.DEFAULT_OUTPUT_DIR,
        limit: int | None = 200,
    ) -> None:
        self.stdscr = stdscr
        self.start_url = (start_url or "").strip()
        self.output_dir = Path(output_dir)
        self.limit = limit
        self.url = self.start_url
        self.mode = "channel"
        self.state = "url"
        self.error = ""
        self.videos: list[core.Video] = []
        self.selected = 0
        self.scroll = 0
        self.progress_data: dict = {}
        self.download_title = ""
        self.finished: list[Path] = []
        self.download_error = ""
        self.mouse_ok = False
        self.quit = False

    # -- terminal helpers -------------------------------------------------
    @property
    def size(self) -> tuple[int, int]:
        return self.stdscr.getmaxyx()

    def add(self, y: int, x: int, text, attr: int = 0) -> None:
        height, width = self.size
        if y < 0 or y >= height or x < 0 or x >= width:
            return
        room = width - x - 1
        if room <= 0:
            return
        try:
            self.stdscr.addnstr(y, x, str(text), room, attr)
        except curses.error:
            pass

    def visible_rows(self) -> int:
        height, _ = self.size
        return max(1, (height - 2) - LIST_TOP)

    def clamp_scroll(self) -> None:
        visible = self.visible_rows()
        if self.selected < self.scroll:
            self.scroll = self.selected
        elif self.selected >= self.scroll + visible:
            self.scroll = self.selected - visible + 1
        self.scroll = max(0, min(self.scroll, max(0, len(self.videos) - visible)))

    def cursor(self, visible: bool) -> None:
        try:
            curses.curs_set(1 if visible else 0)
        except curses.error:
            pass

    def begin_frame(self, with_cursor: bool = False) -> None:
        self.stdscr.erase()
        self.cursor(with_cursor)

    # -- drawing ----------------------------------------------------------
    def draw_input(self) -> None:
        height, width = self.size
        self.begin_frame(with_cursor=True)
        self.add(0, 1, "yt-dlp TUI", curses.A_BOLD)
        if self.mode == "video":
            hint = "Video basligi veya basliktaki kelimeleri gir."
            prefix = "Video: "
            mode_line = "Mod: Video aramasi   (Tab: kanal arama)"
        else:
            hint = "Kanal adi, video veya playlist URL'si gir."
            prefix = "Kanal: "
            mode_line = "Mod: Kanal/URL   (Tab: video aramasi)"
        self.add(1, 1, fit(hint, width - 2))
        self.add(2, 1, fit(mode_line, width - 2), curses.A_BOLD)
        room = max(1, width - len(prefix) - 1)
        shown = self.url[-room:] if len(self.url) > room else self.url
        self.add(3, 1, prefix + shown)
        try:
            self.stdscr.move(3, min(width - 1, 1 + len(prefix) + len(shown)))
        except curses.error:
            pass
        if self.error:
            self.add(height - 3, 1, fit(self.error, width - 2), curses.A_BOLD)
        self.add(
            height - 2,
            1,
            "Enter: listele   Tab: mod   Ctrl-U: temizle   Esc: cikis",
        )
        self.stdscr.refresh()

    def draw_loading(self) -> None:
        height, width = self.size
        self.begin_frame()
        self.add(0, 1, "yt-dlp TUI", curses.A_BOLD)
        self.add(2, 1, "Liste aliniyor...")
        self.add(3, 1, fit(self.url, width - 2))
        self.add(height - 2, 1, "Bu islem birkac saniye surebilir.")
        self.stdscr.refresh()

    def draw_results(self) -> None:
        height, width = self.size
        self.begin_frame()
        kind = "Video aramasi" if self.mode == "video" else "Kanal"
        header = f"{len(self.videos)} video  |  {kind}: {self.url}"
        self.add(0, 1, fit(header, width - 2), curses.A_BOLD)
        self.clamp_scroll()
        visible = self.visible_rows()
        end = min(len(self.videos), self.scroll + visible)
        for offset, index in enumerate(range(self.scroll, end)):
            video = self.videos[index]
            duration = core.format_duration(video.duration)
            suffix = f"  {duration}" if duration else ""
            title = fit(video.title, max(1, width - 4 - len(suffix)))
            marker = ">" if index == self.selected else " "
            line = fit(f"{marker} {title}{suffix}", width - 1)
            line = line.ljust(max(0, width - 1))
            attr = curses.A_REVERSE if index == self.selected else 0
            self.add(LIST_TOP + offset, 0, line, attr)
        self.add(
            height - 2,
            1,
            fit("Enter/tikla: indir   b: geri   j/k, oklar: gez   q: cikis", width - 2),
        )
        self.stdscr.refresh()

    def draw_download(self) -> None:
        height, width = self.size
        self.begin_frame()
        self.add(0, 1, "Indiriliyor", curses.A_BOLD)
        self.add(2, 1, fit(self.download_title, width - 2))
        fraction = core.progress_fraction(self.progress_data)
        bar_width = max(10, min(50, width - 12))
        percent = "..." if fraction is None else f"{fraction * 100:5.1f}%"
        self.add(4, 1, f"{progress_bar(fraction, bar_width)} {percent}")
        self.add(5, 1, fit(core.progress_text(self.progress_data), width - 2))
        self.add(7, 1, fit(f"Klasor: {self.output_dir}", width - 2))
        if self.progress_data.get("status") == "finished":
            self.add(9, 1, "Birlestiriliyor / tamamlaniyor...")
        self.add(height - 2, 1, "Indirme bitene kadar bekleyin (Ctrl-C iptal)")
        self.stdscr.refresh()

    def draw_done(self) -> None:
        height, width = self.size
        self.begin_frame()
        ok = not self.download_error
        self.add(0, 1, "Tamamlandi" if ok else "Indirme hatasi", curses.A_BOLD)
        self.add(2, 1, fit(self.download_title, width - 2))
        if ok:
            if self.finished:
                self.add(4, 1, "Dosyalar:", curses.A_BOLD)
                for offset, path in enumerate(self.finished[: max(1, height - 8)]):
                    self.add(5 + offset, 1, fit(str(path), width - 2))
            else:
                self.add(4, 1, fit(f"Klasor: {self.output_dir}", width - 2))
        else:
            self.add(4, 1, fit(self.download_error, width - 2), curses.A_BOLD)
        self.add(height - 2, 1, "Bir tusa bas: listeye don")
        self.stdscr.refresh()

    # -- actions ----------------------------------------------------------
    def init_screen(self) -> None:
        self.stdscr.keypad(True)
        curses.noecho()
        curses.cbreak()
        try:
            mask = getattr(curses, "ALL_MOUSE_EVENTS", 0)
            mask |= getattr(curses, "REPORT_MOUSE_POSITION", 0)
            curses.mousemask(mask)
            curses.mouseinterval(120)
            self.mouse_ok = True
        except (curses.error, AttributeError):
            self.mouse_ok = False
        self.stdscr.timeout(-1)

    def toggle_mode(self) -> None:
        self.mode = "video" if self.mode == "channel" else "channel"
        self.error = ""

    def submit_url(self) -> None:
        url = self.url.strip()
        if not url:
            self.error = "Once bir arama veya URL gir."
            return
        self.url = url
        self.load(url)

    def load(self, url: str) -> None:
        self.error = ""
        self.state = "loading"
        self.draw_loading()
        limit = self.limit if self.limit and self.limit > 0 else None
        try:
            if self.mode == "video":
                videos = core.search_videos(url, limit=limit)
            else:
                videos = core.fetch_videos(url, limit=limit)
        except Exception as exc:  # keep the UI alive on network/extractor errors
            self.error = f"Hata: {exc}"
            self.state = "url"
            return
        if not videos:
            self.error = "Video bulunamadi (aramayi/URL'yi kontrol et)."
            self.state = "url"
            return
        self.videos = videos
        self.selected = 0
        self.scroll = 0
        self.state = "results"

    def move_selection(self, delta: int) -> None:
        if not self.videos:
            return
        self.selected = max(0, min(len(self.videos) - 1, self.selected + delta))
        self.clamp_scroll()

    def download_selected(self) -> None:
        if not self.videos:
            return
        video = self.videos[self.selected]
        self.download_title = video.title
        self.finished = []
        self.download_error = ""
        self.progress_data = {}
        self.state = "downloading"
        self.draw_download()
        try:
            self.finished = core.download(
                video.url,
                output_dir=self.output_dir,
                progress=self.on_progress,
            )
        except KeyboardInterrupt:
            self.download_error = "Indirme iptal edildi."
        except Exception as exc:
            self.download_error = str(exc) or exc.__class__.__name__
        self.state = "done"

    def on_progress(self, data) -> None:
        self.progress_data = dict(data)
        if self.state == "downloading":
            self.draw_download()

    def handle_mouse(self) -> None:
        if not self.mouse_ok:
            return
        try:
            _, _x, y, _, bstate = curses.getmouse()
        except curses.error:
            return
        click = getattr(curses, "BUTTON1_CLICKED", 0) | getattr(
            curses, "BUTTON1_PRESSED", 0
        )
        if not bstate & click:
            return
        offset = y - LIST_TOP
        if offset < 0 or offset >= self.visible_rows():
            return
        index = self.scroll + offset
        if 0 <= index < len(self.videos):
            self.selected = index
            self.download_selected()

    # -- input ------------------------------------------------------------
    def handle_url_key(self) -> None:
        try:
            key = self.stdscr.get_wch()
        except curses.error:
            return
        if isinstance(key, str):
            if key in ("\n", "\r"):
                self.submit_url()
            elif key in ("\x7f", "\b"):
                self.url = self.url[:-1]
            elif key == "\t":
                self.toggle_mode()
            elif key == "\x15":
                self.url = ""
            elif key == "\x1b":
                self.quit = True
            elif key.isprintable():
                self.url += key
            return
        if key in (curses.KEY_ENTER, 10, 13):
            self.submit_url()
        elif key in (curses.KEY_BACKSPACE, curses.KEY_DC):
            self.url = self.url[:-1]
        elif key == 9 or key == getattr(curses, "KEY_TAB", -1):
            self.toggle_mode()
        elif key == 27:
            self.quit = True

    def handle_results_key(self) -> None:
        try:
            key = self.stdscr.get_wch()
        except curses.error:
            return
        if isinstance(key, str):
            if key in ("\n", "\r"):
                self.download_selected()
            elif key == "j":
                self.move_selection(1)
            elif key == "k":
                self.move_selection(-1)
            elif key == "b":
                self.state = "url"
                self.error = ""
            elif key in ("q", "\x1b"):
                self.quit = True
            return
        if key == curses.KEY_UP:
            self.move_selection(-1)
        elif key == curses.KEY_DOWN:
            self.move_selection(1)
        elif key == curses.KEY_PPAGE:
            self.move_selection(-self.visible_rows())
        elif key == curses.KEY_NPAGE:
            self.move_selection(self.visible_rows())
        elif key == curses.KEY_HOME:
            self.selected = 0
        elif key == curses.KEY_END:
            self.selected = max(0, len(self.videos) - 1)
        elif key == curses.KEY_ENTER:
            self.download_selected()
        elif key == curses.KEY_BACKSPACE:
            self.state = "url"
        elif key == 27:
            self.quit = True
        elif key == getattr(curses, "KEY_MOUSE", -1):
            self.handle_mouse()

    def handle_done_key(self) -> None:
        try:
            key = self.stdscr.get_wch()
        except curses.error:
            return
        if isinstance(key, str) and key in ("q", "\x1b"):
            self.quit = True
            return
        self.state = "results"

    # -- main loop --------------------------------------------------------
    def loop(self) -> None:
        self.init_screen()
        if self.start_url:
            self.load(self.start_url)
        while not self.quit:
            if self.state == "url":
                self.draw_input()
                self.handle_url_key()
            elif self.state == "results":
                self.draw_results()
                self.handle_results_key()
            elif self.state == "done":
                self.draw_done()
                self.handle_done_key()
            else:
                self.state = "url"


def run(
    url: str | None = None,
    *,
    limit: int | None = 200,
) -> None:
    try:
        locale.setlocale(locale.LC_ALL, "")
    except locale.Error:
        pass

    output_dir = app_settings.load().download_path()

    def inner(stdscr) -> None:
        App(
            stdscr,
            start_url=url,
            output_dir=output_dir,
            limit=limit,
        ).loop()

    curses.wrapper(inner)
