"""python3 test_real_life.py : problems real businesses bring. Written before the fixes (about 10 seconds)."""
import json, os, random, subprocess, sys, tempfile
from datetime import datetime, timedelta, timezone

HERE = os.path.dirname(os.path.abspath(__file__))
SCRIPTS = os.path.join(HERE, "..", "scripts")
sys.path[:0] = [HERE, SCRIPTS]
import engine as e, patterns as pt, report, run

CHAT = "01/03/26, 10:00 - Ana: Hello\n01/03/26, 10:05 - Office: Hi\n"


def load(files, results=None, **source):
    """Write the files, run the importer the way a user does, and return its health report and messages."""
    from openpyxl import Workbook
    with tempfile.TemporaryDirectory() as d:
        os.makedirs(f"{d}/data")
        for name, content in files.items():
            if isinstance(content, list):
                book = Workbook()
                for row in content: book.active.append(row)
                book.save(f"{d}/data/{name}")
            else:
                with open(f"{d}/data/{name}", "w", encoding="utf-8") as f: f.write(content)
        m = dict(us=["Office"], country_code="62", sources=[dict(type="whatsapp", files="*Chat*.txt", **source)], results=[results] if results else [])
        with open(f"{d}/map.json", "w") as f: json.dump(m, f)
        p = subprocess.run([sys.executable, f"{SCRIPTS}/ingest.py", "read", f"{d}/data", f"{d}/map.json", f"{d}/w"], capture_output=True, text=True)
        if p.returncode: return dict(error=p.stderr), []
        with open(f"{d}/w/health.json") as f: health = json.load(f)
        with open(f"{d}/w/messages.jsonl", encoding="utf-8") as f: return health, [json.loads(line) for line in f]


# ---------- import ----------
def test_phone_in_file_name_matches_however_it_is_spaced():
    for phone in ("+62 812 3456 7890", "+62 812-3456-7890", "+6281234567890", "0812-3456-7890", "+62 812 3456 7890 (2)"):
        h, _ = load({f"WhatsApp Chat with {phone}.txt": CHAT, "won.csv": "tel\n081234567890\n"}, dict(file="won.csv", person="tel"))
        assert h["wins"] == 1, (phone, h)

def test_a_date_in_the_file_name_is_not_a_phone():
    h, _ = load({"WhatsApp Chat 2026-03-01 10.00.txt": CHAT, "won.csv": "name\nAna\n"}, dict(file="won.csv", person="name"))
    assert h["wins"] == 1, h

def test_excel_dropping_the_first_zero_keeps_the_win():
    for cell in (81234567890, 81234567890.0, "81234567890.0"):
        h, _ = load({"WhatsApp Chat with +6281234567890.txt": CHAT, "won.xlsx": [["tel"], [cell]]}, dict(file="won.xlsx", person="tel"))
        assert h["wins"] == 1, (cell, h)

def test_refunded_sale_is_not_a_win():
    how = dict(file="won.csv", person="tel", status="status", won=["won"]); chat = {"WhatsApp Chat with +6281234567890.txt": CHAT}
    for rows, wins in (("won\n0{p},refunded", 0), ("refunded\n0{p},won", 0), ("won\n0{p},won\n0{p},refunded", 1), ("lost\n0{p},won", 1)):
        h, _ = load({**chat, "won.csv": "tel,status\n0{p},".format(p="81234567890") + rows.format(p="81234567890") + "\n"}, how)
        assert h["wins"] == wins, (rows, h)

def test_two_contacts_with_the_same_name_stay_apart():
    two = {"WhatsApp Chat with Ana.txt": CHAT, "WhatsApp Chat with Ana (2).txt": CHAT.replace("01/03", "09/04").replace("Hello", "I need a car")}
    h, _ = load({**two, "won.csv": "name\nAna\n"}, dict(file="won.csv", person="name"))
    assert h["customers"] == 2 and h["wins"] == 0 and any("same name" in p for p in h["problems"]), h
    h, _ = load({"WhatsApp Chat with Ana.txt": CHAT, "WhatsApp Chat with Ana (2).txt": CHAT + "02/03/26, 09:00 - Ana: And now?\n"})
    assert (h["customers"], h["messages"]) == (1, 3), h                      # the same chat exported twice is still one customer

