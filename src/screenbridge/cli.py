"""Command line access to the same capture and input code the MCP server uses.

    screenbridge doctor
    screenbridge screenshot --out shot.png
    screenbridge click 320 240
    screenbridge key escape
    screenbridge scroll 450 400 3  # 3 wheel notches down over x,y (negative: up)
    screenbridge serve            # run the MCP server on stdio
    screenbridge play --battles 3 # let the local agent play (Miscrits, Ollama)
    screenbridge notify imessage:+15551234567   # send a test message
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
from .notify import Notifier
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


def _names(text: str) -> tuple[str, ...]:
    return tuple(n.strip() for n in text.split(",") if n.strip())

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

    scroll = sub.add_parser("scroll", help="turn the wheel over x,y: positive scrolls down")
    scroll.add_argument("x", type=float)
    scroll.add_argument("y", type=float)
    scroll.add_argument("notches", type=int)

    drag = sub.add_parser("drag", help="drag from x1,y1 to x2,y2 in screenshot pixels")
    for name in ("x1", "y1", "x2", "y2"):
        drag.add_argument(name, type=float)
    drag.add_argument("--button", choices=["left", "right"], default="left")
    drag.add_argument("--duration-ms", type=int, default=300)

    play = sub.add_parser("play", help="let the local agent play Miscrits (Ollama)")
    play.add_argument("--model", default="qwen3:8b", help="Ollama model, or 'none' for rules only")
    play.add_argument("--vision", action="store_true", help="also send the screenshot to the model")
    play.add_argument("--battles", type=int, help="stop after this many battles (0: no limit; default 3, or none with --minutes)")
    play.add_argument("--minutes", type=float, help="stop after this long, back on the world map")
    play.add_argument("--max-steps", type=int, help="hard step limit (default: 60 per battle)")
    play.add_argument("--capture-at", type=int, default=80, help="minimum capture chance, percent")
    play.add_argument("--no-capture", action="store_true", help="never use the free capture")
    play.add_argument("--no-scan", action="store_true", help="don't read the whole collection first")
    play.add_argument("--no-claim", action="store_true", help="don't claim finished story chapters")
    play.add_argument(
        "--rotate", action="store_true",
        help="keep team slots 2-4 filled with your lowest-level miscrits, so all of them level up",
    )  # fmt: skip
    play.add_argument(
        "--best", action="store_true",
        help="fill team slots 2-4 that --keep leaves free with your best miscrits under the level cap: two elements "
        "first, then S+ to A. Never a second copy or form",
    )  # fmt: skip
    play.add_argument(
        "--keep", type=_names, default=(), metavar="NAMES",
        help="comma-separated miscrits to put back on the team (slots 2-4) and never swap out",
    )  # fmt: skip
    play.add_argument(
        "--roam", type=int, default=0, metavar="WINS",
        help="on Mount Gemma, walk to new ground after this many wins, and back to the first clearing under 60%% HP "
        "(default: stay put)",
    )  # fmt: skip
    play.add_argument(
        "--heal-at", type=int, default=0, metavar="PERCENT",
        help="walk to the Miscrit Healer (10 Virtue) when the fighter is under this much HP or faints; start "
        "near Miscrian Forest's entrance (0, the default: never)",
    )  # fmt: skip
    play.add_argument(
        "--skip", type=_names, default=(), metavar="NAMES",
        help="comma-separated miscrits --rotate never swaps in, besides spare copies and lower forms of ones you own evolved",
    )  # fmt: skip
    play.add_argument("--dry-run", action="store_true", help="read and decide, but send no input")
    play.add_argument("--run-dir", type=Path, help="log folder (default runs/<UTC time>-agent)")
    play.add_argument(
        "--state", default=None,
        help="what to remember between runs (default ~/.screenbridge/miscrits.json; 'none' to forget)",
    )  # fmt: skip
    play.add_argument(
        "--notify", action="append", default=[], metavar="TARGET",
        help="send progress to imessage:<phone or Apple ID>, mail:<address> or ntfy:<topic>; repeatable",
    )  # fmt: skip
    play.add_argument("--notify-every", type=int, default=5, help="battles between progress messages")

    note = sub.add_parser("notify", help="send a test message to --notify targets")
    note.add_argument("targets", nargs="+", metavar="TARGET")
    note.add_argument("--message", default="Test from screenbridge: notifications work.")
    note.add_argument("--image", type=Path, help="a picture to send too (iMessage and ntfy)")

    key = sub.add_parser("key", help="press keys in order, e.g. escape or shift+tab")
    key.add_argument("keys", nargs="+")
    key.add_argument("--interval-ms", type=int, default=80)

    for command in (click, move, scroll, drag, key):
        command.add_argument("--record", type=Path, metavar="DIR",
                             help="log this action like an agent step (Miscrits only; docs/dataset.md)")  # fmt: skip
        command.add_argument("--why", default="", help="with --record: why you did it")
    return parser


def _act(bridge: Bridge, args: argparse.Namespace, entry: dict, act) -> dict:
    """Runs the action, logging it under --record when given."""
    if not args.record:
        return act()
    from .targets.miscrits import WINDOW_NAME
    from .targets.miscrits.runlog import recorded

    if args.window.lower() != WINDOW_NAME.lower():
        raise BridgeError(f"--record only knows {WINDOW_NAME}'s screens, not {args.window!r}")
    return recorded(bridge, args.record, {**entry, "why": args.why}, act)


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
                entry = {"action": "click", "point": [round(args.x), round(args.y)]}
                _print(_act(bridge, args, entry, lambda: bridge.click(args.x, args.y, args.button, args.count)))
            case "move":
                entry = {"action": "move", "point": [round(args.x), round(args.y)]}
                _print(_act(bridge, args, entry, lambda: bridge.move(args.x, args.y)))
            case "scroll":
                entry = {"action": f"scroll {args.notches}", "point": [round(args.x), round(args.y)]}
                _print(_act(bridge, args, entry, lambda: bridge.scroll(args.x, args.y, args.notches)))
            case "drag":
                entry = {"action": f"drag {args.duration_ms} ms", "point": [round(args.x1), round(args.y1)],
                         "to": [round(args.x2), round(args.y2)]}  # fmt: skip
                act = lambda: bridge.drag(args.x1, args.y1, args.x2, args.y2, args.button, args.duration_ms)  # noqa: E731
                _print(_act(bridge, args, entry, act))
            case "key":
                entry = {"action": "key " + " ".join(args.keys)}
                _print(_act(bridge, args, entry, lambda: bridge.key(args.keys, args.interval_ms)))
            case "notify":
                errors = Notifier(args.targets).send("screenbridge", args.message, args.image)
                for error in errors:
                    print(f"error: {error}", file=sys.stderr)
                return 1 if errors else 0
            case "play":
                from .targets.miscrits import WINDOW_NAME
                from .targets.miscrits.agent import Config, default_run_dir, play
                from .targets.miscrits.state import DEFAULT_PATH

                if args.window.lower() != WINDOW_NAME.lower():
                    raise BridgeError(f"play only knows {WINDOW_NAME}, not {args.window!r}")
                state = None if args.state == "none" else Path(args.state).expanduser() if args.state else DEFAULT_PATH
                config = Config(
                    model=args.model, vision=args.vision, battles=args.battles if args.battles is not None else 0 if args.minutes else 3, minutes=args.minutes,
                    max_steps=args.max_steps, capture=not args.no_capture, capture_at=args.capture_at,
                    scan=not args.no_scan, rotate=args.rotate, best=args.best, keep=args.keep, skip=args.skip,
                    claim=not args.no_claim, heal_at=args.heal_at, roam=args.roam, dry_run=args.dry_run,
                    run_dir=args.run_dir or default_run_dir(),
                    state_path=state, notify=args.notify, notify_every=args.notify_every,
                )  # fmt: skip
                _print(play(bridge, config))
    except BridgeError as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 1
    return 0
