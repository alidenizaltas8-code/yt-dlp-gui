"""Headless yt-dlp helpers shared by the TUI and GUI.

This module must stay importable without a terminal/display. Tests inject
``ydl_factory`` instead of hitting the network.
"""

from __future__ import annotations

import urllib.parse
from collections.abc import Callable, Mapping
from dataclasses import dataclass
from pathlib import Path
from typing import Any

DEFAULT_OUTPUT_DIR = Path("yt-downloads")
OUTPUT_TEMPLATE = "%(title).120B [%(id)s].%(ext)s"


class DownloadCancelled(Exception):
    """Raised when the user cancels an in-progress download."""


@dataclass(frozen=True)
class Video:
    title: str
    url: str
    video_id: str = ""
    duration: float | None = None
    uploader: str = ""


def normalize_url(url: str) -> str:
    url = (url or "").strip()
    if url and "://" not in url:
        url = "https://" + url
    return url


def looks_like_url(text: str) -> bool:
    text = (text or "").strip()
    if not text:
        return False
    if "://" in text:
        return True
    lowered = text.lower()
    if lowered.startswith(("www.", "youtube.com", "youtu.be", "m.youtube.com")):
        return True
    if not any(sep in text for sep in ("/", "?", "#")):
        return False
    host = text.split("/", 1)[0].split("?", 1)[0].split("#", 1)[0]
    return "." in host and " " not in host


def channel_search_url(name: str) -> str:
    query = urllib.parse.quote_plus(name.strip())
    return (
        "https://www.youtube.com/results?search_query="
        f"{query}&sp=EgIQAg%3D%3D"
    )


def channel_videos_url(url: str) -> str:
    """Point a YouTube channel root at its Videos tab (flat tabs otherwise)."""
    parts = urllib.parse.urlsplit(url)
    if "youtube.com" not in parts.netloc.lower():
        return url
    path = parts.path.rstrip("/")
    if not path:
        return url
    tabs = ("/videos", "/streams", "/shorts", "/playlists", "/featured")
    if path.endswith(tabs):
        return url
    if path.startswith(("/channel/", "/@", "/c/", "/user/")):
        path += "/videos"
        return urllib.parse.urlunsplit(
            (parts.scheme or "https", parts.netloc, path, parts.query, parts.fragment)
        )
    return url


def _coerce_duration(value: Any) -> float | None:
    if value is None or isinstance(value, bool):
        return None
    try:
        seconds = float(value)
    except (TypeError, ValueError):
        return None
    return seconds if seconds >= 0 else None


def entry_to_video(entry: Mapping[str, Any]) -> Video | None:
    url = (
        entry.get("webpage_url")
        or entry.get("url")
        or entry.get("original_url")
        or ""
    )
    url = str(url).strip()
    if not url:
        return None
    video_id = str(entry.get("id") or "")
    title = str(entry.get("title") or "").strip() or video_id or "Basliksiz"
    return Video(
        title=title,
        url=url,
        video_id=video_id,
        duration=_coerce_duration(entry.get("duration")),
        uploader=str(entry.get("uploader") or entry.get("channel") or ""),
    )


def entries_to_videos(info: Any, limit: int | None = None) -> list[Video]:
    if not info or not isinstance(info, Mapping):
        return []
    entries = info.get("entries")
    if entries is None:
        entries = [info]
    videos: list[Video] = []
    for entry in entries:
        if not isinstance(entry, Mapping):
            continue
        video = entry_to_video(entry)
        if video is None:
            continue
        videos.append(video)
        if limit is not None and len(videos) >= limit:
            break
    return videos


def _load_yt_dlp():
    try:
        import yt_dlp  # noqa: PLC0415 - lazy so tests/imports need no network
    except ImportError as exc:
        raise RuntimeError(
            "yt_dlp bulunamadi; 'pkg install python-yt-dlp' calistir."
        ) from exc
    return yt_dlp


