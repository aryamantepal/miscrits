# Run the bot on another Mac

Instructions for a Claude Code session on that Mac. To start one, the player says:

> In ~/Documents/miscrits, pull main and follow docs/run-on-another-mac.md.

## Rules

- Never spend currency. TRAIN NOW is the only free training button. Never click "TRAIN for N", "EVOLVE NOW for N", "Attempt for N", Get Miscrits, or a + next to a currency or a bar.
- A click that comes back "Refused" is a stop sign. Don't work around it.
- Never press Escape: it leaves fullscreen. Don't read game memory or edit saves.
- Let the bot play. Don't play by hand with many screenshots, and don't poll a run.
- Don't commit or push. This repo is public, and run logs can hold personal details.

## 1. Set up (first time only)

1. Install [uv](https://docs.astral.sh/uv/) and [Ollama](https://ollama.com) if they're missing, start Ollama, and run `ollama pull qwen3:8b`.
2. Run `uv sync`, then `uv run screenbridge doctor`. If a permission is missing, tell the player what to turn on, and wait.

## 2. Before each run

1. Run `uv sync`.
2. Ask the player to close Miscrits on any other Mac, open it here in fullscreen on the world map, and leave this Mac alone. Don't launch the game yourself.
3. Run `uv run screenbridge screenshot --out /tmp/shot.png`. Its shape must match 1354x850 (width / height between 1.57 and 1.62). Otherwise the guard refuses every click: stop and tell the player.

## 3. Look at the heal button (once)

Do this only while `docs/controls.md` says the moon icon (737, 52) is "Not tried yet".

1. `uv run screenbridge move 737 52 --record runs/heal-look --why "hover over the heal button"`, then take a screenshot.
2. `uv run screenbridge click 737 52 --record runs/heal-look --why "see what the heal button does"`, then take another.
3. Never click the green + beside it: it buys Virtue. If a price or an unexpected dialog shows up, close it without agreeing.
4. Report the text on both screens.

## 4. Test, then run

1. Five battles:

   ```bash
   caffeinate -d uv run screenbridge play --model qwen3:8b --battles 5 --keep "Dark Subterhuge,Kingly,Pawthorne,Queenie,Wriggledon"
   ```

   In the new `runs/<UTC time>-agent/steps.jsonl`, check that the first three names were swapped onto the team, that some decisions say `"by": "explore"` (new attacks being measured), and that no click was refused over and over.
2. If that worked, run the same command in the background with `--minutes 120` instead of `--battles 5`.

The first three names fill team slots 2-4. The others come in when one of those reaches level 35. The fighter in slot 1 never changes.

## 5. Report

When the run ends, read only its `summary.json`. Tell the player, in a few lines: why it stopped, battles and wins, trainings, levels gained, new species, and anything that was refused repeatedly. Add the heal button's text if you did step 3.
