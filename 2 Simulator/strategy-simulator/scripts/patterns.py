"""Hidden patterns: what moves customers forward, after allowing for who they are and where they stand. Found on half A, confirmed on half B."""
import collections, re
import numpy as np
from scipy.stats import norm as N
from sklearn.linear_model import LogisticRegression
import engine as e

def expected(R, moves, reacts):
    """Chance to move forward that each turn had anyway: position, history and the hidden type (from what happened before, and from which move the staff chose)."""
    w = e.World(R, moves, reacts); n = len(R); A = np.array([w.mi[r["move"]] for r in R]); S = np.array([[r["L"] - 1, w.ri.get(r["react"], 0), r["mood"] + 1, min(r["nrep"], 5), r["fu"]] for r in R]); wt = np.array([0 if r["wait"] < 24 or r["fu"] else 1 for r in R]); X = w.x(S, A, wt); B = X[:, : w.base]
    y = np.array([r["rep"] for r in R]); up = np.array([r["up"] for r in R]); used = list(w.staff.classes_); lp = np.zeros((n, e.NT)); pa = np.zeros((n, e.NT)); full = np.zeros((n, e.NT)); base = np.zeros((n, e.NT)); XB = np.concatenate([np.c_[B, w.ty(n, t)] for t in range(e.NT)]); q = np.concatenate([w.Q[w.ix, t] for t in range(e.NT)]) + 1e-7
    case = np.array([r["c"] for r in R]); fold = np.unique(case, return_inverse=True)[1] % 5; XF = np.concatenate([np.c_[X, w.ty(n, t)] for t in range(e.NT)]); yy = np.tile(up, e.NT); ff = np.tile(fold, e.NT)
    pb, pf = np.zeros(n * e.NT), np.zeros(n * e.NT)
    for k in range(5):
        a, b = ff != k, ff == k
        pb[b] = LogisticRegression(C=.2, max_iter=150, tol=3e-3).fit(XB[a], yy[a], sample_weight=q[a]).predict_proba(XB[b])[:, 1]; pf[b] = LogisticRegression(C=.2, max_iter=150, tol=3e-3).fit(XF[a], yy[a], sample_weight=q[a]).predict_proba(XF[b])[:, 1]
    base, full = pb.reshape(e.NT, n).T, pf.reshape(e.NT, n).T
    for t in range(e.NT):
        Z = np.c_[X, w.ty(n, t)]; p1 = w.rep.predict_proba(Z)[:, 1]; p2 = w.up.predict_proba(Z)[:, 1]; act = (y == 1) | (up == 1); pa[:, t] = np.log(np.maximum(w.staff.predict_proba(np.c_[B, w.ty(n, t)])[np.arange(n), [used.index(a) for a in A]], 1e-6)); lp[:, t] = np.log(np.where(y == 1, p1, 1 - p1)) + np.where(act, np.log(np.where(up == 1, p2, 1 - p2)), 0)
    eb, ef = np.zeros(n), np.zeros(n); run = {}
    for i in range(n):                                                    # rows of one customer are in time order
        g = run.get(case[i], np.log(w.pi + 1e-9)); h = g + pa[i]; p = np.exp(h - h.max()); p /= p.sum(); eb[i] = p @ base[i]; ef[i] = p @ full[i]; run[case[i]] = h + lp[i]
    return eb, ef

WAITS = ((0, 1, "within 1 hour"), (1, 6, "after 1-6 hours"), (6, 24, "after 6-24 hours"), (24, 1e9, "after more than a day"))
def candidates(r, words):
    p = e.PH[r["ph"]]; m = r["move"]; f = "follow-up" if r["fu"] else p
    if m != "OTHER":
        yield ("move", f"{f}: {m}", f)
        if not r["fu"]: yield ("combination", f"{p}: {m} right after {r['react']}", p); yield ("sequence", f"{p}: {m} after our {r['prev']}", p)
        if not r["fu"]: yield from (("persona", f"{p}: {m} for {a}", f"{p}|{a}") for a in r.get("atoms", ()))
    if not r["fu"]:
        yield from (("who", f"customers with {a}", "all") for a in r.get("atoms", ()))
        w = next(n for a, b, n in WAITS if a <= r["wait"] < b) if r["tries"] or r["wait"] else None
        if w: yield ("timing", f"answered {w}", "all"); yield ("timing", f"{p}: answered {w}", p)
        yield ("timing", "sent at " + ("night (22-6)" if r["hour"] >= 22 or r["hour"] < 6 else "morning (6-12)" if r["hour"] < 12 else "afternoon (12-18)" if r["hour"] < 18 else "evening (18-22)"), "all"); yield ("timing", "sent at the weekend" if r["wday"] > 4 else "sent on a weekday", "all")
    t = r["text"]; yield ("style", "short message (under 80 characters)" if len(t) < 80 else "long message (over 250 characters)" if len(t) > 250 else "medium length", "all"); yield ("style", "ends with a question" if t.rstrip().endswith("?") else "no question at the end", "all")
    if t.count("?") > 1: yield ("style", "more than one question", "all")
    if re.search(r"https?://|www\.", t): yield ("style", "has a link", "all")
    for x in r["_w"] & words: yield ("word", f'our words "{x}"', "all")
