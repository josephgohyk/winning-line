"""Do simulated customers behave like real ones, and which strategy wins?

A strategy is a row of numbers, one choice each:
    [opening move, middle game move, endgame move, follow-up move, exception 1, exception 2, ...]
An exception is a special answer to one customer reaction in one phase, or -1 for "same as the main move".
"""
import collections

import numpy as np

from games import play
from prepare import PHASES

READY, WON = 3, 4                                       # columns of what play() returns
OTHER_HALF = {"A": "B", "B": "A"}
AS_STAFF = -1


def as_staff(copies, n_reacts):
    """Books that say: do what our team does today, in every situation."""
    return np.full((copies, 3, n_reacts, 2), AS_STAFF, np.int64)


# ---------- reality check ----------
STEPS = ("answered at least once", "5 or more replies", "need became clear", "ready to act", "won")


def steps_reached(turns):
    """How far one real customer got, in the order of STEPS."""
    replies, level = sum(r["rep"] for r in turns), max(r["L"] for r in turns)
    return [replies > 0,
            replies >= 5,
            level >= 2 or any(r["up"] for r in turns),
            level >= 3 or any(r["win"] or r["up"] and r["L"] == 2 for r in turns),
            any(r["win"] for r in turns)]


def reality(rows, worlds, games=200_000):
    """Do simulated customers, handled like our staff do, get as far as the real ones they were NOT learned from?"""
    n_reacts = worlds["A"][0].next_react.shape[-1]
    real = {}
    for h in "AB":
        turns = collections.defaultdict(list)
        for r in rows:
            if r["half"] == h:
                turns[r["c"]].append(r)
        real[h] = np.array([steps_reached(v) for v in turns.values()], float)

    checks = []
    for h, other in OTHER_HALF.items():
        simulated = np.array([play(as_staff(4, n_reacts), *world, games, i + 1).mean(0)
                              for i, world in enumerate(worlds[h])])
        x, rng = real[other], np.random.default_rng(0)
        resampled = np.array([x[rng.integers(0, len(x), len(x))].mean(0) for _ in range(400)])
        for j, step in enumerate(STEPS):
            gap = simulated[0, j] - x[:, j].mean()
            error = np.sqrt(resampled[:, j].std() ** 2 + simulated[:, j].std() ** 2)
            checks.append(dict(step=step, learned=h, simulated=float(simulated[0, j]), real=float(x[:, j].mean()),
                               ok=bool(abs(gap) <= 2 * error + .005), gap=float(gap)))
    return checks


# ---------- rules ----------
def names_winner(plan):
    """At least one move must be Sure. With "Likely" alone, businesses where nothing works got a winner too often."""
    return any(x["move"] and x["level"] == "confirmed" for x in plan)


def banned(pack, moves):
    """Forbidden moves, with every finer version: forbidding CALL also forbids CALL.student."""
    forbidden = set(pack.get("forbidden", []))
    return forbidden | {m for m in moves if m.split(".")[0] in forbidden}


