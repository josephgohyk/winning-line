# Winning Line

Messy customer chats in, a tested sales strategy out.

Winning Line reads a business's customer messages (chat exports, e-mails, spreadsheets), builds simulated customers from them, plays thousands of strategies against those customers, and reports the best opening, middle game and endgame. It also names the first real test to run, because old data alone cannot prove cause.

**Status:** working prototype, tested on invented data only.

## See it

Download a file from [`1 Sample report`](1%20Sample%20report) and open it in a browser. This is what a customer would receive. Both businesses are invented.

## What is here

| Folder | Contents |
|---|---|
| `1 Sample report` | Two example reports |
| `2 Simulator/strategy-simulator` | The product: a Claude Code skill (`SKILL.md`) with Python scripts and tests |
| `4 Practice data` | Messy files from an invented property agency |

## How it works

1. **Read** messy files and match every message to a customer.
2. **Label** what each side is doing in each message. Claude does this step.
3. **Learn** customers from one half of the data and judge on the other half.
4. **Test** hundreds of patterns, and flag moves that only look good because staff save them for keen customers.
5. **Play** thousands of strategies and write the report.

## Run it

```bash
python3 -m venv .venv
.venv/bin/pip install -r requirements.txt
.venv/bin/python "2 Simulator/strategy-simulator/tests/test_quick.py"
```

To use it, add `2 Simulator/strategy-simulator` to Claude Code as a skill, give Claude a data folder and say: "Run the strategy simulator on this."

## Test results (25 December 2026)

`validate.py` builds invented businesses with known answers and scores the tool against them. Each world has 1,800 customers.

| World | Seeds | Result |
|---|---|---|
| Study agency | 1 to 3 | Found a better strategy in 3 of 3 |
| Property agency | 1 to 3 | Found a better strategy in 3 of 3 |
| "Null" (no strategy works) | 1 to 6 | Correctly named no winner in 5 of 6 |

Across these 12 runs, 0 of 54 patterns marked "Sure" were wrong, and 19 of 80 marked "Likely" were wrong.

## Known limits

- **False winner:** null seed 1 named a winner when none existed. `SKILL.md` says this must never happen. Reproduce it with `python3 -W ignore tests/validate.py null 1` from the simulator folder.
- Not yet tested on a real business.
- It cannot judge something the team never tried, and it cannot prove cause.

## Continue building with Claude

1. Clone this repo and open the folder in Claude Code.
2. Ask Claude to read this README and `2 Simulator/strategy-simulator/SKILL.md`.
3. Start with the false winner above.
4. After any change to `engine.py` or `patterns.py`, run three seeds of each world.

Never put real customer data in this folder. `.gitignore` blocks common data files, but check `git status` before each commit.
