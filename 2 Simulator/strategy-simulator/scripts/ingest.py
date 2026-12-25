#!/usr/bin/env python3
"""Messy files in, one clean message list out. Works offline.
python3 ingest.py peek DATA_DIR                     show what is in the folder, so map.json can be written
python3 ingest.py read DATA_DIR map.json WORK_DIR   -> WORK_DIR/messages.jsonl, results.json, health.json
"""
import collections, csv, email, email.policy, glob, hashlib, json, os, re, sys
from datetime import datetime, timedelta, timezone
from email.utils import parsedate_to_datetime

def table(path, sheet=None):
    """rows of a csv/tsv/xlsx as dicts"""
    if path.lower().endswith((".xlsx", ".xlsm")):
        from openpyxl import load_workbook
        wb = load_workbook(path, read_only=True, data_only=True); s = wb[sheet] if sheet else wb[wb.sheetnames[0]]
        it = s.iter_rows(values_only=True); head = [str(h).strip() if h is not None else f"col{i}" for i, h in enumerate(next(it))]
        return [dict(zip(head, r)) for r in it if any(c is not None for c in r)]
    raw = open(path, "rb").read(); txt = next(t for t in (_dec(raw, e) for e in ("utf-8-sig", "cp932", "cp1252", "latin-1")) if t is not None)
    try: d = csv.Sniffer().sniff(txt[:4000], ",;\t|")
    except csv.Error: d = csv.excel
    return [{(k or "").strip(): v for k, v in r.items()} for r in csv.DictReader(txt.splitlines(keepends=True), delimiter=d.delimiter)]
def _dec(b, e):
    try: return b.decode(e)
    except UnicodeDecodeError: return None

WA = re.compile(r"^\u200e?\[?(\d{1,4}[/.\-]\d{1,2}[/.\-]\d{1,4}),? (\d{1,2}[:.]\d{2}(?:[:.]\d{2})?(?:\s?[APap]\.?[Mm]\.?)?)\]?(?: -)? (.*)$")
NOTICE = re.compile(r"messages (?:and calls|to this chat|you send).{0,40}end-to-end encrypt", re.I)
def day_votes(path):
    """Which date orders do the dates in this file allow? A 15 in second place can only be a day."""
    seen = set()
    for line in open(path, encoding="utf-8", errors="replace"):
        m = WA.match(line.replace("\u202f", " "))
        if m:
            a, b, _ = (int(x) for x in re.split(r"[/.\-]", m[1]))
            if a > 31: seen.add("ymd")
            elif a > 12: seen.add("dmy")
            elif b > 12: seen.add("mdy")
    return seen
def date_orders(files):
    """One date order per file: from the file itself, else from its neighbours. Second result: how many files stay a guess."""
    votes = {f: day_votes(f) for f in files}; everyone = set().union(*votes.values()) if votes else set(); order, guess = {}, 0
    for f, v in votes.items():
        v = v or everyone
        if len(v) == 1: order[f] = next(iter(v))
        else: order[f] = "dmy"; guess += 1
    return order, guess

def phone_in(name):
    """The phone number in a file name such as "WhatsApp Chat with +62 812-3456-7890 (2).txt", or None. Dates are not phones."""
    name = re.sub(r"\s*\(\d{1,3}\)(?=\.\w+$|$)", "", name); name = re.sub(r"(?:19|20)\d\d[-_.]\d\d[-_.]\d\d(?:[ _T]+(?:at )?\d\d[.:\-]\d\d(?:[.:\-]\d\d)?)?", " ", name)
    m = re.search(r"\+?\d[\d\s().\-]{5,}\d", name); return m[0] if m and len(re.sub(r"\D", "", m[0])) >= 7 else None

