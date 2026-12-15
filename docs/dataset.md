# Run logs as a dataset

Every run folder under `runs/` is training and test data for a local model, such as the Ollama one `screenbridge play` already calls for battle moves. The bot's steps and recorded hand play use one format, so they can be mixed.

## Folders

| Folder | Written by |
|---|---|
| `runs/<UTC>-agent/` | `screenbridge play` |
| `runs/<UTC>-claude/` | hand play through the CLI with `--record runs/<UTC>-claude` |

Each folder has `steps.jsonl` (one record per line) and one JPEG per step. Agent runs also have `summary.json`.

## A record

| Field | Meaning |
|---|---|
| `step` | 1, 2, ... in this folder |
| `time` | UTC, to the millisecond |
| `actor` | `agent` (the bot) or `cli` (a recorded hand action) |
| `frame` | the JPEG of the screen the action was chosen on, for example `0007.jpg` |
| `frame_scale`, `screen` | the JPEG is `frame_scale` (0.5) times the screen. `screen` is `[width, height]`, the pixel grid every `point`, `to` and OCR `box` uses. To draw a point on the JPEG, multiply it by `frame_scale`. |
| `state` | the screen's name from `screen.py`: `overworld`, `battle_turn`, `train_panel`, `team_panel`, `questboard`, ... `unknown` means no pattern matched |
| `text` | OCR lines: `{"text", "box": [x, y, w, h]}` |
| `action` | `click <what>`, `drag <what>`, `key ...`, `wait`, ... |
| `point`, `to` | where it clicked, or a drag's start and end |
| `why` | the reason (the agent's rule, or the `--why` given by hand) |
| `decision` | battle moves: `choice`, `reason`, `by` (`ollama` or `rules`), `menu` (the ids it chose from), `state` (what the model was shown) |
| `refused` | the paid-button guard, or another window on top, stopped the action |
| `next_state` | the state of the next screen: the agent's next step, or the screen a second after a hand action. `null` at the end of a run. |

Agent records can also have `scan`, `team`, `notified` and other fields from the step's handler.

## Making examples

- **Next action:** (frame or OCR `text`, `state`) → (`action`, `point`). Skip records with `refused`, and records where `next_state` equals `state` on a screen that should have changed: the click did nothing.
- **What happens next:** (`state`, `action`) → `next_state`.
- **Battle moves:** records with `decision`. Join them with the summary's `damage` to see what each move did. `"by": "explore"` marks a move made to measure an ability, and `"knockout": true` marks damage cut short by the enemy's remaining HP.
- **Screen names:** (frame) → `state`, for screens the patterns name. `tests/fixtures/screens/` has more.

Hand-recorded steps are rare screens done right: the Questboard, team drags, relics, backing out of "destroy your current relic". Weigh them up.

## Privacy

The repo is public. Before a run folder is committed:

- The win summary's player name is blacked out in the JPEG, and left out of `text`, by the code.
- Set `SCREENBRIDGE_REDACT` to a regex for your in-game name on your machine. Every OCR line matching it is blacked out and left out too. The name then never has to be written into the repo.
- OCR every JPEG, and search the `text` fields, for the name before you commit, as with the fixtures.
