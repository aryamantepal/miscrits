# Agent run 1: local model, 3 battles (2026-12-14 13:06–13:12 UTC)

`uv run screenbridge play --battles 3 --max-steps 250` on **qwen3:8b** (text only), from commit dbb2f4d.

**Result:** 3 battles won, 3 captures, 2 free trainings. Then it got **stuck**: from step 53 it clicked a hidden button 78 times until the process was stopped at step 130. **Nothing was spent.** The model picked every battle move, and each pick was a legal move from the menu.

`steps.jsonl` has every step: the screen text, the state, the action and the model's decision. The JPEGs for steps 57–128 were deleted because they are the same frame. The run was stopped from outside before it wrote `summary.json`, so it has none.

## What happened

| Steps | What the agent did |
|---|---|
| 1–3 | Hovered one candidate (786, 468). The tooltip said "Search for Miscrit", so it clicked it. Loading. |
| 4–9 | **Rexie** (92 HP): Mighty Bash brought it to 10/92, and the capture chance went from 34% to 100%. Captured, **Rating B**, kept. |
| 11–14 | Win, Continue. Opened Train: nothing was ready, so it closed the panel. |
| 15–24 | Search spot (615, 333). **Dark Squibee** (94 HP): Mighty Bash brought it to 39/94, chance 21% → 80%. Captured, **Rating A**. The first Keep click was refused because the card was still sliding in; the second worked. |
| 26–33 | Win. Train: Aebex was **READY TO TRAIN**. Clicked its row, then **TRAIN NOW**: Aebex 2 → **3**. Continue, close. |
| 34–42 | Hovered two candidates; the second was a search spot. **Stalkra** (80 HP): Mighty Bash brought it to 13/80, chance 43% → 100%. Captured, **Rating F**. |
| 46–52 | Train: Stalkra was ready. Two row clicks were refused while the panel slid in, then the row was clicked, then **TRAIN NOW**: Stalkra 3 → **4**. Continue. |
| 53–130 | **Stuck.** A "New Abilities! Stalkra has learned 1 new ability" card covered the panel. Its text showed through, so the agent read the screen as the Train panel and clicked **TRAIN NOW** underneath, 78 times. The user spotted it ("gotta click continue"). After the process was stopped, the card's Continue and the panel's X were clicked by hand through the CLI, with the guard on. |

## Money

| | Start (step 1) | End (step 130) |
|---|---|---|
| Gold | 6022 | 6172 (+48, +51, +51 from the 3 wins) |
| Grey currency | 272 | 272 |
| Green currency | 79 | 79 |

The grey count was already 272 at step 1, one more than the 271 noted after the manual session. This agent didn't cause that change. Paid buttons on screen during the run: **TRAIN for 2**, **EVOLVE NOW for 12–18**. The guard was never asked to click one, because the agent never aimed at them.

## Mistakes, and the fixes on the branch

1. **A covered panel was read as the panel.** Fixes:
   - a `new_ability` screen state;
   - a Continue or Okay button seen over the Train panel is clicked first;
   - the agent stops after the same action on the same screen 6 times in a row.

   The card also says "Click an Ability to Enchant", so the agent leaves its abilities alone.
2. **It captured a species the user already owned (Stalkra).** The agent only knew about this run's captures. Fix: it now notes every name in the Train panel list and doesn't capture those.
3. **The OCR misread "Stalkra is now level 4!" as "level 49".**
4. **It counted trainings by TRAIN NOW clicks, so it would have over-counted.** Fix: it now counts the Level Up cards that follow a TRAIN NOW click.
5. **No summary when the run was stopped.** Fix: `play()` now writes `summary.json` when it is interrupted or fails.
