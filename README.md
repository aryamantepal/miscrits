# miscrits

`screenbridge` is a small MCP server that lets an agent see and control Miscrits: World of Creatures (Steam, Godot, native macOS). It takes screenshots of the game window and sends it mouse and keyboard input. Nothing in it reads game memory, edits saves or changes game files.

The bridge itself works on any window. The game-specific code lives in [`src/screenbridge/targets/miscrits/`](src/screenbridge/targets/miscrits/): the window name, the paid-button guard, the screen reader and the local agent.

## Tools

| Tool | What it does |
|---|---|
| `screenshot` | Captures the window. Returns a PNG plus JSON with the window bounds (points), image size, scale factors and a UTC timestamp. |
| `click(x, y, button="left", count=1)` | Clicks at `x,y` in screenshot pixels. `count=2` double-clicks. |
| `key(keys, interval_ms=80)` | Presses keys in order, such as `["escape"]` or `["shift+tab", "return"]`. At most 16 per call. |
| `move(x, y)` | Moves the cursor, for hover effects. |
| `drag(x1, y1, x2, y2, button="left", duration_ms=300)` | Presses, moves and releases. |
| `scroll(x, y, notches)` | Turns the mouse wheel over `x,y`: positive notches scroll down, negative up, at most 20. |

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

### The paid-button guard

Every click and drag on the Miscrits window first goes through [`guard.py`](src/screenbridge/targets/miscrits/guard.py). That covers the MCP tools, the CLI and the agent. The guard reads the screen with Apple's on-device text recognition (Vision), and it refuses the click when:

