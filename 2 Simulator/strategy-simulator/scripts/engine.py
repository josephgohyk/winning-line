#!/usr/bin/env python3
"""Simulated customers, reality check, and the search for the best opening, middle game and endgame.
Customers are learned on one half of the real customers and every strategy is judged on the other half."""
import collections, hashlib, json, os, sys, warnings
os.environ.setdefault("OMP_NUM_THREADS", "1"); os.environ.setdefault("OPENBLAS_NUM_THREADS", "1")
warnings.filterwarnings("ignore")
from datetime import datetime, timedelta
import numpy as np, numba as nb
from sklearn.linear_model import LogisticRegression
import label as lb

PH = ("opening", "middle game", "endgame")   # level 0-1, 2, 3
NT = 3                                        # hidden customer types
phase = lambda L: 0 if L <= 1 else L - 1
def half(c): return "A" if int(hashlib.sha256(("half" + c).encode()).hexdigest(), 16) % 2 else "B"

# ---------- one row per turn of ours ----------
def turns(w):
    pack = json.load(open(f"{w}/pack.json", encoding="utf-8")); U, T, _ = lb.labels(w, pack); won = set(json.load(open(f"{w}/results.json"))); H = json.load(open(f"{w}/health.json"))
    end = datetime.fromisoformat(H["end"]); days = timedelta(days=pack.get("reply_days", 3)); C = collections.defaultdict(list); [C[m["case"]].append((m, i)) for m, i in lb.walk(lb.cases(w))]; R, drop = [], 0
    for c, ms in C.items():
        blocks = []                                                                  # runs of messages from the same side; ours split at 20 h of silence
        for m, i in ms:
            t = datetime.fromisoformat(m["at"])
            if blocks and blocks[-1][0] == m["who"] and not (m["who"] == "us" and t - blocks[-1][1][-1][0] > timedelta(hours=20)): blocks[-1][1].append((t, i, m["text"]))
            else: blocks.append((m["who"], [(t, i, m["text"])]))
        L, react, mood, nrep, fu, hist, last_in, first, prev = 0, "NONE", 0, 0, 0, [], None, None, "START"
        rows = []; top = max([T[i][2] for m, i in ms if m["who"] == "them" and i in T] + [0])
        for b, (who, x) in enumerate(blocks):
            if who == "them":
                q = [T[i] for _, i, _ in x if i in T]
                if q:
                    react = max(q, key=lambda z: (z[2], z[1] < 0))[0] if len(q) > 1 else q[0][0]; mood = int(np.sign(sum(z[1] for z in q))); L = max(L, min(3, max(z[2] for z in q)))
                last_in = x[-1][0]; nrep += 1; fu = 0; first = first or react; hist.append(mood); continue
            nx = blocks[b + 1] if b + 1 < len(blocks) else None; rep = bool(nx and nx[0] == "them" and nx[1][0][0] - x[-1][0] <= days)
            q = [T[i] for _, i, _ in nx[1] if i in T] if rep else []
            mv = [U[i] for _, i, _ in x if i in U]; m = next((z for z in mv if z != "OTHER"), "OTHER"); text = "\n".join(z for _, _, z in x)
            up = max([z[2] for z in q] + [0])
            is_last = b >= len(blocks) - 2
            win = c in won and is_last and L == 3
            obs = end - x[-1][0] >= days                                             # never keep a fresh turn only because it got a reply
            r = dict(c=c, half=half(c), L=max(L, 1), ph=phase(L), react=react, mood=mood, nrep=nrep, fu=min(fu, 2), move=m, prev=prev, moves=mv, text=text, rep=int(rep), won=c in won, first=first,
                     wait=(x[0][0] - last_in).total_seconds() / 3600 if last_in else 0., hour=x[0][0].hour, wday=x[0][0].weekday(), at=x[0][0], pos=float(np.mean(hist)) if hist else 0., tries=len(rows),
                     n_react=(max(q, key=lambda z: (z[2], z[1] < 0))[0] if q else "NONE"), n_mood=int(np.sign(sum(z[1] for z in q))) if q else 0, up=0, inmsg="\n".join(z for _, _, z in blocks[b - 1][1]) if b and blocks[b - 1][0] == "them" else "")
            r["up"] = int(win or (rep and min(up, 3) > max(L, 1) and L < 3)); r["win"] = int(win); prev = m
            fu = min(fu + 1, 2) if not rep else fu
            if obs: rows.append(r)
            else: drop += 1
        R += rows
    H.update(turns=len(R), too_fresh=drop, wins_seen=len({r["c"] for r in R if r["win"]})); return R, pack, H

