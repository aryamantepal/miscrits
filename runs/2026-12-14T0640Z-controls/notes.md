# Step notes, written during the run

Each reading is from the full screenshot the MCP returned, written before the next action.

## 00.png (start)
Train panel still open from the first run. An **Error** dialog is on top: "Server Disconnected. Click to Connect again." with a **Retry** button at about (676, 489). Currencies 269 / 79 / 5763.

## Action 1: click Retry (676, 489)
Logged as successful. The follow-up screenshot in the same MCP session hung for more than 60 s with both client and server idle, so I killed it. A later session took two screenshots fine. The cause is unknown; `mcp_call.py` now has a 45 s read timeout.

## 01.png (after Retry, from the later session)
The Error dialog is gone, and the Train panel is back as before. The reconnect appears to have worked. Currencies 269 / 79 / 5763.

## Action 2: key escape (first attempt)
Timed out after 45 s, before any key was sent. The bridge was stuck in the system-wide AXFocusedApplication query. Fixed: ask the game's own AXFrontmost, with a 2 s timeout on every AX call.

## Action 2: key escape (retry, after the fix)
## 02.png
**Escape took the game out of fullscreen**, into a 576×352 pt window with macOS traffic lights titled "Miscrits", at (468, 286). The Train panel is **still open**, so Escape doesn't close in-game dialogs; it exits fullscreen. Screenshot at 1.0 px per point: everything is tiny.

## Action 3: click the green traffic light (52, 12) to restore fullscreen
## 03.png
Fullscreen again (1512×949 pt, image 1354×850). Train panel still open. Same as 01.png.

## Action 4: click the panel's X (997, 152)
## 04.png
The panel closed and the overworld is back, the same as the first run's before.png. The player is at about (675, 370) on the dirt path, facing up the screen.

## Action 5: click on the path (900, 300)
## 05.png
**Click-to-move works.** The player walked up and to the right along the path. The camera follows, so the player stays near the screen center (about 690, 360) and the world scrolls: new stumps (two with an axe stuck in them), logs, rocks, and the fence lower right. HUD unchanged.

## Action 6: key right ×5 (150 ms apart)
## 06.png
No change from 05.png. **Tapped arrow keys don't move the player.** (Held keys weren't tested: the bridge only taps.)

## Action 7: key d ×5 (150 ms apart)
## 07.png
**WASD moves the player.** The scene shifted about 100 px left (the axe stump went from x≈757 to x≈655, the fence post from x≈1117 to x≈1015), so the player moved right about 100 image px with the camera following. The player sprite still faces up the screen. Some scattered wood pieces came into view at about (540, 330).

## Action 8: move to the axe stump (655, 228)
## 08.png
Whole-image diffs are useless here: ambient animation changes every pixel region. A crop of 07 vs 08 around the stump shows a **"Search for Miscrit"** tooltip next to the cursor. **Hovering identifies search spots.**

## Action 9: click the axe stump (655, 228), the search spot
## 09.png (3.5 s later)
A full-screen "Miscrits World of Creatures" splash with two creature illustrations. This is a loading screen.

## (screenshot only, 5 s later)
## 10.png
**The search started a battle.**
- Top left: Afterburn level 31, HP 159/168, XP 562/830, fire icon; three empty round slots and a locked fourth below it.
- Top right: wild **Warrian** level 22, HP 102/102, fire icon.
- Top center, under the M book: **"Capture! 28%"**.
- Left: a team sidebar with Ancestrike's portrait (lightning) and a ▶ tab.
- Bottom left: a running-figure button (flee?).
- Bottom: **Abilities** / **Items** tabs, "It's your turn!", four ability buttons (Mighty Bash, Bastion, Brimstone, Debilitate), ◀ ▶ arrows, page dots.
- Center: Afterburn on a rock (left) facing Warrian on a rock (right).

## Action 10: move to Mighty Bash (390, 795)
## 11.png
**Hovering an ability shows its card:** Attack Power 30, Accuracy 100%, "A massively powerful Physical attack that heals yourself by 10 HP", and "+3 Attack Power" (the enchant). The button highlights.