def whatsapp(path, order):
    """WhatsApp 'export chat' text. Lines without a date belong to the message above."""
    out = []
    for line in open(path, encoding="utf-8", errors="replace"):
        line = line.rstrip("\n").replace("\u202f", " "); m = WA.match(line)
        if not m:
            if out: out[-1][2] += "\n" + line
            continue
        d = [int(x) for x in re.split(r"[/.\-]", m[1])]; y, mo, da = {"dmy": (2, 1, 0), "mdy": (2, 0, 1), "ymd": (0, 1, 2)}[order]
        h = re.match(r"(\d+)[:.](\d+)(?:[:.](\d+))?\s?([AaPp])?", m[2]); hh = int(h[1]) % 12 + (12 if h[4].lower() == "p" else 0) if h[4] else int(h[1])
        yr = d[y] + (2000 if d[y] < 100 else 0); who, sep, text = m[3].partition(": ")
        if sep and not NOTICE.search(text): out.append([datetime(yr, d[mo], d[da], hh, int(h[2]), int(h[3] or 0)), who.strip("\u200e "), text.strip("\u200e")])
    return out

def person(x, cc=""):
    """One key per customer: phone if there is one, else e-mail, else name."""
    x = re.sub(r"^(\d{7,})\.0$", r"\1", str(x or "").strip()); m = re.search(r"[\w.+-]+@[\w-]+\.[\w.]+", x)
    if m: return m[0].lower()
    p = re.search(r"\+?\d[\d\s().\-]{6,}\d", x)
    if p:
        g = re.sub(r"\D", "", p[0]); g = g[2:] if g.startswith("00") else g
        if g.startswith("0") and cc: g = cc + g[1:]
        return g
    return re.sub(r"\s+", " ", x).lower()

def same_person(k, known, cc):
    """The key under which we already know this person. Excel turns 0812.. into 812.., so also look with and without the country code."""
    if k in known or not k.isdigit() or not cc: return k
    return next((x for x in (cc + k, k[len(cc):] if k.startswith(cc) else "") if x in known), k)

def shape(v):
    """What a value looks like, without showing it: 3/4/2026 -> 0/0/0000. Problems are printed on the report, so no names or numbers."""
    return re.sub(r"[^\W\d_]", "x", re.sub(r"\d", "0", str(v)[:30]))

def when(v, fmt=None):
    if isinstance(v, datetime): return v
    v = str(v).strip()
    if fmt:
        try: return datetime.strptime(v, fmt)
        except ValueError: raise ValueError(f"time looks like {shape(v)!r}, not like the format in map.json") from None
    try: return datetime.fromisoformat(v.replace("Z", "+00:00"))
    except ValueError: pass
    for f in ("%Y/%m/%d %H:%M:%S", "%Y/%m/%d %H:%M"):
        try: return datetime.strptime(v, f)
        except ValueError: pass
    raise ValueError(f"time not understood, it looks like {shape(v)!r}. Add \"format\" to this source in map.json")

def clean_mail(t):
    t = re.split(r"\n--\s*\n|\nOn .{5,80} wrote:|\n-+ ?Original Message|\nSent from my ", t)[0]
    return "\n".join(l for l in t.splitlines() if not l.startswith(">")).strip()

