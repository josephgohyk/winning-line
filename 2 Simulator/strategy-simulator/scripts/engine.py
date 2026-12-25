#!/usr/bin/env python3
"""Simulated customers, reality check, and the search for the best opening, middle game and endgame.
Customers are learned on one half of the real customers and every strategy is judged on the other half."""
import collections, hashlib, json, math, os, sys, warnings
os.environ.setdefault("OMP_NUM_THREADS", "1"); os.environ.setdefault("OPENBLAS_NUM_THREADS", "1")
warnings.filterwarnings("ignore")
from datetime import datetime, timedelta
import numpy as np, numba as nb
from sklearn.linear_model import LogisticRegression
import label as lb

PH = ("opening", "middle game", "endgame")   # level 0-1, 2, 3
CUTS = {1: [], 2: [.7], 3: [.5, .85], 4: [.4, .7, .9], 5: [.35, .6, .8, .92], 6: [.3, .5, .7, .85, .94]}
NT = 3                                        # hidden keenness levels: set by choose_levels() from the data
phase = lambda L: 0 if L <= 1 else L - 1
def half(c): return "A" if int(hashlib.sha256(("half" + c).encode()).hexdigest(), 16) % 2 else "B"

# ---------- one row per turn of ours ----------
def turns(w):
    pack = json.load(open(f"{w}/pack.json", encoding="utf-8")); U, T, _ = lb.labels(w, pack); won = set(json.load(open(f"{w}/results.json"))); H = json.load(open(f"{w}/health.json"))
    end = datetime.fromisoformat(H["end"]); days = timedelta(days=pack.get("reply_days", 3)); META = json.load(open(f"{w}/customers.json", encoding="utf-8")) if os.path.exists(f"{w}/customers.json") else {}; C = collections.defaultdict(list); [C[m["case"]].append((m, i)) for m, i in lb.walk(lb.cases(w))]; R, drop = [], 0
    for c, ms in C.items():
        blocks = []                                                                  # runs of messages from the same side; ours split at 20 h of silence
        for m, i in ms:
            t = datetime.fromisoformat(m["at"])
            if blocks and blocks[-1][0] == m["who"] and not (m["who"] == "us" and t - blocks[-1][1][-1][0] > timedelta(hours=20)): blocks[-1][1].append((t, i, m["text"]))
            else: blocks.append((m["who"], [(t, i, m["text"])]))
        L, react, mood, nrep, fu, hist, last_in, first, prev = 0, "NONE", 0, 0, 0, [], None, None, "START"; know = dict(META.get(c, {}))
        rows = []; top = max([T[i][2] for m, i in ms if m["who"] == "them" and i in T] + [0])
        for b, (who, x) in enumerate(blocks):
            if who == "them":
                q = [T[i] for _, i, _ in x if i in T]
                if q:
                    react = max(q, key=lambda z: (z[2], z[1] < 0))[0] if len(q) > 1 else q[0][0]; mood = int(np.sign(sum(z[1] for z in q))); L = max(L, min(3, max(z[2] for z in q)))
                for z in q: know.update(z[3]) if len(z) > 3 else None                # only what we knew before our next message
                last_in = x[-1][0]; nrep += 1; fu = 0; first = first or react; hist.append(mood); continue
            nx = blocks[b + 1] if b + 1 < len(blocks) else None; rep = bool(nx and nx[0] == "them" and nx[1][0][0] - x[-1][0] <= days)
            q = [T[i] for _, i, _ in nx[1] if i in T] if rep else []
            mv = [U[i] for _, i, _ in x if i in U]; m = next((z for z in mv if z != "OTHER"), "OTHER"); text = "\n".join(z for _, _, z in x)
            up = max([z[2] for z in q] + [0])
            is_last = b >= len(blocks) - 2
            win = c in won and ((is_last and L == 3) or (rep and up == 4))            # some customers jump straight to the win
            obs = end - x[-1][0] >= days                                             # never keep a fresh turn only because it got a reply
            r = dict(c=c, tags=dict(know), half=half(c), L=max(L, 1), ph=phase(L), react=react, mood=mood, nrep=nrep, fu=min(fu, 2), move=m, prev=prev, moves=mv, text=text, rep=int(rep), won=c in won, first=first,
                     wait=(x[0][0] - last_in).total_seconds() / 3600 if last_in else 0., hour=x[0][0].hour, wday=x[0][0].weekday(), at=x[0][0], pos=float(np.mean(hist)) if hist else 0., tries=len(rows),
                     n_react=(max(q, key=lambda z: (z[2], z[1] < 0))[0] if q else "NONE"), n_mood=int(np.sign(sum(z[1] for z in q))) if q else 0, up=0, inmsg="\n".join(z for _, _, z in blocks[b - 1][1]) if b and blocks[b - 1][0] == "them" else "")
            r["up"] = int(win or (rep and min(up, 3) > max(L, 1) and L < 3)); r["win"] = int(win); prev = m
            fu = min(fu + 1, 2) if not rep else fu
            if obs: rows.append(r)
            else: drop += 1
            seen_end = obs
        if c in won and rows and seen_end and not any(r["win"] for r in rows): rows[-1]["win"] = rows[-1]["up"] = 1    # paid at the counter or by bank and never said so in the chat
        R += rows
    for m in sorted({r["move"] for r in R}): pack["moves"].setdefault(m, pack["moves"].get(m.split(".")[0], "") if isinstance(pack["moves"], dict) else "")
    used = len({r["c"] for r in R if r["win"]}); late = late_details(R, pack.get("keep_details", ())); H.update(late_details=late, wins_not_used=len(won) - used, details=tidy(R, late), turns=len(R), too_fresh=drop, wins_seen=used); return R, pack, H

