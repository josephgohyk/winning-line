"""The simulation engine, in the order it runs. Import this file to use all of it.

prepare.py      labelled chats -> one row for each message we sent, with what was known at that moment
customers.py    rows -> models of simulated customers, learned separately on each half of the real ones
games.py        the fast loops that let simulated customers react to a strategy
strategies.py   the reality check, and the search for the best opening, middle game and endgame
groups.py       kinds of customers who need their own move (the personas)

The main safeguard: customers are learned on one half of the real customers, and every strategy is judged
on the other half.
"""
from customers import World, World2, choose_levels, favourites, make, vocabulary
from groups import advice, contrast, personas, profiles
from prepare import PHASES, late_details, tidy, turns
from strategies import banned, names_winner, reality, search

PH = PHASES     # short name used by the tests
