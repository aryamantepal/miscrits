# Run 2026-12-14T0628Z: one training-screen step through the MCP

**Result:** one game action was logged, a click on the **Train** button, and it opened the training panel. No miscrit was trained, nothing was captured, and no currency was spent: 269 / 79 / 5763 before and after. The user watched the game and confirmed that the Train panel opening was the only change.

## Setup

- macOS 26.5.2, a built-in display of 1512×982 pt at 2× (Retina).
- Miscrits 2.43.0 from Steam, fullscreen in its own Space. Window 1512×949 pt at (0, 33).
- Screen Recording and Accessibility were both granted to the terminal (cmux).
- Path: `scripts/mcp_call.py` starts `python -m screenbridge serve` over stdio, as Claude Code would, then calls one tool. Every call is in `calls.jsonl`.
- Calls 3–5 ran on the code in commit `e975dc5`.

## Calls

Times are UTC.

| # | Sent | Tool | Outcome |
|---|---|---|---|
| 1 | 06:28:03 | `screenshot` | **Wrong window.** It captured the cmux terminal tab titled "miscrits", not the game. The image is left out of the repo because it shows the user's terminal; `calls.jsonl` still names `before.png` for this call. Fixed in `e975dc5` (match the app name, not titles). |
| 2 | 06:29:45 | `screenshot` | **Error.** "Miscrits is running (pid 19143) but its window did not come on screen after activating it for 3s." The game's Space did switch in, but later than 3 s. |
| 3 | 06:31:53 | `screenshot` | `before.png` (1354×850, 0.8952 image px per point) |
| 4 | 06:32:14 | `click {"x": 603, "y": 31}` | Sent to screen point (673.6, 67.6). The hit-test confirmed Miscrits was on top there. |
| 5 | 06:32:21 | `screenshot` | `after.png` |

## Reading of `before.png`

Written from the full image the MCP returned, before the click:

- The overworld: a forest map, with the player character (green outfit, backpack) on a dirt path among tree stumps, logs, rocks and flowers, and a wooden fence on the right.
- Player level 73.
- Team bar: two miscrits at levels 31 and 14, and two empty slots. **My Miscrits** and **Train** buttons. Train is at image (603, 31).
- Top bars: a clover bar marked "x2" with a "?" button, and a shield-icon bar at "100/100" with a "+".
- Currencies: silver coin 269, green gem 79, gold coin 5763, each with a "+" (purchase buttons; not touched).
- Buttons on the right: wrench, "D", house. A gear icon at the right edge.
- Left menu: map scroll "M", Daily Quests "6/6 Tasks Left", Questboard, Campaign, Clans, Global Boss.
- Bottom: seven "Add Friend" slots with arrows, **Get Miscrits**, a bag icon and a map icon.
- No battle and no wild miscrit on screen, so a capture isn't available. The training step starts at Train.

## Action

One left click on **Train** at (603, 31). I didn't press the **TRAIN for 5** button that then appeared, because it spends currency and buying is out of scope.

## Reading of `after.png`

Written from the full image the MCP returned, after the click:

- A **My Miscrits** panel opened over the map: "Choose a Miscrit to Train".
- Selected: Afterburn, level 31, XP 562/830. Next is Ancestrike, level 14, XP 0/205, then two "Capture more Miscrits!" slots.
- The list below: Dark Subterhuge 34 (638/979), Terrapig 29 (651/737), Queenie 25 (530/566), Wriggledon 20 (70/382), Dandylion 15 (54/231), Blighted Dandylion 12 (0/157).
- A **TRAIN for 5** button with a silver coin icon.
- Abilities: Mighty Bash, Bastion, Brimstone and Debilitate, all "Enchanted".
- Stats: 168 ▲, 79 ▲, 57 ▼, 88 ▼, 89 ▲, 90 ▲.
- Currencies unchanged.

## Mistakes

I checked both readings against 2–3× crops of the same images. The user's own screenshots of the game (01:33 local) match `after.png`.

**Bridge mistakes that changed what was "read":**

1. **Wrong window (call 1).** The first screenshot was a terminal, not the game. A reader given only that image would have described the wrong program. Cause: a case-insensitive *title* match, and the terminal tab was named after the project. Fixed: match app names by default.
2. **Game not capturable from another Space (call 2).** A window in a Space that isn't showing can't be captured (`screencapture` says "could not create image from window"), so the bridge now activates the app first. The Space switch took longer than the 3 s wait, so the call failed even though the switch happened. The timeout is raised in a later commit.

**Reading mistakes:**

3. **Rank misread.** The first pass of `after.png` read Afterburn's rank badge as "B". The crop shows **B+**. The "+" is about 4 px tall at this image scale.
4. **Icon misnamed.** I called the "100/100" bar a "shield" bar. Its icon is a gold chevron/crest, not a shield. What the bar measures isn't labeled, and I didn't work it out.
5. **Currency names were guesses.** "Silver coin 269" is a grey disc with a swirl. It's the same icon as the cost on **TRAIN for 5**, which makes it the training currency, but its in-game name isn't on screen. "Green gem 79" is a green hexagonal gem with an "M". "Gold coin 5763" is a gold coin seen edge-on. None of the names were verified.
6. **"Capture isn't available" was too strong.** No battle was on screen. But in Miscrits you start a battle by clicking search spots in the world (stumps, rocks, bushes), so a capture was reachable, just in more than one step. A static screenshot doesn't show which objects can be searched.

**Omissions:** read on the crops, missing from the first pass:

7. The rank letters of the other miscrits: Ancestrike S, Dark Subterhuge S+, Terrapig S, Queenie A+, Wriggledon A, Dandylion B, Blighted Dandylion A+.
8. Each row's element icon: fire (Afterburn), lightning (Ancestrike), nature (Dark Subterhuge, Queenie, Dandylion, Blighted Dandylion), water (Terrapig, Wriggledon).
9. Three empty round slots and a locked fourth beside Afterburn's portrait; gear, star and up-arrow buttons on the right; an "M" book; "Stats ▶"; "Filters"; list scroll arrows; and next/previous arrows.
10. What the six stat icons mean. I read the numbers but not which stat each one is.

**Confirmed correct:** player level 73, team levels 31 and 14, "Daily Quests 6/6 Tasks Left", the left menu labels, the currencies being unchanged, Afterburn and Ancestrike's levels and XP, the reserve list's names, levels and XP, the four ability names, the six stat values and arrows, and the Train button's position (the click hit it).

**What would reduce these:** the screenshot is resampled to about 0.9 px per point so its pixels match the click grid. That makes small badges about 4–8 px tall. A tool that returns a full-resolution crop of a region (without changing the click coordinates) would fix mistakes 3 and 7.

## Outside the logged run

Before the click guard existed, three self-test clicks (around 01:23 and 01:26 local) never reached the test window. They were dropped, or they went to whatever window was on top of it, possibly the game. The guard now hit-tests the point with Accessibility and refuses if another app owns it; it later blocked a click that would have gone into Messages. The user watched the game and saw no change other than the logged Train panel.
