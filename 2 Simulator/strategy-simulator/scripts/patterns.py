"""Hidden patterns: what moves customers forward, after allowing for who they are and where they stand.
Found on half A, confirmed on half B."""
import collections
import re

import numpy as np
from scipy.stats import norm
from sklearn.linear_model import LogisticRegression

import customers
from customers import World, log_likelihood
from prepare import PHASES

WAITS = ((0, 1, "within 1 hour"), (1, 6, "after 1-6 hours"), (6, 24, "after 6-24 hours"),
         (24, 1e9, "after more than a day"))
LINK = re.compile(r"https?://|www\.")
MESSAGE_FAMILIES = ("word", "style")                    # judged after allowing for the move they come with
MOVE_FAMILIES = ("move", "combination", "sequence", "persona")


# ---------- what was going to happen anyway ----------
def expected(rows, moves, reacts):
    """The chance to move forward that each turn had anyway, from position, history and hidden keenness (known from
    what happened before, and from which move the staff chose). Returns it without and with knowing our move."""
    world = World(rows, moves, reacts)
    n, levels = len(rows), customers.LEVELS
    state, move, slow, replied, progressed = world.arrays(rows)
    X = world.features(state, move, slow)
    X_state = X[:, : world.n_state]
    case = np.array([r["c"] for r in rows])
    fold = np.unique(case, return_inverse=True)[1] % 5

    without_move = _predict_unseen(world.every_level(X_state), progressed, world, fold)
    with_move = _predict_unseen(world.every_level(X), progressed, world, fold)

    chosen, happened = np.zeros((n, levels)), np.zeros((n, levels))
    column = np.searchsorted(world.staff_model.classes_, move)
    for level in range(levels):
        X_level = world.with_level(X, level)
        p_reply = world.reply_model.predict_proba(X_level)[:, 1]
        p_progress = world.progress_model.predict_proba(X_level)[:, 1]
        p_staff = world.staff_model.predict_proba(world.with_level(X_state, level))[np.arange(n), column]
        chosen[:, level] = np.log(np.maximum(p_staff, 1e-6))
        happened[:, level] = log_likelihood(replied, progressed, p_reply, p_progress)

    base, full, belief = np.zeros(n), np.zeros(n), {}
    for i in range(n):                                  # rows of one customer are in time order
        now = belief.get(case[i], np.log(world.level_share + 1e-9)) + chosen[i]
        p = np.exp(now - now.max())
        p /= p.sum()
        base[i], full[i] = p @ without_move[i], p @ with_move[i]
        belief[case[i]] = now + happened[i]
    return base, full


def _predict_unseen(X, progressed, world, fold):
    """Chances per [row, keenness level], always from a model that did not see this customer."""
    levels = customers.LEVELS
    y, folds, weights = np.tile(progressed, levels), np.tile(fold, levels), world.level_weights()
    out = np.zeros(len(y))
    for k in range(5):
        train, test = folds != k, folds == k
        model = LogisticRegression(C=.2, max_iter=150, tol=3e-3).fit(X[train], y[train], sample_weight=weights[train])
        out[test] = model.predict_proba(X[test])[:, 1]
    return out.reshape(levels, -1).T


# ---------- candidates ----------
def part_of_day(hour):
    if hour >= 22 or hour < 6:
        return "night (22-6)"
    return "morning (6-12)" if hour < 12 else "afternoon (12-18)" if hour < 18 else "evening (18-22)"


