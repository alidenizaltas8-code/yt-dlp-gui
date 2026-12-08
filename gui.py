"""Tkinter GUI: search a channel or video title, then click Indir.

Importing this module must not open a window; only ``run()`` does. Network work
happens in ``gui_jobs`` worker threads; Tk widgets are only touched here, on the
main thread, via the event queue.
"""

from __future__ import annotations

import queue
import threading
import tkinter as tk
from pathlib import Path
from tkinter import filedialog, font as tkfont, messagebox, ttk

import gui_jobs
import settings as app_settings
import ytdlp_core as core

POLL_MS = 100
STATUS_FG = "#1f1f1f"
ERROR_FG = "#a40000"
SUCCESS_FG = "#0a7a2f"


class GuiApp:
    def __init__(
        self,
        root: tk.Tk,
        *,
        source: str | None = None,
        limit: int | None = 200,
    ) -> None:
        self.root = root
        self.limit = limit if limit and limit > 0 else None
        self.events: queue.Queue = queue.Queue()
        self.videos: list[core.Video] = []
        self.download_buttons: list[ttk.Button] = []
        self.title_labels: list[ttk.Label] = []
        self.settings = app_settings.load()
        self.cancel_event: threading.Event | None = None
        self._settings_window: tk.Toplevel | None = None
        self.busy = False
        self.closed = False

        self._build(source or "")
        self.root.protocol("WM_DELETE_WINDOW", self.close)
        self._poll()
        if source:
            self.root.after(0, self.start_search)

    # -- layout -----------------------------------------------------------
    def _build(self, source: str) -> None:
        self.root.title("yt-dlp GUI")
        self.root.geometry("820x600")
        self.root.minsize(520, 380)
        self.root.columnconfigure(0, weight=1)
        self.root.rowconfigure(1, weight=1)

        try:
            style = ttk.Style(self.root)
            style.theme_use("clam")
        except tk.TclError:
            pass
        try:
            tkfont.nametofont("TkDefaultFont").configure(size=11)
            tkfont.nametofont("TkHeadingFont").configure(
                size=11, weight="bold"
            )
        except tk.TclError:
            pass

        top = ttk.Frame(self.root, padding=(10, 10, 10, 4))
        top.grid(row=0, column=0, sticky="ew")
        top.columnconfigure(1, weight=1)
        ttk.Label(top, text="Kanal adi/URL:").grid(
            row=0, column=0, padx=(0, 6)
        )
        self.source_var = tk.StringVar(value=source)
        self.entry = ttk.Entry(top, textvariable=self.source_var)
        self.entry.grid(row=0, column=1, sticky="ew")
        self.entry.bind("<Return>", lambda _event: self.start_search())
        self.search_button = ttk.Button(
            top, text="Ara", command=self.start_search
        )
        self.search_button.grid(row=0, column=2, padx=(6, 0))
        ttk.Label(top, text="Video ara:").grid(
            row=1, column=0, padx=(0, 6), pady=(6, 0)
        )
        self.video_var = tk.StringVar()
        self.video_entry = ttk.Entry(top, textvariable=self.video_var)
        self.video_entry.grid(row=1, column=1, sticky="ew", pady=(6, 0))
        self.video_entry.bind(
            "<Return>", lambda _event: self.start_video_search()
        )
        self.video_button = ttk.Button(
            top, text="Ara", command=self.start_video_search
        )
        self.video_button.grid(row=1, column=2, padx=(6, 0), pady=(6, 0))
        self.search_buttons = [self.search_button, self.video_button]

        list_frame = ttk.Frame(self.root, padding=(10, 0, 10, 0))
        list_frame.grid(row=1, column=0, sticky="nsew")
        list_frame.columnconfigure(0, weight=1)
        list_frame.rowconfigure(0, weight=1)
        self.canvas = tk.Canvas(
            list_frame, highlightthickness=0, borderwidth=0
        )
        self.canvas.grid(row=0, column=0, sticky="nsew")
        scrollbar = ttk.Scrollbar(
            list_frame, orient="vertical", command=self.canvas.yview
        )
        scrollbar.grid(row=0, column=1, sticky="ns")
        self.canvas.configure(yscrollcommand=scrollbar.set)
        self.inner = ttk.Frame(self.canvas)
        self.inner.columnconfigure(0, weight=1)
        self.inner_id = self.canvas.create_window(
            (0, 0), window=self.inner, anchor="nw"
        )
        self.inner.bind("<Configure>", self._on_inner_configure)
        self.canvas.bind("<Configure>", self._on_canvas_configure)
        self.root.bind_all("<Button-4>", self._on_mousewheel)
        self.root.bind_all("<Button-5>", self._on_mousewheel)
        self.root.bind_all("<MouseWheel>", self._on_mousewheel)
        self.root.bind("<Configure>", self._on_root_configure)

        bottom = ttk.Frame(self.root, padding=(10, 6, 10, 10))
        bottom.grid(row=2, column=0, sticky="ew")
        bottom.columnconfigure(0, weight=1)
        self.progress = ttk.Progressbar(
            bottom, orient="horizontal", mode="determinate", maximum=100.0
        )
        self.progress.grid(row=0, column=0, sticky="ew")
        self.percent_label = ttk.Label(bottom, text="", width=8, anchor="e")
        self.percent_label.grid(row=0, column=1, padx=(6, 0))
        self.cancel_button = ttk.Button(
            bottom, text="Iptal et", command=self.cancel_download
        )
        self.cancel_button.grid(row=1, column=0, sticky="w", pady=(4, 0))
        self.cancel_button.configure(state="disabled")
        self.status = tk.Label(
            bottom,
            text="Hazir. Kanal adi veya URL gir.",
            anchor="w",
            justify="left",
            fg=STATUS_FG,
            wraplength=760,
        )
        self.status.grid(row=2, column=0, columnspan=2, sticky="ew", pady=(6, 0))
        self.folder_label = tk.Label(
            bottom,
            text=f"Kayit: {self.settings.download_dir}",
            anchor="w",
            fg="#555555",
        )
        self.folder_label.grid(row=3, column=0, sticky="w", pady=(2, 0))
        self.settings_button = ttk.Button(
            bottom, text="Ayarlar", command=self.open_settings
        )
        self.settings_button.grid(
            row=3, column=1, sticky="e", padx=(6, 0), pady=(2, 0)
        )

    def _on_inner_configure(self, _event) -> None:
        self.canvas.configure(scrollregion=self.canvas.bbox("all"))

    def _title_wrap(self) -> int:
        width = self.canvas.winfo_width()
        if width <= 1:
            width = 820
        return max(160, width - 160)

    def _on_canvas_configure(self, event) -> None:
        self.canvas.itemconfigure(self.inner_id, width=event.width)
        wrap = self._title_wrap()
        for label in self.title_labels:
            label.configure(wraplength=wrap)

    def _on_root_configure(self, event) -> None:
        if event.widget is self.root:
            self.status.configure(wraplength=max(240, event.width - 40))

    def _on_mousewheel(self, event) -> None:
        if getattr(event, "num", None) == 4:
            delta = -1
        elif getattr(event, "num", None) == 5:
            delta = 1
        else:
            delta = -1 if getattr(event, "delta", 0) > 0 else 1
        self.canvas.yview_scroll(delta, "units")

    # -- helpers ----------------------------------------------------------
    def _set_status(self, text: str, color: str = STATUS_FG) -> None:
        self.status.configure(text=text, fg=color)

    def _update_folder_label(self) -> None:
        self.folder_label.configure(text=f"Kayit: {self.settings.download_dir}")

    def _finish_download(self) -> None:
        self.cancel_event = None
        self.cancel_button.configure(state="disabled")

    def cancel_download(self) -> None:
        if self.cancel_event is None:
            return
        self.cancel_event.set()
        self.cancel_button.configure(state="disabled")
        self._set_status("Iptal ediliyor...")

    # -- settings ---------------------------------------------------------
    def open_settings(self) -> None:
        if self._settings_window is not None:
            try:
                self._settings_window.lift()
            except tk.TclError:
                self._settings_window = None
            else:
                return

        window = tk.Toplevel(self.root)
        self._settings_window = window
        window.title("Ayarlar")
        window.transient(self.root)
        window.resizable(False, False)

        frame = ttk.Frame(window, padding=12)
        frame.grid(row=0, column=0, sticky="nsew")
        frame.columnconfigure(1, weight=1)

        dir_var = tk.StringVar(value=self.settings.download_dir)
        player_var = tk.StringVar(value=self.settings.player)

        ttk.Label(frame, text="Indirme dizini:").grid(
            row=0, column=0, sticky="w"
        )
        dir_entry = ttk.Entry(frame, textvariable=dir_var, width=44)
        dir_entry.grid(row=0, column=1, sticky="ew", padx=(8, 6))
        ttk.Button(
            frame,
            text="Gozat...",
            command=lambda: self._browse_dir(dir_var, window),
        ).grid(row=0, column=2)

        ttk.Label(frame, text="Oynatici:").grid(
            row=1, column=0, sticky="w", pady=(10, 0)
        )
        ttk.Combobox(
            frame,
            textvariable=player_var,
            values=("vlc", "mpv", "termux-open", "yok"),
            state="normal",
        ).grid(
            row=1,
            column=1,
            columnspan=2,
            sticky="ew",
            padx=(8, 0),
            pady=(10, 0),
        )
        ttk.Label(
            frame,
            text="Bos veya 'yok' yazarsaniz oynatma sorulmaz.",
            foreground="#555555",
            wraplength=430,
        ).grid(row=2, column=0, columnspan=3, sticky="w", pady=(6, 0))
        ttk.Label(
            frame,
            text=f"Ayarlar: {app_settings.settings_path()}",
            foreground="#777777",
            wraplength=430,
        ).grid(row=3, column=0, columnspan=3, sticky="w", pady=(4, 0))

        buttons = ttk.Frame(frame)
        buttons.grid(row=4, column=0, columnspan=3, sticky="ew", pady=(12, 0))
        buttons.columnconfigure(0, weight=1)
        ttk.Button(
            buttons,
            text="Varsayilan",
            command=lambda: self._reset_settings_fields(dir_var, player_var),
        ).grid(row=0, column=0, sticky="w")
        ttk.Button(
            buttons,
            text="Iptal",
            command=lambda: self._close_settings(window),
        ).grid(row=0, column=1, padx=(6, 0))
        ttk.Button(
            buttons,
            text="Kaydet",
            command=lambda: self._save_settings(window, dir_var, player_var),
        ).grid(row=0, column=2, padx=(6, 0))

        window.protocol("WM_DELETE_WINDOW", lambda: self._close_settings(window))
        dir_entry.focus_set()
        try:
            window.grab_set()
        except tk.TclError:
            pass

    def _browse_dir(self, dir_var: tk.StringVar, parent: tk.Toplevel) -> None:
        current = Path(dir_var.get().strip()).expanduser()
        initial = current if current.is_dir() else Path.home()
        try:
            chosen = filedialog.askdirectory(
                parent=parent,
                initialdir=str(initial),
                title="Indirme dizini sec",
            )
        except tk.TclError:
            return
        if chosen:
            dir_var.set(chosen)

    def _reset_settings_fields(
        self, dir_var: tk.StringVar, player_var: tk.StringVar
    ) -> None:
        dir_var.set(str(core.DEFAULT_OUTPUT_DIR))
        player_var.set(app_settings.DEFAULT_PLAYER)

    def _close_settings(self, window: tk.Toplevel) -> None:
        self._settings_window = None
        try:
            window.destroy()
        except tk.TclError:
            pass

    def _save_settings(
        self,
        window: tk.Toplevel,
        dir_var: tk.StringVar,
        player_var: tk.StringVar,
    ) -> None:
        download_dir = dir_var.get().strip() or str(core.DEFAULT_OUTPUT_DIR)
        player = player_var.get().strip() or "yok"
        try:
            Path(download_dir).expanduser().mkdir(parents=True, exist_ok=True)
        except OSError as exc:
            messagebox.showerror(
                "Ayarlar",
                f"Dizin olusturulamadi: {exc}",
                parent=window,
            )
            return

        new_settings = app_settings.Settings(
            download_dir=download_dir, player=player
        )
        try:
            app_settings.save(new_settings)
        except OSError as exc:
            messagebox.showerror(
                "Ayarlar",
                f"Ayarlar kaydedilemedi: {exc}",
                parent=window,
            )
            return

        self.settings = new_settings
        self._update_folder_label()
        self._close_settings(window)

    def _reset_progress(self) -> None:
        self.progress.configure(value=0)
        self.percent_label.configure(text="")

    def _set_busy(self, busy: bool) -> None:
        self.busy = busy
        state = "disabled" if busy else "normal"
        for button in self.search_buttons:
            button.configure(state=state)
        for button in self.download_buttons:
            button.configure(state=state)

    def _clear_rows(self) -> None:
        for child in self.inner.winfo_children():
            child.destroy()
        self.download_buttons = []
        self.title_labels = []
        self.canvas.yview_moveto(0)
        self.canvas.configure(scrollregion=(0, 0, 0, 0))

    def _show_videos(self, videos: list[core.Video]) -> None:
        self._clear_rows()
        wrap = self._title_wrap()
        for index, video in enumerate(videos):
            row = ttk.Frame(self.inner, padding=(4, 4))
            row.grid(row=index, column=0, sticky="ew")
            row.columnconfigure(0, weight=1)
            title = ttk.Label(
                row,
                text=f"{index + 1}. {video.title}",
                anchor="w",
                wraplength=wrap,
            )
            title.grid(row=0, column=0, sticky="ew")
            self.title_labels.append(title)
            duration = core.format_duration(video.duration)
            if duration:
                ttk.Label(row, text=duration, width=8, anchor="e").grid(
                    row=0, column=1, padx=(8, 8)
                )
            button = ttk.Button(
                row,
                text="Indir",
                width=8,
                command=lambda selected=video: self.start_download(selected),
            )
            button.grid(row=0, column=2, sticky="e")
            self.download_buttons.append(button)
        self.root.update_idletasks()
        self.canvas.configure(scrollregion=self.canvas.bbox("all"))
        self._set_status(f"{len(videos)} video listelendi.")

    # -- actions ----------------------------------------------------------
    def _start_search(
        self,
        source: str,
        *,
        fetch=None,
        empty_message: str,
    ) -> None:
        if self.busy:
            return
        source = source.strip()
        if not source:
            self._set_status(empty_message, ERROR_FG)
            return
        self._clear_rows()
        self._reset_progress()
        self._set_status("Araniyor...")
        self._set_busy(True)
        kwargs = {"fetch": fetch} if fetch is not None else {}
        threading.Thread(
            target=gui_jobs.fetch_job,
            args=(source, self.limit, self.events),
            kwargs=kwargs,
            daemon=True,
        ).start()

    def start_search(self) -> None:
        source = self.source_var.get().strip()
        self.source_var.set(source)
        self._start_search(
            source,
            empty_message="Once kanal adi veya URL gir.",
        )

    def start_video_search(self) -> None:
        query = self.video_var.get().strip()
        self.video_var.set(query)
        self._start_search(
            query,
            fetch=core.search_videos,
            empty_message="Once video basligi veya kelime gir.",
        )

    def start_download(self, video: core.Video) -> None:
        if self.busy:
            return
        self._reset_progress()
        self._set_status(f"Indiriliyor: {video.title}")
        self._set_busy(True)
        self.cancel_event = threading.Event()
        self.cancel_button.configure(state="normal")
        threading.Thread(
            target=gui_jobs.download_job,
            args=(video, self.events),
            kwargs={
                "output_dir": self.settings.download_path(),
                "cancel_event": self.cancel_event,
            },
            daemon=True,
        ).start()

    # -- event pump -------------------------------------------------------
    def _poll(self) -> None:
        if self.closed:
            return
        try:
            while True:
                kind, payload = self.events.get_nowait()
                try:
                    self._handle_event(kind, payload)
                except Exception as exc:
                    self._set_busy(False)
                    self._set_status(f"Beklenmeyen hata: {exc}", ERROR_FG)
        except queue.Empty:
            pass
        finally:
            if not self.closed:
                try:
                    self.root.after(POLL_MS, self._poll)
                except tk.TclError:
                    self.close()

    def _handle_event(self, kind: str, payload) -> None:
        if kind == "videos":
            self._set_busy(False)
            if payload:
                self._show_videos(payload)
            else:
                self._set_status("Video bulunamadi.", ERROR_FG)
        elif kind == "fetch_error":
            self._set_busy(False)
            self._set_status(f"Arama hatasi: {payload}", ERROR_FG)
        elif kind == "progress":
            data = payload if isinstance(payload, dict) else {}
            fraction = core.progress_fraction(data)
            if fraction is None:
                self.percent_label.configure(text="...")
            else:
                self.progress.configure(value=fraction * 100.0)
                self.percent_label.configure(text=f"{fraction * 100:5.1f}%")
            if data.get("status") == "finished":
                self._set_status("Birlestiriliyor / tamamlaniyor...")
            else:
                self._set_status(core.progress_text(data) or "Indiriliyor...")
        elif kind == "download_done":
            self._set_busy(False)
            self._finish_download()
            self.progress.configure(value=100.0)
            self.percent_label.configure(text=" 100.0%")
            paths = payload or []
            if paths:
                final = Path(paths[-1])
                self._set_status(f"Tamamlandi: {final}", SUCCESS_FG)
            else:
                self._set_status(
                    f"Tamamlandi. Kayit: {self.settings.download_dir}",
                    SUCCESS_FG,
                )
            self._offer_playback(paths)
        elif kind == "download_cancelled":
            self._set_busy(False)
            self._finish_download()
            self._reset_progress()
            self._set_status("Indirme iptal edildi.", STATUS_FG)
        elif kind == "download_error":
            self._set_busy(False)
            self._finish_download()
            self._reset_progress()
            self._set_status(f"Indirme hatasi: {payload}", ERROR_FG)

    @staticmethod
    def _final_path(paths) -> Path | None:
        candidates = [Path(path) for path in paths or []]
        existing = [path for path in candidates if path.is_file()]
        if existing:
            return existing[-1]
        return candidates[-1] if candidates else None

    def _offer_playback(self, paths) -> None:
        player = self.settings.player
        if not app_settings.player_enabled(player):
            return
        final = self._final_path(paths)
        if final is None:
            return
        name = app_settings.player_name(player) or player
        try:
            self.root.update_idletasks()
        except tk.TclError:
            pass
        try:
            answer = messagebox.askyesno(
                "Indirme bitti",
                f"Indirme bitti.\n\n{name} ile oynatilsin mi?",
                parent=self.root,
            )
        except tk.TclError:
            return
        if not answer:
            return
        try:
            app_settings.launch_player(player, final)
        except OSError as exc:
            self._set_status(f"Oynatilamadi: {exc}", ERROR_FG)
        else:
            self._set_status(f"Oynatiliyor: {final}", SUCCESS_FG)
            self._show_toast("Buradan indirdiginiz dosyayi bulun", duration_ms=5000)

    def _show_toast(self, message: str, duration_ms: int = 3000) -> None:
        """5 saniye görünen kapatılabilir toast mesajı."""
        toast = tk.Toplevel(self.root)
        toast.overrideredirect(True)
        toast.attributes("-topmost", True)
        toast.withdraw()  # boyut hesaplanana kadar gizle
        lbl = tk.Label(
            toast,
            text=message,
            bg="#333333",
            fg="#ffffff",
            padx=16,
            pady=10,
            font=("TkDefaultFont", 11),
        )
        lbl.pack()
        toast.update_idletasks()
        # pencere ortala
        root_x = self.root.winfo_rootx()
        root_y = self.root.winfo_rooty()
        root_w = self.root.winfo_width()
        root_h = self.root.winfo_height()
        toast_w = toast.winfo_reqwidth()
        toast_h = toast.winfo_reqheight()
        x = root_x + (root_w - toast_w) // 2
        y = root_y + (root_h - toast_h) // 2
        toast.geometry(f"+{x}+{y}")
        toast.deiconify()
        # süre sonra kapat
        def close_toast():
            try:
                toast.destroy()
            except tk.TclError:
                pass
        toast.after(duration_ms, close_toast)
        # tıklayınca da kapan
        lbl.bind("<Button-1>", lambda _e: close_toast())

    def close(self) -> None:
        self.closed = True
        try:
            self.root.destroy()
        except tk.TclError:
            pass


def run(source: str | None = None, *, limit: int | None = 200) -> None:
    try:
        root = tk.Tk()
    except tk.TclError as exc:
        raise RuntimeError(f"GUI acilamadi: {exc}") from exc
    GuiApp(root, source=source, limit=limit)
    root.mainloop()
