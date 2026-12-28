"""Simulated customers: models of whether a customer answers, moves forward, and what they say next.

Every customer has a hidden keenness level that nobody wrote down. Staff treat keen customers differently, so
ignoring it makes the moves they save for keen people look brilliant. It is estimated with EM: guess each
customer's keenness, fit the models, improve the guess, repeat.
"""
import collections
import hashlib
import os
import warnings
from typing import NamedTuple

os.environ.setdefault("OMP_NUM_THREADS", "1")           # before numpy: the games already use every core
os.environ.setdefault("OPENBLAS_NUM_THREADS", "1")
warnings.filterwarnings("ignore")
import numpy as np
from sklearn.linear_model import LogisticRegression

LEVELS = 3                  # hidden keenness levels: set by choose_levels() from the data
FIRST_GUESS = {             # where to cut the customers, from least to most responsive, for the first guess
    1: [], 2: [.7], 3: [.5, .85], 4: [.4, .7, .9], 5: [.35, .6, .8, .92], 6: [.3, .5, .7, .85, .94]}
TINY = 1e-7


class Tables(NamedTuple):
    """Everything a game needs, worked out in advance for every situation. Order matters: games.play(books, *tables).
    c. = cumulative chances, so one random number picks the outcome."""
    reply: np.ndarray           # [keenness, situation, move] chance of an answer
    progress: np.ndarray        # [keenness, situation, move] chance to move forward, given an answer
    next_react: np.ndarray      # [keenness, moved forward?, situation, move, reaction] c.
    next_mood: np.ndarray       # [keenness, moved forward?, situation, move, mood] c.
    staff: np.ndarray           # [keenness, situation, move] what our team does today, c.
    keenness: np.ndarray        # share of customers per keenness level, c.
    starts: np.ndarray          # first situations of real customers, to start games from
    chances: np.ndarray         # follow up after silence; jump to a win from the opening; from the middle game


class PersonalTables(NamedTuple):
    """Tables plus what each real customer's details change. For games.play2. Reply and progress are log-odds here."""
    reply: np.ndarray
    progress: np.ndarray
    next_react: np.ndarray
    next_mood: np.ndarray
    staff: np.ndarray
    keenness: np.ndarray
    starts: np.ndarray
    chances: np.ndarray
    reply_person: np.ndarray            # [customer, early or late]
    reply_person_move: np.ndarray       # [customer, early or late, phase, move]
    progress_person: np.ndarray
    progress_person_move: np.ndarray


def one_hot(values, size):
    return np.eye(size, dtype=np.float32)[values]


def log_odds(p):
    p = np.clip(p, 1e-6, 1 - 1e-6)
    return np.log(p / (1 - p)).astype(np.float32)


def all_columns(model, X, size):
    """predict_proba with a column for every class, also those the model never saw."""
    out = np.zeros((len(X), size), np.float32)
    out[:, model.classes_] = model.predict_proba(X)
    return out


def log_likelihood(replied, progressed, p_reply, p_progress):
    """How well the chances explain what happened. Progress only counts when the customer did something."""
    active = (replied == 1) | (progressed == 1)
    reply = np.log(np.where(replied == 1, p_reply, 1 - p_reply))
    return reply + np.where(active, np.log(np.where(progressed == 1, p_progress, 1 - p_progress)), 0)


