"""Command line access to the same capture and input code the MCP server uses.

    screenbridge doctor
    screenbridge screenshot --out shot.png
    screenbridge click 320 240
    screenbridge key escape
    screenbridge serve            # run the MCP server on stdio
    screenbridge play --battles 3 # let the local agent play (Miscrits, Ollama)
"""

import argparse
import json
import sys
from pathlib import Path
from typing import Any

import AppKit

from . import permissions
from .bridge import Bridge
from .errors import BridgeError
from .targets import default_window_name, guard_for, miscrits


def _print(data: Any) -> None:
    print(json.dumps(data, indent=2))


def _doctor(bridge: Bridge) -> int:
    report: dict[str, Any] = {"window_name": bridge.window_name, "permissions": permissions.status()}
    workspace = AppKit.NSWorkspace.sharedWorkspace()
    if bridge.window_name == miscrits.WINDOW_NAME:
        url = workspace.URLForApplicationWithBundleIdentifier_(miscrits.BUNDLE_ID)
        report["game_installed_at"] = url.path() if url else None
    try:
        report["window"] = bridge.window(activate=False).as_dict()
    except BridgeError as exc:
        report["window"] = None
        report["window_error"] = str(exc)
    _print(report)
    ok = all(report["permissions"].values()) and report["window"] is not None
    return 0 if ok else 1


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(prog="screenbridge", description=__doc__.split("\n")[0])
    parser.add_argument(
        "--window",
        default=default_window_name(),
        help="app name to drive (default: $SCREENBRIDGE_WINDOW or %(default)s)",
    )
    parser.add_argument(
        "--title", action="store_true", help="match --window against window titles instead"
    )
    sub = parser.add_subparsers(dest="command", required=True)

    sub.add_parser("doctor", help="check permissions and find the window")
    sub.add_parser("serve", help="run the MCP server on stdio")

    shot = sub.add_parser("screenshot", help="capture the window")
    shot.add_argument("--out", type=Path, required=True, help="where to write the PNG")

    click = sub.add_parser("click", help="click at x,y in screenshot pixels")
    click.add_argument("x", type=float)
    click.add_argument("y", type=float)
    click.add_argument("--button", choices=["left", "right"], default="left")
    click.add_argument("--count", type=int, default=1)

    move = sub.add_parser("move", help="move the cursor to x,y in screenshot pixels")
    move.add_argument("x", type=float)
    move.add_argument("y", type=float)

    drag = sub.add_parser("drag", help="drag from x1,y1 to x2,y2 in screenshot pixels")
    for name in ("x1", "y1", "x2", "y2"):
        drag.add_argument(name, type=float)
    drag.add_argument("--button", choices=["left", "right"], default="left")
    drag.add_argument("--duration-ms", type=int, default=300)

    play = sub.add_parser("play", help="let the local agent play Miscrits (Ollama)")
    play.add_argument("--model", default="qwen3:8b", help="Ollama model, or 'none' for rules only")
    play.add_argument("--vision", action="store_true", help="also send the screenshot to the model")
    play.add_argument("--battles", type=int, default=3, help="stop after this many battles")
    play.add_argument("--max-steps", type=int, default=400)
    play.add_argument("--capture-at", type=int, default=80, help="minimum capture chance, percent")
    play.add_argument("--no-capture", action="store_true", help="never use the free capture")
    play.add_argument("--dry-run", action="store_true", help="read and decide, but send no input")
    play.add_argument("--run-dir", type=Path, help="log folder (default runs/<UTC time>-agent)")

    key = sub.add_parser("key", help="press keys in order, e.g. escape or shift+tab")
    key.add_argument("keys", nargs="+")
    key.add_argument("--interval-ms", type=int, default=80)
    return parser


def main(argv: list[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    bridge = Bridge(args.window, "title" if args.title else "app", guard_for(args.window))
    try:
        match args.command:
            case "doctor":
                return _doctor(bridge)
            case "serve":
                from .server import serve

                serve(args.window, "title" if args.title else "app")
            case "screenshot":
                shot = bridge.screenshot()
                args.out.parent.mkdir(parents=True, exist_ok=True)
                args.out.write_bytes(shot.png)
                _print({"saved": str(args.out), **shot.metadata()})
            case "click":
                _print(bridge.click(args.x, args.y, args.button, args.count))
            case "move":
                _print(bridge.move(args.x, args.y))
            case "drag":
                _print(
                    bridge.drag(args.x1, args.y1, args.x2, args.y2, args.button, args.duration_ms)
                )
            case "key":
                _print(bridge.key(args.keys, args.interval_ms))
            case "play":
                from .targets.miscrits import WINDOW_NAME
                from .targets.miscrits.agent import Config, default_run_dir, play

                if args.window.lower() != WINDOW_NAME.lower():
                    raise BridgeError(f"play only knows {WINDOW_NAME}, not {args.window!r}")
                config = Config(
                    model=args.model, vision=args.vision, battles=args.battles,
                    max_steps=args.max_steps, capture=not args.no_capture,
                    capture_at=args.capture_at, dry_run=args.dry_run,
                    run_dir=args.run_dir or default_run_dir(),
                )  # fmt: skip
                _print(play(bridge, config))
    except BridgeError as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 1
    return 0