class Options:
    """What the search may choose from: moves with enough cases that are allowed and, if there is evidence, not
    proven to hurt."""

    def __init__(self, rows, moves, reacts, pack, min_cases, skip, evidence):
        self.moves, self.reacts = moves, reacts
        self.main_cases, self.special_cases, self.follow_up_cases = (collections.Counter() for _ in range(3))
        for r in rows:
            if r["fu"]:
                self.follow_up_cases[r["move"]] += 1
            else:
                self.main_cases[(r["ph"], r["move"])] += 1
                self.special_cases[(r["ph"], r["react"], r["move"])] += 1

        bad = banned(pack, moves) | {"OTHER"} | set(skip)
        allowed = [i for i, m in enumerate(moves) if m not in bad]
        self.main = [[i for i in allowed if self.main_cases[(p, moves[i])] >= min_cases] for p in range(3)]
        self.follow_up = [i for i in allowed if self.follow_up_cases[moves[i]] >= min_cases] or allowed[:1] or [0]
        if evidence:
            self.main = [self._supported(options, evidence, p) for p, options in enumerate(self.main)]
            self.follow_up = self._supported(self.follow_up, evidence, 3)
            special = {(p, reacts.index(reaction)): [moves.index(m) for m in found if m not in bad]
                       for (p, reaction), found in evidence["combo"].items()}
            self.special = {key: options for key, options in special.items() if options}
        else:
            special = {(p, q): [i for i in allowed
                                if self.special_cases[(p, reacts[q], moves[i])] >= min_cases * .6]
                       for p in range(3) for q in range(len(reacts))}
            self.special = {key: options for key, options in special.items() if len(options) >= 2}

        self.exceptions = sorted(self.special)          # (phase, reaction), one per exception in a strategy
        answers = {reacts.index(reaction): move for reaction, move in pack.get("must_answer", {}).items()}
        self.must_answer = {q: moves.index(move) for q, move in answers.items() if move in moves}
        self.empty = not any(self.main)
        self.main = [options or [AS_STAFF] for options in self.main]        # too few cases: as the team does today

    def _supported(self, options, evidence, p):
        """A proven helper if there is one, and never a proven loser."""
        return ([i for i in options if self.moves[i] in evidence["help"][p]]
                or [i for i in options if self.moves[i] not in evidence["hurt"][p]]
                or options)

    def of(self, j):
        """All options for choice j of a strategy."""
        if j < 3:
            return self.main[j]
        return self.follow_up if j == 3 else [AS_STAFF] + self.special[self.exceptions[j - 4]]

    def where(self, j):
        if j < 4:
            return (*PHASES, "follow-up")[j]
        p, q = self.exceptions[j - 4]
        return f"{PHASES[p]}, after {self.reacts[q]}"

    def cases(self, j, choice):
        """How often our team already did this."""
        move = self.moves[choice]
        if j < 3:
            return int(self.main_cases[(j, move)])
        if j == 3:
            return int(self.follow_up_cases[move])
        p, q = self.exceptions[j - 4]
        return int(self.special_cases[(p, self.reacts[q], move)]) if choice >= 0 else 0

    def random(self, n, rng):
        """n random strategies. An exception is used in a quarter of them."""
        columns = [rng.choice(options, n) for options in self.main] + [rng.choice(self.follow_up, n)]
        for key in self.exceptions:
            columns.append(np.where(rng.random(n) < .25, rng.choice(self.special[key], n), AS_STAFF))
        return np.stack(columns, 1)

    def books(self, strategies):
        """Write strategies out as games.play() needs them: the move for every phase, reaction and follow-up."""
        books = np.zeros((len(strategies), 3, len(self.reacts), 2), np.int64)
        for p in range(3):
            books[:, p, :, 0] = strategies[:, p][:, None]
        books[:, :, :, 1] = strategies[:, 3][:, None, None]
        for j, (p, q) in enumerate(self.exceptions):
            choice = strategies[:, 4 + j]
            books[:, p, q, 0] = np.where(choice >= 0, choice, books[:, p, q, 0])
        for q, move in self.must_answer.items():
            books[:, :, q, 0] = move
        return books

    def possible(self):
        """How many different strategies exist."""
        total = 1.
        for options in (*self.main, self.follow_up):
            total *= len(options)
        for options in self.special.values():
            total *= len(options) + 1
        return total


class Arena:
    """Plays strategies against every version of a half, and counts the games."""

    def __init__(self, worlds, options):
        self.worlds, self.options = worlds, options
        self.games, self.tried = 0, set()

    def play(self, strategies, h, games, seed):
        """Results [version, strategy, step] on the customers of half h."""
        self.tried.update(map(bytes, strategies.astype(np.int8)))
        self.games += len(strategies) * games * len(self.worlds[h])
        books = self.options.books(strategies)
        return np.array([play(books, *world, games, seed + 31 * i) for i, world in enumerate(self.worlds[h])])

    def play_both(self, strategies, games, seed):
        return np.concatenate([self.play(strategies, "A", games, seed), self.play(strategies, "B", games, seed + 500)])

    def staff(self, h):
        """What our team reaches today, per version."""
        books = as_staff(8, len(self.options.reacts))
        return np.array([play(books, *world, 100_000, 7 + i).mean(0) for i, world in enumerate(self.worlds[h])])


# ---------- search ----------
def score(results):
    """Mostly wins, and a little credit for customers who became ready: wins alone are rare and noisy."""
    return results[..., WON].mean(0) + .1 * results[..., READY].mean(0)


