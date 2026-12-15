# Miscrits controls, as observed through screenbridge

Every row comes from the logged run [`runs/2026-12-14T0640Z-controls`](../runs/2026-12-14T0640Z-controls/log.md), on Miscrits 2.43.0 (macOS, fullscreen, 1512×949 pt window). Screenshot names are files in that folder, and coordinates are in its 1354×850 screenshot pixels. Anything not listed here wasn't tested.

## World (overworld)

| Control | What it does | Evidence |
|---|---|---|
| Click the ground | The player walks there. The camera follows, so the player stays near the screen center (about 690, 360) and the world scrolls. | `04.png` → `05.png` |
| `W` `A` `S` `D` (tapped) | Moves the player. Five `d` taps moved about 100 px right. | `06.png` → `07.png` |
| Arrow keys (tapped) | Nothing. | `05.png` → `06.png` |
| `Escape` | **Exits macOS fullscreen** (the game becomes a 576×352 pt window). It does *not* close in-game dialogs. Restore fullscreen with the green window button. | `01.png` → `02.png` → `03.png` |
| Hover an object | Search spots show a **"Search for Miscrit"** tooltip. Other scenery shows nothing. Both plain stumps and stumps with an axe are search spots; the grey rock tested was not. | `08.png`, `18.png`, `19.png`, `20.png` |
| Click a search spot | The player walks to it, a loading splash appears, then a **battle** starts with a wild miscrit. | `09.png` → `10.png`, `21.png` |
| A dialog's **X** | Closes it (Train panel, capture dialog). | `03.png` → `04.png`, `14.png` → `15.png` |
| **Train** (team bar) | Opens "Choose a Miscrit to Train". It glows when a miscrit is **READY TO TRAIN** (full XP bar). Selecting a ready miscrit shows a free **TRAIN NOW**. A miscrit that isn't ready shows **TRAIN for N** in the same spot, which spends currency, and every miscrit has **EVOLVE NOW for N** (paid). | first run `runs/2026-12-14T0628Z`; agent runs `runs/2026-12-14T1306Z-agent`, `runs/2026-12-14T1314Z-agent` |
| The Train panel's list | The 4 team rows stay put. The bench below them is sorted by level, highest first, and shows 6 rows at a time. **▼** at about (304, 660) pages it down 6 rows, and **▲** at about (304, 410) pages it up, with no animation. The mouse wheel and dragging do nothing. The bench ends in **Capture more Miscrits!** filler rows; don't click them. | `miscrits-player` session, 2026-12-14 15:40 UTC |
| READY TO TRAIN on the bench | A bench miscrit can be ready while the Train button shows no glow (Nero, level 1). After TRAIN NOW the list re-sorts, so the trained miscrit moves up and the rows below it shift. | same |
| **My Miscrits** (top bar, about 549, 31) | Opens "Click and Drag to Change the Order of Your Party". It fades and slides in from the left for about 0.5 s. The 4 team slots are at the top; below is the bench, 12 cards a page sorted by level (highest first), with **▶** at (1043, 545) and **◀** at (310, 545). Each card shows name, HP and XP; the level badge is too small for OCR. Bottom: Filters, Manage, My Teams, **Save** (947, 696), and X at (1021, 172). Nothing in it has a price. | `miscrits-player` session, 2026-12-14 15:55 UTC; fixtures `tests/fixtures/screens/team_*.json` |
| Swap a team member | **Drag a bench card slowly (1.5 s) onto a team portrait.** It replaces that slot, and the old member goes to the bench. A 300-700 ms drag does nothing, and clicking the card then the slot only selects it. For about 2 s every portrait says "Drag Here to Replace". The bench page you dragged from doesn't refresh until **Save**, which shows a spinner, closes the panel and updates the top bar. | same |
| **Inventory** (bag, bottom right, about 940, 825) | Tabs Relics (414, 232), Potions (565, 232), Packs (716, 232), Others (866, 232); X at (1021, 162). Across the top are gold, grey and green counters with green **+** (buy) buttons at about (583, 185), (728, 185), (874, 185): the guard refuses them while the Inventory is open. Every potion says "Use in Battle Only" (Minor Heal +15 HP, Powerful Heal +30, Magical Heal +100, and buffs). Others holds XP Tokens: Small "trains a Miscrit from Level 1-9 to Level 10", Medium "Level 10-19 to Level 20", used from the Train panel's XP button. Packs holds Relic Sacks (OPEN). | `miscrits-player` session, 2026-12-14; fixtures `inventory_potions.json`, `inventory_others.json` |
| **Daily Quests** (left bar, about 50, 320) | A book of 6 tasks with grey-currency rewards: Play 2 Fights in any Arena, Win 20 Wild Battles, Play 1 Fight in the Battle Arena, Breed a Miscrit, Level up Miscrits 3 times, Capture 3 Miscrits from the Wild, plus "Complete all the other tasks" for 5 green gems. Hover a bar to see "Progress: 17/20". It resets about 00:00 UTC. Close with X (944, 190). | `miscrits-player` session, 2026-12-14 15:58 UTC; fixture `daily_quests.json` |
| **Questboard** (left bar, about 50, 390) | The story quest: "<Chapter>, Story Quest - Step n of m", with a Quest Tip and a Chapter Rewards bar. A finished chapter says "Chapter complete! Claim your rewards", and **Claim** (673, 576) is green. Claim brings up "Chapter Complete! Your rewards have been added to your account", dismissed with **Continue**, then the next chapter. Step rewards come as "Quest Completed" popups that queue about 2.5 s apart, each with **Okay**. A red dot on the icon means something can be claimed. Close with X (758, 233). | same, 16:00-16:08 UTC; fixtures `questboard_claim.json`, `questboard_open.json`, `quest_story.json` |
| Train panel, right column | Icon-only buttons: gear (957, 190), star (957, 226), then either a yellow **↑** (957, 264) with the green **XP** hexagon under it (957, 305), as on Lv15+ miscrits, or, on low-level miscrits, a pale-blue **XP** hexagon at (957, 264). The hexagon uses an owned XP Token: "evolve <name> with an XP token?" (no price), and the miscrit can evolve and change its name (Ancestrike became Kingly). **↑ is paid**: it asks "Add 1 extra stat points to <name> for 1 Platinum?" with Yes (629, 475), No (722, 475) and X (829, 375). The guard refuses the gear and star, refuses the third slot unless its colors are the hexagon's, and refuses Yes under any priced question. | `miscrits-player` session, 2026-12-14, pressed No; fixture `train_confirm.json` |
| TRAIN NOW | **Level Up!** card with the stat gains, then **Continue**. Sometimes a **New Abilities!** card follows ("has learned 1 new ability", "Click an Ability to Enchant"), and it also needs **Continue**. Its text shows through to the panel underneath. | agent runs, steps 16–18 of run 2 |
| A search spot clicked again soon after a battle | Nothing happens: the spot is on cooldown. Another spot works. | agent run 2, steps 25–29 |
| Daily quest done | A "Daily Quest Completed" popup with the reward (Capture 3 Miscrits from the Wild: +2 grey currency). Dismiss it with **Okay**. | manual session, 2026-12-14 12:52 UTC |
| Idle disconnect | The game shows "Server Disconnected. Click to Connect again." **Retry** reconnects. | `00.png` → `01.png` |

