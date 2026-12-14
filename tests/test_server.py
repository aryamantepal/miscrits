import json

import pytest
from mcp import Client

from screenbridge.capture import Capture
from screenbridge.coords import Bounds
from screenbridge.errors import BridgeError
from screenbridge.server import build_server
from screenbridge.window import Window

WINDOW = Window(window_id=9, pid=42, owner="Miscrits", title="Miscrits", bounds=Bounds(0, 0, 640, 480))


class FakeBridge:
    """Stands in for the real bridge so these tests touch no windows or input devices."""

    window_name = "Miscrits"

    def __init__(self):
        self.calls = []

    def screenshot(self):
        return Capture(b"\x89PNG fake", WINDOW, 640, 480, 1.0, 2.0, "2026-01-01T00:00:00.000+00:00")

    def click(self, x, y, button, count):
        self.calls.append(("click", x, y, button, count))
        return {"action": "click", "x": x, "y": y}

    def key(self, keys, interval_ms):
        if keys == ["nope"]:
            raise BridgeError("unknown key 'nope'")
        self.calls.append(("key", keys, interval_ms))
        return {"action": "key", "keys": keys}

    def move(self, x, y):
        return {"action": "move"}

    def drag(self, *args):
        return {"action": "drag"}

    def scroll(self, x, y, notches):
        self.calls.append(("scroll", x, y, notches))
        return {"action": "scroll"}


@pytest.fixture
def bridge():
    return FakeBridge()


@pytest.mark.anyio
async def test_exposes_the_tools(bridge):
    async with Client(build_server(bridge)) as client:
        names = {tool.name for tool in (await client.list_tools()).tools}
    assert {"screenshot", "click", "key", "move", "drag", "scroll"} <= names


@pytest.mark.anyio
async def test_screenshot_returns_image_and_metadata(bridge):
    async with Client(build_server(bridge)) as client:
        result = await client.call_tool("screenshot", {})
    image, text = result.content
    assert image.type == "image" and image.mime_type == "image/png"
    meta = json.loads(text.text)
    assert meta["window"]["bounds_pt"] == {"x": 0, "y": 0, "width": 640, "height": 480}
    assert meta["image"] == {"width": 640, "height": 480}
    assert meta["timestamp"].startswith("2026-01-01")


@pytest.mark.anyio
async def test_click_and_key_reach_the_bridge(bridge):
    async with Client(build_server(bridge)) as client:
        await client.call_tool("click", {"x": 10, "y": 20})
        await client.call_tool("key", {"keys": ["escape"]})
        await client.call_tool("scroll", {"x": 5, "y": 6, "notches": -3})
    assert bridge.calls == [("click", 10, 20, "left", 1), ("key", ["escape"], 80), ("scroll", 5, 6, -3)]


@pytest.mark.anyio
async def test_bridge_errors_keep_their_message(bridge):
    async with Client(build_server(bridge)) as client:
        result = await client.call_tool("key", {"keys": ["nope"]})
    assert result.is_error
    assert "unknown key 'nope'" in result.content[0].text


@pytest.fixture
def anyio_backend():
    return "asyncio"