def evolve(arena, h, rng, first, rounds, games):
    """Learn good strategies on half h: start random, keep the best 300, mix and change them, repeat."""
    options = arena.options
    pool = options.random(first, rng)
    pool = pool[np.argsort(-score(arena.play(pool, h, games // 2, 1)))[:300]]
    memory = {}                                         # strategy -> (average score, games), over all rounds
    for step in range(rounds):
        mothers = pool[rng.integers(0, len(pool), 1500)]
        fathers = pool[rng.integers(0, len(pool), 1500)]
        children = np.where(rng.random(mothers.shape) < .5, mothers, fathers)
        children = np.where(rng.random(children.shape) < .08, options.random(1500, rng), children)
        pool = np.unique(np.concatenate([pool[:150], children]), axis=0)

        n = games * (1 + step // 2)
        for strategy, new in zip(map(tuple, pool), score(arena.play(pool, h, n, 100 + step))):
            average, played = memory.get(strategy, (0, 0))
            memory[strategy] = ((average * played + new * n) / (played + n), played + n)

        def trusted_score(strategy):                    # a high score from few games may be luck: rank it lower
            average, played = memory[tuple(strategy)]
            return average - .02 / np.sqrt(played / 1000)

        pool = pool[np.argsort([-trusted_score(x) for x in pool])[:300]]

    top = pool[:40]
    return top[np.argsort(-score(arena.play(top, h, 60_000, 900)))]


def best_shared(arena, top):
    """Of the best strategies of both halves: the one that does well even in the half where it does worst."""
    both = np.unique(np.concatenate([top["A"], top["B"]]), axis=0)
    results = arena.play_both(both, 40_000, 3000)[:, :, WON]
    versions = len(arena.worlds["A"])
    worst = np.minimum(results[:versions].mean(0), results[versions:].mean(0))
    return both[np.argmax(worst)].copy()


def value_of_choices(arena, best):
    """What is each single choice worth? Swap it for every alternative and compare, on all versions of both halves."""
    options, moves = arena.options, arena.options.moves
    base = arena.play_both(best[None], 200_000, 5000)[:, 0, WON]

    def label(choice):
        return "same as main move" if choice < 0 else moves[choice]

    decisions = []
    for j in range(len(best)):
        others = [x for x in options.of(j) if x != best[j]]
        if not others:
            continue
        swapped = np.repeat(best[None], len(others), 0)
        swapped[:, j] = others
        wins = arena.play_both(swapped, 120_000, 5000)[..., WON]
        rows = sorted((float((base - wins[:, i]).mean()), int((base > wins[:, i]).sum()), label(x))
                      for i, x in enumerate(others))
        closest, furthest = rows[0], rows[-1]
        decisions.append(dict(
            where=options.where(j), move=label(best[j]), next_best=closest[2], gain=closest[0], agree=closest[1],
            of=len(base), worst=furthest[2], worst_gap=furthest[0], cases=options.cases(j, best[j])))
    return decisions


def explain(options, best, evidence):
    """The plan: every choice with the evidence behind it. A choice without a proven helper stays open.
    Exceptions use the move with the strongest evidence, so this can change best."""
    plan = []
    for j in range(4):
        move = options.moves[best[j]] if best[j] >= 0 else None
        proof, hurt = evidence["help"][j].get(move), evidence["hurt"][j]
        level = proof["level"] if proof else "avoid only" if hurt else "open"
        plan.append(dict(where=options.where(j), move=move if proof else None, level=level, proof=proof,
                         avoid=sorted(hurt, key=lambda m: hurt[m]["effect"])))
    for j, (p, q) in enumerate(options.exceptions, 4):
        found = evidence["combo"][(p, options.reacts[q])]
        move = max(found, key=lambda m: found[m]["low"])
        best[j] = options.moves.index(move)
        plan.append(dict(where=PHASES[p], after=options.reacts[q], move=move, level=found[move]["level"],
                         proof=found[move], avoid=[]))
    return plan


def search(rows, worlds, moves, reacts, pack, seed=0, first=4000, rounds=7, games=1500, min_cases=25, skip=(),
           ev=None):
    """Find the best strategy: learned on one half, judged on the other. skip: moves we cannot judge.
    ev: what the data supports (patterns.evidence). Without it, any allowed move may be played."""
    options = Options(rows, moves, reacts, pack, min_cases, skip, ev)
    if options.empty:
        return None
    arena, rng = Arena(worlds, options), np.random.default_rng(seed)

    top, judged = {}, {}
    for h, other in OTHER_HALF.items():
        top[h] = evolve(arena, h, rng, first, rounds, games)
        judged[h] = arena.play(top[h], other, 120_000, 950)[:, 0]           # the winner, on customers it never saw
    staff = {h: arena.staff(h) for h in "AB"}

    best = best_shared(arena, top)
    decisions = value_of_choices(arena, best)
    plan = explain(options, best, ev) if ev else None
    final = arena.play_both(best[None], 200_000 if ev else 100_000, 7000)[:, 0]

    better = {h: judged[h][:, WON] > staff[OTHER_HALF[h]][:, WON] for h in "AB"}
    beats_all = np.mean(final[:, WON] > np.concatenate([staff["A"][:, WON], staff["B"][:, WON]]))
    beats_unseen = np.mean([better[h].mean() for h in "AB"])

    def today(step):
        return float(np.mean([staff[h][:, step].mean() for h in "AB"]))

    wins = final[:, WON]
    return dict(
        plan=plan,
        winner=names_winner(plan) if ev else None,
        beats=float(min(beats_all, beats_unseen)),      # the stricter of the two
        win_now=today(WON),
        win_line=[float(wins.mean()), float(wins.min()), float(wins.max())],
        ready_now=today(READY),
        ready_line=float(final[:, READY].mean()),
        moves=moves,
        best=[int(x) for x in best],
        decisions=decisions,
        possible=options.possible(),
        games=int(arena.games),
        strategies=len(arena.tried),
        staff={h: staff[h].mean(0).tolist() for h in "AB"},
        judged={h: dict(win=float(judged[h][:, WON].mean()), ready=float(judged[h][:, READY].mean()),
                        better=int(better[h].sum()), of=len(worlds[h]),
                        staff=float(staff[OTHER_HALF[h]][:, WON].mean())) for h in "AB"},
        shared=[sum(int(a == b) for a, b in zip(top["A"][0][:4], top["B"][0][:4])), 4])