def test_date_order_is_worked_out_from_the_data():
    us = "3/4/26, 10:00 AM - Ana: Hello\n3/15/26, 10:05 AM - Office: Hi\n"
    h, _ = load({"WhatsApp Chat with +6281234567890.txt": us}); assert (h.get("first"), h.get("last")) == ("2026-03-04", "2026-03-15"), h
    h, _ = load({"WhatsApp Chat with +6281234567890.txt": CHAT}); assert any("day or month first" in p for p in h["problems"]), h
    h, _ = load({"WhatsApp Chat with +6281234567890.txt": CHAT}, date_order="dmy"); assert h["problems"] == {} and h["first"] == "2026-03-01", h

def test_encryption_notice_is_not_a_customer_message():
    _, m = load({"WhatsApp Chat with +6281234567890.txt": "[01/03/26, 10:00:01] Ana: \u200eMessages and calls are end-to-end encrypted.\n[01/03/26, 10:02:00] Ana: Hello\n"}, date_order="dmy")
    assert [x["text"] for x in m] == ["Hello"], m

def test_unknown_second_sender_is_reported():
    h, _ = load({"WhatsApp Chat with +6281234567890.txt": CHAT + "01/03/26, 10:09 - Office Tokyo: Can I help?\n"}, date_order="dmy")
    assert any("more than one sender" in p for p in h["problems"]), h

def test_nothing_readable_gives_a_clear_message():
    h, _ = load({"WhatsApp Chat with Ana.txt": "no dates here\n"}); assert "No messages could be read" in h.get("error", ""), h
    assert "Traceback" not in h["error"], h

def test_problems_never_show_customer_names():
    h, _ = load({"WhatsApp Chat with +6281234567890.txt": CHAT, "WhatsApp Chat with Secret Person.txt": "31/31/26, 10:00 - Secret Person: Hello\n"}, date_order="dmy")
    assert h["problems"] and "Secret" not in json.dumps(h), h


# ---------- a small labelled business ----------
MOVES = dict(ASK="ask", HELP="help", PUSH="push")
REACTS = dict(ASKS="asks", AGREES="agrees", READY="ready", PAID="paid", OTHER="other")

def business(d, offline, n=20):
    """Customers who chat; the first 40% buy. offline: they pay at the counter and never write "ready" or "paid"."""
    start = datetime(2026, 3, 1, 10, tzinfo=timezone.utc); rows, won = [], []
    for i in range(n):
        c = f"c{i}"; talk = [("them", "how much is it"), ("us", "what do you need"), ("them", "sounds fine to me"), ("us", "let me help you with that")]
        if i < .4 * n: won.append(c); talk += [] if offline else [("them", "i want to buy it"), ("us", "what do you need"), ("them", "i have paid now")]
        if .6 * n <= i < .8 * n: talk[2] = ("them", "how much is it")            # some answer without coming closer
        if i >= .8 * n: talk = talk[:2]                                          # some never answer
        rows += [dict(case=c, at=(start + timedelta(days=i, hours=k)).isoformat(), who=w, text=t, name="") for k, (w, t) in enumerate(talk)]
    write = lambda f, x: open(f"{d}/{f}", "w").write(x)
    write("messages.jsonl", "\n".join(map(json.dumps, rows)) + "\n"); write("results.json", json.dumps(won)); write("health.json", json.dumps(dict(end="2026-06-01T00:00:00+00:00", wins=8)))
    write("pack.json", json.dumps(dict(moves=MOVES, reactions=REACTS, forbidden=[])))
    import label as lb
    us = {"what do you need": "ASK", "let me help you with that": "HELP"}; them = {"how much is it": ("ASKS", 1), "sounds fine to me": ("AGREES", 2), "i want to buy it": ("READY", 3), "i have paid now": ("PAID", 4)}
    u, t = {}, {}
    for m, i in lb.walk(lb.cases(d)):
        if m["who"] == "us": u[i] = us[m["text"]]
        else: t[i] = them[m["text"]]
    write("us_1.out", "".join(f"{i}\t{m}\n" for i, m in u.items())); write("them_1.out", "".join(f"{i}\t{r}\t{int(r == 'AGREES')}\t{l}\n" for i, (r, l) in t.items()))

def test_buyers_who_never_say_so_in_chat_are_counted():
    for offline in (False, True):
        with tempfile.TemporaryDirectory() as d:
            business(d, offline); R, _, H = e.turns(d); assert H["wins_seen"] == 8, (offline, H["wins_seen"])
            assert max(sum(r["win"] for r in R if r["c"] == c) for c in {r["c"] for r in R}) == 1      # nobody wins twice

