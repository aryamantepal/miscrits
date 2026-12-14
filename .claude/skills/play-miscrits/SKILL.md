---
name: play-miscrits
description: Play Miscrits (the macOS Steam game) through the miscrits MCP server - search for wild miscrits, battle, capture new species, and train for free - without ever spending currency. Use when the user asks to play, grind, battle, capture or train in Miscrits.
---

# Playing Miscrits through the MCP

The `miscrits` MCP server (this repo, `screenbridge serve`) gives you `screenshot`, `click`, `move`, `key`, `scroll` and `drag` on the game window. Coordinates are pixels in the latest screenshot; the fullscreen capture is 1354x850. The positions below are from that size, and they are hints. Always read the current screenshot before you click.

To grind for a long time without spending Claude turns on every step, suggest the local agent instead: `uv run screenbridge play --battles 0 --minutes 120 --notify imessage:<their number>` (see the README). It remembers the collection and what each ability did between runs.

## Rules

- **Never spend currency.** Don't press anything with a price: **TRAIN for N**, **EVOLVE NOW for N**, **Attempt for N**, a **+** next to a currency, or **Get Miscrits**. The server refuses those clicks ("Refused: ... costs currency"). Treat a refusal as a stop sign. Don't look for a way around it.
- **Never press Escape.** It takes the game out of fullscreen. If that happens, restore fullscreen with the green window button.
- Take a screenshot after every action. Panels slide in for about a second, and a click during the slide misses. The server refuses clicks while the text near the point is moving, so take a new screenshot and click again.
- Log what you did. For a long session, write `runs/<UTC time>-<topic>/log.md` with the steps and the screenshots that prove them. Black out the in-game username on battle summaries before committing anything; the repo is public.

## The loop

1. **Overworld:** hover a tree stump (`move`). If the tooltip says **Search for Miscrit**, `click` it. The player walks there and a battle starts in about 3 s. A stump that was searched recently does nothing when clicked, so try another one. Walk with WASD (`key ["d","d","d"]`) to find more stumps. Arrow keys do nothing.
2. **Battle** ("It's your turn!" bottom center): click an ability in the bottom bar (y about 796).
   - Fire (Brimstone) hits nature types such as Stalkra and Aebex hard.
   - Against water types such as Mech, use the physical Mighty Bash.
   - Wait about 3 s for the turn to play out.
3. **Capture:** each battle has **one free attempt**: the **Capture!** button, top center, with its chance below it. Lower the enemy's HP first; the chance reaches 99-100% at about a third of its HP. Capture only species you want. On the **Captured!** card, click **Keep**.
4. **Win summary:** click **Continue**. Daily-quest popups: click **Okay**.
5. **Training:** when a miscrit says **READY TO TRAIN**, the **Train** button (top bar) glows.
   - Open Train, then click that miscrit's row.
   - Click **TRAIN NOW**, which has no price.
   - On the **Level Up!** card, click **Continue**.
   - Close the panel with the X at about (997, 152).

   A row that isn't ready shows **TRAIN for N** in the same spot, and that one costs currency.

6. **Team rotation:** every team member gets the same XP, but only slot 1 fights, so keep your strongest miscrit in slot 1 and your lowest-level ones in slots 2-4.
   - Open **My Miscrits** (top bar) and wait about a second for it to stop sliding.
   - **Drag** a bench card onto a team portrait with `duration_ms=1500`. Shorter drags do nothing.
   - Click **Save**.
   - Low-level team members become READY TO TRAIN almost every battle.

7. **Quests:** a red dot on **Questboard** means a finished story chapter: open it and press **Claim**, then **Continue**. "Quest Completed" popups queue up; press **Okay** on each, and don't click again after the last one, because that click walks the player. **Daily Quests** (the scroll above Questboard) lists today's tasks. Never press **Get More Relics / Relic Shop**. On the Train panel, the yellow **↑** at about (957, 264) buys stat points for Platinum; the **XP** hexagon uses owned XP Tokens, and sits below the ↑ (957, 305) or, on low-level miscrits, in its place (957, 264). Read every Confirm dialog, and press **No** on anything with a price. Don't equip a relic into a slot that already holds one: the game destroys the old relic.

The full controls reference, with evidence, is in `docs/controls.md`.