## Battle

| Control | What it does | Evidence |
|---|---|---|
| Hover an ability | Shows its card: attack power, accuracy, description, enchant bonus. | `11.png` |
| Click an ability | Uses it. One full turn resolves (your move, then the enemy's) and "It's your turn!" returns. | `10.png` → `12.png` |
| **Capture!** (top center, shows a %) | **One free attempt per battle**, and it uses your turn. The chance rises as the wild miscrit's HP falls (Warrian: 28% at full HP, 80% at 49/102; Stalkra: 33% → 75% at 57/99). A failure shows no message by the next screenshot. Clicking again opens "already used your capture attempt… **Attempt for 10**" (paid; close it with X). | `12.png` → `13.png` → `14.png`, `22.png` → `23.png` |
| Successful capture | A **"Captured!"** card with name, rating (Stalkra B+), six stats, a rename pencil, and **Keep** / **Release**. **Keep** ends the battle as a win. The new miscrit joins the team at **level 1** (the wild one was level 23). | `23.png` → `24.png` → `25.png` |
| Knock-out | When the wild miscrit's HP reaches 0, a **"You Win!"** summary shows XP and gold. **Continue** returns to the world. | `16.png` → `17.png` |
| Not tested | **Items** tab, the run button (bottom left), the team switcher (left), the ability page arrows, relic slots. | |

## Rewards seen

| Battle | Outcome | XP to *each* team miscrit | Gold |
|---|---|---|---|
| Warrian (level 22) | knocked out | +63 (Ancestrike too, though it never fought) | +56 |
| Stalkra (level 23) | captured | +33 | +54 |

## For an agent driving the game

- Use click-to-move or WASD, never the arrow keys, and never `Escape`.
- Find search spots by hovering and reading the tooltip. A whole-image diff doesn't work: ambient animation changes nearly every region between frames.
- Wait about 10 s after clicking a search spot (walk, splash, battle intro), about 6 s after an ability, and about 2.5 s after Capture.
- Lower HP before capturing, because there is only one free attempt per battle.
- Never press any button with a price: **TRAIN for N**, **Attempt for N**, or a **+** next to a currency.
- Virtue is the yellow bar at the top (100/100). It refills with time, and the user approved spending it on healing. The guard lets the moon icon at its left end (737, 52) be clicked, but not the **+** at its right end (885, 52), which buys Virtue. Not tried yet: the user says the icon heals, and fan guides say healing away from the village temple needs a player trait.