UNDONE = ("refunded", "refund", "cancelled", "canceled", "chargeback", "returned", "voided")
def read(folder, m):
    us = [u.lower() for u in m["us"]]; cc = str(m.get("country_code", "")); tz = timezone(timedelta(hours=float(m.get("utc_offset", 0)))); R, bad, src = [], collections.Counter(), collections.Counter()
    fix = lambda t: t if t.tzinfo else t.replace(tzinfo=tz)
    is_us = lambda x: any(u == str(x).strip().lower() or ("@" in u and u in str(x).lower()) for u in us)
    twins = collections.defaultdict(list)                                        # contact name -> message sets of the different chats that carry it
    def apart(k, ms):
        """Two chats with one contact name are one customer only when they share messages (the same chat exported twice)."""
        i = next((i for i, x in enumerate(twins[k]) if x & ms), None)
        if i is None: twins[k].append(ms); i = len(twins[k]) - 1
        else: twins[k][i] |= ms
        return (k, i)
    for s in m["sources"]:
        files = sorted(glob.glob(os.path.join(folder, s["files"]), recursive=True))
        if not files: bad[f"no file matches {s['files']}"] += 1
        order, guess = ({f: s.get("date_order") for f in files}, 0) if s.get("date_order") or s["type"] != "whatsapp" else date_orders(files)
        if guess: bad[f"{s['files']}: day or month first? Not clear from the dates, read as day first. Ask, then set date_order"] += guess
        for f in files:
            try:
                if s["type"] == "whatsapp":
                    ms = whatsapp(f, order[f]); names = [w for _, w, _ in ms if not is_us(w)]; tel = phone_in(os.path.basename(f))
                    k = person(tel or (names[0] if names else os.path.basename(f)), cc)
                    if len(set(names)) > 1: bad["chats with more than one sender who is not us: a colleague missing in \"us\", or a group chat to leave out"] += 1
                    if not tel: k = apart(k, {(t, x) for t, _, x in ms})
                    for t, w, x in ms: R.append([k, fix(t), "us" if is_us(w) else "them", x, w])
                    src[s["files"]] += len(ms)
                elif s["type"] == "email":
                    e = email.message_from_binary_file(open(f, "rb"), policy=email.policy.default); a, b = str(e["From"]), str(e["To"]); u = is_us(a) or any(q in a.lower() for q in us)
                    b_ = e.get_body(preferencelist=("plain", "html")); x = b_.get_content() if b_ else ""; x = re.sub(r"<[^>]+>", " ", x) if b_ and b_.get_content_type() == "text/html" else x
                    k = person(e[s["person_header"]] if s.get("person_header") and e[s["person_header"]] else (b if u else a), cc)
                    R.append([k, fix(parsedate_to_datetime(str(e["Date"]))), "us" if u else "them", clean_mail(x), a]); src[s["files"]] += 1
                elif s["type"] == "table":
                    for r in table(f, s.get("sheet")):
                        try:
                            t = r[s["time"][0]] if len(s["time"]) == 1 else " ".join(str(r[c]) for c in s["time"])
                            R.append([person(r[s["person"]], cc), fix(when(t, s.get("format"))), "us" if is_us(r[s["side"]]) else "them", str(r[s["text"]] or ""), str(r.get(s.get("name", ""), "") or "")]); src[s["files"] + (":" + s["sheet"] if s.get("sheet") else "")] += 1
                        except (ValueError, TypeError) as e: bad[f"{s['files']}: {e}"[:120]] += 1
                elif s["type"] == "events":   # free text (call notes, PDFs) that the AI turned into lines: {"person","at","side","text"}
                    for l in open(f, encoding="utf-8"):
                        r = json.loads(l); R.append([person(r["person"], cc), fix(when(r["at"])), r["side"], r["text"], ""]); src[s["files"]] += 1
            except (KeyError, ValueError, TypeError) as e: bad[f"{s['files']}: file skipped, {type(e).__name__} {e}"[:140]] += 1
    double = {k for k, v in twins.items() if len(v) > 1}
    if double: bad["chats whose contacts have the same name: kept apart, and a win under that name is not counted. Use phone numbers"] += sum(len(twins[k]) for k in double)
    for r in R:
        if isinstance(r[0], tuple): r[0] = f"{r[0][0]} #{r[0][1] + 1}" if r[0][0] in double else r[0][0]
    known = {r[0] for r in R}
    for r in R:                                                                  # 812.. joins 62812.. when both are in the messages
        if r[0].isdigit() and cc and cc + r[0] in known: r[0] = cc + r[0]
    seen, M = set(), []
    for r in sorted(R, key=lambda r: (r[0], r[1])):
        q = (r[0], r[1].strftime("%Y%m%d%H%M"), r[2], r[3].strip())
        if r[3].strip() and q not in seen: seen.add(q); M.append(r)
    ids = {k: "c" + hashlib.sha256(k.encode()).hexdigest()[:10] for k in {r[0] for r in M}}   # customers get a code; the key file stays in WORK_DIR
    won, un = collections.Counter(), []
    for s in m.get("results", []):
        for r in table(os.path.join(folder, s["file"]), s.get("sheet")):
            k = same_person(person(r[s["person"]], cc), ids, cc); st = str(r.get(s["status"], "")).strip().lower() if s.get("status") else "won"
            back = st in [w.lower() for w in s.get("undone", UNDONE)]; hit = not back and (st in [w.lower() for w in s["won"]] if s.get("won") else True)
            if k in ids: won[ids[k]] += hit - back                               # a refund takes one win away
            elif hit: un.append(k)
    return M, ids, {c for c, n in won.items() if n > 0}, un, len(R) - len(M), src, bad

