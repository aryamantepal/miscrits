# Run 2026-12-14T0640Z: learning the controls through the MCP (issue #3)

**Result:** 24 input calls through the MCP, every one followed by a screenshot. I learned how to walk, search, fight and capture (see [`docs/controls.md`](../../docs/controls.md)).

- **Battles:** two won. Warrian (level 22) was knocked out after a failed capture. **Stalkra (level 23) was captured** with rating B+ and kept, and it's on the team at level 1.
- **XP:** Afterburn and Ancestrike each gained 96.
- **Currency:** gold went 5763 → 5873 (+110 from battle rewards). Nothing was spent: 269 and 79 are unchanged. Every paid button that came up (**TRAIN for 5**, **Attempt for 10**) was left alone.

The user was asleep for this run. The game was running fullscreen, and the screen was unlocked and awake.

## Files

- `NN.png`: screenshots in order. `16.png` and `24.png` have the player's in-game name blacked out because the repo is public.
- `calls.jsonl`: every MCP call (tool, arguments, result text, image file), in order. Two entries come from a separate session and say so in their `note` field.
- `notes.md`: my reading of each screenshot, written before the next action. That's the "screen reading" checked below.

## Actions

| # | Input | Why | Result |
|---|---|---|---|
| 1 | click Retry (676, 489) | the idle-disconnect dialog (issue guardrail amended to allow one Retry) | reconnected |
| 2 | key `escape` | test: does Escape close dialogs? | the first attempt hung before sending input (bridge bug, see below). After the fix it **exited fullscreen** |
| 3 | click the green window button (52, 12) | restore what I changed | fullscreen again |
| 4 | click the panel X (997, 152) | close Train | overworld |
| 5 | click the path (900, 300) | test click-to-move | walked |
| 6 | key `right` ×5 | test arrow keys | nothing |
| 7 | key `d` ×5 | test WASD | moved right |
| 8 | move to the axe stump | test hover | "Search for Miscrit" |
| 9 | click the axe stump | search | battle vs Warrian |
| 10 | move to Mighty Bash | read the ability | ability card |
| 11 | click Mighty Bash | one turn | Warrian 102 → 49, capture 28% → 80% |
| 12 | click Capture! | capture | failed (inferred, then confirmed by #13) |
| 13 | click Capture! again | check retries | "already used… Attempt for 10" (paid, not pressed) |
| 14 | click X | close the paid dialog | back to battle |
| 15 | click Mighty Bash | finish the battle | You Win, +63 XP each, +56 gold |
| 16 | click Continue | | overworld |
| 17 | move to the searched stump | cooldown hint? | still "Search for Miscrit" |
| 18 | move to a rock | negative control | no tooltip |
| 19 | move to a plain stump | is it a spot? | "Search for Miscrit" |
| 20 | click the plain stump | search | battle vs Stalkra |
| 21 | click Mighty Bash | lower HP | 99 → 57, capture 33% → 75% |
| 22 | click Capture! | capture | **Captured!** Stalkra B+ |
| 23 | click Keep | keep it | You Win, +33 XP each, +54 gold |
| 24 | click Continue | | overworld; Stalkra on the team at level 1 |

## Screen-reading mistakes and inferences

I checked each reading in `notes.md` against the screenshots, using 3× crops for small text (`verify` crops of 10, 23 and 25).

**Wrong:**

1. **I expected Escape to close the dialog.** It exited macOS fullscreen and left the dialog open. That was a wrong prediction, not a misread, but it changed the game's window state and needed an extra action (#3) to undo.
2. **Whole-image diffs as change detection.** I tried diffing 07 against 08 to spot a hover tooltip. The diff box was the whole image, because ambient animation (grass, light) changes every frame. Crops of the area worked.

**Inferred, not seen** (marked as such in `notes.md`; listed so nobody treats them as observed):

3. **The first capture failed** (#12). No message was visible 6 s later. I inferred the failure from Afterburn losing HP (a turn passed) and Warrian still being in battle. #13's dialog later confirmed it.
4. **"Enemy hit for about 15"** (#11) and **"no damage taken"** (#21) are arithmetic on the HP bars, assuming Mighty Bash's +10 heal is applied before the enemy's move. Neither enemy move was seen.
5. **"Some HP comes back between battles"** (145 → 155 before battle 2). It could be time-based regeneration instead. Not distinguished.
6. **"Clicking a search spot walks the player to it first."** That's based on where the player stood after battle 1, not on watching the walk.
7. In chat I said **"fire beats nature, so Brimstone might knock it out"**. That's genre knowledge, not checked in this game. Brimstone was never used.
8. The **yellow lightning badge** under Stalkra's HP (#21) is "probably a status effect". Its meaning wasn't checked.

**Checked and correct:** every HP, XP, capture % and gold value in `notes.md` (the XP sums match: 562+63=625, +33=658; 0+63=63, +33=96; gold 5763+56=5819, +54=5873), the Stalkra card (B+; 13 —, 6 ▲, 6 ▼ / 6 ▲, 7 —, 7 ▲), Stalkra at level 1 on the team, the elements (Warrian fire, Stalkra nature), and every tooltip text.

## Bridge problems this run found

All are fixed in this PR.

- **Accessibility calls could hang forever.** The system-wide `AXFocusedApplication` query hung (or failed with -25204) while Miscrits was in front, so `key` timed out before sending anything. Fixed: ask the game's own `AXFrontmost`, which answers in about 0.1 s, and set a 2 s messaging timeout on every AX call.
- **A follow-up screenshot hung once** after the Retry click, with both client and server idle. The cause is unknown, and it didn't recur. `scripts/mcp_call.py` now has a 45 s read timeout, so a hang fails instead of blocking.
- **`scripts/selftest.py` is currently blocked:** any new GUI process on this Mac (even `NSApplication.sharedApplication()` alone) hangs at LaunchServices check-in, waiting on WindowServer, while capture and input to existing apps work. That's outside the bridge; the self-test passed earlier the same night. I re-checked the AX change directly instead: frontmost check, hit-test and bring-to-front each answer in about 0.1 s against the game.