def grams(t):
    o = set()
    for s in re.split(r"[\n.!?]+", t.lower()): w = re.findall(r"[^\W\d_]+(?:'\w+)?", s); o |= {x for x in w if len(x) > 3} | {" ".join(w[i:i + 2]) for i in range(len(w) - 1)}
    return o

def find(R, pack, moves, reacts, min_cases=20, shuffles=40, fav=()):
    eb, ef = expected(R, moves, reacts); up = np.array([r["up"] for r in R], float); case = np.unique([r["c"] for r in R], return_inverse=True)[1]; A = np.array([r["half"] == "A" for r in R]); fu = np.array([r["fu"] > 0 for r in R]); ph = np.array([r["ph"] for r in R])
    cw = collections.defaultdict(set)
    for i, r in enumerate(R): r["_w"] = grams(r["text"]); [cw[x].add((case[i])) for x in r["_w"]]
    words = {x for x, c in cw.items() if len(c) >= max(40, 2 * min_cases)}; G = collections.defaultdict(list); fam, where = {}, {}
    for i, r in enumerate(R):
        for k, n, w in candidates(r, words): G[n].append(i); fam[n] = k; where[n] = w
    peers = {"all": ~fu, "follow-up": fu, **{e.PH[p]: (ph == p) & ~fu for p in range(3)}}; e0, e1 = up - eb, up - ef
    def stat(x, ix):
        u = x[ix]; d = u.mean(); v = (np.bincount(case[ix], u - d) ** 2).sum() / len(ix) ** 2; return d, np.sqrt(max(v, (u - d).var() / len(ix), 1e-12))
    T = []; same = {}
    for n, ix in G.items():
        ix = np.array(sorted(set(ix))); a, b = ix[A[ix]], ix[~A[ix]]
        na, nb_ = len(set(case[a])), len(set(case[b]))
        if min(na, nb_) < min_cases:
            if fam[n] != "combination" or min(na, nb_) < 8 or na + nb_ < 30: continue
            fam[n] = "rare"                                                      # too few cases to prove anything, enough for an idea
        k = (fam[n] == "word") and ix.tobytes()
        if k and k in same: same[k]["name"] = min(same[k]["name"], n, key=len); continue
        x = e1 if fam[n] in ("word", "style") else e0; peer = peers[where[n]] if where[n] in peers else peers.setdefault(where[n], (lambda p, a: peers[p] & np.array([a in r["atoms"] for r in R]))(*where[n].split("|"))); o = np.setdiff1d(np.where(peer)[0], ix); o = o if len(o) > 20 else np.where(~fu)[0]
        def diff(x, i, j): (d1, s1), (d0, s0) = stat(x, i), stat(x, j); return d1 - d0, np.hypot(s1, s0)
        r = dict(name=n, family=fam[n], cases=len(set(case[ix])), raw=float(up[ix].mean() - up[o].mean()), ix=ix); r["all"] = diff(x, ix, o); r["A"] = diff(x, a, o[A[o]]); r["B"] = diff(x, b, o[~A[o]]); r["raw_z"] = diff(up, ix, o); T.append(r)
        if k: same[k] = r
    z = lambda t: t[0] / t[1]
    def confirmed(rows, za, zb):
        """Benjamini-Hochberg per family on half A, then same direction and p < 0.05 on half B"""
        keep = np.zeros(len(rows), bool)
        for f in {r["family"] for r in rows} - {"rare"}:
            j = np.array([i for i, r in enumerate(rows) if r["family"] == f]); p = 2 * (1 - N.cdf(np.abs(za[j]))); o = np.argsort(p); q = p[o] * len(p) / (np.arange(len(p)) + 1); q = np.minimum.accumulate(q[::-1])[::-1]; s = np.zeros(len(j), bool); s[o] = q < .1
            keep[j] = s & (za[j] * zb[j] > 0) & (np.abs(zb[j]) > 1.96)
        return keep
    def likely(rows, zz, za, zb):
        """both halves together, Benjamini-Hochberg per family, and the same direction in each half"""
        keep = np.zeros(len(rows), bool)
        for f in {r["family"] for r in rows} - {"rare"}:
            j = np.array([i for i, r in enumerate(rows) if r["family"] == f]); p = 2 * (1 - N.cdf(np.abs(zz[j]))); o = np.argsort(p); q = p[o] * len(p) / (np.arange(len(p)) + 1); q = np.minimum.accumulate(q[::-1])[::-1]; s = np.zeros(len(j), bool); s[o] = q < .1; keep[j] = s & (za[j] * zb[j] > 0)
        return keep
    za, zb, zall = (np.array([z(r[h]) for r in T]) for h in ("A", "B", "all")); keep = confirmed(T, za, zb); maybe = likely(T, zall, za, zb) & ~keep; luck2, luck3 = [], []; rng = np.random.default_rng(0); luck = []
    for _ in range(shuffles):                                            # flip the sign of each customer's results: nothing true is left
        sg = rng.choice([-1, 1], case.max() + 1)[case]; Z = []
        for h in (A, ~A, A | ~A):
            zz = []
            for r in T: x = (e1 if r["family"] in ("word", "style") else e0) * sg; d, s_ = stat(x, r["ix"][h[r["ix"]]]); zz.append(d / s_)
            Z.append(np.array(zz))
        luck.append(int(confirmed(T, *Z[:2]).sum())); luck2.append(int(likely(T, Z[2], *Z[:2]).sum())); luck3.append(sum(T[i]["family"] in ("combination", "rare") and Z[2][i] > 1.96 and Z[0][i] > 0 and Z[1][i] > 0 for i in range(len(T))))
    # a combination only counts as its own discovery when it beats what its move does anyway in that phase
    main = {r["name"]: r for r in T if r["family"] == "move"}; good, false, more, unsure, ideas = [], [], [], [], []
    for i, r in enumerate(T):
        d, s_ = r["all"]; out = dict(name=r["name"], family=r["family"], cases=r["cases"], effect=100 * d, low=100 * (d - 1.96 * s_), high=100 * (d + 1.96 * s_), half_a=100 * r["A"][0], half_b=100 * r["B"][0], raw=100 * r["raw"])
        if keep[i] or maybe[i]:
            m = main.get(re.sub(r" (right after|after our|for) .*", "", r["name"])) if r["family"] in ("combination", "sequence", "persona") else None
            if m and abs(d) < abs(m["all"][0]) + 1.64 * s_ and d * m["all"][0] > 0: out["echo_of"] = m["name"]
            mv = re.sub(r"^[^:]*: | (right after|after our|for) .*", "", r["name"]) if r["family"] in ("move", "combination", "sequence", "persona") else ""
            (unsure if mv in fav else good if keep[i] else more).append(out)
        elif r["family"] in ("combination", "rare") and z(r["all"]) > 1.96 and za[i] > 0 and zb[i] > 0 and re.sub(r"^[^:]*: | right after .*", "", r["name"]) not in fav:   # rare, so not proven: worth a real test
            m = main.get(re.sub(r" right after .*", "", r["name"]))
            if not m or d > m["all"][0] + s_: ideas.append(out)
        elif r["family"] in ("move", "combination") and abs(z(r["raw_z"])) > 3 and abs(z(r["all"])) < 1.7: false.append(out)
    more.sort(key=lambda r: -abs(r["effect"])); good.sort(key=lambda r: -abs(r["effect"])); false.sort(key=lambda r: -abs(r["raw"]))
    find.resid = e0
    return dict(tested=len(T), confirmed=good, likely=more, ideas=sorted(ideas, key=lambda r: -r["low"])[:8], cannot_judge=sorted(unsure, key=lambda r: -abs(r["effect"])), false_friends=false, luck_likely=float(np.mean(luck2)), luck_ideas=float(np.mean(luck3)), luck=float(np.mean(luck)), luck95=float(np.percentile(luck, 95)))