class World:
    """Simulated customers learned from the given rows. weights: how often each customer counts (resampling)."""

    def __init__(self, rows, moves, reacts, seed=0, weights=None, brake=6.):
        self.moves, self.reacts = moves, reacts
        self.move_index = {m: i for i, m in enumerate(moves)}
        self.react_index = {r: i for i, r in enumerate(reacts)}
        customers, self.customer = np.unique([r["c"] for r in rows], return_inverse=True)
        weights = np.ones(len(customers)) if weights is None else weights
        self.row_weight = weights[self.customer]
        self.C = 1 / brake

        state, move, slow, replied, progressed = self.arrays(rows)
        X = self.features(state, move, slow)
        self._first_guess(replied, len(customers), seed)
        self._learn(X, move, replied, progressed, weights)
        self._learn_next_message(X, rows, replied, progressed)

        self.slow_share = np.average(slow, weights=self.row_weight)
        followed_up = np.average([r["fu"] > 0 for r in rows], weights=self.row_weight)
        self.follow_up_chance = followed_up / max(1e-9, 1 - np.average(replied, weights=self.row_weight))
        first = [i for i, r in enumerate(rows) if r["tries"] == 0]
        self.starts = state[first]
        if weights.max() > 1:
            self.starts = np.repeat(self.starts, np.maximum(1, self.row_weight[first].astype(int)), 0)
        self.jump_chance = [
            float(np.mean([r["win"] for r in rows if r["up"] and r["L"] == level] or [0])) for level in (1, 2)]

    # ---------- rows -> numbers ----------
    def arrays(self, rows):
        """state (level, reaction, mood, replies so far, follow-ups), move, slow answer?, replied?, moved forward?"""
        state = np.array([[r["L"] - 1, self.react_index.get(r["react"], 0), r["mood"] + 1, min(r["nrep"], 5), r["fu"]]
                          for r in rows])
        other = self.move_index.get("OTHER", 0)
        move = np.array([self.move_index.get(r["move"], other) for r in rows])
        slow = np.array([0 if r["wait"] < 24 or r["fu"] else 1 for r in rows])
        return state, move, slow, np.array([r["rep"] for r in rows]), np.array([r["up"] for r in rows])

    def features(self, state, move, slow):
        """Model columns. The first self.n_state of them describe the situation, before we choose a move."""
        n_moves, n_reacts = len(self.moves), len(self.reacts)
        level, react, mood, replies, follow_ups = state.T
        level = np.maximum(level, 0)
        situation = [one_hot(level, 3), one_hot(react, n_reacts), one_hot(mood, 3), one_hot(replies, 6),
                     one_hot(follow_ups, 3), one_hot(react * 3 + level, n_reacts * 3)]
        self.n_state = sum(block.shape[1] for block in situation)
        choice = [slow[:, None] * np.ones((len(state), 1), np.float32),
                  one_hot(move, n_moves),
                  one_hot(level * n_moves + move, 3 * n_moves),
                  one_hot(react * n_moves + move, n_reacts * n_moves) * .7,
                  one_hot((follow_ups > 0) * n_moves + move, 2 * n_moves)]
        return np.concatenate(situation + choice, 1)

    @staticmethod
    def with_level(X, level):
        """X plus columns that say: suppose these customers have this keenness level."""
        columns = np.zeros((len(X), LEVELS), np.float32)
        columns[:, level] = 3
        return np.c_[X, columns]

    def every_level(self, X):
        """The rows once per keenness level. Their weights say how likely each level is."""
        return np.concatenate([self.with_level(X, level) for level in range(LEVELS)])

    def level_weights(self, row_weight=None):
        """How much each row counts at each keenness level, in the order of every_level()."""
        row_weight = self.row_weight if row_weight is None else row_weight
        return np.concatenate([row_weight * self.keenness[self.customer, level] for level in range(LEVELS)]) + TINY

    # ---------- learning ----------
    def _first_guess(self, replied, n_customers, seed):
        """Customers who answer more, over more turns, start as keener."""
        turns = np.bincount(self.customer)
        response = np.bincount(self.customer, replied, n_customers) / np.maximum(turns, 1) * np.log1p(turns)
        response = response + np.random.default_rng(seed).normal(0, .1, n_customers)
        rank = np.argsort(np.argsort(response)) / n_customers
        self.keenness = np.full((n_customers, LEVELS), .1)
        self.keenness[np.arange(n_customers), np.digitize(rank, FIRST_GUESS[LEVELS])] = .8

    def _learn(self, X, move, replied, progressed, weights):
        """EM: fit the models with the current guess of keenness, then improve the guess, until nothing changes."""
        n = len(X)
        X_all, X_state = self.every_level(X), self.every_level(X[:, : self.n_state])
        active = np.tile((replied == 1) | (progressed == 1), LEVELS)
        move_column = np.searchsorted(np.unique(move), move)
        previous = -1e18

        def fit(X, y, w):
            return LogisticRegression(C=self.C, max_iter=200, tol=3e-3).fit(X, y, sample_weight=w)

        for step in range(14):
            w = self.level_weights()
            self.reply_model = fit(X_all, np.tile(replied, LEVELS), w)
            self.progress_model = fit(X_all[active], np.tile(progressed, LEVELS)[active], w[active])
            if step % 2 == 0:                           # what staff chose is also a clue about keenness
                self.staff_model = LogisticRegression(C=self.C, max_iter=60, tol=1e-2)
                self.staff_model.fit(X_state, np.tile(move, LEVELS), sample_weight=w)
                p_staff = self.staff_model.predict_proba(X_state).reshape(LEVELS, n, -1)[:, np.arange(n), move_column]

            p_reply = self.reply_model.predict_proba(X_all)[:, 1].reshape(LEVELS, n)
            p_progress = self.progress_model.predict_proba(X_all)[:, 1].reshape(LEVELS, n)
            fits = log_likelihood(replied, progressed, p_reply, p_progress) + np.log(np.maximum(p_staff, 1e-6))

            self.level_share = (weights[:, None] * self.keenness).sum(0) / weights.sum()
            per_customer = np.stack([np.bincount(self.customer, fits[k], len(weights)) for k in range(LEVELS)], 1)
            per_customer = per_customer + np.log(self.level_share + 1e-9)
            best = per_customer.max(1, keepdims=True)
            relative = np.exp(per_customer - best)
            total = (weights * (best[:, 0] + np.log(relative.sum(1)))).sum()
            self.keenness = relative / relative.sum(1, keepdims=True)
            if total - previous < .5 and step > 4:
                break
            previous = total

    def _learn_next_message(self, X, rows, replied, progressed):
        """What the customer says next, and in which mood, given that they answer."""
        answered = np.tile((replied == 1) & (self.row_weight > 0), LEVELS)
        X_next = np.c_[self.every_level(X), np.tile(progressed == 1, LEVELS)][answered]
        w = self.level_weights()[answered]

        def fit(y):
            return LogisticRegression(C=self.C, max_iter=80, tol=1e-2).fit(
                X_next, np.tile(y, LEVELS)[answered], sample_weight=w)

        self.next_react_model = fit(np.array([self.react_index.get(r["n_react"], 0) for r in rows]))
        self.next_mood_model = fit(np.array([r["n_mood"] + 1 for r in rows]))

    # ---------- answers for every possible situation ----------
    def tables(self):
        return self._tables(self.reply_model, self.progress_model)

    def _tables(self, reply_model, progress_model):
        n_reacts, n_moves = len(self.reacts), len(self.moves)
        shape = (3, n_reacts, 3, 6, 3)                  # level, reaction, mood, replies so far, follow-ups
        states = np.stack(np.unravel_index(np.arange(np.prod(shape)), shape), 1)
        n = len(states)
        reply = np.zeros((LEVELS, n, n_moves), np.float32)
        progress = np.zeros_like(reply)
        next_react = np.zeros((LEVELS, 2, n, n_moves, n_reacts), np.float32)
        next_mood = np.zeros((LEVELS, 2, n, n_moves, 3), np.float32)
        for move in range(n_moves):
            X = self.features(states, np.full(n, move), np.full(n, self.slow_share))
            for level in range(LEVELS):
                X_level = self.with_level(X, level)
                reply[level, :, move] = reply_model.predict_proba(X_level)[:, 1]
                progress[level, :, move] = progress_model.predict_proba(X_level)[:, 1]
                for moved in (0, 1):
                    X_next = np.c_[X_level, np.full(n, moved)]
                    next_react[level, moved, :, move] = all_columns(self.next_react_model, X_next, n_reacts)
                    next_mood[level, moved, :, move] = all_columns(self.next_mood_model, X_next, 3)

        situation = self.features(states, np.zeros(n, int), np.zeros(n))[:, : self.n_state]
        staff = np.stack([all_columns(self.staff_model, self.with_level(situation, level), n_moves)
                          for level in range(LEVELS)])

        def cumulative(p):
            return np.cumsum(p, -1) / p.sum(-1, keepdims=True)

        return Tables(reply, progress, cumulative(next_react), cumulative(next_mood), cumulative(staff),
                      np.cumsum(self.level_share).astype(np.float32), self.starts.astype(np.int64),
                      np.array([min(self.follow_up_chance, 1), *self.jump_chance]))