def resolve_channel(
    name: str,
    *,
    ydl_factory: Callable[[dict[str, Any]], Any] | None = None,
) -> str | None:
    """Return the first YouTube channel URL matching a name, or None."""
    name = (name or "").strip()
    if not name:
        raise ValueError("Kanal adi bos olamaz")
    if ydl_factory is None:
        ydl_factory = _load_yt_dlp().YoutubeDL

    options: dict[str, Any] = {
        "quiet": True,
        "no_warnings": True,
        "skip_download": True,
        "extract_flat": "in_playlist",
        "ignoreerrors": True,
        "playlistend": 10,
    }
    ydl = ydl_factory(options)
    try:
        info = ydl.extract_info(channel_search_url(name), download=False)
    finally:
        close = getattr(ydl, "close", None)
        if callable(close):
            close()
    if not isinstance(info, Mapping):
        return None
    for entry in info.get("entries") or []:
        if not isinstance(entry, Mapping):
            continue
        url = str(entry.get("webpage_url") or entry.get("url") or "").strip()
        if not url:
            continue
        ie_key = entry.get("ie_key") or entry.get("extractor_key")
        is_channel = ie_key == "YoutubeTab" or any(
            part in url for part in ("/channel/", "/@", "/c/", "/user/")
        )
        if is_channel:
            return url
    return None


def input_to_target(
    source: str,
    *,
    ydl_factory: Callable[[dict[str, Any]], Any] | None = None,
) -> str:
    """Map user input (URL, @handle, or channel name) to an extraction URL."""
    raw = (source or "").strip()
    if not raw:
        raise ValueError("URL veya kanal adi bos olamaz")
    if raw.startswith("@") and " " not in raw and not looks_like_url(raw):
        return channel_videos_url(normalize_url("youtube.com/" + raw))
    if looks_like_url(raw):
        return channel_videos_url(normalize_url(raw))
    channel = resolve_channel(raw, ydl_factory=ydl_factory)
    if not channel:
        raise LookupError(f"Kanal bulunamadi: {raw}")
    return channel_videos_url(channel)


def _fetch_target(
    target: str,
    *,
    limit: int | None,
    ydl_factory: Callable[[dict[str, Any]], Any] | None,
) -> list[Video]:
    if ydl_factory is None:
        ydl_factory = _load_yt_dlp().YoutubeDL

    options: dict[str, Any] = {
        "quiet": True,
        "no_warnings": True,
        "skip_download": True,
        "extract_flat": "in_playlist",
        "ignoreerrors": True,
    }
    if limit is not None:
        options["playlistend"] = limit

    ydl = ydl_factory(options)
    try:
        info = ydl.extract_info(target, download=False)
    finally:
        close = getattr(ydl, "close", None)
        if callable(close):
            close()
    return entries_to_videos(info, limit=limit)


def fetch_videos(
    source: str,
    *,
    limit: int | None = None,
    ydl_factory: Callable[[dict[str, Any]], Any] | None = None,
) -> list[Video]:
    """Return videos for a URL, @handle, or channel name."""
    target = input_to_target(source, ydl_factory=ydl_factory)
    return _fetch_target(target, limit=limit, ydl_factory=ydl_factory)


DEFAULT_SEARCH_RESULTS = 50


def search_videos(
    query: str,
    *,
    limit: int | None = None,
    ydl_factory: Callable[[dict[str, Any]], Any] | None = None,
) -> list[Video]:
    """Search YouTube for a video title or words and return the results."""
    query = (query or "").strip()
    if not query:
        raise ValueError("Video aramasi bos olamaz")
    if limit is not None and limit <= 0:
        limit = None
    count = limit or DEFAULT_SEARCH_RESULTS
    videos = _fetch_target(
        f"ytsearch{count}:{query}",
        limit=limit,
        ydl_factory=ydl_factory,
    )
    return videos[:limit] if limit is not None else videos


