"""Personas: kinds of customers who need their own move. The data decides how many there are: maybe none, maybe many."""
import collections
import math

import numpy as np

from customers import World2, resample
from games import play2
from prepare import PHASES
from strategies import READY, WON

MOST_CANDIDATES, MOST_RULES = 14, 8


def contrast(rows, p, detail, move, standard, surprise):
    """For customers with this detail in phase p: does the move do better than the standard move? surprise: the result
    of each turn beyond what was expected anyway. Returns (difference, z) for each half and for all, or None."""
    here = [i for i, r in enumerate(rows) if r["ph"] == p and not r["fu"] and detail in r["atoms"]]
    out = {}
    for h in ("A", "B", "all"):
        part = [i for i in here if h in (rows[i]["half"], "all")]
        ours = surprise[[i for i in part if rows[i]["move"] == move]]
        theirs = surprise[[i for i in part if rows[i]["move"] == standard]]
        if min(len(ours), len(theirs)) < 8:
            return None
        difference = ours.mean() - theirs.mean()
        error = np.sqrt(ours.var() / len(ours) + theirs.var() / len(theirs) + 1e-9)
        out[h] = (float(difference), float(difference / error))
    return out


def ideas(ev, standard, moves, skip):
    """Every (effect, phase, detail, move, proof) worth a look, best first, each one once."""
    found = []
    for (p, detail), options in ev["persona"].items():          # a move that helps these people
        for move, proof in options.items():
            if move not in skip and move in moves and move != standard[p] and standard[p]:
                found.append((proof["effect"], p, detail, move, proof))
    for (p, detail), hurts in ev["persona_hurt"].items():       # our main move fails them: try the other helpers
        if not standard[p] or standard[p] not in hurts:
            continue
        for move, proof in ev["help"][p].items():
            if move in moves and move != standard[p] and move not in skip and move not in hurts:
                proof = dict(proof, reason=f"{standard[p]} fails here")
                found.append((proof["effect"] - 5, p, detail, move, proof))
    once = {}
    for x in sorted(found, key=lambda x: -x[0]):
        once.setdefault(x[1:4], x)
    return list(once.values())


def proven(found, rows, standard, surprise):
    """Keep ideas that beat the standard move for these same people, in both halves. Benjamini-Hochberg: of all that
    pass, about 1 in 10 may be luck."""
    tested = []
    for _, p, detail, move, proof in found:
        result = contrast(rows, p, detail, move, standard[p], surprise)
        if result and result["A"][0] > 0 and result["B"][0] > 0:
            better, z = 100 * result["all"][0], result["all"][1]
            proof = dict(proof, better_than=standard[p], better=better, z=z)
            tested.append((z, (better, p, detail, move, proof)))
    tested.sort(key=lambda t: -t[0])

    passed = 0
    for i, (z, _) in enumerate(tested, 1):
        chance = 2 * (1 - .5 * (1 + math.erf(z / 2 ** .5)))
        if chance * len(found) / i < .1:
            passed = i
    return [rule for _, rule in tested[:passed]][:MOST_CANDIDATES]


class PersonaArena:
    """Plays sets of persona rules against customers with their real details, simulated from each half."""

    def __init__(self, rows, moves, reacts, details, line, special, versions, seed):
        self.moves, self.reacts, self.details, self.special = moves, reacts, details, special
        self.main, self.follow_up = line["best"][:3], line["best"][3]
        self.games = 0
        self.worlds = {}
        for h in "AB":
            part = [r for r in rows if r["half"] == h]
            n = len({r["c"] for r in part})
            self.worlds[h] = []
            for v in range(versions):
                rng = np.random.default_rng(seed + 50 + v * 10 + (h == "A"))
                world = World2(part, moves, reacts, details, v, resample(n, rng) if v else None)
                self.worlds[h].append((world.customer_details, world.tables2()))

    def book(self, rules, details):
        """The move for every phase and reaction, for a customer with these details. The strongest effect decides."""
        book = np.zeros((3, len(self.reacts)), np.int64)
        for p in range(3):
            mine = max((r for r in rules if r[1] == p and r[2] in details), key=lambda r: r[0], default=None)
            book[p] = self.moves.index(mine[3]) if mine else self.main[p]
            for (phase, reaction), (move, effect) in self.special.items():
                if phase == p and (mine is None or effect >= mine[0]):
                    book[p, reaction] = move
        return book

    def play(self, rule_sets, h, games, seed):
        """Score per version and rule set: mostly wins, and a little credit for customers who became ready."""
        out = []
        for i, (has, tables) in enumerate(self.worlds[h]):
            kinds = [[frozenset(self.details[j] for j in np.where(d > 0)[0]) for d in has[:, time]] for time in (0, 1)]
            every_kind = sorted({k for side in kinds for k in side}, key=sorted)
            number = {k: j for j, k in enumerate(every_kind)}
            group = np.stack([[number[k] for k in side] for side in kinds], 1)
            books = np.stack([np.stack([self.book(rules, k) for k in every_kind]) for rules in rule_sets])
            results = play2(books, group, np.full(len(rule_sets), self.follow_up), *tables, games, seed + i)
            self.games += games * len(rule_sets)
            out.append(results[:, WON] + .1 * results[:, READY])
        return np.array(out)