class SharedPart:
    """The part of a World2 model that does not depend on who the customer is."""

    def __init__(self, model, n_columns):
        self.weights, self.constant = model.coef_[0][:n_columns], model.intercept_[0]

    def predict_proba(self, X):
        p = 1 / (1 + np.exp(-(X @ self.weights + self.constant)))
        return np.c_[1 - p, p]


class World2(World):
    """World plus who the customer is: every known detail may change how they behave, and how they take each move."""

    # Few cases per detail: weaker brakes, or real differences shrink to nothing. The real brake is groups.contrast()
    BOOST = 2.

    def __init__(self, rows, moves, reacts, details, seed=0, weights=None):
        super().__init__(rows, moves, reacts, seed, weights)
        self.details = details
        state, move, slow, replied, progressed = self.arrays(rows)
        phase = np.maximum(state[:, 0], 0)
        has = detail_matrix(rows, details)
        w = self.level_weights()
        base = self.every_level(self.features(state, move, slow))
        self.n_base = base.shape[1]

        def fit(X, y, w):
            return LogisticRegression(C=1 / 6, max_iter=250, tol=3e-3).fit(X, y, sample_weight=w)

        # What is left to explain once the situation, the move and the details themselves are known?
        X_plain = np.c_[base, np.tile(has, (LEVELS, 1))]
        expected = fit(X_plain, np.tile(progressed, LEVELS), w).predict_proba(X_plain)[:, 1].reshape(LEVELS, -1)
        by_level = w.reshape(LEVELS, -1)
        surprise = progressed - (by_level / by_level.sum(0) * expected).sum(0)

        # Start broad: a detail gets its own answer to a move only when the data hints at it.
        self.interactions = []
        for p in range(3):
            for a in range(len(moves)):
                these = (phase == p) & (move == a) & (self.row_weight > 0)
                for d in range(len(details)):
                    k = these & (has[:, d] > 0)
                    if k.sum() >= 15 and abs(surprise[k].mean()) > 1.3 * surprise[k].std() / np.sqrt(k.sum()):
                        self.interactions.append((p, a, d))

        special = np.zeros((len(rows), len(self.interactions)), np.float32)
        for column, (p, a, d) in enumerate(self.interactions):
            special[:, column] = (phase == p) & (move == a) & (has[:, d] > 0)
        X = np.c_[base, np.tile(np.c_[has, special * self.BOOST], (LEVELS, 1))]
        active = np.tile((replied == 1) | (progressed == 1), LEVELS)
        self.reply_model = fit(X, np.tile(replied, LEVELS), w)
        self.progress_model = fit(X[active], np.tile(progressed, LEVELS)[active], w[active])

        # Games start from real customers: what we knew at their first turn and at their last one.
        turns_of = collections.defaultdict(list)
        for i, r in enumerate(rows):
            turns_of[r["c"]].append(i)
        first, last = [], []
        for turns in turns_of.values():
            copies = 1 if weights is None else int(self.row_weight[turns[0]])
            first += [turns[0]] * copies
            last += [turns[-1]] * copies
        self.customer_details = np.stack([has[first], has[last]], 1)
        self.first_states = state[first]

    def tables2(self):
        shared = self._tables(SharedPart(self.reply_model, self.n_base), SharedPart(self.progress_model, self.n_base))
        personal = []
        for model in (self.reply_model, self.progress_model):
            effects = model.coef_[0][self.n_base:]
            n = len(self.details)
            person = (self.customer_details @ effects[:n]).astype(np.float32)
            person_move = np.zeros((*person.shape, 3, len(self.moves)), np.float32)
            for (p, a, d), effect in zip(self.interactions, effects[n:]):
                person_move[:, :, p, a] += self.customer_details[:, :, d] * effect * self.BOOST
            personal += [person, person_move]
        return PersonalTables(log_odds(shared.reply), log_odds(shared.progress), *shared[2:6],
                              self.first_states.astype(np.int64), shared.chances, *personal)