def candidates(r, words):
    """Everything about one turn that could matter: (family, name, which turns to compare it with)."""
    phase, move = PHASES[r["ph"]], r["move"]
    if move != "OTHER":
        where = "follow-up" if r["fu"] else phase
        yield "move", f"{where}: {move}", where
        if not r["fu"]:
            yield "combination", f"{phase}: {move} right after {r['react']}", phase
            yield "sequence", f"{phase}: {move} after our {r['prev']}", phase
            for detail in r.get("atoms", ()):
                yield "persona", f"{phase}: {move} for {detail}", f"{phase}|{detail}"
    if not r["fu"]:
        for detail in r.get("atoms", ()):
            yield "who", f"customers with {detail}", "all"
        if r["tries"] or r["wait"]:
            wait = next(name for low, high, name in WAITS if low <= r["wait"] < high)
            yield "timing", f"answered {wait}", "all"
            yield "timing", f"{phase}: answered {wait}", phase
        yield "timing", f"sent at {part_of_day(r['hour'])}", "all"
        yield "timing", "sent at the weekend" if r["wday"] > 4 else "sent on a weekday", "all"

    text = r["text"]
    if len(text) < 80:
        yield "style", "short message (under 80 characters)", "all"
    else:
        yield "style", "long message (over 250 characters)" if len(text) > 250 else "medium length", "all"
    yield "style", "ends with a question" if text.rstrip().endswith("?") else "no question at the end", "all"
    if text.count("?") > 1:
        yield "style", "more than one question", "all"
    if LINK.search(text):
        yield "style", "has a link", "all"
    for word in r["_w"] & words:
        yield "word", f'our words "{word}"', "all"


def grams(text):
    """Words of four letters or more, and pairs of words within one sentence."""
    out = set()
    for sentence in re.split(r"[\n.!?]+", text.lower()):
        words = re.findall(r"[^\W\d_]+(?:'\w+)?", sentence)
        out |= {w for w in words if len(w) > 3} | {" ".join(words[i:i + 2]) for i in range(len(words) - 1)}
    return out


# ---------- tests ----------
class Comparison:
    """Compares groups of turns by how far they beat expectations. One customer counts once in the uncertainty."""

    def __init__(self, rows, case):
        self.case = case
        self.in_a = np.array([r["half"] == "A" for r in rows])

    def mean(self, values, ix):
        """(mean, standard error). Turns of the same customer are not independent."""
        x = values[ix]
        mean = x.mean()
        by_customer = (np.bincount(self.case[ix], x - mean) ** 2).sum() / len(ix) ** 2
        return mean, np.sqrt(max(by_customer, (x - mean).var() / len(ix), 1e-12))

    def difference(self, values, ix, others):
        (mean, error), (other_mean, other_error) = self.mean(values, ix), self.mean(values, others)
        return mean - other_mean, np.hypot(error, other_error)


def false_discovery(z, limit=.1):
    """Benjamini-Hochberg: which results stay when at most this share may be luck?"""
    p = 2 * (1 - norm.cdf(np.abs(z)))
    order = np.argsort(p)
    q = p[order] * len(p) / (np.arange(len(p)) + 1)
    q = np.minimum.accumulate(q[::-1])[::-1]
    keep = np.zeros(len(p), bool)
    keep[order] = q < limit
    return keep


def _per_family(tests, check):
    """Run a check separately for each family of patterns. Rare ones are never proof."""
    keep = np.zeros(len(tests), bool)
    for family in {t["family"] for t in tests} - {"rare"}:
        ix = np.array([i for i, t in enumerate(tests) if t["family"] == family])
        keep[ix] = check(ix)
    return keep


def confirmed(tests, z_a, z_b):
    """Sure: found on half A, then the same direction and p < 0.05 on half B."""
    return _per_family(tests, lambda ix: false_discovery(z_a[ix]) & (z_a[ix] * z_b[ix] > 0) & (np.abs(z_b[ix]) > 1.96))


def likely(tests, z_all, z_a, z_b):
    """Likely: found on both halves together, with the same direction in each."""
    return _per_family(tests, lambda ix: false_discovery(z_all[ix]) & (z_a[ix] * z_b[ix] > 0))


def z(result):
    return result[0] / result[1]


def _collect(rows, case, min_cases):
    """Which turns belong to each candidate pattern? {name: (family, compared with, row numbers)}"""
    seen_in = collections.defaultdict(set)
    for i, r in enumerate(rows):
        r["_w"] = grams(r["text"])
        for word in r["_w"]:
            seen_in[word].add(case[i])
    words = {word for word, people in seen_in.items() if len(people) >= max(40, 2 * min_cases)}
    found = {}
    for i, r in enumerate(rows):
        for family, name, where in candidates(r, words):
            found.setdefault(name, (family, where, []))[2].append(i)
    return found