# ---------- fit ----------
class World:
    def __init__(s, R, moves, reacts, seed=0, w=None, l2=6.):
        s.M, s.Rx = moves, reacts; s.mi = {m: i for i, m in enumerate(moves)}; s.ri = {r: i for i, r in enumerate(reacts)}
        s.case, s.ix = np.unique([r["c"] for r in R], return_inverse=True); w = np.ones(len(s.case)) if w is None else w; W = w[s.ix]; k = W > 0
        S = np.array([[r["L"] - 1, s.ri.get(r["react"], 0), r["mood"] + 1, min(r["nrep"], 5), r["fu"]] for r in R]); A = np.array([s.mi[r["move"]] for r in R]); wt = np.array([0 if r["wait"] < 24 or r["fu"] else 1 for r in R])
        y = np.array([r["rep"] for r in R]); up = np.array([r["up"] for r in R]); X = s.x(S, A, wt); n = len(R)
        rng = np.random.default_rng(seed); fr = np.bincount(s.ix, y, len(w)) / np.maximum(np.bincount(s.ix), 1) * np.log1p(np.bincount(s.ix)) + rng.normal(0, .1, len(w)); rk = np.argsort(np.argsort(fr)) / len(w)
        Q = np.full((len(w), NT), .1); Q[np.arange(len(w)), np.digitize(rk, [.5, .85])] = .8; f = lambda X, y, w: LogisticRegression(C=1 / l2, max_iter=200, tol=3e-3).fit(X, y, sample_weight=w)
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
        return rep, up, c(nx), c(md), c(st), np.cumsum(s.pi).astype(np.float32), s.start.astype(np.int64), float(min(s.fur, 1))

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
                        L += 1
                        if L >= 1: need = True
                        if L == 2: ready = True
                        if L == 3: win = True; break
                else:
                    if f >= 2 or np.random.random() > fur: break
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

def favourites(R, pack, versions=6):
    """Moves that staff keep for customers who were keen anyway. Their effect cannot be judged from old data, only with a fair test."""
    moves = [m for m in pack["moves"] if any(r["move"] == m for r in R)]; reacts = ["NONE"] + [r for r in pack["reactions"] if r != "PAID"] + ["PAID"]; n = len({r["c"] for r in R}); o = collections.defaultdict(list)
    for v in range(versions):
        rng = np.random.default_rng(100 + v); w = World(R, moves, reacts, v, np.bincount(rng.integers(0, n, n), minlength=n).astype(float) if v else None); c = w.staff.coef_[:, -NT:] * 3; c = c - c.mean(0)
        for i, a in enumerate(w.staff.classes_): o[moves[a]].append(float(np.exp(c[i, 2] - c[i, 0])))
    return {m: float(np.median(x)) for m, x in o.items() if m != "OTHER" and len(x) == versions and min(x) >= 1.4 and np.median(x) >= 1.6}