# ---------- fit ----------
class World:
    def __init__(s, R, moves, reacts, seed=0, w=None, l2=6.):
        s.M, s.Rx = moves, reacts; s.mi = {m: i for i, m in enumerate(moves)}; s.ri = {r: i for i, r in enumerate(reacts)}
        s.case, s.ix = np.unique([r["c"] for r in R], return_inverse=True); w = np.ones(len(s.case)) if w is None else w; W = w[s.ix]; k = W > 0
        S = np.array([[r["L"] - 1, s.ri.get(r["react"], 0), r["mood"] + 1, min(r["nrep"], 5), r["fu"]] for r in R]); A = np.array([s.mi[r["move"]] for r in R]); wt = np.array([0 if r["wait"] < 24 or r["fu"] else 1 for r in R])
        y = np.array([r["rep"] for r in R]); up = np.array([r["up"] for r in R]); X = s.x(S, A, wt); n = len(R)
        rng = np.random.default_rng(seed); fr = np.bincount(s.ix, y, len(w)) / np.maximum(np.bincount(s.ix), 1) * np.log1p(np.bincount(s.ix)) + rng.normal(0, .1, len(w)); rk = np.argsort(np.argsort(fr)) / len(w)
        Q = np.full((len(w), NT), .1); Q[np.arange(len(w)), np.digitize(rk, CUTS[NT])] = .8; f = lambda X, y, w: LogisticRegression(C=1 / l2, max_iter=200, tol=3e-3).fit(X, y, sample_weight=w)
        XX = np.concatenate([np.c_[X, s.ty(n, t)] for t in range(NT)]); act = (y == 1) | (up == 1); old = -1e18; XB = np.concatenate([np.c_[X[:, : s.base], s.ty(n, t)] for t in range(NT)]); usedA = np.unique(A); posA = np.searchsorted(usedA, A)
        for it in range(14):
            q = np.concatenate([W * Q[s.ix, t] for t in range(NT)]) + 1e-7; s.rep = f(XX, np.tile(y, NT), q); a3 = np.tile(act, NT); s.up = f(XX[a3], np.tile(up, NT)[a3], q[a3])
            if it % 2 == 0: s.staff = LogisticRegression(C=1 / l2, max_iter=60, tol=1e-2).fit(XB, np.tile(A, NT), sample_weight=q); pa = s.staff.predict_proba(XB).reshape(NT, n, -1)[:, np.arange(n), posA]
            p1 = s.rep.predict_proba(XX)[:, 1].reshape(NT, n); p2 = s.up.predict_proba(XX)[:, 1].reshape(NT, n); lp = np.log(np.where(y == 1, p1, 1 - p1)) + np.where(act, np.log(np.where(up == 1, p2, 1 - p2)), 0) + np.log(np.maximum(pa, 1e-6))
            pi = (w[:, None] * Q).sum(0) / w.sum(); G = np.stack([np.bincount(s.ix, lp[t], len(w)) for t in range(NT)], 1) + np.log(pi + 1e-9); mx = G.max(1, keepdims=True); ll = (w * (mx[:, 0] + np.log(np.exp(G - mx).sum(1)))).sum(); Q = np.exp(G - mx); Q /= Q.sum(1, keepdims=True)
            if ll - old < .5 and it > 4: break
            old = ll
        s.pi, s.Q = pi, Q; r1 = y == 1
        r3 = np.tile(r1 & k, NT); q = np.concatenate([W * Q[s.ix, t] for t in range(NT)]) + 1e-7; XU = np.c_[XX, np.tile(up == 1, NT)]; g = lambda y: LogisticRegression(C=1 / l2, max_iter=80, tol=1e-2).fit(XU[r3], np.tile(y, NT)[r3], sample_weight=q[r3])
        s.nr = g(np.array([s.ri.get(r["n_react"], 0) for r in R])); s.nm = g(np.array([r["n_mood"] + 1 for r in R])); s.slow = np.average(wt, weights=W); s.fur = np.average([r["fu"] > 0 for r in R], weights=W) / max(1e-9, 1 - np.average(y, weights=W))
        st = [i for i, r in enumerate(R) if r["tries"] == 0]; s.start = np.repeat(S[st], np.maximum(1, W[st].astype(int)), 0) if w.max() > 1 else S[st]
        g_ = lambda p: [r["win"] for r in R if r["up"] and r["L"] == p]; s.jump = [float(np.mean(g_(p) or [0])) for p in (1, 2)]
        s.sup = collections.Counter((r["ph"], r["react"], r["move"]) for r in R)
    def ty(s, n, t): m = np.zeros((n, NT), np.float32); m[:, t] = 3; return m
    def x(s, S, A, wt):
        n = len(S); oh = lambda v, k: np.eye(k, dtype=np.float32)[v]; ph = np.maximum(S[:, 0], 0); nm, nr = len(s.M), len(s.Rx)
        B = [oh(ph, 3), oh(S[:, 1], nr), oh(S[:, 2], 3), oh(S[:, 3], 6), oh(S[:, 4], 3), oh(S[:, 1] * 3 + ph, nr * 3)]; s.base = sum(b.shape[1] for b in B)
        return np.concatenate(B + [wt[:, None] * np.ones((n, 1), np.float32), oh(A, nm), oh(ph * nm + A, 3 * nm), oh(S[:, 1] * nm + A, nr * nm) * .7, oh((S[:, 4] > 0) * nm + A, 2 * nm)], 1)
    def tables(s):
        nr, nm = len(s.Rx), len(s.M); g = np.stack(np.unravel_index(np.arange(3 * nr * 3 * 6 * 3), (3, nr, 3, 6, 3)), 1); N = len(g); rep = np.zeros((NT, N, nm), np.float32); up = np.zeros_like(rep); nx = np.zeros((NT, 2, N, nm, nr), np.float32); md = np.zeros((NT, 2, N, nm, 3), np.float32)
        full = lambda m, X, k: (lambda o, p: (o.__setitem__((slice(None), m.classes_), p), o)[1])(np.zeros((len(X), k), np.float32), m.predict_proba(X))
        for a in range(nm):
            A = np.full(N, a); X = s.x(g, A, np.full(N, s.slow))
            for t in range(NT): Z = np.c_[X, s.ty(N, t)]; rep[t, :, a] = s.rep.predict_proba(Z)[:, 1]; up[t, :, a] = s.up.predict_proba(Z)[:, 1]
            for t in range(NT):
                for u in (0, 1): Z = np.c_[X, s.ty(N, t), np.full(N, u)]; nx[t, u, :, a] = full(s.nr, Z, nr); md[t, u, :, a] = full(s.nm, Z, 3)
        st = np.stack([full(s.staff, np.c_[s.x(g, np.zeros(N, int), np.zeros(N))[:, : s.base], s.ty(N, t)], nm) for t in range(NT)]); c = lambda p: np.cumsum(p, -1) / p.sum(-1, keepdims=True)
        return rep, up, c(nx), c(md), c(st), np.cumsum(s.pi).astype(np.float32), s.start.astype(np.int64), np.array([min(s.fur, 1), *s.jump])

