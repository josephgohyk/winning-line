# Winning Line

**Turns a business's messy customer chats into one sales idea worth testing, and says so when the data shows nothing.**

**[Open the sample report](https://josephgohyk.github.io/winning-line/)** (nothing to download)

[![Sample report for an invented study abroad agency](docs/images/sample-report.png)](https://josephgohyk.github.io/winning-line/)

## The problem

Small sales teams answer hundreds of customers by chat, but nobody knows which answers win. Looking at the winners is misleading: a discount can look brilliant only because staff offer it to people who were going to buy anyway.

## What it does

1. **Reads** messy exports (WhatsApp, e-mail, CSV, Excel) and matches every message and sale to a customer.
2. **Asks for the goal** and what must never be done, and refuses to run without an answer.
3. **Labels** what each side is doing in each message. Claude does this step.
4. **Builds simulated customers** from half of the real ones, and checks them against the other half.
5. **Plays thousands of strategies** against them, and finds groups of customers who need their own approach.
6. **Writes a one-page report**: the best opening, middle game and endgame, what only looks good, and the first real test to run.

It works for any business where customers talk with a team and then buy or leave: study agencies, property, cars, travel, repairs.

## See it

[Open the sample report](https://josephgohyk.github.io/winning-line/) in your browser. The same file is in [`1 Sample report`](1%20Sample%20report), with two older samples made with version 1.

## Does it work?

The exam invents businesses where the right answer is known, then scores the tool. In many of them **no strategy works**, and the right answer is "no winner".

**Version 2.1 on new businesses, not used to design the fixes** (25 December 2026):

| Invented business | What it said |
|---|---|
| Nothing works | "No winner" in 23 of 24 |
| Nothing works, but a busy season, a star seller or staff instinct makes a move look good | "No winner" in 24 of 24 |
| A strategy works | Found one in 8 of 8. Followed to the letter, sales rose from about 10% to between 14% and 19% |
| A strategy works, and customers differ | Found one in 2 of 3 |

These are invented businesses, so they show the method works as designed. They do not show it raises sales in a real one.

## What I learned building it

- **Winning was the easy part. Saying "nothing works" was hard.** Early versions named a winner in businesses where none existed. A winner now needs at least one pattern found in one half of the customers and confirmed in the other.
- **The dangerous bugs were in the import, not in the maths.** A space in a phone number was enough to lose a sale. Each real-life problem found this way now has a test in [`test_real_life.py`](2%20Simulator/strategy-simulator/tests/test_real_life.py).
- **Test on worlds that break your own assumptions.** The first exam shared its assumptions with the engine, so I added seasons, star sellers and staff instinct.

## Known limits

- **Not yet proven on a real business.** The next step is a fair test: the new reply for every second customer.
- **It still names a false winner sometimes:** 1 in 48 of the new "nothing works" businesses.
- **It cannot see what nobody wrote down.** When buyers never say "ready" or "paid" in chat, its claimed gains are far too high.
- **It needs data:** at least 400 customers and 40 sales, and it is cautious below about 1,000 customers.
- It cannot judge something the team never tried, and it cannot prove cause.

## Run it

```bash
python3 -m venv .venv
.venv/bin/pip install -r requirements.txt
.venv/bin/python "2 Simulator/strategy-simulator/tests/test_quick.py"
.venv/bin/python "2 Simulator/strategy-simulator/tests/test_real_life.py"
```

To use it, add `2 Simulator/strategy-simulator` to Claude Code as a skill, give Claude a data folder and say: "Run the strategy simulator on this."

To rerun one exam (a few minutes): `.venv/bin/python -W ignore "2 Simulator/strategy-simulator/tests/validate.py" null_star 501`

| Folder | Contents |
|---|---|
| `1 Sample report` | What a business receives. All invented |
| `2 Simulator/strategy-simulator` | The engine: instructions for Claude (`SKILL.md`), Python scripts and tests |
| `4 Practice data` | Messy files from an invented property agency |
| `docs` | The web page with the sample report |

### Reading the code

All in [`scripts`](2%20Simulator/strategy-simulator/scripts), in the order it runs:

| File | What it does |
|---|---|
| `ingest.py` | Messy files in, one clean message list out |
| `label.py` | Prepares the messages for Claude to label, and checks the answers |
| `prepare.py` | Turns labelled chats into one row per message sent |
| `customers.py` | Learns the simulated customers, including how keen each one secretly was |
| `games.py` | The fast loops in which simulated customers react to a strategy |
| `patterns.py` | Finds hidden patterns in one half of the customers and confirms them in the other |
| `strategies.py` | The reality check, and the search for the best strategy |
| `groups.py` | Finds customers who need their own approach |
| `report.py` | Writes the report |

`run.py` puts the steps together. A good place to start is `strategies.py`.

**Built with** Python, NumPy, scikit-learn, Numba and Claude Code.

## Privacy

Everything in this repository is invented. The analysis uses a code for each customer, and the report holds totals only. Claude does read the message texts, which can contain names, so get permission before using real chats. Never put real customer data in this folder.