def reality(R, W, games=200_000):
    """Do simulated customers, handled like our staff do, get as far as the real ones they were NOT learned from?"""
    nr = W["A"][0][0].shape[1] // 162; staff = np.full((4, 3, nr, 2), -1, np.int64); out = []
    def real(h):
        C = collections.defaultdict(list); [C[r["c"]].append(r) for r in R if r["half"] == h]
        return np.array([[sum(r["rep"] for r in v) > 0, sum(r["rep"] for r in v) >= 5, max(r["L"] for r in v) >= 2 or any(r["up"] for r in v), max(r["L"] for r in v) >= 3 or any(r["up"] and r["L"] == 2 for r in v), any(r["win"] for r in v)] for v in C.values()], float)
    names = ["answered at least once", "5 or more replies", "need became clear", "ready to act", "won"]
    for h, o in (("A", "B"), ("B", "A")):
        s = np.array([play(staff, *w, games, i + 1).mean(0) for i, w in enumerate(W[h])]); x = real(o); rng = np.random.default_rng(0); bt = np.array([x[rng.integers(0, len(x), len(x))].mean(0) for _ in range(400)])
        for j, n in enumerate(names):
            d = s[0, j] - x[:, j].mean(); se = np.sqrt(bt[:, j].std() ** 2 + s[:, j].std() ** 2); out.append(dict(step=n, learned=h, simulated=float(s[0, j]), real=float(x[:, j].mean()), ok=bool(abs(d) <= 2 * se + .005), gap=float(d)))
    return out

# ---------- strategies ----------
def search(R, W, moves, reacts, pack, seed=0, first=4000, rounds=7, games=1500, min_cases=25, skip=(), ev=None):
    """A strategy = one main move per phase, exceptions for special reactions, and a follow-up move. Learned on one half, judged on the other."""
    nr = len(reacts); C = collections.Counter(); D = collections.Counter(); F = collections.Counter()
    for r in R:
        if r["fu"]: F[r["move"]] += 1
        else: C[(r["ph"], r["move"])] += 1; D[(r["ph"], r["react"], r["move"])] += 1
    bad = set(pack.get("forbidden", [])) | {"OTHER"} | set(skip); opt = [[i for i, m in enumerate(moves) if C[(p, m)] >= min_cases and m not in bad] for p in range(3)]; fo = [i for i, m in enumerate(moves) if F[m] >= min_cases and m not in bad] or [0]
    if ev:                                                                       # only play what the data supports: a proven helper if there is one, never a proven loser
        only = lambda o, p: [i for i in o if moves[i] in ev["help"][p]] or [i for i in o if moves[i] not in ev["hurt"][p]] or o
        opt = [only(o, p) for p, o in enumerate(opt)]; fo = only(fo, 3)
    ex = {(p, q): [i for i, m in enumerate(moves) if D[(p, reacts[q], m)] >= min_cases * .6 and m not in bad] for p in range(3) for q in range(nr)}; ex = {k: v for k, v in ex.items() if len(v) >= 2}
    if ev: ex = {(p, reacts.index(q)): [moves.index(m) for m in ms if m not in bad] for (p, q), ms in ev["combo"].items()}; ex = {k: v for k, v in ex.items() if v}
    keys = sorted(ex)
    must = {q: moves.index(m) for q, m in ((reacts.index(a), b) for a, b in pack.get("must_answer", {}).items()) if m in moves}
    if any(not o for o in opt): return None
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
        won = any(x["move"] for x in plan if x["level"] in ("confirmed", "likely")); fin = al(best[None], 200_000, 7000)[:, 0]
    else: plan, won, fin = None, None, al(best[None], 100_000, 7000)[:, 0]
    return dict(plan=plan, winner=won, win_now=float(np.mean([staff[h][:, 4].mean() for h in "AB"])), win_line=[float(fin[:, 4].mean()), float(fin[:, 4].min()), float(fin[:, 4].max())], ready_now=float(np.mean([staff[h][:, 3].mean() for h in "AB"])), ready_line=float(fin[:, 3].mean()), moves=moves, best=[int(x) for x in best], decisions=dec, possible=sz, games=int(played[0]), strategies=len(tried), staff={h: staff[h][:, :].mean(0).tolist() for h in "AB"},
                judged={h: dict(win=float(res[h]["judged"][:, 0, 4].mean()), ready=float(res[h]["judged"][:, 0, 3].mean()), better=int((res[h]["judged"][:, 0, 4] > staff["B" if h == "A" else "A"][:, 4]).sum()), of=len(W[h]), staff=float(staff["B" if h == "A" else "A"][:, 4].mean())) for h in "AB"},
                shared=[sum(int(a == b) for a, b in zip(res["A"]["top"][0][:4], res["B"]["top"][0][:4])), 4])