@nb.njit(inline="always")
def pick(c, u):
    k = 0
    while k < len(c) - 1 and u > c[k]: k += 1
    return k
@nb.njit(parallel=True, fastmath=True)
def play(books, T_rep, T_up, T_nx, T_md, T_st, T_pi, starts, fur, N, seed):
    """books[b, phase, reaction, followup?] = move, or -1 = play like the staff. Returns reply1, reply5, need, ready, win, messages per customer."""
    B = len(books); nr = books.shape[2]; out = np.zeros((B, 6))
    for b in nb.prange(B):
        np.random.seed(seed * 7919 + b); o = np.zeros(6)
        for g in range(N):
            s = starts[np.random.randint(len(starts))]; L, r, m, d, f = s[0], s[1], s[2], s[3], s[4]; t = pick(T_pi, np.random.random()); n = 0; need = L >= 1; ready = L >= 2; win = False
            for k in range(30):
                q = (((L * nr + r) * 3 + m) * 6 + d) * 3 + f; a = books[b, L, r, 1 if f > 0 else 0]
                if a < 0: a = pick(T_st[t, q], np.random.random())
                o[5] += 1
                if np.random.random() < T_rep[t, q, a]:
                    n += 1; u = 1 if np.random.random() < T_up[t, q, a] else 0
                    r2 = pick(T_nx[t, u, q, a], np.random.random()); m = pick(T_md[t, u, q, a], np.random.random()); r = r2; d = min(5, d + 1); f = 0
                    if u:
                        if L < 2 and np.random.random() < fur[1 + L]: need = ready = win = True; break
                        L += 1
                        if L >= 1: need = True
                        if L == 2: ready = True
                        if L == 3: win = True; break
                else:
                    if f >= 2 or np.random.random() > fur[0]: break
                    f += 1
            o[0] += n > 0; o[1] += n >= 5; o[2] += need; o[3] += ready; o[4] += win
        out[b] = o / N
    return out

# ---------- several versions of each half ----------
def make(R, pack, versions=6, seed=0):
    moves = [m for m in pack["moves"] if any(r["move"] == m for r in R)]; reacts = ["NONE"] + [r for r in pack["reactions"] if r != "PAID"] + ["PAID"]; W = {}
    for h in "AB":
        X = [r for r in R if r["half"] == h]; n = len({r["c"] for r in X}); W[h] = []
        for v in range(versions):
            rng = np.random.default_rng(seed + v * 10 + (h == "A")); w = np.bincount(rng.integers(0, n, n), minlength=n).astype(float) if v else np.ones(n)
            W[h].append(World(X, moves, reacts, v, w).tables())
    return W, moves, reacts

def favourites(R, pack, versions=8):
    """Moves that staff keep for customers who were keen anyway. Their effect cannot be judged from old data, only with a fair test."""
    global NT; keep = NT; NT = 3                                                  # always look with three levels, or a trap could hide when the data asks for fewer
    try: f = _favourites(R, pack, versions); return {**f, **{m: f[m.split(".")[0]] for m in {r["move"] for r in R} if m not in f and m.split(".")[0] in f}}   # a flagged move flags its finer versions
    finally: NT = keep
def _favourites(R, pack, versions):
    moves = [m for m in pack["moves"] if any(r["move"] == m for r in R)]; reacts = ["NONE"] + [r for r in pack["reactions"] if r != "PAID"] + ["PAID"]; n = len({r["c"] for r in R}); o = collections.defaultdict(list)
    for v in range(versions):
        rng = np.random.default_rng(100 + v); w = World(R, moves, reacts, v, np.bincount(rng.integers(0, n, n), minlength=n).astype(float) if v else None); c = w.staff.coef_[:, -NT:] * 3; c = c - c.mean(0)
        for i, a in enumerate(w.staff.classes_): o[moves[a]].append(float(np.exp(c[i, -1] - c[i, 0])))
    return {m: float(np.median(x)) for m, x in o.items() if m != "OTHER" and len(x) == versions and np.percentile(x, 20) >= 1.3 and np.median(x) >= 1.55}   # one unlucky version may not silence the alarm

def reality(R, W, games=200_000):
    """Do simulated customers, handled like our staff do, get as far as the real ones they were NOT learned from?"""
    nr = W["A"][0][0].shape[1] // 162; staff = np.full((4, 3, nr, 2), -1, np.int64); out = []
    def real(h):
        C = collections.defaultdict(list); [C[r["c"]].append(r) for r in R if r["half"] == h]
        return np.array([[sum(r["rep"] for r in v) > 0, sum(r["rep"] for r in v) >= 5, max(r["L"] for r in v) >= 2 or any(r["up"] for r in v), max(r["L"] for r in v) >= 3 or any(r["win"] or r["up"] and r["L"] == 2 for r in v), any(r["win"] for r in v)] for v in C.values()], float)
    names = ["answered at least once", "5 or more replies", "need became clear", "ready to act", "won"]
    for h, o in (("A", "B"), ("B", "A")):
        s = np.array([play(staff, *w, games, i + 1).mean(0) for i, w in enumerate(W[h])]); x = real(o); rng = np.random.default_rng(0); bt = np.array([x[rng.integers(0, len(x), len(x))].mean(0) for _ in range(400)])
        for j, n in enumerate(names):
            d = s[0, j] - x[:, j].mean(); se = np.sqrt(bt[:, j].std() ** 2 + s[:, j].std() ** 2); out.append(dict(step=n, learned=h, simulated=float(s[0, j]), real=float(x[:, j].mean()), ok=bool(abs(d) <= 2 * se + .005), gap=float(d)))
    return out