def _test_all(rows, case, compare, beyond, beyond_move, progressed, min_cases):
    """Test every candidate with enough customers in both halves."""
    follow_up = np.array([r["fu"] > 0 for r in rows])
    phase = np.array([r["ph"] for r in rows])
    peers = {"all": ~follow_up, "follow-up": follow_up,
             **{PHASES[p]: (phase == p) & ~follow_up for p in range(3)}}

    def peers_for(where):
        if where not in peers:                          # "opening|who=parent": only customers with that detail
            name, detail = where.split("|")
            peers[where] = peers[name] & np.array([detail in r["atoms"] for r in rows])
        return peers[where]

    tests, same_turns = [], {}
    for name, (family, where, ix) in _collect(rows, case, min_cases).items():
        ix = np.array(sorted(set(ix)))
        a, b = ix[compare.in_a[ix]], ix[~compare.in_a[ix]]
        in_a, in_b = len(set(case[a])), len(set(case[b]))
        if min(in_a, in_b) < min_cases:
            if family != "combination" or min(in_a, in_b) < 8 or in_a + in_b < 30:
                continue
            family = "rare"                             # too few cases to prove anything, enough for an idea
        key = ix.tobytes() if family == "word" else None
        if key in same_turns:                           # words that always come together are one pattern
            same_turns[key]["name"] = min(same_turns[key]["name"], name, key=len)
            continue

        others = np.setdiff1d(np.where(peers_for(where))[0], ix)
        others = others if len(others) > 20 else np.where(~follow_up)[0]
        values = beyond_move if family in MESSAGE_FAMILIES else beyond
        test = dict(
            name=name, family=family, cases=len(set(case[ix])), ix=ix,
            raw=float(progressed[ix].mean() - progressed[others].mean()),
            raw_z=compare.difference(progressed, ix, others),
            all=compare.difference(values, ix, others),
            A=compare.difference(values, a, others[compare.in_a[others]]),
            B=compare.difference(values, b, others[~compare.in_a[others]]))
        tests.append(test)
        if key:
            same_turns[key] = test
    return tests


def _luck(tests, case, compare, beyond, beyond_move, shuffles):
    """How many patterns would pass if nothing were true? Flips the sign of whole customers, so no effect is left.
    Returns the counts per shuffle for sure, likely and ideas."""
    rng = np.random.default_rng(0)
    sure, probable, ideas = [], [], []
    for _ in range(shuffles):
        sign = rng.choice([-1, 1], case.max() + 1)[case]
        z_a, z_b, z_all = [], [], []
        for t in tests:
            values = (beyond_move if t["family"] in MESSAGE_FAMILIES else beyond) * sign
            in_a = compare.in_a[t["ix"]]
            z_a.append(z(compare.mean(values, t["ix"][in_a])))
            z_b.append(z(compare.mean(values, t["ix"][~in_a])))
            z_all.append(z(compare.mean(values, t["ix"])))
        z_a, z_b, z_all = np.array(z_a), np.array(z_b), np.array(z_all)
        special = np.array([t["family"] in ("combination", "rare") for t in tests], bool)
        sure.append(int(confirmed(tests, z_a, z_b).sum()))
        probable.append(int(likely(tests, z_all, z_a, z_b).sum()))
        ideas.append(int((special & (z_all > 1.96) & (z_a > 0) & (z_b > 0)).sum()))
    return sure, probable, ideas


def _describe(t):
    effect, error = t["all"]
    return dict(name=t["name"], family=t["family"], cases=t["cases"], effect=100 * effect,
                low=100 * (effect - 1.96 * error), high=100 * (effect + 1.96 * error),
                half_a=100 * t["A"][0], half_b=100 * t["B"][0], raw=100 * t["raw"])


def _move_only(name):
    """"opening: CALL for who=parent" -> "opening: CALL" """
    return re.sub(r" (right after|after our|for) .*", "", name)


