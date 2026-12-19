# Handoff: Miscrits agent (written 2026-12-18 for Codex)

## What this is
`screenbridge` drives the macOS Steam game Miscrits: it takes screenshots, OCRs them, works out the screen state, and clicks. The guard (`guard.py`) refuses unsafe clicks, such as shop and currency zones, or a click when the game is not the topmost window.
- How to run it on a Mac: `docs/run-on-another-mac.md`. Controls: `docs/controls.md`. Run log format: `docs/dataset.md`.
- Agent loop: `src/screenbridge/targets/miscrits/agent.py`. Team logic: `team.py`. Map movement: `travel.py`, plus the new `roam.py` for Mount Gemma.
- Run command shape: `caffeinate -d uv run screenbridge play --model none|qwen3:8b --minutes N --keep "A,B" --heal-at P --roam WINS --run-dir runs/<name>`. Run `uv run screenbridge play -h` for every flag.
- Tests: `uv run pytest`. All 305 pass on the current working tree.

## Recent work (branch `roam-gemma-and-handoff`, not pushed)
On top of b3837a3 (#47):
- `roam.py` + `atlas_gemma/` (new, untracked): walks to new ground on Mount Gemma. Before this, 500 battles were all played in the entrance clearing. Turned on with `--roam WINS`; when HP is under 60% it walks back to the home clearing.
- `team.py`: `free_slots`, `best_card`, `further_copy`. These stop XP going to maxed or duplicate lines, and train the further-along copy instead (for example, it had trained a level 7 Nessy while a level 27 Cryptile sat on the bench).
- `agent.py` (+240 lines) wires these in. There are smaller changes in `cli.py`, `control.py`, `state.py`, `screen.py`, `travel.py` and `evolutions.py`, and tests to match.
- `runs/` is now in .gitignore (about 70 MB of jpgs per long run).

## What the previous runs show (`runs/*/summary.json`, `steps.jsonl`)
- **The agent never lost a recorded battle.** Every run has wins == battles. The fighter spams MIGHTY BASH for 50–80 damage per hit, so fighting is solved for this area.
- **Owned miscrits went from 11 to 128** between 12-14 and 12-16.
- Longest runs:
  - overnight-3: 531 min, 404 battles, 11 captures, 111 trainings.
  - day-3: 243 min, 274 battles.
  - nonstop-1: 204 min, 150 battles.
  - overnight-1: 211 min, 99 battles.
- Throughput is about 1 battle every 1.3–2 min. About 65–70% of steps are `wait`, during loading and battle animation (day-3: 4110 of 6181 steps). That is the main thing slowing it down.
- Latest run, day-4 (12-16, 144 min, 105 battles, owned 128): it played on Mount Gemma (Cave of Mists guard) and levelled Winstral, Dark Krakenhook and Aukamotive, but captured **nothing in 105 battles**. Check whether the capture filter (`--capture-at`, rating rules from #45/#47) is too strict for Gemma's spawns, or whether those spawns are all owned already.
- Captures happen mostly in fresh areas: gemma-2 got 6 in 10 battles, explore-5 got 6 in 49.

## Why runs stopped (recurring failures to watch)
1. **Focus / topmost window (the most common hard stop).**
   - day-3 ended with "topmost app is Python (pid …), not Miscrits" at the bottom-left, around (73, 857) and (226, 869). That is very likely our own Pause/Stop panel (#43) sitting over the game's bottom bar. Move the panel away from the game window, or exclude it from the topmost check.
   - hunt-2 and hunt-4 failed with "Could not bring Miscrits to the front", and hunt-5 with "topmost app is nothing Accessibility can identify".
   - nonstop-1 failed when screencapture could not see the window because it was on another Space. Keep the game visible on the active Space and don't switch Spaces.
2. **No-progress loops**, where the same click repeats 6 times and the run stops: `train_panel click Kingly` (long-run-2), `My Miscrits` (long-run-3), `battle_turn click SACRED` (overnight-1). These were addressed in later commits and have not come back since 12-15, but the 6-repeat stop is the safety net.
3. **Guard refusals**: "Get Miscrits (shop) no-click zone" 12 times in a row (setup-test-3), and "screen still moving" (a few per run, harmless).
4. **Healing**: hunt-1 ended with "hurt, and lost on the way to the healer". `--heal-at` walking is fragile. `trip-test-2` was the only run that healed successfully.
5. Most recent runs end with "stopped by you", so the user stopped them by hand; nothing failed.

## Suggested next steps
1. Fix the panel-over-game focus refusal, then do a long `--roam` run on Gemma. The roam-test-1/2/3 runs were only about 10 min each. day-3 and day-4 did use roam ("click the ground (to new ground)" appears 120 times in day-3), but nobody has evaluated how well it explores.
2. Find out why day-4 captured nothing.
3. Cut the waiting: shorter polls or skipping animations during loading and battle.

## Before playing
- Run `uv run screenbridge doctor`. It needs Screen Recording and Accessibility permission, and the game window must be about 1354x850.
- The game must stay visible on the current Space. Don't cover its bottom bar with other windows.
- Never send clicks to shop or currency areas. The guard blocks them; don't bypass it.