def main():
    a = sys.argv
    if a[1] == "peek":
        g = collections.defaultdict(list)
        for d, _, fs in os.walk(a[2]):
            for f in sorted(fs): g[(os.path.relpath(d, a[2]), os.path.splitext(f)[1].lower())].append(os.path.join(d, f))
        for (d, x), fs in sorted(g.items()):
            print(f"\n## {d}/*{x}  {len(fs)} file(s), e.g. {os.path.basename(fs[0])}")
            if x in (".xlsx", ".xlsm"):
                from openpyxl import load_workbook
                wb = load_workbook(fs[0], read_only=True)
                for s in wb: print(f"  sheet {s.title!r}:", [r for r in s.iter_rows(max_row=4, values_only=True)])
            else: print("  " + open(fs[0], "rb").read(700).decode("utf-8", "replace").replace("\n", "\n  "))
        return
    folder, m, out = a[2], json.load(open(a[3], encoding="utf-8")), a[4]; os.makedirs(out, exist_ok=True); M, ids, won, un, dup, src, bad = read(folder, m); cc = str(m.get("country_code", ""))
    if not M: sys.exit("No messages could be read. Check the file names, sides and dates in map.json.\n" + "\n".join(f"- {k} ({v})" for k, v in bad.most_common(12)))
    with open(f"{out}/messages.jsonl", "w", encoding="utf-8") as f:
        for k, t, s, x, w in M: f.write(json.dumps(dict(case=ids[k], at=t.isoformat(), who=s, text=x.strip(), name=w if s == "them" else ""), ensure_ascii=False) + "\n")
    traits = {}                                                                 # details from customer lists: "customers": [{"file", "sheet", "person", "traits": {"source": "Lead source"}}]
    for s in m.get("customers", []):
        for r in table(os.path.join(folder, s["file"]), s.get("sheet")):
            k = same_person(person(r[s["person"]], cc), ids, cc)
            if k in ids: traits.setdefault(ids[k], {}).update({a: re.sub(r"\s+", "_", str(r[c]).strip().lower()) for a, c in s["traits"].items() if r.get(c) not in (None, "")})
    json.dump(traits, open(f"{out}/customers.json", "w")); json.dump(sorted(won), open(f"{out}/results.json", "w")); json.dump({v: k for k, v in ids.items()}, open(f"{out}/PRIVATE_customer_keys.json", "w"))
    side = collections.defaultdict(set); [side[k].add(s) for k, _, s, _, _ in M]
    h = dict(messages=len(M), customers=len(ids), wins=len(won), first=min(r[1] for r in M).date().isoformat(), last=max(r[1] for r in M).date().isoformat(), end=max(r[1] for r in M).isoformat(), read_per_source=dict(src), duplicates_removed=dup, wins_not_found_in_chats=len(set(un)), only_us=sum(v == {"us"} for v in side.values()), only_them=sum(v == {"them"} for v in side.values()), problems=dict(bad.most_common(12)))
    json.dump(h, open(f"{out}/health.json", "w"), indent=1); print(json.dumps(h, indent=1, ensure_ascii=False))
if __name__ == "__main__": main()
