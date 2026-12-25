"""Version against version on the same new invented world. python3 versus.py SCRIPTS_DIR study|property|rich_study|rich_property|null|rich_null SEED [customers] -> one json line.
The world is the same for every version; an old version simply cannot see customer details or finer moves."""
import collections, json, os, random, sys, tempfile, time
from datetime import timezone, timedelta
H = os.path.dirname(os.path.abspath(__file__)); sys.path[:0] = [sys.argv[1], H]
import make_demo as md, engine as e, patterns as pt, label as lb, numpy as np
kind, seed, n = sys.argv[2], int(sys.argv[3]), int(sys.argv[4]) if len(sys.argv) > 4 else 2400; null = "null" in kind; name = "property" if "property" in kind else "study"; b = md.rich(name) if kind.startswith("rich") else md.B[name]; v2 = hasattr(e, "personas"); t0 = time.time()
cs = md.simulate(b, n, random.Random(seed), null=null); w = tempfile.mkdtemp(); tz = timezone(timedelta(hours=9)); lev = dict(GIVES_INFO=2, READY=3, PAID=4); rnd = random.Random(1); cut = (lambda m: m) if v2 else (lambda m: m.split(".")[0])
with open(f"{w}/messages.jsonl", "w") as f:
    for x in cs:
        for t, who, c in x["ev"]: f.write(json.dumps(dict(case=f"c{x['i']}", at=t.replace(tzinfo=tz).isoformat(), who=who, text=rnd.choice((b["moves"] if who == "us" else b["reacts"])[c]), name="")) + "\n")
json.dump([f"c{x['i']}" for x in cs if x["won"]], open(f"{w}/results.json", "w")); json.dump(dict(end=max(m["at"] for m in lb.messages(w))), open(f"{w}/health.json", "w")); json.dump({f"c{x['i']}": x["who"] for x in cs}, open(f"{w}/customers.json", "w"))
pack = dict(moves={cut(m): "" for m in b["moves"]}, reactions={r: "" for r in b["reacts"]}, forbidden=[], reply_days=3)
if v2: pack["moves"].update({m.split(".")[0]: "" for m in b["moves"]})
json.dump(pack, open(f"{w}/pack.json", "w")); T = {x: k for d in ("moves", "reacts") for k, xs in b[d].items() for x in xs}; seen = set()
with open(f"{w}/us_1.out", "w") as u, open(f"{w}/them_1.out", "w") as t:
    for m, i in lb.walk(lb.cases(w)):
        if i in seen: continue
        seen.add(i); c = T[m["text"]]; (u.write(f"{i}\t{cut(c)}\n") if m["who"] == "us" else t.write(f"{i}\t{c}\t{1 if c in ('AGREES', 'READY') else -1 if 'WORRY' in c else 0}\t{lev.get(c, 1)}\n"))
R, pack, _ = e.turns(w); fav = e.favourites(R, pack); mv0 = [m for m in pack["moves"] if any(r["move"] == m for r in R)]; rx0 = ["NONE"] + [r for r in pack["reactions"] if r != "PAID"] + ["PAID"]
levels = e.choose_levels(R, mv0, rx0) if v2 else 3; W, mv, rx = e.make(R, pack, 4); f = pt.find(R, pack, mv, rx, fav=fav, shuffles=8); ev = pt.evidence(f, rx); s = e.search(R, W, mv, rx, pack, first=1200, rounds=3, games=800, skip=fav, ev=ev); P = e.personas(R, mv, rx, s, ev, pt.find.resid, skip=fav) if v2 else dict(rules=[]); real = e.reality(R, W, 60_000); sec = time.time() - t0
back = {cut(m): [x for x in b["moves"] if cut(x) == cut(m)] for m in b["moves"]}; pick = random.Random(5)                # an old version says "ask the goal": staff then use either way of asking
def old(L, r, fu): return next((x["move"] for x in s["plan"][4:] if x["where"] == e.PH[L - 1] and x["after"] == r), None) or mv[s["best"][3 if fu else L - 1]] if not fu else mv[s["best"][3]]
def pol(L, r, fu, tags=frozenset()): m = e.advice(P, s, mv, rx, tags, L, r, fu) if v2 else old(L, r, fu); return pick.choice(back.get(m) or [x for x in b["moves"] if x.split(".")[0] == m])
own = b.get("own", ())
def best(L, r, fu, tags=frozenset()):
    if fu: return max(b["fup"], key=b["fup"].get) if max(b["fup"].values()) > 0 else None
    return max(b["moves"], key=lambda m: b["up"][L].get(m, 0) + .5 * b["rep"].get(m, 0) + (b["key"][1] if L == 2 and r == b["worry"] and m == b["key"][0] else 0) + sum(x for a, l, q, x in own if l == L and a in tags and m.split(".")[0] == q))
win = lambda p: round(100 * np.mean([x["won"] for x in md.simulate(b, 40000, random.Random(99), policy=p, null=null)]), 1)
real_own = lambda r: any(a == r["who"] and e.PH[l - 1] == r["where"] and q == r["move"].split(".")[0] and x > 0 for a, l, q, x in own) and not null
import re
def judge(x):                                                                    # is the claimed direction true in the planted world? None = nothing to compare with
    g = re.match(r"(opening|middle game|endgame): ([\w.]+)(?: right after (\w+)| for (\S+))?$", x["name"])
    if not g or x["family"] not in ("move", "persona", "combination"): return None
    p = e.PH.index(g[1]); A = g[4]
    def eff(m, r=None):
        vs = back.get(m) or [q for q in b["moves"] if q.split(".")[0] == m]; pr = {a: q for k, (vals, ws) in md.WHO.items() for a, q in zip([f"{k}={z}" for z in vals], ws)}; same = lambda a: A and a.split("=")[0] == A.split("=")[0]
        return 0 if null else np.mean([b["up"][p + 1].get(q, 0) + .6 * b["rep"].get(q, 0) for q in vs]) + sum(z * (float(a == A) if same(a) else pr[a]) for a, l, q, z in own if l == p + 1 and q == m.split(".")[0]) + (b["key"][1] * (1 if r == b["worry"] else .2 if r is None else 0) if p == 1 and m == b["key"][0] else 0)
    use = collections.Counter(r["move"] for r in R if not r["fu"] and r["ph"] == p and (not A or A in r.get("atoms", ()))); av = sum(c * eff(m) for m, c in use.items() if m != "OTHER") / sum(use.values()); return bool((eff(g[2], g[3]) - av) * x["effect"] > .05)
J = {l: [judge(x) for x in f[l]] for l in ("confirmed", "likely")}
per = [x for l in ("confirmed", "likely") for x in f[l] if x["family"] == "persona"]
print(json.dumps(dict(version=2 if v2 else 1, world=kind, seed=seed, winner=s["winner"], staff=win(None), line=win(pol) if s["winner"] or P["rules"] else win(None), best=win(best), levels=levels, trap=b["trap"] in fav, reality=sum(x["ok"] for x in real), sure=[J["confirmed"].count(True), J["confirmed"].count(False)], likely=[J["likely"].count(True), J["likely"].count(False)], persona_patterns=sum("echo_of" not in x for x in per), rules=[(r["where"], r["who"], r["move"], real_own(r)) for r in P["rules"]], groups=P.get("groups", 1), claims=[round(100 * s["win_now"], 1), round(100 * s["win_line"][0], 1)], seconds=round(sec))))
