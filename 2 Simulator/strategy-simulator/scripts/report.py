"""result.json -> one page a business owner can read. Aggregates only: no customer names, numbers or messages."""
import html, json, re, sys
esc = lambda x: html.escape(str(x)); NAMES = {}; nice = lambda c: esc(NAMES.get(c) or c.replace("_", " ").lower().capitalize()); pc = lambda x: f"{100 * x:.0f}%" if x >= .1 else f"{100 * x:.1f}%"
LEVEL = dict(confirmed="Sure", likely="Likely", ideas="Idea to test")
CSS = """:root{color-scheme:light dark;--wood:light-dark(#e6bb6e,#2b1c0c);--line:light-dark(#4a2f10,#a87a3c);--paper:light-dark(#fffaf0,#1a1209);--ink:light-dark(#1b130a,#f6ead6);--soft:light-dark(#6b5334,#c9ad82);--seal:light-dark(#b3261e,#ff7a66);--b:light-dark(#14110e,#0a0806);--w:light-dark(#fdfcf8,#efe7d8)}
:root[data-theme=light]{color-scheme:light}:root[data-theme=dark]{color-scheme:dark}*{box-sizing:border-box;min-width:0}
body{margin:0;background:var(--paper);color:var(--ink);font:16px/1.55 "Zen Kaku Gothic New",system-ui,sans-serif;overflow-x:clip}
h1,h2,h3{font-family:"Shippori Mincho",Georgia,serif;line-height:1.08;margin:0;text-wrap:balance}h1{font-size:clamp(32px,5vw,50px);max-width:19ch}h2{font-size:clamp(24px,3vw,32px);margin-bottom:6px}h3{font-size:20px;line-height:1.2}p{margin:0 0 10px;max-width:68ch}
section,header,footer{padding:clamp(28px,4vw,56px) max(5vw,16px)}section>*,header>*,footer>*{max-width:1180px;margin-inline:auto}
header{background:var(--wood)}.now{display:flex;flex-wrap:wrap;gap:8px 28px;margin-top:14px;font-size:17px}.now b{font-family:"Shippori Mincho",Georgia,serif;font-size:30px;margin-right:6px;font-variant-numeric:tabular-nums}
.board{margin-top:28px;display:grid;grid-template-columns:repeat(3,minmax(0,1fr));border:2px solid var(--line);background-image:linear-gradient(var(--line) 1px,transparent 1px),linear-gradient(90deg,var(--line) 1px,transparent 1px);background-size:44px 44px;background-position:21px 21px}
.ph{padding:20px 18px 24px;border-right:2px solid var(--line)}.ph:last-child{border:0}.ph>small{display:inline-block;background:var(--wood);padding:0 6px;font-size:15px}
.mv{display:grid;grid-template-columns:52px minmax(0,1fr);gap:12px;align-items:start;margin-top:14px}.st{width:52px;height:52px;border-radius:50%;background:var(--b);color:#fff;display:grid;place-items:center;font:700 21px "Shippori Mincho",Georgia,serif;box-shadow:inset 7px 7px 12px #ffffff38,2px 4px 0 #0000003d}.st.open{background:var(--w);color:#1b130a;box-shadow:inset -6px -6px 10px #0000001f,2px 4px 0 #0000003d}.st.s{width:38px;height:38px;font-size:16px;margin:4px 7px}
.tx{background:var(--wood);padding:4px 8px 6px}.tx p{margin:2px 0 0;font-size:15px;line-height:1.4}.tag{font-size:14px;color:var(--seal);font-weight:700}.no{font-size:15px;margin-top:16px;background:var(--wood);padding:4px 8px}
.row{display:grid;grid-template-columns:minmax(0,1fr) minmax(0,1fr);gap:4px 22px;padding:12px 0;border-top:1px solid var(--line);align-items:center}.row b{font-weight:700}.row small{color:var(--soft);font-size:14px;display:block}.bar{position:relative;height:26px;background:linear-gradient(90deg,transparent calc(50% - 1px),var(--line) calc(50% - 1px) calc(50% + 1px),transparent 0)}.bar i{position:absolute;top:10px;height:6px;border-radius:3px;background:var(--ink);opacity:.35}.bar u{position:absolute;top:4px;width:18px;height:18px;margin-left:-9px;border-radius:50%;background:var(--ink)}.bar u.bad{background:var(--seal)}
.bar span{position:absolute;top:0;font-size:15px;font-weight:700;font-variant-numeric:tabular-nums}.chk{display:grid;grid-template-columns:repeat(auto-fit,minmax(190px,1fr));gap:18px;margin-top:16px}.chk div{border-top:3px solid var(--ink);padding-top:8px}.chk div.f{border-color:var(--seal)}.chk b{font:700 26px "Shippori Mincho",Georgia,serif;display:block;font-variant-numeric:tabular-nums}.chk small{color:var(--soft);font-size:14px}
.two{display:grid;grid-template-columns:repeat(2,minmax(0,1fr));gap:clamp(20px,4vw,56px)}.wood{background:var(--wood)}.big{font:700 clamp(40px,6vw,64px)/1 "Shippori Mincho",Georgia,serif;font-variant-numeric:tabular-nums}li{margin-bottom:6px}ul{padding-left:20px;margin:8px 0}
.pers{display:grid;grid-template-columns:repeat(auto-fit,minmax(250px,1fr));gap:26px;margin-top:18px}.pers>div{border-top:3px solid var(--ink);padding-top:10px}.pers small{color:var(--soft);font-size:14px}.pers ol{padding-left:20px;margin:10px 0 0}.pers .own{color:var(--seal);font-weight:700}
@media(max-width:760px){.board,.two{grid-template-columns:minmax(0,1fr)}.ph{border-right:0;border-bottom:2px solid var(--line)}.row{grid-template-columns:minmax(0,1fr)}}"""