# ---------- strategies ----------
def names_winner(plan):
    """At least one move must be Sure. With "Likely" alone, businesses where nothing works got a winner too often."""
    return any(x["move"] and x["level"] == "confirmed" for x in plan)

def banned(pack, moves):
    """Forbidden moves, with every finer version: forbidding CALL also forbids CALL.student."""
    no = set(pack.get("forbidden", [])); return no | {m for m in moves if m.split(".")[0] in no}

def search(R, W, moves, reacts, pack, seed=0, first=4000, rounds=7, games=1500, min_cases=25, skip=(), ev=None):
    """A strategy = one main move per phase, exceptions for special reactions, and a follow-up move. Learned on one half, judged on the other."""
    nr = len(reacts); C = collections.Counter(); D = collections.Counter(); F = collections.Counter()
    for r in R:
        if r["fu"]: F[r["move"]] += 1
        else: C[(r["ph"], r["move"])] += 1; D[(r["ph"], r["react"], r["move"])] += 1
    bad = banned(pack, moves) | {"OTHER"} | set(skip); opt = [[i for i, m in enumerate(moves) if C[(p, m)] >= min_cases and m not in bad] for p in range(3)]; fo = [i for i, m in enumerate(moves) if F[m] >= min_cases and m not in bad] or [next((i for i, m in enumerate(moves) if m not in bad), 0)]
    if ev:                                                                       # only play what the data supports: a proven helper if there is one, never a proven loser
        only = lambda o, p: [i for i in o if moves[i] in ev["help"][p]] or [i for i in o if moves[i] not in ev["hurt"][p]] or o
        opt = [only(o, p) for p, o in enumerate(opt)]; fo = only(fo, 3)
    ex = {(p, q): [i for i, m in enumerate(moves) if D[(p, reacts[q], m)] >= min_cases * .6 and m not in bad] for p in range(3) for q in range(nr)}; ex = {k: v for k, v in ex.items() if len(v) >= 2}
    if ev: ex = {(p, reacts.index(q)): [moves.index(m) for m in ms if m not in bad] for (p, q), ms in ev["combo"].items()}; ex = {k: v for k, v in ex.items() if v}
    keys = sorted(ex)
    must = {q: moves.index(m) for q, m in ((reacts.index(a), b) for a, b in pack.get("must_answer", {}).items()) if m in moves}
    if not any(opt): return None
    opt = [o or [-1] for o in opt]                                               # a phase without enough cases: play it as the team does today
    G = 4 + len(keys); rng = np.random.default_rng(seed); played = [0]; tried = set()
    def rnd(n):
        g = np.stack([rng.choice(o, n) for o in opt] + [rng.choice(fo, n)] + [np.where(rng.random(n) < .25, rng.choice(ex[k], n), -1) for k in keys], 1); return g
    def book(g):
        b = np.zeros((len(g), 3, nr, 2), np.int64)
        for p in range(3): b[:, p, :, 0] = g[:, p][:, None]
        b[:, :, :, 1] = g[:, 3][:, None, None]
        for j, (p, q) in enumerate(keys): b[:, p, q, 0] = np.where(g[:, 4 + j] >= 0, g[:, 4 + j], b[:, p, q, 0])
        for q, m in must.items(): b[:, :, q, 0] = m
        return b
    def run(g, h, n, sd): tried.update(map(bytes, g.astype(np.int8))); played[0] += len(g) * n * len(W[h]); return np.array([play(book(g), *w, n, sd + 31 * i) for i, w in enumerate(W[h])])
    score = lambda r: r[..., 4].mean(0) + .1 * r[..., 3].mean(0); res = {}
    for h, o in (("A", "B"), ("B", "A")):
        P = rnd(first); m = score(run(P, h, games // 2, 1)); P = P[np.argsort(-m)[:300]]; mem = {}
        for it in range(rounds):
            a, b = P[rng.integers(0, len(P), 1500)], P[rng.integers(0, len(P), 1500)]; ch = np.where(rng.random(a.shape) < .5, a, b); ch = np.where(rng.random(ch.shape) < .08, rnd(1500), ch); P = np.unique(np.concatenate([P[:150], ch]), axis=0); n = games * (1 + it // 2); m = score(run(P, h, n, 100 + it))
            for x, v in zip(map(tuple, P), m): z = mem.get(x, (0, 0)); mem[x] = ((z[0] * z[1] + v * n) / (z[1] + n), z[1] + n)
            P = P[np.argsort([-mem[tuple(x)][0] + .02 / np.sqrt(mem[tuple(x)][1] / 1000) for x in P])[:300]]
        top = P[:40]; r = run(top, h, 60_000, 900); top = top[np.argsort(-score(r))]; res[h] = dict(top=top, judged=run(top, o, 120_000, 950))
    staff = {h: np.array([play(np.full((8, 3, nr, 2), -1, np.int64), *w, 100_000, 7 + i).mean(0) for i, w in enumerate(W[h])]) for h in "AB"}
    # value of each single decision, on all versions of both halves: start from the best shared line, swap one choice
    both = np.unique(np.concatenate([res["A"]["top"], res["B"]["top"]]), axis=0); al = lambda g, n, sd: np.concatenate([run(g, "A", n, sd), run(g, "B", n, sd + 500)]); sc = al(both, 40_000, 3000); best = both[np.argmax(np.minimum(sc[: len(W["A"]), :, 4].mean(0), sc[len(W["A"]):, :, 4].mean(0)))].copy()
    base = al(best[None], 200_000, 5000)[:, 0, 4]; dec = []
    for j in range(G):
        cur = best[j]; o = (opt[j] if j < 3 else fo if j == 3 else [-1] + ex[keys[j - 4]]); alt = [a for a in o if a != cur]
        if not alt: continue
        g = np.repeat(best[None], len(alt), 0); g[:, j] = alt; v = al(g, 120_000, 5000)[..., 4]
        nm = lambda a: "same as main move" if a < 0 else moves[a]; where = PH[j] if j < 3 else "follow-up" if j == 3 else f"{PH[keys[j - 4][0]]}, after {reacts[keys[j - 4][1]]}"
        rows = sorted([(float((base - v[:, i]).mean()), int((base > v[:, i]).sum()), nm(a)) for i, a in enumerate(alt)]); dec.append(dict(where=where, move=nm(cur), next_best=rows[0][2], gain=rows[0][0], agree=rows[0][1], of=len(base), worst=rows[-1][2], worst_gap=rows[-1][0], cases=int(D[(keys[j - 4][0], reacts[keys[j - 4][1]], moves[cur])]) if j > 3 and cur >= 0 else int(C[(j, moves[cur])]) if j < 3 else int(F[moves[cur]]) if j == 3 else 0))
    sz = 1.
    for o in opt: sz *= len(o)
    sz *= len(fo)
    for k in keys: sz *= len(ex[k]) + 1
    if ev:                                                                       # how good is the reason for each choice?
        plan = []
        for j in range(G):
            m = moves[best[j]] if best[j] >= 0 else None
            if j < 4: h = ev["help"][j].get(m); plan.append(dict(where=PH[j] if j < 3 else "follow-up", move=m if h else None, level=h["level"] if h else "avoid only" if ev["hurt"][j] else "open", proof=h, avoid=sorted(ev["hurt"][j], key=lambda q: ev["hurt"][j][q]["effect"])))
            else:
                p, q = keys[j - 4]; m = max(ev["combo"][(p, reacts[q])], key=lambda q_: ev["combo"][(p, reacts[q])][q_]["low"]); h = ev["combo"][(p, reacts[q])][m]; best[j] = moves.index(m); plan.append(dict(where=PH[p], after=reacts[q], move=m, level=h["level"], proof=h, avoid=[]))
        won = names_winner(plan); fin = al(best[None], 200_000, 7000)[:, 0]
    else: plan, won, fin = None, None, al(best[None], 100_000, 7000)[:, 0]
    beat = float(np.mean(fin[:, 4] > np.concatenate([staff[h][:, 4] for h in "AB"]))); seen = np.mean([(res[h]["judged"][:, 0, 4] > staff["B" if h == "A" else "A"][:, 4]).mean() for h in "AB"]); return dict(plan=plan, winner=won, beats=float(min(beat, seen)),     # the stricter of: all versions, customers it was not learned from
                win_now=float(np.mean([staff[h][:, 4].mean() for h in "AB"])), win_line=[float(fin[:, 4].mean()), float(fin[:, 4].min()), float(fin[:, 4].max())], ready_now=float(np.mean([staff[h][:, 3].mean() for h in "AB"])), ready_line=float(fin[:, 3].mean()), moves=moves, best=[int(x) for x in best], decisions=dec, possible=sz, games=int(played[0]), strategies=len(tried), staff={h: staff[h][:, :].mean(0).tolist() for h in "AB"},
                judged={h: dict(win=float(res[h]["judged"][:, 0, 4].mean()), ready=float(res[h]["judged"][:, 0, 3].mean()), better=int((res[h]["judged"][:, 0, 4] > staff["B" if h == "A" else "A"][:, 4]).sum()), of=len(W[h]), staff=float(staff["B" if h == "A" else "A"][:, 4].mean())) for h in "AB"},
                shared=[sum(int(a == b) for a, b in zip(res["A"]["top"][0][:4], res["B"]["top"][0][:4])), 4])

# ====================== version 2: no fixed types, an open list of moves, the best move for each situation ======================
def late_details(R, keep=()):
    """Details that look filled in after the sale ("visa file: opened"): one value holds almost only buyers, or a big group without buyers.
    They would "predict" the win perfectly and teach nothing. The owner can overrule with keep_details in pack.json."""
    last = {}; [last.__setitem__(r["c"], (r["tags"], bool(r.get("won")))) for r in R]; base = sum(w for _, w in last.values()) / max(1, len(last)); n, wins = collections.Counter(), collections.Counter()
    for tags, w in last.values():
        for x in tags.items(): n[x] += 1; wins[x] += w
    only_buyers = lambda x: n[x] >= 20 and wins[x] / n[x] >= max(.6, 3 * base)
    no_buyers = lambda x: n[x] * base >= 10 and wins[x] <= .1 * n[x] * base
    return sorted({x[0] for x in n if x[0] not in keep and (only_buyers(x) or no_buyers(x))})

def tidy(R, late=None, min_move=30, min_customers=40):
    """Open lists need a floor: "CALL.student" with too few cases becomes "CALL"; a rare customer detail becomes unknown."""
    n = collections.Counter(r["move"] for r in R); late = late_details(R) if late is None else late
    for r in R:
        r["tags"] = {a: b for a, b in r["tags"].items() if a not in late}
        for f in ("move", "prev"): r[f] = r[f].split(".")[0] if "." in r[f] and n[r[f]] < min_move else r[f]
    last = {}; [last.__setitem__(r["c"], r["tags"]) for r in R]; k = collections.Counter(f"{a}={b}" for t in last.values() for a, b in t.items()); keep = {x for x, c in k.items() if c >= max(min_customers, .03 * len(last)) and c <= .97 * len(last)}
    for r in R: r["atoms"] = sorted(f"{a}={b}" for a, b in r["tags"].items() if f"{a}={b}" in keep)
    return sorted(keep)

def atoms_matrix(R, atoms): i = {a: j for j, a in enumerate(atoms)}; M = np.zeros((len(R), len(atoms)), np.float32); [M.__setitem__((k, [i[a] for a in r["atoms"]]), 1) for k, r in enumerate(R)]; return M

def choose_levels(R, moves, reacts, most=6):
    """How many hidden keenness levels does the data ask for? Learn on 3 of 4 customers, score the rest, stop when more levels do not help.
    Never under 3: with fewer, moves that staff save for keen customers look like winners. This is a safety correction, not the number of personas."""
    global NT
    cs = sorted({r["c"] for r in R}); test = {c for c in cs if int(hashlib.sha256(("k" + c).encode()).hexdigest(), 16) % 4 == 0}; tr, te = [r for r in R if r["c"] not in test], [r for r in R if r["c"] in test]; best, out = None, []
    for k in range(3, most + 1):
        NT = k; w = World(tr, moves, reacts); S, A, wt, y, up = arrays(te, w); X = w.x(S, A, wt); ix = np.unique([r["c"] for r in te], return_inverse=True)[1]; G = np.zeros((ix.max() + 1, k))
        for t in range(k):
            Z = np.c_[X, w.ty(len(te), t)]; p, u = w.rep.predict_proba(Z)[:, 1], w.up.predict_proba(Z)[:, 1]; G[:, t] = np.bincount(ix, np.log(np.where(y == 1, p, 1 - p)) + np.where((y == 1) | (up == 1), np.log(np.where(up == 1, u, 1 - u)), 0)) + np.log(w.pi[t] + 1e-9)
        m = G.max(1); ll = m + np.log(np.exp(G - m[:, None]).sum(1)); out.append(ll)
        if best is None or (ll - out[best]).mean() > (ll - out[best]).std() / np.sqrt(len(ll)): best = k - 3
        elif k - 3 >= best + 2: break
    NT = best + 3; return NT

def arrays(R, w): return (np.array([[r["L"] - 1, w.ri.get(r["react"], 0), r["mood"] + 1, min(r["nrep"], 5), r["fu"]] for r in R]), np.array([w.mi.get(r["move"], w.mi.get("OTHER", 0)) for r in R]), np.array([0 if r["wait"] < 24 or r["fu"] else 1 for r in R]), np.array([r["rep"] for r in R]), np.array([r["up"] for r in R]))

class World2(World):
    K = 2.                                                                      # few cases per detail: weaker brakes, or real differences shrink to nothing. The brake is contrast() below
    """World plus who the customer is: every known detail may change how they behave, and how they take each move."""
    def __init__(s, R, moves, reacts, atoms, seed=0, w=None):
        super().__init__(R, moves, reacts, seed, w); s.atoms = atoms; n = len(R); nm = len(moves); S, A, wt, y, up = arrays(R, s); X = s.x(S, A, wt); W = np.ones(n) if w is None else w[s.ix]; D = atoms_matrix(R, atoms); act = (y == 1) | (up == 1); ph = np.maximum(S[:, 0], 0)
        q = np.concatenate([W * s.Q[s.ix, t] for t in range(NT)]) + 1e-7; base = np.concatenate([np.c_[X, s.ty(n, t)] for t in range(NT)]); f = lambda X, y, w, C: LogisticRegression(C=C, max_iter=250, tol=3e-3).fit(X, y, sample_weight=w)
        m0 = f(np.c_[base, np.tile(D, (NT, 1))], np.tile(up, NT), q, 1 / 6); res = up - (q.reshape(NT, n) / q.reshape(NT, n).sum(0) * m0.predict_proba(np.c_[base, np.tile(D, (NT, 1))])[:, 1].reshape(NT, n)).sum(0); s.inter = []
        for p in range(3):                                                     # start broad: a detail gets its own answer to a move only when the data hints at it
            for a in range(nm):
                r0 = (ph == p) & (A == a) & (W > 0)
                for j in range(len(atoms)):
                    k = r0 & (D[:, j] > 0)
                    if k.sum() >= 15 and abs(res[k].mean()) > 1.3 * res[k].std() / np.sqrt(k.sum()): s.inter.append((p, a, j))
        I = np.stack([(ph == p) & (A == a) & (D[:, j] > 0) for p, a, j in s.inter], 1).astype(np.float32) if s.inter else np.zeros((n, 0), np.float32); E = np.tile(np.c_[D, I * s.K], (NT, 1)); Z = np.c_[base, E]; a3 = np.tile(act, NT)
        s.rep, s.up = f(Z, np.tile(y, NT), q, 1 / 6), f(Z[a3], np.tile(up, NT)[a3], q[a3], 1 / 6); s.nb = base.shape[1]
        g = collections.defaultdict(list); [g[r["c"]].append(i) for i, r in enumerate(R)]; rows = [(v[0], v[-1]) for c, v in g.items() for _ in range(1 if w is None else int(w[s.ix[v[0]]]))]; s.D = np.stack([D[[a for a, _ in rows]], D[[b for _, b in rows]]], 1); s.cust = [R[a]["c"] for a, _ in rows]; s.S0 = S[[a for a, _ in rows]]
    def tables2(s):
        rep, up, s.rep_, s.up_ = None, None, s.rep, s.up; nb = s.nb
        class Cut:                                                              # the part of the model that does not depend on who the customer is
            def __init__(c, m): c.w, c.b = m.coef_[0][:nb], m.intercept_[0]
            def predict_proba(c, X): p = 1 / (1 + np.exp(-(X @ c.w + c.b))); return np.c_[1 - p, p]
        s.rep, s.up = Cut(s.rep_), Cut(s.up_); t = World.tables(s); s.rep, s.up = s.rep_, s.up_; lg = lambda p: np.log(np.clip(p, 1e-6, 1 - 1e-6) / (1 - np.clip(p, 1e-6, 1 - 1e-6))).astype(np.float32); nd = len(s.atoms); out = []
        for m in (s.rep, s.up):
            c = m.coef_[0][nb:]; C = (s.D @ c[:nd]).astype(np.float32); TM = np.zeros((*C.shape, 3, len(s.M)), np.float32)
            for (p, a, j), v in zip(s.inter, c[nd:]): TM[:, :, p, a] += s.D[:, :, j] * v * s.K
            out += [C, TM]
        return (lg(t[0]), lg(t[1]), *t[2:6], s.S0.astype(np.int64), t[7], *out)

@nb.njit(parallel=True, fastmath=True)
def play2(book, who, fol, Zr, Zu, T_nx, T_md, T_st, T_pi, S0, fur, Cr, TMr, Cu, TMu, N, seed):
    """book[b, group of the customer (early or late), phase, reaction] = move or -1 for "as the staff do". Returns per strategy: reply, 5+, need, ready, win, messages; and win per customer row."""
    B = len(book); nr = book.shape[3]; nc = len(S0); out = np.zeros((B, 6)); per = np.zeros((B, nc)); cnt = np.zeros((B, nc))
    for b in nb.prange(B):
        np.random.seed(seed * 7919 + b); o = np.zeros(6)
        for g in range(N):
            c = np.random.randint(nc); s = S0[c]; L, r, m, d, f = s[0], s[1], s[2], s[3], s[4]; t = pick(T_pi, np.random.random()); n = 0; need = L >= 1; ready = L >= 2; win = False; late = 1 if L >= 1 else 0
            for k in range(30):
                q = (((L * nr + r) * 3 + m) * 6 + d) * 3 + f; a = fol[b] if f > 0 else book[b, who[c, late], L, r]
                if a < 0: a = pick(T_st[t, q], np.random.random())
                o[5] += 1; p = 1 / (1 + np.exp(-(Zr[t, q, a] + Cr[c, late] + TMr[c, late, L, a])))
                if np.random.random() < p:
                    n += 1; u = 1 if np.random.random() < 1 / (1 + np.exp(-(Zu[t, q, a] + Cu[c, late] + TMu[c, late, L, a]))) else 0; r2 = pick(T_nx[t, u, q, a], np.random.random()); m = pick(T_md[t, u, q, a], np.random.random()); r = r2; d = min(5, d + 1); f = 0
                    if u:
                        if L < 2 and np.random.random() < fur[1 + L]: need = ready = win = True; break
                        L += 1; late = 1
                        if L >= 1: need = True
                        if L == 2: ready = True
                        if L == 3: win = True; break
                else:
                    if f >= 2 or np.random.random() > fur[0]: break
                    f += 1
            o[0] += n > 0; o[1] += n >= 5; o[2] += need; o[3] += ready; o[4] += win; per[b, c] += win; cnt[b, c] += 1
        out[b] = o / N
    return out, per, cnt

def contrast(R, p, a, m, m0, resid):
    """For customers with detail a in phase p: does move m do better than the standard move m0? Per half and together: (difference, z)."""
    X = [i for i, r in enumerate(R) if r["ph"] == p and not r["fu"] and a in r["atoms"]]; out = {}
    for h in ("A", "B", "all"):
        u, v = ([i for i in X if R[i]["move"] == q and h in (R[i]["half"], "all")] for q in (m, m0))
        if min(len(u), len(v)) < 8: return None
        x, y = resid[u], resid[v]; d = x.mean() - y.mean(); out[h] = (float(d), float(d / np.sqrt(x.var() / len(x) + y.var() / len(y) + 1e-9)))
    return out

def personas(R, moves, reacts, line, ev, resid, skip=(), versions=2, games=40_000, seed=0):
    """Start with one line for everybody. Give a kind of customer its own move only when the data supports it AND customers simulated from each half win more with it.
    So the data decides how many personas there are: maybe none, maybe many."""
    atoms = sorted({a for r in R for a in r["atoms"]}); base = {p: line["best"][p] for p in range(3)}; fol = line["best"][3]
    combo = {}
    for (p, q), ms in ev["combo"].items(): m = max((m for m in ms if m not in skip), key=lambda m: ms[m]["low"], default=None); combo.update({(p, reacts.index(q)): (moves.index(m), ms[m]["effect"])} if m else {})
    cand = []
    for (p, a), ms in ev["persona"].items():
        for m, x in ms.items():
            if m not in skip and m in moves and moves.index(m) != base[p] and base[p] >= 0: cand.append((x["effect"], p, a, m, x))
    for (p, a), ms in ev["persona_hurt"].items():                                 # our main move fails for these people: try the next best helper
        if base[p] >= 0 and moves[base[p]] in ms:
            for m, x in ev["help"][p].items():
                if m in moves and moves.index(m) != base[p] and m not in skip and m not in ms: cand.append((x["effect"] - 5, p, a, m, dict(x, reason=f"{moves[base[p]]} fails here")))
    seen = {}; [seen.setdefault((c[1], c[2], c[3]), c) for c in sorted(cand, key=lambda c: -c[0])]; test = []
    for (p, a, m), c in seen.items():                                              # the real question: is it better than the standard move for these same people?
        k = contrast(R, p, a, m, moves[base[p]], resid)
        if k and k["A"][0] > 0 and k["B"][0] > 0: test.append((k["all"][1], c, k))
    test.sort(key=lambda t: -t[0]); tail = [2 * (1 - .5 * (1 + math.erf(t[0] / 2 ** .5))) for t in test]; ok = max([i + 1 for i, q in enumerate(tail) if q * len(seen) / (i + 1) < .1] + [0])
    cand = [(100 * k["all"][0], c[1], c[2], c[3], dict(c[4], better_than=moves[base[c[1]]], better=100 * k["all"][0], z=k["all"][1])) for _, c, k in test[:ok]][:14]
    if not atoms or not cand: return dict(rules=[], groups=1, atoms=atoms)
    W = {}
    for h in "AB":
        X = [r for r in R if r["half"] == h]; n = len({r["c"] for r in X}); W[h] = []
        for v in range(versions): rng = np.random.default_rng(seed + 50 + v * 10 + (h == "A")); W[h].append(World2(X, moves, reacts, atoms, v, np.bincount(rng.integers(0, n, n), minlength=n).astype(float) if v else None))
    T = {h: [w.tables2() for w in W[h]] for h in "AB"}; nr = len(reacts); played = [0]
    def book(rules, key):                                                          # key = which rule conditions this customer meets
        b = np.zeros((3, nr), np.int64)
        for p in range(3):
            mine = [r for r in rules if r[1] == p and r[2] in key]; r = max(mine, key=lambda r: r[0], default=None); b[p] = moves.index(r[3]) if r else base[p]
            for (q, x), (m, eff) in combo.items():
                if q == p and (r is None or eff >= r[0]): b[p, x] = m
        return b
    def run(sets, h, n, sd):
        out = []
        for i, w in enumerate(W[h]):
            keys = [[frozenset(atoms[j] for j in np.where(d > 0)[0]) for d in w.D[:, l]] for l in (0, 1)]; u = sorted({k for s in keys for k in s}, key=sorted); ix = {k: j for j, k in enumerate(u)}; who = np.stack([[ix[k] for k in s] for s in keys], 1)
            B = np.stack([np.stack([book(s, k) for k in u]) for s in sets]); o, _, _ = play2(B, who, np.full(len(sets), fol), *T[h][i], n, sd + i); played[0] += n * len(sets); out.append(o[:, 4] + .1 * o[:, 3])
        return np.array(out)
    rules, left, log = [], list(cand), []
    while left and len(rules) < 8:
        sets = [rules] + [rules + [c] for c in left]; v = {h: run(sets, h, games, 11 + 100 * len(rules)) for h in "AB"}; g = {h: v[h][:, 1:] - v[h][:, :1] for h in "AB"}
        s = (g["A"].mean(0) + g["B"].mean(0)) / 2; s[np.minimum(g["A"].mean(0), g["B"].mean(0)) < -.004] = -1; k = int(np.argmax(s)); se = np.sqrt(2 * .15 * .85 / games / versions)
        if s[k] <= 2 * se: break
        c = left.pop(k); rules.append(c); log.append(dict(gain=[float(g["A"].mean(0)[k]), float(g["B"].mean(0)[k])]))
    end = {h: run([[], rules], h, 200_000, 9000) for h in "AB"}; fin = np.concatenate([end["A"], end["B"]])
    return dict(rules=[dict(where=PH[p], who=a, move=m, effect=eff, proof=x, gain=l) for (eff, p, a, m, x), l in zip(rules, log)], groups=len({frozenset(a for _, _, a, _, _ in rules if a in r["atoms"]) for r in R}), atoms=atoms, one_line=float(fin[:, 0].mean()), own_line=float(fin[:, 1].mean()), games=int(played[0]), tried=len(cand), combo={f"{p}|{q}": [moves[m], eff] for (p, q), (m, eff) in combo.items()})

def advice(res, line, moves, reacts, atoms, L, react, fu=0):
    """The move for one situation: L = 1 opening, 2 middle game, 3 endgame."""
    if fu: return moves[line["best"][3]]
    p = L - 1; mine = max((r for r in res["rules"] if r["where"] == PH[p] and r["who"] in atoms), key=lambda r: r["effect"], default=None); c = res.get("combo", {}).get(f"{p}|{reacts.index(react)}") if react in reacts else None
    if c is None and "combo" not in res: x = next((x for x in line["plan"][4:] if x["where"] == PH[p] and x["after"] == react), None); c = [x["move"], 1e9] if x else None
    if c and (mine is None or c[1] >= mine["effect"]): return c[0]
    return mine["move"] if mine else moves[line["best"][p]]

def profiles(R, P, line, moves, reacts, pack):
    """The personas in words: every group that needs its own line, plus everybody else."""
    use = sorted({r["who"] for r in P["rules"]}); C = collections.defaultdict(list); [C[r["c"]].append(r) for r in R]; G = collections.defaultdict(list)
    for c, v in C.items(): G[frozenset(a for a in v[-1]["atoms"] if a in use)].append(v)
    out = []; allv = list(C.values()); share = lambda vs, x: sum(any(r["react"] == x or r["n_react"] == x for r in v) for v in vs) / len(vs); skip = {"NONE", "OTHER", "PAID", "READY", "THANKS"}
    for k, vs in sorted(G.items(), key=lambda g: -len(g[1])):
        if len(vs) < 20: continue
        lift = sorted(((share(vs, x) - share(allv, x), x) for x in reacts if x not in skip), reverse=True); worry = sorted(((share(vs, x), x) for x in reacts if x.startswith("WORRY") or x == "ASKS_PRICE"), reverse=True)
        out.append(dict(who=sorted(k), customers=len(vs), share=len(vs) / len(allv), win=float(np.mean([any(r["win"] for r in v) for v in vs])), replies=float(np.mean([sum(r["rep"] for r in v) for v in vs])), says=lift[0][1] if lift and lift[0][0] > .03 else None, asks=worry[0][1] if worry and worry[0][0] > .1 else None,
                        line=[dict(move=advice(P, line, moves, reacts, k, L, ""), own=any(r["where"] == PH[L - 1] and r["who"] in k and r["move"] == advice(P, line, moves, reacts, k, L, "") for r in P["rules"]), known=bool(line["plan"][L - 1]["move"]) or any(r["where"] == PH[L - 1] and r["who"] in k for r in P["rules"])) for L in (1, 2, 3)]))
    return out