def detail_matrix(rows, details):
    """1 where a customer has a detail: one line per row, one column per detail."""
    column = {detail: j for j, detail in enumerate(details)}
    out = np.zeros((len(rows), len(details)), np.float32)
    for i, r in enumerate(rows):
        out[i, [column[detail] for detail in r["atoms"]]] = 1
    return out


def vocabulary(rows, pack):
    """The moves our team really used, and every customer reaction."""
    used = {r["move"] for r in rows}
    return [m for m in pack["moves"] if m in used], ["NONE", *(r for r in pack["reactions"] if r != "PAID"), "PAID"]


def resample(n, rng):
    """Draw n customers with replacement: how often does each one count?"""
    return np.bincount(rng.integers(0, n, n), minlength=n).astype(float)


def make(rows, pack, versions=6, seed=0):
    """Several versions of the simulated customers per half. The first uses everybody once, the others resample."""
    moves, reacts = vocabulary(rows, pack)
    worlds = {}
    for h in "AB":
        part = [r for r in rows if r["half"] == h]
        n = len({r["c"] for r in part})
        worlds[h] = []
        for v in range(versions):
            rng = np.random.default_rng(seed + v * 10 + (h == "A"))
            worlds[h].append(World(part, moves, reacts, v, resample(n, rng) if v else None).tables())
    return worlds, moves, reacts


