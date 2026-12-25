#!/usr/bin/env python3
"""python3 run.py WORK_DIR   after ingest and labelling: simulate, find hidden patterns, search strategies -> result.json and report.html"""
import json, math, sys, time
import engine as e, patterns as pt, report

def main(w):
    t0 = time.time(); R, pack, H = e.turns(w); wins, n = H["wins_seen"], len({r["c"] for r in R}); res = dict(pack=pack, health=H)
    res["enough"] = n >= 400 and wins >= 40; print(f"{n} customers, {len(R)} turns, {wins} wins", flush=True)
    if n < 120: res["stop"] = "Fewer than 120 customers with messages: a simulation would only repeat noise."
    else:
        fav = e.favourites(R, pack); W, mv, rx = e.make(R, pack, 6); res["reality"] = e.reality(R, W); res["favourites"] = fav; print(f"customers built, {time.time() - t0:.0f} s", flush=True)
        f = pt.find(R, pack, mv, rx, fav=fav); res["patterns"] = f; print(f"{f['tested']} patterns tested, {time.time() - t0:.0f} s", flush=True)
        if res["enough"]:
            free = e.search(R, W, mv, rx, pack, skip=fav, first=6000, rounds=4, games=500)             # play anything that is allowed
            print(f"free play: {free['strategies'] if free else 0:,} strategies, {time.time() - t0:.0f} s", flush=True)
            s = e.search(R, W, mv, rx, pack, skip=fav, ev=pt.evidence(f, rx), first=1500, rounds=4)   # then only what the evidence supports
            if s:
                if free: s["games"] += free["games"]; s["strategies"] += free["strategies"]; res["free_play"] = dict(best=[mv_ for mv_ in (free["moves"][i] for i in free["best"][:4])], win=free["win_line"][0])
                res["strategy"] = {k: s[k] for k in ("plan", "winner", "win_now", "win_line", "ready_now", "ready_line", "strategies", "games", "possible", "judged")}
                x = next((p for p in sorted((p for p in s["plan"] if p["move"]), key=lambda p: -{"ideas": 0, "likely": 1, "confirmed": 2}[p["level"]] * 100 - p["proof"]["effect"])), None)
                if x:                                                                   # how many customers a real test of the first change needs (80% power)
                    rows = [r for r in R if r["ph"] == (e.PH.index(x["where"]) if x["where"] in e.PH else r["ph"]) and bool(r["fu"]) == (x["where"] == "follow-up") and r["move"] != x["move"]]; a = sum(r["up"] for r in rows) / max(1, len(rows)); b = min(.95, a + max(.03, x["proof"]["effect"] / 100 * .7)); m = (a + b) / 2
                    res["first_test"] = dict(where=x["where"], after=x.get("after"), move=x["move"], now=a, hoped=b, per_side=math.ceil(2 * m * (1 - m) * (1.96 + .84) ** 2 / (b - a) ** 2))
    json.dump(res, open(f"{w}/result.json", "w"), indent=1, default=float); report.write(res, f"{w}/report.html"); print(f"done in {time.time() - t0:.0f} s: {w}/report.html")
if __name__ == "__main__": main(sys.argv[1])
