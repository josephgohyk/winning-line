"""python3 test_quick.py : messy files must be read without losing a message, a customer or a win (a few seconds)."""
import json, os, subprocess, sys, tempfile
H = os.path.dirname(os.path.abspath(__file__)); sys.path[:0] = [H, H + "/../scripts"]
import make_demo as md, ingest as ig, label as lb
for b in ("study", "property"):
    with tempfile.TemporaryDirectory() as d:
        t = md.write(b, f"{d}/data", 150, 5); subprocess.run([sys.executable, H + "/../scripts/ingest.py", "read", f"{d}/data", f"{H}/map_{b}.json", f"{d}/w"], check=True, capture_output=True); h = json.load(open(f"{d}/w/health.json"))
        assert (h["messages"], h["customers"], h["wins"], h["problems"]) == (t["turns"], t["customers"], t["wins"], {}), (b, h, t["turns"], t["wins"])
        assert not any(k in open(f"{d}/w/messages.jsonl").read() for k in ('"case": "62', '"case": "+'))   # customers are codes, not numbers
assert ig.person("+62 800-1000-037", "62") == ig.person("08001000037", "62") == ig.person("628001000037", "62") and ig.person("Ayu  CONTOH") == "ayu contoh"
assert lb.us_id("Ayu, here is the list", "") == lb.us_id("Hi Omar, here is the list", "") == lb.us_id("here is the list", "") != lb.us_id("Great, here we go", "")
with tempfile.TemporaryDirectory() as d:                                      # customer details from a separate list reach the right customer
    t = md.write("study", f"{d}/data", 150, 5, True); subprocess.run([sys.executable, H + "/../scripts/ingest.py", "read", f"{d}/data", f"{H}/map_study_personas.json", f"{d}/w"], check=True, capture_output=True); c = json.load(open(f"{d}/w/customers.json"))
    assert len(c) == 150 and {x["who"] for x in c.values() if "who" in x} == {"self", "parent", "partner"}
import engine as e
assert lb.tags("Who=Parent; budget = low ;junk") == {"who": "parent", "budget": "low"}
R = [dict(c=f"c{i}", move="CALL.rare" if i < 5 else "CALL.often", prev="START", tags={"who": "parent" if i % 2 else "self", "odd": f"x{i}"}) for i in range(100)]
assert e.tidy(R) == ["who=parent", "who=self"] and {r["move"] for r in R} == {"CALL", "CALL.often"}     # rare details and rare versions fall back, common ones stay
line = dict(best=[0, 1, 2, 3], plan=[]); P = dict(rules=[dict(where="opening", who="who=parent", move="V", effect=9.)], combo={"0|1": ["K", 20.]})
assert [e.advice(P, line, list("ABCD"), ["NONE", "WORRY"], a, 1, r) for a, r in (((), "NONE"), (("who=parent",), "NONE"), (("who=parent",), "WORRY"))] == ["A", "V", "K"]
import run
assert len(run.goal_missing({})) == 4 and len(run.goal_missing(dict(goal=dict(result="paid", proof=" ")))) == 3 and run.goal_missing(dict(goal=dict(result="paid", proof="bank list", confirmed_by="owner", never="nothing"))) == []
print("all passed")
