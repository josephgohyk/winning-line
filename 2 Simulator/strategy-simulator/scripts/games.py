"""The games: simulated customers react to a strategy, message by message. Compiled by numba, so millions take seconds.

A situation is (level, reaction, mood, replies so far, follow-ups). Move -1 means: do what our team does today.
"""
import numba as nb
import numpy as np

MAX_MESSAGES = 30


@nb.njit(inline="always")
def pick(cumulative, u):
    """The outcome that belongs to the random number u."""
    k = 0
    while k < len(cumulative) - 1 and u > cumulative[k]:
        k += 1
    return k


@nb.njit(inline="always")
def situation(level, react, mood, replies, follow_ups, n_reacts):
    """The row of this situation in the tables of customers.py."""
    return (((level * n_reacts + react) * 3 + mood) * 6 + replies) * 3 + follow_ups


@nb.njit(parallel=True, fastmath=True)
def play(books, reply, progress, next_react, next_mood, staff, keenness, starts, chances, n_games, seed):
    """books[strategy, phase, reaction, follow-up?] = move. Returns per strategy, as a share of the customers:
    answered, 5 or more replies, need clear, ready, won; and messages per customer."""
    n_books, n_reacts = len(books), books.shape[2]
    out = np.zeros((n_books, 6))
    for b in nb.prange(n_books):
        np.random.seed(seed * 7919 + b)
        total = np.zeros(6)
        for _ in range(n_games):
            start = starts[np.random.randint(len(starts))]
            level, react, mood, replies, follow_ups = start[0], start[1], start[2], start[3], start[4]
            keen = pick(keenness, np.random.random())
            answers, need, ready, win = 0, level >= 1, level >= 2, False
            for _ in range(MAX_MESSAGES):
                s = situation(level, react, mood, replies, follow_ups, n_reacts)
                move = books[b, level, react, 1 if follow_ups > 0 else 0]
                if move < 0:
                    move = pick(staff[keen, s], np.random.random())
                total[5] += 1
                if np.random.random() < reply[keen, s, move]:
                    answers += 1
                    forward = 1 if np.random.random() < progress[keen, s, move] else 0
                    react = pick(next_react[keen, forward, s, move], np.random.random())
                    mood = pick(next_mood[keen, forward, s, move], np.random.random())
                    replies, follow_ups = min(5, replies + 1), 0
                    if forward:
                        if level < 2 and np.random.random() < chances[1 + level]:       # straight to the win
                            need = ready = win = True
                            break
                        level += 1
                        need = True
                        if level == 2:
                            ready = True
                        if level == 3:
                            win = True
                            break
                else:
                    if follow_ups >= 2 or np.random.random() > chances[0]:              # we give up
                        break
                    follow_ups += 1
            total[0] += answers > 0
            total[1] += answers >= 5
            total[2] += need
            total[3] += ready
            total[4] += win
        out[b] = total / n_games
    return out


@nb.njit(parallel=True, fastmath=True)
def play2(books, group, follow_up_move, reply, progress, next_react, next_mood, staff, keenness, starts, chances,
          reply_person, reply_person_move, progress_person, progress_person_move, n_games, seed):
    """Like play(), but with real customers' details, and a book per kind of customer:
    books[strategy, group, phase, reaction] = move, group[customer, early or late] = their kind of customer.
    We know more about a customer later on, so the details can change once the need is clear."""
    n_books, n_reacts, n_customers = len(books), books.shape[3], len(starts)
    out = np.zeros((n_books, 6))
    for b in nb.prange(n_books):
        np.random.seed(seed * 7919 + b)
        total = np.zeros(6)
        for _ in range(n_games):
            c = np.random.randint(n_customers)
            start = starts[c]
            level, react, mood, replies, follow_ups = start[0], start[1], start[2], start[3], start[4]
            keen = pick(keenness, np.random.random())
            answers, need, ready, win = 0, level >= 1, level >= 2, False
            late = 1 if level >= 1 else 0
            for _ in range(MAX_MESSAGES):
                s = situation(level, react, mood, replies, follow_ups, n_reacts)
                move = follow_up_move[b] if follow_ups > 0 else books[b, group[c, late], level, react]
                if move < 0:
                    move = pick(staff[keen, s], np.random.random())
                total[5] += 1
                odds = reply[keen, s, move] + reply_person[c, late] + reply_person_move[c, late, level, move]
                if np.random.random() < 1 / (1 + np.exp(-odds)):
                    answers += 1
                    odds = (progress[keen, s, move] + progress_person[c, late]
                            + progress_person_move[c, late, level, move])
                    forward = 1 if np.random.random() < 1 / (1 + np.exp(-odds)) else 0
                    react = pick(next_react[keen, forward, s, move], np.random.random())
                    mood = pick(next_mood[keen, forward, s, move], np.random.random())
                    replies, follow_ups = min(5, replies + 1), 0
                    if forward:
                        if level < 2 and np.random.random() < chances[1 + level]:       # straight to the win
                            need = ready = win = True
                            break
                        level += 1
                        late = 1
                        need = True
                        if level == 2:
                            ready = True
                        if level == 3:
                            win = True
                            break
                else:
                    if follow_ups >= 2 or np.random.random() > chances[0]:              # we give up
                        break
                    follow_ups += 1
            total[0] += answers > 0
            total[1] += answers >= 5
            total[2] += need
            total[3] += ready
            total[4] += win
        out[b] = total / n_games
    return out
