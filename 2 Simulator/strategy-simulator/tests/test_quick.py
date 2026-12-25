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
print("all passed")