def name(x, pack):
    n = x["name"]
    for c in sorted([*pack["moves"], *pack["reactions"]], key=len, reverse=True): n = re.sub(rf"\b{re.escape(c)}\b", (NAMES.get(c) or c.replace("_", " ")).lower(), n)
    n = re.sub(r"\b(\w+)=(\w+)", lambda g: (NAMES.get(g[0]) or f"{g[1]}: {g[2]}").replace("_", " ").lower(), n).replace("our START", "nothing yet"); return esc(n[0].upper() + n[1:])
def bars(rows, pack):
    m = max([abs(v) for r in rows for v in (r["low"], r["high"])] + [10]); at = lambda v: 50 + 42 * max(-1, min(1, v / m)); o = ""
    for r in rows:
        e = r["effect"]; o += f'<div class="row"><div><b>{name(r, pack)}</b><small>{r["cases"]} customers, likely range {r["low"]:+.0f} to {r["high"]:+.0f}</small></div><div class="bar" role="img" aria-label="{e:+.0f} points"><i style="left:{at(r["low"]):.1f}%;width:{at(r["high"]) - at(r["low"]):.1f}%"></i><u class="{"bad" if e < 0 else ""}" style="left:{at(e):.1f}%"></u><span style="{"left:0" if e > 0 else "right:0"}">{e:+.0f}</span></div></div>'
    return o

def verdict(d):
    """play: say it plainly. promising: only a test. none: no winner. Weak reality checks (under 8 of 10) or under 90% of unseen customers won: never "play"."""
    s, r = d.get("strategy"), d.get("reality") or []
    if not (s and s["winner"]): return "none"
    return "play" if s.get("beats", 1) >= .9 and sum(x["ok"] for x in r) >= .8 * len(r) else "promising"