def test_wins_that_cannot_be_used_are_reported():
    with tempfile.TemporaryDirectory() as d:
        business(d, True)
        with open(f"{d}/results.json") as f: won = json.load(f)
        with open(f"{d}/results.json", "w") as f: json.dump(won + ["nobody"], f)
        _, _, H = e.turns(d); assert H["wins_not_used"] == 1, H


# ---------- decisions ----------
def test_a_step_nobody_shows_in_chat_does_not_stop_the_strategy():
    with tempfile.TemporaryDirectory() as d:
        business(d, True, 120); R, pack, _ = e.turns(d); assert not any(r["ph"] == 2 for r in R)            # no endgame at all in these chats
        W, moves, reacts = e.make(R, pack, 1); s = e.search(R, W, moves, reacts, pack, first=40, rounds=1, games=50)
        assert s is not None and s["best"][0] >= 0 and s["best"][2] == -1, s and s["best"]                   # -1: as the team does today

def test_a_winner_needs_a_sure_move():
    assert not e.names_winner([dict(move="A", level="likely"), dict(move="B", level="ideas")])
    assert not e.names_winner([dict(move=None, level="confirmed")])
    assert e.names_winner([dict(move="A", level="likely"), dict(move="B", level="confirmed")])

def test_headline_is_careful_when_simulated_customers_are_not_realistic():
    strong, weak = [dict(ok=True)] * 8 + [dict(ok=False)] * 2, [dict(ok=True)] * 7 + [dict(ok=False)] * 3; line = dict(winner=True, beats=1.0)
    assert report.verdict(dict(strategy=line, reality=strong)) == "play" and report.verdict(dict(strategy=line, reality=weak)) == "promising"
    assert report.verdict(dict(strategy=dict(winner=True, beats=.8), reality=strong)) == "promising" and report.verdict(dict(strategy=dict(winner=False, beats=1.0), reality=strong)) == "none"

def test_forbidden_moves_never_reach_the_strategy():
    row = lambda n, family: dict(name=n, family=family, effect=9., low=5., high=12., cases=99)
    f = dict(confirmed=[row("opening: PUSH", "move"), row("opening: PUSH.hard right after ASKS", "combination"), row("opening: PUSH for who=parent", "persona"), row("opening: HELP", "move")], likely=[], ideas=[])
    ev = pt.evidence(f, ["ASKS"], e.banned(dict(forbidden=["PUSH"]), ["PUSH", "PUSH.hard", "HELP"]))
    assert "PUSH" not in json.dumps([ev["help"], list(map(str, ev["combo"].values())), list(map(str, ev["persona"].values()))]) and "HELP" in ev["help"][0], ev

def test_never_rule_must_be_turned_into_forbidden_moves():
    goal = dict(result="paid", proof="bank list", confirmed_by="owner", never="nothing"); pack = dict(goal=goal, moves=MOVES, forbidden=[])
    assert run.goal_missing(pack) == []
    assert run.goal_missing({**pack, "goal": {**goal, "never": ""}})                                    # the question must be answered
    assert run.goal_missing({**pack, "goal": {**goal, "never": "No pressure"}})                         # a rule without a forbidden move stops the run
    assert run.goal_missing({**pack, "goal": {**goal, "never": "No pressure"}, "forbidden": ["PUSH"]}) == []
    assert run.goal_missing({**pack, "forbidden": ["PUSHH"]})                                            # a typing mistake may not switch the rule off
    assert run.goal_missing({**pack, "goal": {**goal, "never": "No pressure", "never_in_moves": False}}) == []    # confirmed: no move does this

def test_details_filled_in_after_the_sale_are_left_out():
    rnd = random.Random(1); R = []
    for i in range(1000):
        won = i < 100; tags = dict(visa="opened" if won or rnd.random() < .03 else "none", who="parent" if rnd.random() < (.45 if won else .3) else "self", contract="signed" if won else "")
        R.append(dict(c=f"c{i}", move="ASK", prev="START", won=won, tags={k: v for k, v in tags.items() if v}))
    assert e.late_details(R) == ["contract", "visa"]
    assert not any(a.startswith(("visa", "contract")) for a in e.tidy(R)) and "who=parent" in e.tidy(R)


if __name__ == "__main__":
    failed = 0
    for name, test in [(n, t) for n, t in list(globals().items()) if n.startswith("test_")]:
        try: test(); print("pass", name)
        except Exception as x: failed += 1; print("FAIL", name, "|", type(x).__name__, str(x)[:200])
    print("all passed" if not failed else f"{failed} failed"); sys.exit(bool(failed))
