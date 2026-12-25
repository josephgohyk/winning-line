#!/usr/bin/env python3
"""Every different message is read once by an AI reader. This file prepares the reading lists and checks the answers.
python3 label.py export WORK_DIR            -> us_1.tsv.., them_1.tsv..  (id <tab> text ; id <tab> our previous message <tab> customer text)
python3 label.py check WORK_DIR             all answers present and valid?  us_*.out: id <tab> MOVE ; them_*.out: id <tab> REACTION <tab> mood(-1,0,1) <tab> level(0-4) <tab> details (open list, may be empty: who=parent;budget=low)
python3 label.py agree A.out B.out          two readers, same list: how often do they agree
"""
import collections, glob, hashlib, json, os, re, sys
def norm(t, name=""):
    t = t.lower()
    for w in re.findall(r"\w{3,}", name.lower()): t = re.sub(rf"\b{re.escape(w)}\b", "@", t)
    t = re.sub(r"https?://\S+|www\.\S+", "<link>", re.sub(r"\s+", " ", t)); t = re.sub(r"\d+([.,:]\d+)*", "#", t)
    return re.sub(r"^((hi|hello|hey|dear|halo)\b[ ,!]*)?(@[ ,!]*)+", "", t).strip()
hid = lambda s: hashlib.sha256(s.encode()).hexdigest()[:10]
CALL = re.compile(r"^((?:hi|hello|hey|dear|halo)\s+)?(?!(?:hi|hello|hey|yes|no|ok|okay|sure|great|thanks|good|sorry|please|well|so)\b)([A-Z][a-z]{2,14}),\s+(?=\S)", re.I)
def us_id(text, name):
    """"Ayu, here is ..." and "Hi Omar, here is ..." are the same message, also when the file has no names."""
    t = re.sub(r"\s+", " ", text).strip(); m = CALL.match(t)
    return hid("u|" + norm(t[m.end():] if m and m[2][0].isupper() else t, name))
def them_id(prev, text):
    n = norm(text); return hid("t|" + n + ("|" + norm(prev)[:60] if len(n.split()) <= 3 else ""))   # short answers ("yes") depend on what we asked
def messages(w): return [json.loads(l) for l in open(f"{w}/messages.jsonl", encoding="utf-8")]
def cases(w):
    C = collections.defaultdict(list); [C[m["case"]].append(m) for m in messages(w)]; return C
def walk(C):
    for c, ms in C.items():
        name = next((m["name"] for m in ms if m["name"]), ""); prev = ""
        for m in ms:
            m["prev"] = prev
            if m["who"] == "us": yield m, us_id(m["text"], name); prev = m["text"]
            else: yield m, them_id(prev, m["text"])
def tags(s):
    """open customer details: any key=value the reader finds worth noting"""
    return {k.strip().lower().replace(" ", "_"): v.strip().lower().replace(" ", "_") for k, _, v in (x.partition("=") for x in s.split(";")) if k.strip() and v.strip()}
def labels(w, pack):
    U, T, bad = {}, {}, []
    for f in sorted(glob.glob(f"{w}/*.out")):
        for n, l in enumerate(open(f, encoding="utf-8"), 1):
            p = l.rstrip("\n").split("\t")
            if not l.strip(): continue
            try:
                if os.path.basename(f).startswith("us_"): assert p[1].split(".")[0] in pack["moves"] and re.fullmatch(r"\w+(\.\w+)?", p[1]); U[p[0]] = p[1]      # open list: CALL.student is a finer version of CALL
                else: assert p[1] in pack["reactions"] and int(p[2]) in (-1, 0, 1) and 0 <= int(p[3]) <= 4; T[p[0]] = (p[1], int(p[2]), int(p[3]), tags(p[4]) if len(p) > 4 else {})
            except (AssertionError, IndexError, ValueError): bad.append(f"{os.path.basename(f)}:{n} {l[:60]!r}")
    return U, T, bad
if __name__ == "__main__":
    a = sys.argv
    if a[1] == "agree":
        A, B = ({p[0]: p[1:] for p in (l.rstrip("\n").split("\t") for l in open(x, encoding="utf-8")) if len(p) > 1} for x in a[2:4]); k = [i for i in A if i in B]
        for c, n in enumerate(["label", "mood", "level"][: len(A[k[0]])]): print(f"{n}: {100 * sum(A[i][c] == B[i][c] for i in k) / len(k):.0f}% of {len(k)}")
        sys.exit()
    w = a[2]; us, them = {}, {}
    for m, i in walk(cases(w)):
        if m["who"] == "us": us.setdefault(i, m["text"])
        else: them.setdefault(i, (m["prev"], m["text"]))
    if a[1] == "export":
        cut = lambda t, n: re.sub(r"\s+", " ", t)[:n]
        for nm, rows in (("us", [f"{i}\t{cut(t, 500)}" for i, t in us.items()]), ("them", [f"{i}\t{cut(p, 90)}\t{cut(t, 500)}" for i, (p, t) in them.items()])):
            for j in range(0, len(rows), 400): open(f"{w}/{nm}_{j // 400 + 1}.tsv", "w", encoding="utf-8").write("\n".join(rows[j:j + 400]) + "\n")
        print(f"different messages to read: ours {len(us)}, customers {len(them)}")
    else:
        U, T, bad = labels(w, json.load(open(f"{w}/pack.json", encoding="utf-8"))); print(f"ours {len(set(us) & set(U))}/{len(us)}, customers {len(set(them) & set(T))}/{len(them)}, invalid lines {len(bad)}", bad[:5])
        sys.exit(bool(bad or set(us) - set(U) or set(them) - set(T)))
