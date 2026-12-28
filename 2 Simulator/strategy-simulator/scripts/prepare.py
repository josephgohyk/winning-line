"""Labelled chats -> one row for each of our turns: the situation, what we did, and what happened next."""
import collections
import hashlib
import json
import os
from datetime import datetime, timedelta

import label as lb

PHASES = ("opening", "middle game", "endgame")      # customer level 0-1, 2 and 3
NEW_TURN_AFTER = timedelta(hours=20)                # our messages with more silence between them are separate turns


def phase(level):
    return 0 if level <= 1 else level - 1


def half(case):
    """A fixed coin flip per customer: half A and half B are never mixed."""
    return "A" if int(hashlib.sha256(("half" + case).encode()).hexdigest(), 16) % 2 else "B"


def load(path, default=None):
    if default is not None and not os.path.exists(path):
        return default
    with open(path, encoding="utf-8") as f:
        return json.load(f)


def turns(w):
    """Read a work folder. Returns the rows, the pack (moves, reactions, goal) and the health report."""
    pack, health = load(f"{w}/pack.json"), load(f"{w}/health.json")
    our_labels, their_labels, _ = lb.labels(w, pack)
    won = set(load(f"{w}/results.json"))
    traits = load(f"{w}/customers.json", default={})
    end = datetime.fromisoformat(health["end"])
    reply_time = timedelta(days=pack.get("reply_days", 3))

    chats = collections.defaultdict(list)
    for message, label_id in lb.walk(lb.cases(w)):
        chats[message["case"]].append((message, label_id))

    rows, too_fresh = [], 0
    for case, chat in chats.items():
        new, fresh = customer_rows(
            case, blocks_of(chat), our_labels, their_labels, case in won, traits.get(case, {}), end, reply_time)
        rows += new
        too_fresh += fresh

    for move in sorted({r["move"] for r in rows}):      # a finer version is described like its main move
        pack["moves"].setdefault(move, pack["moves"].get(move.split(".")[0], ""))
    wins_seen = len({r["c"] for r in rows if r["win"]})
    late = late_details(rows, pack.get("keep_details", ()))
    health.update(late_details=late, wins_not_used=len(won) - wins_seen, details=tidy(rows, late),
                  turns=len(rows), too_fresh=too_fresh, wins_seen=wins_seen)
    return rows, pack, health


def blocks_of(chat):
    """Join messages in a row from the same side. Returns [(side, [(time, label id, text), ...]), ...]."""
    blocks = []
    for message, label_id in chat:
        time, side = datetime.fromisoformat(message["at"]), message["who"]
        same_side = bool(blocks) and blocks[-1][0] == side
        if same_side and not (side == "us" and time - blocks[-1][1][-1][0] > NEW_TURN_AFTER):
            blocks[-1][1].append((time, label_id, message["text"]))
        else:
            blocks.append((side, [(time, label_id, message["text"])]))
    return blocks


def summary(labels):
    """Several customer messages in a row, seen as one: (reaction, mood, level). The highest level counts."""
    reaction = max(labels, key=lambda x: (x[2], x[1] < 0))[0]
    total = sum(x[1] for x in labels)
    return reaction, (total > 0) - (total < 0), max(x[2] for x in labels)


