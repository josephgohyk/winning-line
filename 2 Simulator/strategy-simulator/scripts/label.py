#!/usr/bin/env python3
"""Every different message is read once by an AI reader. This file prepares the reading lists and checks the answers.

python3 label.py export WORK_DIR        -> us_1.tsv.., them_1.tsv..
                                           id <tab> text ; id <tab> our previous message <tab> customer text
python3 label.py check WORK_DIR         all answers present and valid?
                                        us_*.out:   id <tab> MOVE
                                        them_*.out: id <tab> REACTION <tab> mood(-1,0,1) <tab> level(0-4) <tab> details
                                        (details are an open list and may be empty: who=parent;budget=low)
python3 label.py agree A.out B.out      two readers, same list: how often do they agree
"""
import collections
import glob
import hashlib
import json
import os
import re
import sys

LINES_PER_LIST = 400
GREETING = r"(?:hi|hello|hey|dear|halo)"
CALLED_BY_NAME = re.compile(
    rf"^({GREETING}\s+)?"
    r"(?!(?:hi|hello|hey|yes|no|ok|okay|sure|great|thanks|good|sorry|please|well|so)\b)"
    r"([A-Z][a-z]{2,14}),\s+(?=\S)", re.I)


# ---------- which messages are the same? ----------
def norm(text, name=""):
    """The message without names, numbers, links and greeting, so the same text to two customers is read once."""
    text = text.lower()
    for word in re.findall(r"\w{3,}", name.lower()):
        text = re.sub(rf"\b{re.escape(word)}\b", "@", text)
    text = re.sub(r"\s+", " ", text)
    text = re.sub(r"https?://\S+|www\.\S+", "<link>", text)
    text = re.sub(r"\d+([.,:]\d+)*", "#", text)
    return re.sub(rf"^({GREETING}\b[ ,!]*)?(@[ ,!]*)+", "", text).strip()


def short_hash(text):
    return hashlib.sha256(text.encode()).hexdigest()[:10]


def us_id(text, name):
    """"Ayu, here is ..." and "Hi Omar, here is ..." are the same message, also when the file has no names."""
    text = re.sub(r"\s+", " ", text).strip()
    called = CALLED_BY_NAME.match(text)
    if called and called[2][0].isupper():
        text = text[called.end():]
    return short_hash("u|" + norm(text, name))


def them_id(previous, text):
    """A short answer such as "yes" depends on what we asked, so our question is part of it."""
    text = norm(text)
    question = "|" + norm(previous)[:60] if len(text.split()) <= 3 else ""
    return short_hash("t|" + text + question)


# ---------- reading ----------
def messages(w):
    with open(f"{w}/messages.jsonl", encoding="utf-8") as f:
        return [json.loads(line) for line in f]


def cases(w):
    """Messages per customer, in time order."""
    out = collections.defaultdict(list)
    for m in messages(w):
        out[m["case"]].append(m)
    return out


def walk(chats):
    """Every message with its label id. Adds our previous message as m["prev"]."""
    for chat in chats.values():
        name = next((m["name"] for m in chat if m["name"]), "")
        previous = ""
        for m in chat:
            m["prev"] = previous
            if m["who"] == "us":
                yield m, us_id(m["text"], name)
                previous = m["text"]
            else:
                yield m, them_id(previous, m["text"])


def tags(text):
    """Open customer details: any key=value the reader finds worth noting."""
    def clean(x):
        return x.strip().lower().replace(" ", "_")

    pairs = (x.partition("=") for x in text.split(";"))
    return {clean(key): clean(value) for key, _, value in pairs if key.strip() and value.strip()}


def read_move(parts, pack):
    """Open list: CALL.student is a finer version of CALL."""
    move = parts[1]
    if move.split(".")[0] not in pack["moves"] or not re.fullmatch(r"\w+(\.\w+)?", move):
        raise ValueError(move)
    return move


def read_reaction(parts, pack):
    """(reaction, mood, level, details)"""
    reaction, mood, level = parts[1], int(parts[2]), int(parts[3])
    if reaction not in pack["reactions"] or mood not in (-1, 0, 1) or not 0 <= level <= 4:
        raise ValueError(reaction)
    return reaction, mood, level, tags(parts[4]) if len(parts) > 4 else {}


def labels(w, pack):
    """All answers: {id: move}, {id: (reaction, mood, level, details)}, and the lines that are not valid."""
    ours, theirs, bad = {}, {}, []
    for path in sorted(glob.glob(f"{w}/*.out")):
        file = os.path.basename(path)
        with open(path, encoding="utf-8") as f:
            for n, line in enumerate(f, 1):
                if not line.strip():
                    continue
                parts = line.rstrip("\n").split("\t")
                try:
                    if file.startswith("us_"):
                        ours[parts[0]] = read_move(parts, pack)
                    else:
                        theirs[parts[0]] = read_reaction(parts, pack)
                except (IndexError, ValueError):
                    bad.append(f"{file}:{n} {line[:60]!r}")
    return ours, theirs, bad


# ---------- commands ----------
def different_messages(w):
    """Each different message once: ours {id: text}, theirs {id: (our previous message, text)}."""
    ours, theirs = {}, {}
    for m, label_id in walk(cases(w)):
        if m["who"] == "us":
            ours.setdefault(label_id, m["text"])
        else:
            theirs.setdefault(label_id, (m["prev"], m["text"]))
    return ours, theirs


def export(w):
    def cut(text, n):
        return re.sub(r"\s+", " ", text)[:n]

    ours, theirs = different_messages(w)
    lists = dict(us=[f"{i}\t{cut(text, 500)}" for i, text in ours.items()],
                 them=[f"{i}\t{cut(previous, 90)}\t{cut(text, 500)}" for i, (previous, text) in theirs.items()])
    for side, lines in lists.items():
        for n, start in enumerate(range(0, len(lines), LINES_PER_LIST), 1):
            with open(f"{w}/{side}_{n}.tsv", "w", encoding="utf-8") as f:
                f.write("\n".join(lines[start:start + LINES_PER_LIST]) + "\n")
    print(f"different messages to read: ours {len(ours)}, customers {len(theirs)}")


def check(w):
    """True when every message has a valid answer."""
    with open(f"{w}/pack.json", encoding="utf-8") as f:
        our_labels, their_labels, bad = labels(w, json.load(f))
    ours, theirs = different_messages(w)
    print(f"ours {len(ours.keys() & our_labels.keys())}/{len(ours)}, "
          f"customers {len(theirs.keys() & their_labels.keys())}/{len(theirs)}, invalid lines {len(bad)}", bad[:5])
    return not (bad or ours.keys() - our_labels.keys() or theirs.keys() - their_labels.keys())


def agree(path_a, path_b):
    def read(path):
        with open(path, encoding="utf-8") as f:
            rows = (line.rstrip("\n").split("\t") for line in f)
            return {parts[0]: parts[1:] for parts in rows if len(parts) > 1}

    a, b = read(path_a), read(path_b)
    both = [i for i in a if i in b]
    for column, name in enumerate(["label", "mood", "level"][: len(a[both[0]])]):
        same = sum(a[i][column] == b[i][column] for i in both)
        print(f"{name}: {100 * same / len(both):.0f}% of {len(both)}")


if __name__ == "__main__":
    command = sys.argv[1]
    if command == "agree":
        agree(*sys.argv[2:4])
    elif command == "export":
        export(sys.argv[2])
    else:
        sys.exit(not check(sys.argv[2]))