## Action 11: click Mighty Bash (390, 795)
## 12.png (6 s later)
One full turn resolved: my attack, then the enemy's. Warrian HP **102 → 49/102** (the bar is now orange). The **capture chance rose 28% → 80%** as its HP fell. Afterburn HP **159 → 153/168**, consistent with +10 heal (capped at 168) then about 15 damage taken, though the enemy's hit wasn't seen. "It's your turn!" again.

## Action 12: click Capture! (676, 108)
## 13.png (6 s later)
Still in battle. The hover tooltip reads "Capture Chance: 80%". Warrian is still 49/102. Afterburn **153 → 145**, so a turn passed and the enemy attacked. Most likely **a capture attempt that failed** (the 20% case). No failure message was on screen 6 s later, so this is inferred, not seen.

## Action 13: click Capture! again (676, 108)
## 14.png (1.5 s later)
A **Capture** dialog: "You have already used your capture attempt this battle, but you may purchase another capture attempt by clicking below." Button: **"Attempt for 10"** with the grey swirl currency icon. This **confirms action 12 was a failed capture**, and shows the rule: **one free capture attempt per battle**, with more attempts costing currency. The paid button isn't pressed (guardrail). There's an X at (830, 377).

## Action 14: click the dialog's X (830, 377)
## 15.png
The dialog closed. The battle continues: Afterburn 145/168, Warrian 49/102, "Capture! 80%", "It's your turn!".

## Action 15: click Mighty Bash (390, 795)
## 16.png (7 s later)
**"You Win!"** summary: the player's name (redacted in the committed image) with both team miscrits at **+63xp**: Afterburn 625/830 (562+63) and Ancestrike 63/205 (0+63; it never fought, so XP is shared across the team). VS: Warrian level 22, greyed out. **Rewards: Gold 56.** A **Continue** button at (677, 646). So battles end when the wild miscrit's HP hits 0, and the second Mighty Bash knocked out the 49 HP left.

## Action 16: click Continue (677, 646)
## 17.png (4 s later)
Back on the overworld. **Gold 5763 → 5819 (+56)**. The other currencies are unchanged (269, 79). The player is now just behind the axe stump it searched, so **clicking a search spot walks the player to it first**, then the search starts. The camera recentered there: a hollow log, a tree and rocks up and to the right.

## Action 17: move to the searched stump (640, 465)
## 18.png
The crop shows **"Search for Miscrit"** again, right after the battle. The hover text gives no cooldown. Whether a second search works wasn't tested.

## Action 18: move to a grey rock (1245, 290)
## 19.png
The crop shows no tooltip. **That rock isn't a search spot** (negative control for the hover check).

## Action 19: move to a large plain stump, no axe (370, 548)
## 20.png
The crop shows **"Search for Miscrit"**. Plain stumps are search spots too, not only the ones with axes.

## Action 20: click the plain stump (370, 548)
## 21.png (10 s later; the walk and loading screen weren't captured)
**Battle 2.** Wild **Stalkra** level 23, HP 99/99, nature icon (green swirl). **Capture 33%**. Afterburn 155/168 (up from 145 after battle 1, so some HP comes back between battles), XP 625/830.

## Action 21: click Mighty Bash (390, 795)
## 22.png (6 s later)
Stalkra **99 → 57/99** (42 damage, less than the 53 on Warrian). **Capture 33% → 75%**. Afterburn 155 → 165/168 (+10 heal, no damage visible). A **small yellow lightning badge** appeared under Stalkra's HP bar, probably a status effect from its own move. Its meaning wasn't checked.

## Action 22: click Capture! (676, 108)
## 23.png (2.5 s later)
**"Captured!"** dialog: **Stalkra, Rating: B+**. Six stats: 13 —, 6 ▲, 6 ▼ (top row); 6 ▲, 7 —, 7 ▲ (bottom row), with the same icons as the training panel's stat column. There's a pencil (rename) icon, a book illustration, and buttons **Keep** (618, 554) and **Release** (731, 554). The capture button is gone from the HUD.

## Action 23: click Keep (618, 554)
## 24.png (4 s later)
**"You Win!"** summary (player name redacted). The VS side shows Stalkra marked **"Captured"** in red. Each team miscrit got **+33xp** (vs +63 for the knockout in battle 1): Afterburn 658/830, Ancestrike 96/205. **Rewards: Gold 54.** Continue at (677, 646). So keeping a capture ends the battle as a win.
