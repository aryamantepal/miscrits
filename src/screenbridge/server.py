"""MCP server exposing screenshot, click, key, move, scroll and drag for one window."""

import json
import sys
from collections.abc import Callable
from typing import Any, Literal

from mcp.server.mcpserver import Image, MCPServer
from mcp.server.mcpserver.exceptions import ToolError
from mcp_types import TextContent, ToolAnnotations

from . import permissions
from .bridge import Bridge
from .errors import BridgeError
from .targets import guard_for
from .window import MatchBy

Button = Literal["left", "right"]


def _run[T](fn: Callable[[], T]) -> T:
    """Turn bridge failures into ToolErrors, the only kind whose message reaches the client."""
    try:
        return fn()
    except BridgeError as exc:
        raise ToolError(str(exc)) from exc


def _text(data: dict[str, Any]) -> TextContent:
    return TextContent(type="text", text=json.dumps(data, indent=2))


def build_server(bridge: Bridge) -> MCPServer:
    name = bridge.window_name
    server = MCPServer(
        "screenbridge",
        instructions=(
            f"Screenshots and mouse/keyboard input for the {name!r} window on macOS. "
            "Take a screenshot first: click, move and drag take x,y in that screenshot's "
            "pixels, origin at the top left of the window. Input brings the window to the "
            "front and moves the real cursor."
            + (
                " Clicks on anything that shows a price, and on the currency and shop "
                "buttons, are refused."
                if getattr(bridge, "guard", None)
                else ""
            )
        ),
    )
    action = ToolAnnotations(read_only_hint=False, destructive_hint=True, open_world_hint=False)

    @server.tool(
        annotations=ToolAnnotations(read_only_hint=True, open_world_hint=False),
        structured_output=False,
    )
    def screenshot() -> list[Image | TextContent]:
        """Capture the window. Returns the PNG, then JSON with the window bounds (points),
        image size, scale factors and a UTC timestamp."""
        shot = _run(bridge.screenshot)
        return [Image(data=shot.png, format="png"), _text(shot.metadata())]

    @server.tool(annotations=action, structured_output=False)
    def click(x: float, y: float, button: Button = "left", count: int = 1) -> TextContent:
        """Click at x,y in screenshot pixels (origin: top left of the window).
        count=2 double-clicks."""
        return _text(_run(lambda: bridge.click(x, y, button, count)))

    @server.tool(annotations=action, structured_output=False)
    def key(keys: list[str], interval_ms: int = 80) -> TextContent:
        """Press keys in order, e.g. ["escape"], ["space"], ["shift+tab"], ["down", "return"].
        Names: letters, digits, return, escape, space, tab, delete, arrows (up/down/left/right),
        f1-f12, punctuation; modifiers cmd, shift, alt, ctrl joined with '+'. At most 16."""
        return _text(_run(lambda: bridge.key(keys, interval_ms)))

    @server.tool(annotations=action, structured_output=False)
    def move(x: float, y: float) -> TextContent:
        """Move the cursor to x,y in screenshot pixels, for hover effects."""
        return _text(_run(lambda: bridge.move(x, y)))

    @server.tool(annotations=action, structured_output=False)
    def scroll(x: float, y: float, notches: int) -> TextContent:
        """Turn the mouse wheel over x,y in screenshot pixels, for scrolling lists.
        Positive notches scroll down, negative up; at most 20 either way."""
        return _text(_run(lambda: bridge.scroll(x, y, notches)))

    @server.tool(annotations=action, structured_output=False)
    def drag(
        x1: float, y1: float, x2: float, y2: float, button: Button = "left", duration_ms: int = 300
    ) -> TextContent:
        """Press at x1,y1, move to x2,y2 over duration_ms, release. Screenshot pixels."""
        return _text(_run(lambda: bridge.drag(x1, y1, x2, y2, button, duration_ms)))

    return server


def serve(window_name: str, by: MatchBy = "app") -> None:
    status = permissions.status()
    print(f"screenbridge: {by}={window_name!r} permissions={status}", file=sys.stderr)
    guard = guard_for(window_name)
    print(f"screenbridge: paid-button guard {'on' if guard else 'off'}", file=sys.stderr)
    build_server(Bridge(window_name, by, guard)).run("stdio")