def write(d, path):
    NAMES.clear(); NAMES.update(d["pack"].get("names", {})); p, h, f, s = d["pack"], d["health"], d.get("patterns"), d.get("strategy"); wl = esc(p.get("win_label", "won")); biz = esc(p.get("business", "Your business")); B = []
    win = s and s["winner"]
    if d.get("stop"): head = "Too little data to simulate"
    elif not d["enough"]: head = "Too little data for a strategy, enough for first clues"
    elif not win: head = "No winning strategy in this data"
    elif verdict(d) == "promising": head = "A promising line, not proven yet"
    else: head = f"Play this line: {pc(s['win_now'])} {wl} could become {pc(s['win_line'][0])}"
    g = p.get("goal") or {}; B.append(f'<header><p>{biz}</p><h1>{head}</h1>')
    if g.get("result"): B.append(f'<p style="margin-top:12px;font-size:18px"><b>Goal:</b> {esc(g["result"])}. <b>Proof:</b> {esc(g.get("proof", ""))}.{" <b>This is a stand-in for: " + esc(g["stand_in_for"]) + "</b>, which has too few cases to learn from." if g.get("stand_in_for") else ""}</p>')
    if win:
        B.append(f'<div class="now"><span><b>{s["games"] / 1e6:,.0f} million</b>simulated customers</span><span><b>{s["strategies"]:,}</b>strategies played</span><span><b>{f["tested"]}</b>patterns tested</span><span><b>{h["customers"]:,}</b>real customers read</span></div><div class="board">'); k = 1
        for i, ph in enumerate(("opening", "middle game", "endgame")):
            x = s["plan"][i]; B.append(f'<div class="ph"><small>{ph.capitalize()}: {p.get("phase_ends", ("until the need is clear", "until they are ready", "until they win"))[i]}</small>')
            if x["move"]: B.append(f'<div class="mv"><div class="st">{k}</div><div class="tx"><h3>{nice(x["move"])}</h3><p>{esc(p["moves"][x["move"]])}</p><span class="tag">{LEVEL[x["level"]]}, {x["proof"]["effect"]:+.0f} points</span></div></div>'); k += 1
            else: B.append('<div class="mv"><div class="st open">?</div><div class="tx"><h3>No proven best move</h3><p>Any normal move works about the same here.</p></div></div>')
            for y in s["plan"][4:]:
                if y["where"] == ph and y["move"] and y["move"] != x["move"]: B.append(f'<div class="mv"><div class="st s">{k}</div><div class="tx"><h3>{nice(y["move"])}</h3><p>Only right after: {esc(p["reactions"][y["after"]])}</p><span class="tag">{LEVEL[y["level"]]}, {y["proof"]["effect"]:+.0f} points</span></div></div>'); k += 1
            x["avoid"] = [a for a in x["avoid"] if a.split(".")[0] not in p.get("keep", ())]
            if x["avoid"]: B.append(f'<p class="no"><b>Avoid:</b> {", ".join(nice(a).lower() for a in x["avoid"][:3])}</p>')
            B.append("</div>")
        z = s["plan"][3]; B.append(f'</div><p style="margin-top:16px">{"<b>When they go silent:</b> " + nice(z["move"]) + " (" + esc(p["moves"][z["move"]]) + "). " if z["move"] else ""}A point is one more customer in 100 who moves a step forward after that message.</p>')
        if s.get("beats", 1) < .9: B.append(f'<p style="margin-top:14px"><b>Handle with care:</b> this line beat your team in only {round(100 * s["beats"])}% of the simulated versions of customers it had not learned from. Use it as a test, not as a rule.</p>')
    elif d.get("stop"): B.append(f"<p>{esc(d['stop'])}</p>")
    else: B.append(f'<p style="margin-top:14px;font-size:18px">{"We read " + format(h["customers"], ",") + " customers and played " + format(s["games"] / 1e6, ",.0f") + " million simulated ones. No way of answering is proven to do better than another. " + ("The strongest idea is below. Test it before you change anything." if d.get("first_test") else "That is a real result: spend your effort elsewhere, such as speed, price or finding better customers.") if s else "We found " + str(h["wins_seen"]) + " wins among " + format(h["customers"], ",") + " customers. A strategy needs at least 40 wins and 400 customers. Below are only clues."}</p>')
    if p.get("note"): B.append(f'<p style="margin-top:14px"><b>Please read:</b> {esc(p["note"])}</p>')
    B.append("</header>")
    P = d.get("personas") or {}
    if win and P.get("rules"):
        what = lambda a: esc(NAMES.get(a) or ": ".join(q.replace("_", " ") for q in a.split("=")).capitalize()); B.append(f'<section><h2>{len(P["groups"])} personas, each with its own line</h2><p>We started with one line for everybody and split only where customers really behaved differently. The data chose this number, not us. A red move is special to that persona.{f" In the simulation, giving each persona its own line lifts the result from {100 * P["one_line"]:.1f}% to {100 * P["own_line"]:.1f}%." if P.get("own_line") else ""}</p><div class="pers">')
        for g in P["groups"]:
            t = " and ".join(what(a) for a in g["who"]) or "Everyone else"; bits = [f'{pc(g["share"])} of customers', f'{pc(g["win"])} {wl}', f'{g["replies"]:.1f} replies each'] + ([f'most typical: {nice(g["says"]).lower()}'] if g["says"] else [])
            B.append(f'<div><h3>{t}</h3><small>{", ".join(bits)}</small><ol>' + "".join(f'<li class="{"own" if x["own"] else ""}">{nice(x["move"]) if x["known"] else "No proven best move"}</li>' for x in g["line"]) + "</ol></div>")
        B.append("</div></section>")
    elif win and P.get("details"): B.append("<section><h2>No persona needs its own line yet</h2><p>We looked for kinds of customers who need a different approach, using every detail we had. None did clearly better with their own line. That can mean they are alike, or that there are too few cases to see it.</p></section>")
    if d.get("first_test"):
        t = d["first_test"]; B.append(f'<section><div class="two"><div><h2>Test this first</h2><p><b>{nice(t["move"])}</b> in the {esc(t["where"])}{", right after: " + esc(p["reactions"][t["after"]]) if t.get("after") else ""}. Give it to every second customer and answer the others as today.</p><p>Today about {pc(t["now"])} move forward at this point. We hope for {pc(t["hoped"])}.</p></div><div><div class="big">{t["per_side"]:,}</div><p>customers on each side are needed to know for sure. Until then this is a strong idea, not proof.</p></div></div></section>')
    if f:
        cl = [r for r in f["confirmed"] if "echo_of" not in r]; li = [r for r in f["likely"] if "echo_of" not in r]
        B.append(f'<section><h2>Hidden patterns</h2><p>What moved customers forward or lost them, after allowing for who they were and where they stood. Dots right of the line help, red dots hurt.</p>')
        if cl: B.append(f'<h3 style="margin-top:22px">Sure</h3><p>Found in one half of your customers and confirmed in the other. Luck alone would give {f["luck"]:.1f}.</p>{bars(cl, p)}')
        if li: B.append(f'<h3 style="margin-top:30px">Likely</h3><p>True in both halves, less certain. About 1 in 7 of these was wrong in our own exams, and more than half when no way of answering works. Luck alone would give {f["luck_likely"]:.1f}.</p>{bars(li[:12], p)}')
        if f["ideas"]: B.append(f'<h3 style="margin-top:30px">Rare ideas to test</h3><p>Special answers to one customer reaction. Too few cases to prove; luck alone would give {f["luck_ideas"]:.1f}.</p>{bars(f["ideas"], p)}')
        if not (cl or li or f["ideas"]): B.append("<p><b>Nothing held up.</b> Every pattern that looked good in one half of the customers failed in the other.</p>")
        B.append("</section>")
        if d.get("favourites"):
            rows = "".join(f'<li><b>{nice(m)}</b> went to keen customers {x:.1f} times as often as to cold ones.</li>' for m, x in sorted(d["favourites"].items(), key=lambda q: -q[1])); B.append(f'<section class="wood"><h2>False friends</h2><p>These look like winners because your team saves them for customers who were keen anyway. Old data cannot tell whether they work, so they are not in the strategy. Only a fair test can.</p><ul>{rows}</ul></section>')
    if d.get("reality"):
        r = d["reality"]; ok = sum(x["ok"] for x in r); B.append(f'<section><h2>Do the simulated customers behave like yours?</h2><p>{ok} of {len(r)} checks passed. Each compares simulated customers with real ones they were not learned from.{"" if ok >= .8 * len(r) else " <b>That is weak: treat the strategy as ideas only.</b>"}</p><div class="chk">')
        for st in dict.fromkeys(x["step"] for x in r): q = [x for x in r if x["step"] == st]; B.append(f'<div class="{"" if all(x["ok"] for x in q) else "f"}"><b>{pc(sum(x["simulated"] for x in q) / 2)}</b>simulated, real {pc(sum(x["real"] for x in q) / 2)}<br><small>{esc(p.get("step_names", {}).get(st, st))}{"" if all(x["ok"] for x in q) else ". Not close enough in one half: " + " and ".join(f"{pc(x["simulated"])} against {pc(x["real"])}" for x in q if not x["ok"])}</small></div>')
        B.append("</div></section>")
    B.append(f'<footer class="wood"><div class="two"><div><h2>What we read</h2><p>{h["messages"]:,} messages from {h["customers"]:,} customers, {h["first"]} to {h["last"]}, {h["wins_seen"]} {wl}.</p><ul>{"".join(f"<li>{esc(k)}: {v:,}</li>" for k, v in h["read_per_source"].items())}</ul>{"<p>Could not read: " + "; ".join(f"{esc(k)} ({v})" for k, v in h["problems"].items()) + "</p>" if h["problems"] else ""}{f"<p>{h["wins_not_found_in_chats"]} wins had no matching chat.</p>" if h["wins_not_found_in_chats"] else ""}{f"<p>{h["wins_not_used"]} wins could not be used: we never wrote to them, or it was too recent.</p>" if h.get("wins_not_used") else ""}{"<p>Left out because it looks filled in after the sale: " + ", ".join(esc(a.replace("_", " ")) for a in h["late_details"]) + ".</p>" if h.get("late_details") else ""}{"<p>Never recommended, by your own rule: " + ", ".join(nice(m).lower() for m in p["forbidden"]) + ".</p>" if p.get("forbidden") else ""}</div><div><h2>What this cannot tell you</h2><ul><li>What happens if you do something your team has never done.</li><li>Cause for certain. Your team chose who got which message.</li>{"<li>The exact gain. In our exams on invented businesses the true gain was between 60% and 160% of the simulated one. Expect less in real life.</li>" if win else ""}</ul></div></div></footer>')
    open(path, "w", encoding="utf-8").write(f'<!DOCTYPE html><html lang="en"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1"><title>Winning line report</title><meta name="claude:search" content="A strategy report made by simulating customers from a business\'s own messages. It shows the best opening, middle game and endgame on a wooden Go board, the hidden patterns with their ranges, moves that only look good, and a reality check."><link rel="stylesheet" href="https://fonts.googleapis.com/css2?family=Shippori+Mincho:wght@700&family=Zen+Kaku+Gothic+New:wght@400;700&display=swap"><style>{CSS}</style></head><body>{"".join(B)}</body></html>')
if __name__ == "__main__": write(json.load(open(sys.argv[1])), sys.argv[2])
