# Agent run 2: local model, 3 battles (2026-12-14 13:14–13:17 UTC)

`uv run screenbridge play --battles 3 --max-steps 250` on **qwen3:8b** (text only). The code had run 1's fixes (the new-ability card, cards covering the Train panel, the repeat stop, the summary on exit). It did not yet have the "owned species" check, which was added while this run played.

**Result: it finished as asked.** `summary.json` says `"stopped": "done: 3 battles"`.

- 3 wins and 3 captures.
- 3 free trainings: Aebex 3 → 4, Ancestrike 14 → 15, Stalkra 4 → 5.
- 62 steps in 2 min 48 s.
- **Nothing was spent.**

## What happened

| Steps | What the agent did |
|---|---|
| 1–9 | Search spot (726, 324). **Nessy** (100 HP): Mighty Bash brought it to 34/100, chance 34% → 100%. Captured, **Rating B**, kept. |
| 11–24 | Win. Train:<ul><li>Aebex was ready: TRAIN NOW, then "Aebex is now level 4" (the OCR read it as "level 49" again).</li><li>The **New Abilities!** card came up, and Continue was clicked: **the run 1 bug is fixed**.</li><li>Ancestrike was ready: TRAIN NOW, level 15.</li><li>The first click on the panel's X was refused because the panel was still moving; the second closed it.</li></ul> |
| 25–29 | Search spot (618, 315): no battle after 6 s, so it was marked as on cooldown. Next spot (825, 360) worked. |
| 34–43 | **Rexie** (86 HP): Mighty Bash brought it to 25/86, chance 34% → 100%. Captured, **Rating B**. Win. Train: nothing ready, close. |
| 44–61 | Search spot (516, 480). **Aebex** (80 HP): Mighty Bash brought it to 12/80, chance 39% → 100%. Captured, **Rating D+**. Win. Train: Stalkra was ready, TRAIN NOW, level 5. Continue (one refusal while the card moved), close. |
| 62 | Overworld. Stopped: 3 battles done. |

The model (`qwen3:8b`) picked all 6 battle moves, about 1.5 s each:

- **Mighty Bash** while the capture chance was under 80%. It did 66, 61 and 68 damage.
- **Capture** once the chance reached 100%.

## Money

| | Start | End |
|---|---|---|
| Gold | 6172 | 6363 (+50, +52, +89 over the 3 wins) |
| Grey currency | 272 | 272 |
| Green currency | 79 | 79 |

The OCR misread the gold as "3222" in one frame (step 30) and the green currency as "+" in another (step 42). The frames before and after read 6222 and 79, so both were OCR errors and the numbers didn't change.

## Mistakes

1. **It captured Rexie and Aebex, which the user already owned.** Run 1 caught a Rexie, and the manual session caught an Aebex. This run started with empty memory and didn't have the owned-species check yet. With that check, it learns the names in the Train panel list. That list only shows the team and the top of the collection, so duplicates are still possible.
2. **"level 4!" was read as "level 49" again.** That text is only logged, so nothing else depends on it.
