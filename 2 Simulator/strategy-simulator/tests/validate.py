"""The exam: new invented worlds with known truth. python3 validate.py study|property|null SEED [customers]  -> one json line
Harder versions: add _season, _star or _sense (see make_demo.py), or _offline (buyers never write "ready" or "paid"), for example null_star or study_offline."""
import collections, json, os, random, re, sys, tempfile
from datetime import timezone, timedelta
sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "scripts")); sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import make_demo as md, engine as e, patterns as pt, report, label as lb, numpy as np
(kind, _, extra), seed, n = sys.argv[1].partition("_"), int(sys.argv[2]), int(sys.argv[3]) if len(sys.argv) > 3 else 1800; null = kind == "null"; md.STRESS = extra if extra != "offline" else ""; assert extra in ("", "season", "star", "sense", "offline"); b = md.B["study" if null else kind]; cs = md.simulate(b, n, random.Random(seed), null=null)
if extra == "offline":
    for x in cs: x["ev"] = [(t, who, "AGREES" if c == "READY" else c) for t, who, c in x["ev"] if c != "PAID"]
w = tempfile.mkdtemp(); tz = timezone(timedelta(hours=9)); lev = dict(GIVES_INFO=2, READY=3, PAID=4); rnd = random.Random(1)
with open(f"{w}/messages.jsonl", "w") as f:
    for x in cs:
        for t, who, c in x["ev"]: f.write(json.dumps(dict(case=f"c{x['i']}", at=t.replace(tzinfo=tz).isoformat(), who=who, text=rnd.choice((b["moves"] if who == "us" else b["reacts"])[c]), name="")) + "\n")
json.dump([f"c{x['i']}" for x in cs if x["won"]], open(f"{w}/results.json", "w")); json.dump(dict(end=max(m["at"] for m in lb.messages(w))), open(f"{w}/health.json", "w"))
pack = dict(moves=b["moves"], reactions=b["reacts"], forbidden=[], reply_days=3); json.dump(pack, open(f"{w}/pack.json", "w")); T = {v: k for d in ("moves", "reacts") for k, vs in b[d].items() for v in vs}; seen = set()
with open(f"{w}/us_1.out", "w") as u, open(f"{w}/them_1.out", "w") as t:
    for m, i in lb.walk(lb.cases(w)):
        if i in seen: continue
        seen.add(i); c = T[m["text"]]; (u.write(f"{i}\t{c}\n") if m["who"] == "us" else t.write(f"{i}\t{c}\t{1 if c in ('AGREES', 'READY') else -1 if 'WORRY' in c else 0}\t{lev.get(c, 1)}\n"))
R, pack, H = e.turns(w); fav = e.favourites(R, pack); W, mv, rx = e.make(R, pack, 4); f = pt.find(R, pack, mv, rx, fav=fav, shuffles=10); ev = pt.evidence(f, rx); s = e.search(R, W, mv, rx, pack, first=1200, rounds=3, games=800, skip=fav, ev=ev); real = e.reality(R, W, 60_000)
# --- compare with the planted truth: is each claimed effect really above / below the average of that phase?
use = collections.Counter((r["ph"], r["move"]) for r in R if not r["fu"]); tru = lambda p, m: 0 if null else b["up"][p + 1].get(m, 0) + .6 * b["rep"].get(m, 0) + (.2 * b["key"][1] if p == 1 and m == b["key"][0] else 0)
avg = {p: sum(c * tru(p, m) for (q, m), c in use.items() if q == p) / max(1, sum(c for (q, _), c in use.items() if q == p)) for p in range(3)}
def judge(x):
    g = re.match(r"(opening|middle game|endgame|follow-up): (\w+)(?: right after (\w+))?", x["name"]); d = np.sign(x["effect"])
    if x["family"] == "timing": return ("more than a day" in x["name"]) == (d < 0)   # slow answers hurt in every world
    if not g or x["family"] in ("word", "style"): return False
    if g[1] == "follow-up": return bool(not null and (b["fup"].get(g[2], 0) - .3 * max(b["fup"].values())) * d > 0)
    p = e.PH.index(g[1]); v = tru(p, g[2]) - avg[p] + (b["key"][1] if not null and p == 1 and g[2] == b["key"][0] and g[3] == b["worry"] else 0); return bool(v * d > .05)
hid = f"middle game: {b['key'][0]} right after {b['worry']}"; got = [x["name"] for x in f["confirmed"]] + [x["name"] for x in f["likely"]]
def win(pol, k=12000): return 100 * np.mean([x["won"] for x in md.simulate(b, k, random.Random(99), policy=pol, null=null)])
out = dict(world=sys.argv[1], seed=seed, customers=n, wins=sum(x["won"] for x in cs), sure=len(f["confirmed"]), sure_wrong=[x["name"] for x in f["confirmed"] if not judge(x)], likely=len(f["likely"]), likely_wrong=[x["name"] for x in f["likely"] if not judge(x)], hidden="sure or likely" if hid in got else "idea" if hid in [x["name"] for x in f["ideas"]] else "missed", ideas=len(f["ideas"]), luck_ideas=round(f["luck_ideas"], 1), trap_caught=b["trap"] in fav, flagged=sorted(fav), reality=f"{sum(x['ok'] for x in real)}/{len(real)}", true_staff=round(win(None), 1))
if s:
    M = s["moves"]; g = s["best"]; keys = None
    D = {f"{x['where']}, after {x['after']}": x["move"] for x in s["plan"] if "after" in x}; main = [M[g[j]] if g[j] >= 0 else None for j in range(4)]
    def pol(L, r, fu): return main[3] if fu else (lambda m: main[L - 1] if m in (None, "same as main move") else m)(D.get(f"{e.PH[L - 1]}, after {r}"))
    k = b["key"]; best = lambda L, r, fu: (max(b["fup"], key=b["fup"].get) if max(b["fup"].values()) > 0 else None) if fu else k[0] if L == 2 and r == b["worry"] else max(b["up"][L], key=lambda m: b["up"][L][m])
    out.update(headline=dict(none="no winner", promising="promising, not proven", play="play this line")[report.verdict(dict(strategy=s, reality=real))], winner=s["winner"], beats=round(s["beats"], 2), claims=[round(100 * s["win_now"], 1), round(100 * s["win_line"][0], 1)], plan=[(x["where"], x.get("after", ""), x["move"], x["level"]) for x in s["plan"]], line=main, after_worry=D.get(f"middle game, after {b['worry']}"), true_line=round(win(pol), 1), true_best=round(win(best), 1), better=[s["judged"][h]["better"] for h in "AB"])
print(json.dumps(out))