def favourites(rows, pack, versions=8):
    """False friends: moves that staff keep for customers who were keen anyway. Old data cannot judge them, only a
    fair test can. Returns {move: how many times more often keen customers got it than cold ones}."""
    global LEVELS
    before, LEVELS = LEVELS, 3      # always three levels, or a trap could hide when the data asks for fewer
    try:
        found = _favourites(rows, pack, versions)
    finally:
        LEVELS = before
    for move in {r["move"] for r in rows}:              # a flagged move flags its finer versions
        if move not in found and move.split(".")[0] in found:
            found[move] = found[move.split(".")[0]]
    return found


def _favourites(rows, pack, versions):
    moves, reacts = vocabulary(rows, pack)
    n = len({r["c"] for r in rows})
    ratios = collections.defaultdict(list)
    for v in range(versions):
        weights = resample(n, np.random.default_rng(100 + v)) if v else None
        staff = World(rows, moves, reacts, v, weights).staff_model
        by_level = staff.coef_[:, -LEVELS:] * 3
        by_level = by_level - by_level.mean(0)
        for i, move in enumerate(staff.classes_):
            ratios[moves[move]].append(float(np.exp(by_level[i, -1] - by_level[i, 0])))

    def suspicious(x):                                  # one unlucky version may not silence the alarm
        return len(x) == versions and np.percentile(x, 20) >= 1.3 and np.median(x) >= 1.55

    return {move: float(np.median(x)) for move, x in ratios.items() if move != "OTHER" and suspicious(x)}


def choose_levels(rows, moves, reacts, most=6):
    """How many hidden keenness levels does the data ask for? Learn on 3 of 4 customers, score the rest, stop when
    more levels do not help. Never under 3: with fewer, moves that staff save for keen customers look like winners.
    This is a safety correction, not the number of personas."""
    global LEVELS

    def is_test(case):
        return int(hashlib.sha256(("k" + case).encode()).hexdigest(), 16) % 4 == 0

    train = [r for r in rows if not is_test(r["c"])]
    test = [r for r in rows if is_test(r["c"])]
    customer = np.unique([r["c"] for r in test], return_inverse=True)[1]
    best, scores = None, {}
    for k in range(3, most + 1):
        LEVELS = k
        world = World(train, moves, reacts)
        state, move, slow, replied, progressed = world.arrays(test)
        X = world.features(state, move, slow)
        fits = np.zeros((customer.max() + 1, k))
        for level in range(k):
            X_level = world.with_level(X, level)
            p_reply = world.reply_model.predict_proba(X_level)[:, 1]
            p_progress = world.progress_model.predict_proba(X_level)[:, 1]
            fits[:, level] = np.bincount(customer, log_likelihood(replied, progressed, p_reply, p_progress))
            fits[:, level] += np.log(world.level_share[level] + 1e-9)
        top = fits.max(1)
        scores[k] = top + np.log(np.exp(fits - top[:, None]).sum(1))

        if best is None:
            best = k
            continue
        gain = scores[k] - scores[best]
        if gain.mean() > gain.std() / np.sqrt(len(gain)):
            best = k
        elif k >= best + 2:
            break
    LEVELS = best
    return best