def customer_rows(case, blocks, our_labels, their_labels, bought, traits, end, reply_time):
    """The rows of one customer, and how many turns were too recent to know the answer."""
    level, reaction, mood, replies, follow_ups = 0, "NONE", 0, 0, 0
    last_message, previous_move, known = None, "START", dict(traits)
    rows, too_fresh, last_is_old_enough = [], 0, False

    for b, (side, block) in enumerate(blocks):
        first_time, last_time = block[0][0], block[-1][0]

        if side == "them":
            labels = [their_labels[i] for _, i, _ in block if i in their_labels]
            if labels:
                reaction, mood, highest = summary(labels)
                level = max(level, min(3, highest))
                for x in labels:
                    known.update(x[3])                  # only what we knew before our next message
            last_message, replies, follow_ups = last_time, replies + 1, 0
            continue

        after = blocks[b + 1] if b + 1 < len(blocks) else None
        replied = bool(after and after[0] == "them" and after[1][0][0] - last_time <= reply_time)
        answer = [their_labels[i] for _, i, _ in after[1] if i in their_labels] if replied else []
        next_reaction, next_mood, next_level = summary(answer) if answer else ("NONE", 0, 0)

        moves = [our_labels[i] for _, i, _ in block if i in our_labels]
        move = next((m for m in moves if m != "OTHER"), "OTHER")
        now = max(level, 1)
        is_last_turn = b >= len(blocks) - 2
        jumped_to_win = replied and next_level == 4     # some customers skip the steps in between
        win = bought and ((is_last_turn and level == 3) or jumped_to_win)
        step_up = replied and min(next_level, 3) > now and level < 3

        row = dict(
            c=case, half=half(case), won=bought, tags=dict(known),
            L=now, ph=phase(level), react=reaction, mood=mood, nrep=replies, fu=min(follow_ups, 2),
            wait=(first_time - last_message).total_seconds() / 3600 if last_message else 0.,
            hour=first_time.hour, wday=first_time.weekday(), tries=len(rows),
            move=move, prev=previous_move, text="\n".join(text for _, _, text in block),
            rep=int(replied), n_react=next_reaction, n_mood=next_mood, up=int(win or step_up), win=int(win))
        previous_move = move
        if not replied:
            follow_ups = min(follow_ups + 1, 2)

        last_is_old_enough = end - last_time >= reply_time      # a fresh turn is left out, even with a reply
        if last_is_old_enough:
            rows.append(row)
        else:
            too_fresh += 1

    if bought and rows and last_is_old_enough and not any(r["win"] for r in rows):
        rows[-1]["win"] = rows[-1]["up"] = 1            # paid at the counter or by bank, never said so in the chat
    return rows, too_fresh


def late_details(rows, keep=()):
    """Details that look filled in after the sale ("visa file: opened"): one value holds almost only buyers, or a
    big group without buyers. They would "predict" the win perfectly and teach nothing. The owner can overrule
    this with keep_details in pack.json."""
    customers = {r["c"]: (r["tags"], bool(r.get("won"))) for r in rows}
    buyers_overall = sum(won for _, won in customers.values()) / max(1, len(customers))
    count, wins = collections.Counter(), collections.Counter()
    for tags, won in customers.values():
        for detail in tags.items():
            count[detail] += 1
            wins[detail] += won

    def only_buyers(x):
        return count[x] >= 20 and wins[x] / count[x] >= max(.6, 3 * buyers_overall)

    def no_buyers(x):
        return count[x] * buyers_overall >= 10 and wins[x] <= .1 * count[x] * buyers_overall

    return sorted({x[0] for x in count if x[0] not in keep and (only_buyers(x) or no_buyers(x))})


def tidy(rows, late=None, min_move=30, min_customers=40):
    """Open lists need a floor: "CALL.student" with too few cases becomes "CALL", and a rare customer detail
    becomes unknown. Writes the details that stay into r["atoms"] and returns them all."""
    move_count = collections.Counter(r["move"] for r in rows)
    late = late_details(rows) if late is None else late
    for r in rows:
        r["tags"] = {key: value for key, value in r["tags"].items() if key not in late}
        for field in ("move", "prev"):
            if "." in r[field] and move_count[r[field]] < min_move:
                r[field] = r[field].split(".")[0]

    customers = {r["c"]: r["tags"] for r in rows}
    count = collections.Counter(f"{key}={value}" for tags in customers.values() for key, value in tags.items())
    fewest, most = max(min_customers, .03 * len(customers)), .97 * len(customers)
    keep = {detail for detail, n in count.items() if fewest <= n <= most}
    for r in rows:
        r["atoms"] = sorted(x for x in (f"{key}={value}" for key, value in r["tags"].items()) if x in keep)
    return sorted(keep)
