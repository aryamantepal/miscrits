# miscrits

`screenbridge` is a small MCP server that lets an agent see and control Miscrits: World of Creatures (Steam, Godot, native macOS). It takes screenshots of the game window and sends it mouse and keyboard input. Nothing in it reads game memory, edits saves or changes game files.

The bridge itself works on any window. The only game-specific code is [`src/screenbridge/targets/miscrits.py`](src/screenbridge/targets/miscrits.py), which holds the window name and bundle id.

## Tools

| Tool | What it does |
|---|---|
| `screenshot` | Captures the window. Returns a PNG plus JSON with the window bounds (points), image size, scale factors and a UTC timestamp. |
| `click(x, y, button="left", count=1)` | Clicks at `x,y` in screenshot pixels. `count=2` double-clicks. |
| `key(keys, interval_ms=80)` | Presses keys in order, such as `["escape"]` or `["shift+tab", "return"]`. At most 16 per call. |
| `move(x, y)` | Moves the cursor, for hover effects. |
| `drag(x1, y1, x2, y2, button="left", duration_ms=300)` | Presses, moves and releases. |

**Coordinates.** `x,y` are pixels in the last screenshot, with the origin at the top left of the window frame (title bar included). The bridge handles Retina scaling. The screenshot is resampled to at most one pixel per point, and further down if the window is bigger than a vision model takes without resizing (1568 px on the long edge, about 1.15 megapixels). That way the image the model sees has the same pixel grid that `click` uses. If the window changes size, take a new screenshot.

**Finding the window.** The bridge matches the app name (`Miscrits`), not window titles: in the first run a terminal tab named "miscrits" won a title match. If the game runs in another Space, such as fullscreen, `screenshot` and the input tools switch to it first, because macOS can't capture or click a window whose Space isn't showing.

**Input takes over the Mac.** Before sending input the bridge brings the game to the front. It posts events at the HID level, so the real cursor moves. Before each click, move or drag it asks Accessibility which app is on top at that point, and it refuses if that app isn't the game. Keys go to whichever app has focus. Don't use the Mac while it runs.

## Setup

You need macOS, [uv](https://docs.astral.sh/uv/) and the game installed from Steam.

```sh
git clone https://github.com/aryamantepal/miscrits && cd miscrits
uv sync
uv run screenbridge doctor
```

`doctor` reports both permissions, where the game is installed, and whether its window is on screen. It exits non-zero if anything is missing.

### Permissions

macOS grants these to the app that starts the server, not to Python. That app is your terminal (Terminal, iTerm, Ghostty and so on) when you run Claude Code there, or the Claude desktop app.

| Permission | Needed for | Where |
|---|---|---|
| Screen Recording | `screenshot` | System Settings > Privacy & Security > Screen & System Audio Recording |
| Accessibility | `click`, `key`, `move`, `drag` | System Settings > Privacy & Security > Accessibility |

Quit and reopen the app after you grant a permission. If one is missing, the tools that need it fail with an error that says which permission and where to turn it on. The bridge never opens the system prompt itself.

### Register with Claude Code

```sh
claude mcp add miscrits -- uv run --directory /absolute/path/to/miscrits screenbridge serve
```

Add `--scope user` to make it available in every project. To drive a different window, pass `-e SCREENBRIDGE_WINDOW="App Name"` before the `--`. Run `claude mcp list` to check that it connects, then restart Claude Code to load the tools.

## Testing without an MCP client

The CLI runs the same capture and input code:

```sh
uv run screenbridge screenshot --out shot.png   # prints the bounds and scale as JSON
uv run screenbridge click 640 400
uv run screenbridge key escape
uv run screenbridge --window "Other App" screenshot --out other.png
uv run screenbridge --window "Some title" --title screenshot --out t.png   # match a window title instead
```

Checks:

```sh
uv run pytest                          # unit tests and in-process MCP tests; no screen or input
uv run python scripts/selftest.py      # opens a test window, screenshots it, clicks a red square, checks the hit
uv run python scripts/mcp_call.py list # starts the server over stdio and lists its tools
```

`scripts/mcp_call.py` calls one tool through the real stdio MCP path and can log each call into a run folder. Logged game runs use it; see [`runs/`](runs/).

## Playing

[`docs/controls.md`](docs/controls.md) lists the game controls found through the bridge (walking, searching, battles, capture), each with the screenshots that show it.
