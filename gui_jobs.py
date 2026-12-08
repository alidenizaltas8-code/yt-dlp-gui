"""Background jobs for the Tkinter GUI.

These run in worker threads and communicate only through a queue, so they never
touch Tk widgets. No tkinter import here, which keeps them testable headless.
"""

from __future__ import annotations

import queue
import threading
from collections.abc import Callable, Mapping
from pathlib import Path

import ytdlp_core as core


def fetch_job(
    source: str,
    limit: int | None,
    events: queue.Queue,
    fetch: Callable[..., list[core.Video]] | None = None,
) -> None:
    fetch = fetch or core.fetch_videos
    try:
        videos = fetch(source, limit=limit)
        events.put(("videos", videos))
    except Exception as exc:
        events.put(("fetch_error", str(exc) or exc.__class__.__name__))


def download_job(
    video: core.Video,
    events: queue.Queue,
    *,
    output_dir: Path | str | None = None,
    cancel_event: threading.Event | None = None,
    download: Callable[..., list] | None = None,
) -> None:
    download = download or core.download
    output_dir = output_dir or core.DEFAULT_OUTPUT_DIR

    def progress(data: Mapping[str, Any]) -> None:
        events.put(("progress", dict(data)))

    kwargs: dict = {}
    if cancel_event is not None:
        kwargs["cancel"] = cancel_event.is_set

    try:
        paths = download(
            video.url,
            output_dir=output_dir,
            progress=progress,
            **kwargs,
        )
        events.put(("download_done", paths))
    except core.DownloadCancelled:
        events.put(("download_cancelled", None))
    except Exception as exc:
        events.put(("download_error", str(exc) or exc.__class__.__name__))
