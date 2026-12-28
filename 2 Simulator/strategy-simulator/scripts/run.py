#!/usr/bin/env python3
"""python3 run.py WORK_DIR   after ingest and labelling: simulate, find hidden patterns, search strategies
-> result.json and report.html"""
import json
import math
import sys
import time

import engine as e
import patterns as pt
import report

FEWEST_CUSTOMERS = 120                                  # below this, a simulation only repeats noise
STRATEGY_CUSTOMERS, STRATEGY_WINS = 400, 40             # below this, only clues and no strategy

GOAL_QUESTIONS = dict(
    result="What result do you want more of?",
    proof="How do we know it happened (which list, system or message)?",
    confirmed_by="Who confirmed this goal? Repeat it back to them and wait for a yes.",
    never='What must never be said or done to get there? If there is nothing, write "nothing".')


def goal_missing(pack):
    """The person sets the goal, not the engine. Returns what is still missing."""
    goal, forbidden = pack.get("goal") or {}, pack.get("forbidden") or []
    missing = [question for key, question in GOAL_QUESTIONS.items() if not str(goal.get(key) or "").strip()]

    if "moves" in pack:
        known = set(pack["moves"]) | {m.split(".")[0] for m in pack["moves"]}
        typos = [m for m in forbidden if m not in known]
        if typos:
            missing.append(f'"forbidden" names moves that are not in the move list: {", ".join(typos)}. '
                           "Correct the names.")

    never = str(goal.get("never") or "").strip().lower().rstrip(".")
    has_rule = never not in ("", "nothing", "none", "no")
    if has_rule and not forbidden and goal.get("never_in_moves") is not False:
        missing.append('The goal has a never-rule but no move is forbidden. Which moves break the rule? List them '
                       'under "forbidden", or write "never_in_moves": false once the person confirms that none does.')
    return missing


def first_test(rows, plan):
    """The best supported move of the plan, and how many customers a real test of it needs (80% power)."""
    strength = {"ideas": 0, "likely": 1, "confirmed": 2}
    moves = [x for x in plan if x["move"]]
    if not moves:
        return None
    x = max(moves, key=lambda x: strength[x["level"]] * 100 + x["proof"]["effect"])
    follow_up = x["where"] == "follow-up"
    today = [r["up"] for r in rows
             if (follow_up or r["ph"] == e.PH.index(x["where"])) and bool(r["fu"]) == follow_up
             and r["move"] != x["move"]]
    now = sum(today) / max(1, len(today))
    hoped = min(.95, now + max(.03, x["proof"]["effect"] / 100 * .7))
    middle = (now + hoped) / 2
    per_side = math.ceil(2 * middle * (1 - middle) * (1.96 + .84) ** 2 / (hoped - now) ** 2)
    return dict(where=x["where"], after=x.get("after"), move=x["move"], now=now, hoped=hoped, per_side=per_side)


def add_strategy(result, rows, pack, worlds, moves, reacts, log):
    """Search the best line, then the personas, and write both into the result."""
    forbidden, skip = e.banned(pack, pack["moves"]), result["favourites"]
    ev = pt.evidence(result["patterns"], reacts, forbidden)

    # First play anything that is allowed, then only what the evidence supports.
    free = e.search(rows, worlds, moves, reacts, pack, skip=skip, first=6000, rounds=4, games=500)
    log(f"free play: {free['strategies'] if free else 0:,} strategies")
    line = e.search(rows, worlds, moves, reacts, pack, skip=skip, ev=ev, first=1500, rounds=4)
    if not line:
        return
    if free:
        line["games"] += free["games"]
        line["strategies"] += free["strategies"]
        result["free_play"] = dict(best=[free["moves"][i] for i in free["best"][:4]], win=free["win_line"][0])

    own = e.personas(rows, moves, reacts, line, ev, pt.find.resid, skip={*skip, *forbidden})
    line["games"] += own.get("games", 0)
    result["strategy"] = {key: line[key] for key in (
        "plan", "winner", "beats", "win_now", "win_line", "ready_now", "ready_line", "strategies", "games",
        "possible", "judged")}
    result["personas"] = dict(rules=own["rules"], details=own["atoms"],
                              groups=e.profiles(rows, own, line, moves, reacts, pack),
                              one_line=own.get("one_line"), own_line=own.get("own_line"))
    log(f"personas: {len(result['personas']['groups'])}")
    test = first_test(rows, line["plan"])
    if test:
        result["first_test"] = test


def main(w):
    with open(f"{w}/pack.json", encoding="utf-8") as f:
        missing = goal_missing(json.load(f))
    if missing:
        sys.exit("No simulation without a goal. Ask the person first:\n- " + "\n- ".join(missing)
                 + '\nThen write the answers into pack.json under "goal".')

    started = time.time()

    def log(text):
        print(f"{text}, {time.time() - started:.0f} s", flush=True)

    rows, pack, health = e.turns(w)
    n, wins = len({r["c"] for r in rows}), health["wins_seen"]
    result = dict(pack=pack, health=health, enough=n >= STRATEGY_CUSTOMERS and wins >= STRATEGY_WINS)
    print(f"{n} customers, {len(rows)} turns, {wins} wins", flush=True)
    if health["wins_not_used"]:
        print(f"WARNING: {health['wins_not_used']} wins could not be used (no message from us, or too fresh)",
              flush=True)
    if health["late_details"]:
        print(f"WARNING: left out, looks filled in after the sale: {', '.join(health['late_details'])}. Ask the owner; "
              "if it was known before, add it to keep_details in pack.json", flush=True)

    if n < FEWEST_CUSTOMERS:
        result["stop"] = "Fewer than 120 customers with messages: a simulation would only repeat noise."
    else:
        result["levels"] = e.choose_levels(rows, *e.vocabulary(rows, pack))
        favourites = e.favourites(rows, pack)
        worlds, moves, reacts = e.make(rows, pack, 6)
        result["reality"], result["favourites"] = e.reality(rows, worlds), favourites
        log("customers built")
        result["patterns"] = pt.find(rows, pack, moves, reacts, fav=favourites)
        log(f"{result['patterns']['tested']} patterns tested")
        if result["enough"]:
            add_strategy(result, rows, pack, worlds, moves, reacts, log)

    with open(f"{w}/result.json", "w") as f:
        json.dump(result, f, indent=1, default=float)
    report.write(result, f"{w}/report.html")
    print(f"done in {time.time() - started:.0f} s: {w}/report.html")


if __name__ == "__main__":
    main(sys.argv[1])