def evidence(f, reacts, banned=()):
    """What the search may use: moves that help or hurt per phase, and special answers to one customer reaction. Banned moves never help."""
    ev = dict(help=[{}, {}, {}, {}], hurt=[{}, {}, {}, {}], combo={})
    for level in ("confirmed", "likely", "ideas"):
        for r in f[level]:
            g = re.match(r"(opening|middle game|endgame|follow-up): ([\w.]+)(?: right after (\w+))?$", r["name"])
            if not g or r["family"] not in ("move", "combination", "rare"): continue
            if r["effect"] > 0 and g[2] in banned: continue
            p = 3 if g[1] == "follow-up" else e.PH.index(g[1]); x = dict(level=level, effect=r["effect"], low=r["low"], high=r["high"], cases=r["cases"])
            if g[3] is None: ev["help" if r["effect"] > 0 else "hurt"][p][g[2]] = x
            elif r["effect"] > 0 and "echo_of" not in r and g[3] in reacts: ev["combo"].setdefault((p, g[3]), {})[g[2]] = x
    ev["persona"], ev["persona_hurt"] = {}, {}
    for level in ("confirmed", "likely"):
        for r in f[level]:
            g = re.match(r"(opening|middle game|endgame): ([\w.]+) for (.+)$", r["name"])
            if g and r["family"] == "persona" and not (r["effect"] > 0 and g[2] in banned): ev["persona" if r["effect"] > 0 else "persona_hurt"].setdefault((e.PH.index(g[1]), g[3]), {})[g[2]] = dict(level=level, effect=r["effect"], low=r["low"], high=r["high"], cases=r["cases"], echo="echo_of" in r)
    return ev