def download(
    url: str,
    *,
    output_dir: Path | str = DEFAULT_OUTPUT_DIR,
    progress: Callable[[Mapping[str, Any]], None] | None = None,
    cancel: Callable[[], bool] | None = None,
    ydl_factory: Callable[[dict[str, Any]], Any] | None = None,
) -> list[Path]:
    """Download one video and return the paths reported by progress hooks.

    ``cancel`` is polled from the progress hook; when it returns true the
    download is aborted and :class:`DownloadCancelled` is raised.
    """
    target = normalize_url(url)
    if not target:
        raise ValueError("URL bos olamaz")
    out = Path(output_dir).expanduser()
    out.mkdir(parents=True, exist_ok=True)
    if ydl_factory is None:
        ydl_factory = _load_yt_dlp().YoutubeDL

    if cancel is not None and cancel():
        raise DownloadCancelled("Indirme iptal edildi")

    cancel_exc: type[BaseException] = DownloadCancelled
    if cancel is not None:
        try:
            from yt_dlp.utils import DownloadCancelled as _YtDlpCancelled
        except ImportError:
            pass
        else:
            cancel_exc = _YtDlpCancelled

    finished: list[Path] = []
    cancelled = False

    def hook(data: Mapping[str, Any]) -> None:
        nonlocal cancelled
        if cancel is not None and not cancelled and cancel():
            cancelled = True
            raise cancel_exc("Indirme iptal edildi")
        if data.get("status") == "finished" and data.get("filename"):
            path = Path(str(data["filename"]))
            if path not in finished:
                finished.append(path)
        if progress is not None:
            progress(data)

    options: dict[str, Any] = {
        "quiet": True,
        "no_warnings": True,
        "noprogress": True,
        "outtmpl": str(out / OUTPUT_TEMPLATE),
        "format": "bv*+ba/b",
        "progress_hooks": [hook],
    }

    ydl = ydl_factory(options)
    try:
        ydl.download([target])
    except Exception as exc:
        if cancelled:
            raise DownloadCancelled("Indirme iptal edildi") from exc
        raise
    finally:
        close = getattr(ydl, "close", None)
        if callable(close):
            close()
    existing = [path for path in finished if path.exists()]
    return existing or finished


def progress_fraction(data: Mapping[str, Any]) -> float | None:
    total = data.get("total_bytes") or data.get("total_bytes_estimate")
    downloaded = data.get("downloaded_bytes")
    if not total or downloaded is None:
        return None
    try:
        return max(0.0, min(1.0, float(downloaded) / float(total)))
    except (TypeError, ValueError, ZeroDivisionError):
        return None


def format_bytes(value: Any) -> str:
    try:
        size = float(value)
    except (TypeError, ValueError):
        return "?"
    if size < 0:
        return "?"
    units = ("B", "KiB", "MiB", "GiB", "TiB")
    index = 0
    while size >= 1024 and index < len(units) - 1:
        size /= 1024
        index += 1
    if index == 0:
        return f"{int(size)} B"
    return f"{size:.1f} {units[index]}"


def format_duration(seconds: Any) -> str:
    if seconds is None:
        return ""
    try:
        total = int(round(float(seconds)))
    except (TypeError, ValueError):
        return ""
    if total < 0:
        return ""
    hours, remainder = divmod(total, 3600)
    minutes, secs = divmod(remainder, 60)
    if hours:
        return f"{hours}:{minutes:02d}:{secs:02d}"
    return f"{minutes}:{secs:02d}"


def progress_text(data: Mapping[str, Any]) -> str:
    parts: list[str] = []
    downloaded = data.get("downloaded_bytes")
    total = data.get("total_bytes") or data.get("total_bytes_estimate")
    if downloaded is not None:
        if total:
            parts.append(f"{format_bytes(downloaded)} / {format_bytes(total)}")
        else:
            parts.append(format_bytes(downloaded))
    speed = data.get("speed")
    if speed:
        parts.append(f"{format_bytes(speed)}/s")
    eta = data.get("eta")
    if eta is not None:
        parts.append(f"ETA {format_duration(eta)}")
    return "  ".join(parts)