def find(rows, pack, moves, reacts, min_cases=20, shuffles=40, fav=()):
    """Test every candidate pattern and sort them: sure, likely, ideas, false friends, and moves we cannot judge."""
    base, full = expected(rows, moves, reacts)
    progressed = np.array([r["up"] for r in rows], float)
    beyond, beyond_move = progressed - base, progressed - full
    case = np.unique([r["c"] for r in rows], return_inverse=True)[1]
    compare = Comparison(rows, case)
    tests = _test_all(rows, case, compare, beyond, beyond_move, progressed, min_cases)

    z_a, z_b, z_all = (np.array([z(t[h]) for t in tests]) for h in ("A", "B", "all"))
    is_sure = confirmed(tests, z_a, z_b)
    is_likely = likely(tests, z_all, z_a, z_b) & ~is_sure
    luck, luck_likely, luck_ideas = _luck(tests, case, compare, beyond, beyond_move, shuffles)

    main = {t["name"]: t for t in tests if t["family"] == "move"}
    sure, probable, ideas, cannot_judge, false_friends = [], [], [], [], []
    for i, t in enumerate(tests):
        effect, error = t["all"]
        family, out = t["family"], _describe(t)
        move = _move_only(t["name"]).partition(": ")[2] if family in (*MOVE_FAMILIES, "rare") else ""
        parent = main.get(_move_only(t["name"])) if family in (*MOVE_FAMILIES, "rare") and family != "move" else None

        if is_sure[i] or is_likely[i]:
            # Only a discovery of its own when it beats what its move does anyway in that phase.
            if parent and effect * parent["all"][0] > 0 and abs(effect) < abs(parent["all"][0]) + 1.64 * error:
                out["echo_of"] = parent["name"]
            (cannot_judge if move in fav else sure if is_sure[i] else probable).append(out)
        elif family in ("combination", "rare") and z_all[i] > 1.96 and z_a[i] > 0 and z_b[i] > 0 and move not in fav:
            if not parent or effect > parent["all"][0] + error:
                ideas.append(out)                       # rare, so not proven: worth a real test
        elif family in ("move", "combination") and abs(z(t["raw_z"])) > 3 and abs(z_all[i]) < 1.7:
            false_friends.append(out)                   # looks strong until you allow for who got it

    def strongest(found, key="effect"):
        return sorted(found, key=lambda x: -abs(x[key]))

    find.resid = beyond                                 # groups.personas() needs the result of every single turn
    return dict(tested=len(tests), confirmed=strongest(sure), likely=strongest(probable),
                ideas=sorted(ideas, key=lambda x: -x["low"])[:8], cannot_judge=strongest(cannot_judge),
                false_friends=strongest(false_friends, "raw"), luck_likely=float(np.mean(luck_likely)),
                luck_ideas=float(np.mean(luck_ideas)), luck=float(np.mean(luck)),
                luck95=float(np.percentile(luck, 95)))


# ---------- what the search may use ----------
MOVE_PATTERN = re.compile(r"(opening|middle game|endgame|follow-up): ([\w.]+)(?: right after (\w+))?$")
PERSONA_PATTERN = re.compile(r"(opening|middle game|endgame): ([\w.]+) for (.+)$")


def evidence(found, reacts, banned=()):
    """What the search may use: moves that help or hurt per phase, special answers to one customer reaction, and
    moves that work for one kind of customer. Banned moves never help."""
    ev = dict(help=[{}, {}, {}, {}], hurt=[{}, {}, {}, {}], combo={}, persona={}, persona_hurt={})
    for level in ("confirmed", "likely", "ideas"):
        for r in found[level]:
            helps = r["effect"] > 0
            proof = dict(level=level, effect=r["effect"], low=r["low"], high=r["high"], cases=r["cases"])

            match = MOVE_PATTERN.match(r["name"])
            if match and r["family"] in ("move", "combination", "rare"):
                where, move, reaction = match.groups()
                if helps and move in banned:
                    continue
                p = 3 if where == "follow-up" else PHASES.index(where)
                if reaction is None:
                    ev["help" if helps else "hurt"][p][move] = proof
                elif helps and "echo_of" not in r and reaction in reacts:
                    ev["combo"].setdefault((p, reaction), {})[move] = proof

            match = PERSONA_PATTERN.match(r["name"])
            if match and r["family"] == "persona" and level != "ideas":
                where, move, detail = match.groups()
                if helps and move in banned:
                    continue
                group = ev["persona" if helps else "persona_hurt"]
                group.setdefault((PHASES.index(where), detail), {})[move] = dict(proof, echo="echo_of" in r)
    return ev
