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
        if sep: out.append([datetime(yr, d[mo], d[da], hh, int(h[2]), int(h[3] or 0)), who.strip("\u200e "), text])
    return out

def person(x, cc=""):
    """One key per customer: phone if there is one, else e-mail, else name."""
    x = str(x or "").strip(); m = re.search(r"[\w.+-]+@[\w-]+\.[\w.]+", x)
    if m: return m[0].lower()
    p = re.search(r"\+?\d[\d\s().\-]{6,}\d", x)
    if p:
        g = re.sub(r"\D", "", p[0]); g = g[2:] if g.startswith("00") else g
        if g.startswith("0") and cc: g = cc + g[1:]
        return g
    return re.sub(r"\s+", " ", x).lower()

def when(v, fmt=None):
    if isinstance(v, datetime): return v
    v = str(v).strip()
    if fmt: return datetime.strptime(v, fmt)
    try: return datetime.fromisoformat(v.replace("Z", "+00:00"))
    except ValueError: pass
    for f in ("%Y/%m/%d %H:%M:%S", "%Y/%m/%d %H:%M"):
        try: return datetime.strptime(v, f)
        except ValueError: pass
    raise ValueError(f"time not understood: {v[:30]!r}. Add \"format\" to this source in map.json")

def clean_mail(t):
    t = re.split(r"\n--\s*\n|\nOn .{5,80} wrote:|\n-+ ?Original Message|\nSent from my ", t)[0]
    return "\n".join(l for l in t.splitlines() if not l.startswith(">")).strip()

def read(folder, m):
    us = [u.lower() for u in m["us"]]; cc = str(m.get("country_code", "")); tz = timezone(timedelta(hours=float(m.get("utc_offset", 0)))); R, bad, src = [], collections.Counter(), collections.Counter()
    fix = lambda t: t if t.tzinfo else t.replace(tzinfo=tz)
    is_us = lambda x: any(u == str(x).strip().lower() or ("@" in u and u in str(x).lower()) for u in us)
    for s in m["sources"]:
        files = sorted(glob.glob(os.path.join(folder, s["files"]), recursive=True))
        if not files: bad[f"no file matches {s['files']}"] += 1
        for f in files:
            try:
                if s["type"] == "whatsapp":
                    ms = whatsapp(f, s.get("date_order", "dmy")); names = [w for _, w, _ in ms if not is_us(w)]; base = os.path.basename(f)
                    k = person(base, cc) if re.search(r"\d{7}", base) else person(names[0] if names else base, cc)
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
            except (KeyError, ValueError, TypeError) as e: bad[f"{os.path.basename(f)}: {type(e).__name__} {e}"[:140]] += 1
    seen, M = set(), []
    for r in sorted(R, key=lambda r: (r[0], r[1])):
        q = (r[0], r[1].strftime("%Y%m%d%H%M"), r[2], r[3].strip())
        if r[3].strip() and q not in seen: seen.add(q); M.append(r)
    ids = {k: "c" + hashlib.sha256(k.encode()).hexdigest()[:10] for k in {r[0] for r in M}}   # customers get a code; the key file stays in WORK_DIR
    won, lost, un = set(), set(), []
    for s in m.get("results", []):
        for r in table(os.path.join(folder, s["file"]), s.get("sheet")):
            k = person(r[s["person"]], cc); st = str(r.get(s["status"], "")).strip().lower() if s.get("status") else "won"
            hit = st in [w.lower() for w in s["won"]] if s.get("won") else True
            if k not in ids: un.append(k); continue
            (won if hit else lost).add(ids[k])
    return M, ids, won, un, len(R) - len(M), src, bad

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
    folder, m, out = a[2], json.load(open(a[3], encoding="utf-8")), a[4]; os.makedirs(out, exist_ok=True); M, ids, won, un, dup, src, bad = read(folder, m)
    with open(f"{out}/messages.jsonl", "w", encoding="utf-8") as f:
        for k, t, s, x, w in M: f.write(json.dumps(dict(case=ids[k], at=t.isoformat(), who=s, text=x.strip(), name=w if s == "them" else ""), ensure_ascii=False) + "\n")
    json.dump(sorted(won), open(f"{out}/results.json", "w")); json.dump({v: k for k, v in ids.items()}, open(f"{out}/PRIVATE_customer_keys.json", "w"))
    side = collections.defaultdict(set); [side[k].add(s) for k, _, s, _, _ in M]
    h = dict(messages=len(M), customers=len(ids), wins=len(won), first=min(r[1] for r in M).date().isoformat(), last=max(r[1] for r in M).date().isoformat(), end=max(r[1] for r in M).isoformat(), read_per_source=dict(src), duplicates_removed=dup, wins_not_found_in_chats=len(set(un)), only_us=sum(v == {"us"} for v in side.values()), only_them=sum(v == {"them"} for v in side.values()), problems=dict(bad.most_common(12)))
    json.dump(h, open(f"{out}/health.json", "w"), indent=1); print(json.dumps(h, indent=1, ensure_ascii=False))
if __name__ == "__main__": main()