- the point is on a button that shows a price ("TRAIN for 5", "EVOLVE NOW for 18", "Attempt for 10", anything with "for <number>", "buy", "purchase" or "Platinum");
- a price is on screen and the point is on **Yes**, **Confirm**, **Accept**, **Buy** or **OK**, or anywhere just below a priced question ("Add 1 extra stat points to Ancestrike for 1 Platinum?") other than **No**, **Cancel**, **Close** or **X**;
- the point is on the currency **+** buttons (top right, on the Virtue bar, and across the top of the Inventory while it's open), the Train panel's icon buttons above its XP hexagon (gear, star, and the **↑** that buys stat points), or the shop (**Get Miscrits**);
- the text near the point slid between two reads 0.15 s apart, as happens while a panel slides in, or the text under the point changed. Numbers that only count up in place, like a Level Up card's stats, don't count as movement.

A refused click returns an error that starts with `Refused:`. The guard has no off switch. It doesn't cover keys, so an agent shouldn't press Return on a purchase dialog.

### Claude Code skill

[`.claude/skills/play-miscrits`](.claude/skills/play-miscrits/SKILL.md) teaches Claude Code the play loop: search, battle, capture, the free training flow, and the rules. It loads automatically when Claude Code runs in this repo with the MCP server registered. Ask it to "play a few battles of Miscrits".

### Local agent (Ollama)

To have Claude Code set it up and run it on another Mac, see [docs/run-on-another-mac.md](docs/run-on-another-mac.md).

`screenbridge play` plays the game on your Mac without Claude, so it uses none of your Claude usage.

- **Each step:** take a screenshot, read the text on it, name the screen (overworld, battle, capture card, win summary, train panel, ...), then act.
- **Fixed rules handle the routine:** dialogs, the free **TRAIN NOW** flow, and finding search spots. For search spots, things that stand out from the grass (stumps, rocks, logs, flowers, glows) are hovered in random order until the tooltip reads "Search for Miscrit".
- **The model picks battle moves:** a local [Ollama](https://ollama.com) model chooses the next move from a menu of the buttons on screen, using the damage each ability has done before. It never makes up coordinates. `--model none` uses a fixed rule instead: the ability with the best average damage. Before either one chooses, the agent measures abilities that have no record, once per enemy species, while the enemy is at full HP and yours is over half. A knockout only shows the HP that was left, so it counts only when it raises the average. Once an ability has a good record on this enemy, the best one is a lookup and the model isn't asked (that took about 4 s a turn), unless a capture is on the menu or `--vision` is on.
- **Capture rules are in code:** "capture" is on the menu only when the chance is at least `--capture-at` (default 80%) and you don't own the species yet. A new species is first weakened with the hardest hit it will survive; if every hit would knock it out, the free attempt is used at any chance. If that species' HP can't be read, it looks up to 3 more times before choosing. A species you own is caught again if it looks like an S+ or S and no copy you own, in any form, is known to be as good. An A+ or A is caught again only if your copy's rating is known and worse. The agent knows the ratings it has seen in My Miscrits or on a Captured! card; the capture chance at full HP gives the rating away (S+ is 27% for a common, 17% for a rare and 7% for an epic; S is 1 point more, A+ 3 and A 4). Until a scan has read your whole collection once, it captures nothing, since a species that seems new may be further down the list.
- **It reads your collection first:** at the start of a run it opens Train and pages through the list with its ▼ button, noting every miscrit you own, its level, and which four are on the team. Then it goes back down the list and uses the free **TRAIN NOW** on every miscrit marked READY TO TRAIN. Bench miscrits can be ready without the Train button glowing. After a win it opens Train again only if the summary says READY TO TRAIN, or if the summary couldn't be read.
- **Team rotation (`--rotate`):** only the first team slot fights, but all four get the same XP. With `--rotate`, the first slot keeps your strongest miscrit, and slots 2-4 go to your lowest-level ones. After each training, the agent opens My Miscrits, pages to the end of the bench (the lowest levels), and drags the lowest one onto the highest of slots 2-4, if it's at least 2 levels lower. Then it saves. Levels are read from the XP bar, because the XP a miscrit needs depends only on its level. It's off by default because it changes your team.
- **Main team (`--keep NAMES`):** comma-separated miscrits that go back on the team (slots 2-4) if they're off it, and that rotation never swaps out. A miscrit at the level cap (35) earns no more XP, so its slot goes to the next name in the list; names past the third wait their turn. A name whose final form you already own at the level cap is left out. It works without `--rotate`: `--keep "Dark Subterhuge,Kingly,Pawthorne"` with Afterburn in slot 1 gives the main team all the XP. Rotation also leaves out spare copies (a species you own at a higher level) and lower forms of a miscrit you own evolved (a Dark Quirk when you have Dark Subterhuge). The evolution lines in [`evolutions.py`](src/screenbridge/targets/miscrits/evolutions.py) come from a fan table that misses some species; leave out others by name with `--skip NAMES`.
- **Best team (`--best`):** fills the slots of 2-4 that `--keep` leaves free with your best miscrits under the level cap: dual-type ones first, then S+ to A, never a second copy or form of the same miscrit.
- **No competitive battles:** clicks on or near Arena, PvP, Ranked, Find Match or Challenge text are refused, so the agent can't start a battle against another player.
- **Healing (`--heal-at PERCENT`):** when the fighter is under that much HP, or faints, it walks to the Miscrit Healer, pays 10 Virtue and walks back. It only knows the way from near Miscrian Forest's entrance. Elsewhere it plays on, and stops after a loss. Off by default.
- **Story chapters:** at the start, and after any quest popup, it opens the Questboard. If the chapter says "Chapter complete! Claim your rewards", it presses Claim (free: gems, gold, XP items, crates) and the Continue after it. Otherwise it closes the book. `--no-claim` turns this off.
- **Daily quests:** "Win 20 Wild Battles", "Capture 3 Miscrits from the Wild" and "Level up Miscrits 3 times" get done just by playing. The Arena and breeding ones need screens the agent doesn't know yet.
- **Run logs are data:** each step's frame, OCR text, action and the screen it led to go into `runs/`, for teaching a local model later. Hand play can be logged the same way with `--record DIR` on `click`, `drag`, `key`, `move` and `scroll`. See [docs/dataset.md](docs/dataset.md).
- **It remembers between runs:** owned species, damage by ability per enemy species, levels, quests completed and all-time totals go in `~/.screenbridge/miscrits.json` (`--state` moves it; `--state none` turns it off). Everything in it was read off the screen.

```sh
ollama pull qwen3:8b                     # text-only is enough: the agent sends the screen as text
uv run screenbridge play --battles 3     # logs to runs/<UTC time>-agent/
uv run screenbridge play --battles 0 --minutes 120          # two hours, any number of battles
uv run screenbridge play --model none    # rules only
uv run screenbridge play --dry-run --max-steps 5            # read and decide, no input
```

While it plays, the Mac stays awake (`caffeinate`), and `summary.json` is rewritten after every battle.

The agent stops when any of these happens:

- it has finished `--battles` battles, or `--minutes` have passed (it stops back on the world map, never mid-battle);
- it reaches the step limit (`--max-steps`, by default 60 per battle);
- it loses a battle;
- the paid capture-retry dialog opens;
- it repeats the same click 6 times, or can't read about 25 screens in a row;
- it finds no search spot 20 times in a row.

A popup it has no rule for gets 3 reads. Then, if it has exactly one plain button (Continue, Okay, OK, Close, Got it, Done), the agent presses it, and the paid-button guard checks that click too.

Each step goes to `steps.jsonl`, with a half-size JPEG of the screen. The player name on battle summaries is blacked out and left out of the text.

The game has to be in front when the agent starts. macOS can refuse to switch Spaces for a background process while you're using another app. While it plays, it uses the real mouse and keyboard.

To stop it, use the small **Pause** / **Stop** panel at the bottom left of the screen. Leaving the game pauses it too: it won't pull the game back until you press Resume. If you move the mouse, it waits until the mouse has been still for 3 seconds, and the panel says so.

### Progress messages

`--notify` sends a short message when the run starts, every `--notify-every` battles (default 5), on each new capture (with a picture of its Captured! card, over iMessage and ntfy) and completed daily quest, and when it stops, with the reason:

```sh
uv run screenbridge notify imessage:+15551234567     # a test message first (--image card.jpg adds a picture)
uv run screenbridge play --battles 0 --minutes 180 --notify imessage:+15551234567
```

| Target | How it's sent | Notes |
|---|---|---|
| `imessage:<phone or Apple ID>` | Messages on this Mac | Sent from your own account, so it shows up on your phone. Pictures are copied to `~/Pictures/screenbridge` first, because Messages often won't send files from elsewhere. The first send asks to let the terminal control Messages. |
| `mail:<address>` | Mail on this Mac | Text only. Needs an account set up in Mail. The first send asks to let the terminal control Mail. |
| `ntfy:<topic>` | A push through [ntfy.sh](https://ntfy.sh): subscribe to the topic in the ntfy phone app | ntfy's server sees the text, and anyone who knows the topic can read it, so pick a long, random topic. |

A message that fails to send is printed and skipped; it never stops the run. The messages hold only game progress: battles, new species, trainings and quests.