def add_rules(arena, candidates, games, versions):
    """Add the rule that wins most, again and again, while the gain is clearly more than noise."""
    rules, gains, left = [], [], list(candidates)
    noise = np.sqrt(2 * .15 * .85 / games / versions)
    while left and len(rules) < MOST_RULES:
        sets = [rules] + [rules + [c] for c in left]
        gain = {}
        for h in "AB":
            results = arena.play(sets, h, games, 11 + 100 * len(rules))
            gain[h] = (results[:, 1:] - results[:, :1]).mean(0)
        both = (gain["A"] + gain["B"]) / 2
        both[np.minimum(gain["A"], gain["B"]) < -.004] = -1             # never at the cost of one half
        k = int(np.argmax(both))
        if both[k] <= 2 * noise:
            break
        rules.append(left.pop(k))
        gains.append(dict(gain=[float(gain["A"][k]), float(gain["B"][k])]))
    return rules, gains


def special_answers(ev, moves, reacts, skip):
    """The best allowed answer to one reaction: {(phase, reaction number): (move number, effect)}."""
    out = {}
    for (p, reaction), found in ev["combo"].items():
        move = max((m for m in found if m not in skip), key=lambda m: found[m]["low"], default=None)
        if move:
            out[(p, reacts.index(reaction))] = (moves.index(move), found[move]["effect"])
    return out


def personas(rows, moves, reacts, line, ev, surprise, skip=(), versions=2, games=40_000, seed=0):
    """Start with one line for everybody. Give a kind of customer its own move only when the data supports it AND
    customers simulated from each half win more with it."""
    details = sorted({x for r in rows for x in r["atoms"]})
    standard = [moves[i] if i >= 0 else None for i in line["best"][:3]]
    candidates = proven(ideas(ev, standard, moves, skip), rows, standard, surprise)
    if not details or not candidates:
        return dict(rules=[], groups=1, atoms=details)

    special = special_answers(ev, moves, reacts, skip)
    arena = PersonaArena(rows, moves, reacts, details, line, special, versions, seed)
    rules, gains = add_rules(arena, candidates, games, versions)
    final = np.concatenate([arena.play([[], rules], h, 200_000, 9000) for h in "AB"])
    used = {rule[2] for rule in rules}
    return dict(
        rules=[dict(where=PHASES[p], who=detail, move=move, effect=effect, proof=proof, gain=gain)
               for (effect, p, detail, move, proof), gain in zip(rules, gains)],
        groups=len({frozenset(used & set(r["atoms"])) for r in rows}),
        atoms=details,
        one_line=float(final[:, 0].mean()),
        own_line=float(final[:, 1].mean()),
        games=int(arena.games),
        tried=len(candidates),
        combo={f"{p}|{q}": [moves[move], effect] for (p, q), (move, effect) in special.items()})


def own_rule(result, p, details):
    """The strongest persona rule for a customer with these details in phase p, or None."""
    mine = (r for r in result["rules"] if r["where"] == PHASES[p] and r["who"] in details)
    return max(mine, key=lambda r: r["effect"], default=None)


def advice(result, line, moves, reacts, details, level, reaction, follow_up=0):
    """The move for one situation: level = 1 opening, 2 middle game, 3 endgame."""
    if follow_up:
        return moves[line["best"][3]]
    p = level - 1
    mine, special = own_rule(result, p, details), None
    if "combo" in result:
        if reaction in reacts:
            special = result["combo"].get(f"{p}|{reacts.index(reaction)}")
    else:                                               # no personas were simulated: the plan's exceptions decide
        special = next(([x["move"], 1e9] for x in line["plan"][4:]
                        if x["where"] == PHASES[p] and x["after"] == reaction), None)
    if special and (mine is None or special[1] >= mine["effect"]):
        return special[0]
    return mine["move"] if mine else moves[line["best"][p]]


def profiles(rows, result, line, moves, reacts, pack):
    """The personas in words: every group that needs its own line, plus everybody else."""
    used = {r["who"] for r in result["rules"]}
    customers = collections.defaultdict(list)
    for r in rows:
        customers[r["c"]].append(r)
    groups = collections.defaultdict(list)
    for turns in customers.values():
        groups[frozenset(used & set(turns[-1]["atoms"]))].append(turns)
    everyone = list(customers.values())

    def share(people, reaction):
        return sum(any(reaction in (r["react"], r["n_react"]) for r in turns) for turns in people) / len(people)

    def typical(people):
        """What they say clearly more often than the average customer."""
        ordinary = {"NONE", "OTHER", "PAID", "READY", "THANKS"}
        lift = max(((share(people, x) - share(everyone, x), x) for x in reacts if x not in ordinary), default=None)
        return lift[1] if lift and lift[0] > .03 else None

    def worry(people):
        """The price question or worry they raise most."""
        most = max(((share(people, x), x) for x in reacts if x.startswith("WORRY") or x == "ASKS_PRICE"), default=None)
        return most[1] if most and most[0] > .1 else None

    def step(kind, level):
        p = level - 1
        move = advice(result, line, moves, reacts, kind, level, "")
        own = [r for r in result["rules"] if r["where"] == PHASES[p] and r["who"] in kind]
        return dict(move=move, own=any(r["move"] == move for r in own),
                    known=bool(line["plan"][p]["move"]) or bool(own))

    return [dict(who=sorted(kind), customers=len(people), share=len(people) / len(everyone),
                 win=float(np.mean([any(r["win"] for r in turns) for turns in people])),
                 replies=float(np.mean([sum(r["rep"] for r in turns) for turns in people])),
                 says=typical(people), asks=worry(people), line=[step(kind, level) for level in (1, 2, 3)])
            for kind, people in sorted(groups.items(), key=lambda g: -len(g[1])) if len(people) >= 20]
