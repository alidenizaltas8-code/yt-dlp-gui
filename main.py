"""Entrypoint for the yt-dlp TUI/GUI."""

from __future__ import annotations

import argparse
import os
import sys


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="yt-dlp-gui",
        description="yt-dlp icin terminal (TUI) veya grafik (GUI) arayuzu",
    )
    parser.add_argument(
        "url",
        nargs="?",
        help="kanal adi, video veya playlist URL'si",
    )
    parser.add_argument(
        "-l",
        "--limit",
        type=int,
        default=200,
        help="listelenecek en fazla video; 0 = sinirsiz (varsayilan: 200)",
    )
    parser.add_argument(
        "-dis",
        "--display",
        dest="display",
        metavar="DISPLAY",
        help="GUI icin DISPLAY sec (orn. :1); DISPLAY degiskenini ayarlar",
    )
    frontend = parser.add_mutually_exclusive_group()
    frontend.add_argument(
        "--gui", action="store_true", help="GUI'yi zorla (DISPLAY gerekir)"
    )
    frontend.add_argument(
        "--tui", action="store_true", help="TUI'yi zorla (gercek terminal gerekir)"
    )
    return parser


def _use_gui(args: argparse.Namespace) -> bool:
    if args.gui:
        return True
    if args.tui:
        return False
    return bool(os.environ.get("DISPLAY"))


def _run_tui(source: str | None, limit: int | None) -> int:
    if not sys.stdout.isatty() or not sys.stdin.isatty():
        print(
            "TUI gercek bir terminalde calistirilmali (veya --gui kullan).",
            file=sys.stderr,
        )
        return 1
    try:
        import tui
    except ImportError as exc:
        print(f"TUI baslatilamadi: {exc}", file=sys.stderr)
        return 1
    try:
        tui.run(source, limit=limit)
    except KeyboardInterrupt:
        return 130
    return 0


def _run_gui(source: str | None, limit: int | None) -> int:
    try:
        import gui
    except ImportError as exc:
        print(f"GUI baslatilamadi: {exc}", file=sys.stderr)
        return 1
    try:
        gui.run(source, limit=limit)
    except RuntimeError as exc:
        print(str(exc), file=sys.stderr)
        print(
            "Ipucu: 'termux-x11 :0 -ac &' calistir, 'export DISPLAY=:0' yap, "
            "Termux:X11 uygulamasini ac. Alternatif: --tui",
            file=sys.stderr,
        )
        return 1
    except KeyboardInterrupt:
        return 130
    return 0


def main(argv: list[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    if args.display:
        os.environ["DISPLAY"] = args.display
    limit = args.limit if args.limit > 0 else None
    auto = not (args.gui or args.tui)
    if _use_gui(args):
        code = _run_gui(args.url, limit)
        if code == 1 and auto and sys.stdin.isatty() and sys.stdout.isatty():
            print("GUI acilamadi; TUI'ye geciliyor.", file=sys.stderr)
            return _run_tui(args.url, limit)
        return code
    return _run_tui(args.url, limit)


if __name__ == "__main__":
    raise SystemExit(main())
