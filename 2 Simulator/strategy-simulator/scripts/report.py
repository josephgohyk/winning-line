"""result.json -> one page a business owner can read. Aggregates only: no customer names, numbers or messages."""
import html
import json
import os
import re
import sys

from prepare import PHASES

LEVEL = dict(confirmed="Sure", likely="Likely", ideas="Idea to test")
PHASE_ENDS = ("until the need is clear", "until they are ready", "until they win")
STYLE = os.path.join(os.path.dirname(os.path.abspath(__file__)), "report.css")
FONTS = ("https://fonts.googleapis.com/css2?family=Shippori+Mincho:wght@700&family=Zen+Kaku+Gothic+New:wght@400;700"
         "&display=swap")
ABOUT = ("A strategy report made by simulating customers from a business's own messages. It shows the best opening, "
         "middle game and endgame on a wooden Go board, the hidden patterns with their ranges, moves that only look "
         "good, and a reality check.")


def esc(x):
    return html.escape(str(x))


def percent(x):
    return f"{100 * x:.0f}%" if x >= .1 else f"{100 * x:.1f}%"


def verdict(result):
    """play: say it plainly. promising: only a test. none: no winner.
    Weak reality checks (under 8 of 10) or under 90% of unseen customers won: never "play"."""
    strategy, checks = result.get("strategy"), result.get("reality") or []
    if not (strategy and strategy["winner"]):
        return "none"
    realistic = sum(x["ok"] for x in checks) >= .8 * len(checks)
    return "play" if strategy.get("beats", 1) >= .9 and realistic else "promising"


class Report:
    """One method per part of the page. Each returns HTML, or nothing when there is nothing to say."""

    def __init__(self, result):
        self.result = result
        self.pack, self.health = result["pack"], result["health"]
        self.patterns, self.strategy = result.get("patterns"), result.get("strategy")
        self.names = self.pack.get("names", {})         # words the owner uses for our codes
        self.win_label = esc(self.pack.get("win_label", "won"))
        self.has_winner = bool(self.strategy and self.strategy["winner"])

    def page(self):
        parts = [self.header(), self.personas(), self.first_test(), self.hidden_patterns(), self.false_friends(),
                 self.reality_check(), self.footer()]
        with open(STYLE, encoding="utf-8") as f:
            style = f.read()
        return ('<!DOCTYPE html><html lang="en"><head><meta charset="utf-8">'
                '<meta name="viewport" content="width=device-width,initial-scale=1"><title>Winning line report</title>'
                f'<meta name="claude:search" content="{ABOUT}"><link rel="stylesheet" href="{FONTS}">'
                f'<style>{style}</style></head><body>{"".join(part or "" for part in parts)}</body></html>')

    # ---------- words ----------
    def nice(self, code):
        """STUDENT_CALL -> Student call, or the owner's own words."""
        return esc(self.names.get(code) or code.replace("_", " ").lower().capitalize())

    def pattern_name(self, name):
        """A pattern in plain words, without codes."""
        for code in sorted([*self.pack["moves"], *self.pack["reactions"]], key=len, reverse=True):
            words = (self.names.get(code) or code.replace("_", " ")).lower()
            name = re.sub(rf"\b{re.escape(code)}\b", words, name)

        def detail(match):
            return (self.names.get(match[0]) or f"{match[1]}: {match[2]}").replace("_", " ").lower()

        name = re.sub(r"\b(\w+)=(\w+)", detail, name).replace("our START", "nothing yet")
        return esc(name[0].upper() + name[1:])

    def persona_name(self, details):
        def one(detail):
            words = ": ".join(part.replace("_", " ") for part in detail.split("="))
            return esc(self.names.get(detail) or words.capitalize())

        return " and ".join(one(detail) for detail in details) or "Everyone else"

    # ---------- top of the page ----------
    def headline(self):
        if self.result.get("stop"):
            return "Too little data to simulate"
        if not self.result["enough"]:
            return "Too little data for a strategy, enough for first clues"
        decision = verdict(self.result)
        if decision == "none":
            return "No winning strategy in this data"
        if decision == "promising":
            return "A promising line, not proven yet"
        now, line = self.strategy["win_now"], self.strategy["win_line"][0]
        return f"Play this line: {percent(now)} {self.win_label} could become {percent(line)}"

    def header(self):
        business = esc(self.pack.get("business", "Your business"))
        out = f"<header><p>{business}</p><h1>{self.headline()}</h1>{self.goal()}"
        if self.has_winner:
            out += self.numbers() + self.board() + self.after_board()
        elif self.result.get("stop"):
            out += f"<p>{esc(self.result['stop'])}</p>"
        else:
            out += f'<p style="margin-top:14px;font-size:18px">{self.why_no_winner()}</p>'
        if self.pack.get("note"):
            out += f'<p style="margin-top:14px"><b>Please read:</b> {esc(self.pack["note"])}</p>'
        return out + "</header>"

    def goal(self):
        goal = self.pack.get("goal") or {}
        if not goal.get("result"):
            return ""
        stand_in = ""
        if goal.get("stand_in_for"):
            stand_in = (f' <b>This is a stand-in for: {esc(goal["stand_in_for"])}</b>, which has too few cases to '
                        "learn from.")
        return (f'<p style="margin-top:12px;font-size:18px"><b>Goal:</b> {esc(goal["result"])}. '
                f'<b>Proof:</b> {esc(goal.get("proof", ""))}.{stand_in}</p>')

    def numbers(self):
        facts = ((f'{self.strategy["games"] / 1e6:,.0f} million', "simulated customers"),
                 (f'{self.strategy["strategies"]:,}', "strategies played"),
                 (self.patterns["tested"], "patterns tested"),
                 (f'{self.health["customers"]:,}', "real customers read"))
        return f'<div class="now">{"".join(f"<span><b>{n}</b>{what}</span>" for n, what in facts)}</div>'

    def why_no_winner(self):
        customers = f'{self.health["customers"]:,}'
        if not self.strategy:
            return (f'We found {self.health["wins_seen"]} wins among {customers} customers. A strategy needs at least '
                    "40 wins and 400 customers. Below are only clues.")
        if self.result.get("first_test"):
            advice = "The strongest idea is below. Test it before you change anything."
        else:
            advice = ("That is a real result: spend your effort elsewhere, such as speed, price or finding better "
                      "customers.")
        return (f'We read {customers} customers and played {self.strategy["games"] / 1e6:,.0f} million simulated ones. '
                f"No way of answering is proven to do better than another. {advice}")

    # ---------- the board: opening, middle game, endgame ----------
    def stone(self, number, move, explanation, choice, small=False):
        tag = f'{LEVEL[choice["level"]]}, {choice["proof"]["effect"]:+.0f} points'
        return (f'<div class="mv"><div class="st{" s" if small else ""}">{number}</div><div class="tx">'
                f'<h3>{self.nice(move)}</h3><p>{explanation}</p><span class="tag">{tag}</span></div></div>')

    def board(self):
        plan, number, out = self.strategy["plan"], 1, '<div class="board">'
        ends = self.pack.get("phase_ends", PHASE_ENDS)
        for main, phase, end in zip(plan, PHASES, ends):
            out += f'<div class="ph"><small>{phase.capitalize()}: {end}</small>'
            if main["move"]:
                out += self.stone(number, main["move"], esc(self.pack["moves"][main["move"]]), main)
                number += 1
            else:
                out += ('<div class="mv"><div class="st open">?</div><div class="tx"><h3>No proven best move</h3>'
                        "<p>Any normal move works about the same here.</p></div></div>")
            for x in plan[4:]:
                if x["where"] == phase and x["move"] and x["move"] != main["move"]:
                    when = f'Only right after: {esc(self.pack["reactions"][x["after"]])}'
                    out += self.stone(number, x["move"], when, x, small=True)
                    number += 1
            avoid = [m for m in main["avoid"] if m.split(".")[0] not in self.pack.get("keep", ())]
            if avoid:
                moves = ", ".join(self.nice(m).lower() for m in avoid[:3])
                out += f'<p class="no"><b>Avoid:</b> {moves}</p>'
            out += "</div>"
        return out + "</div>"

    def after_board(self):
        silent, text = self.strategy["plan"][3]["move"], ""
        if silent:
            text = f'<b>When they go silent:</b> {self.nice(silent)} ({esc(self.pack["moves"][silent])}). '
        out = (f'<p style="margin-top:16px">{text}A point is one more customer in 100 who moves a step forward after '
               "that message.</p>")
        beats = self.strategy.get("beats", 1)
        if beats < .9:
            out += (f'<p style="margin-top:14px"><b>Handle with care:</b> this line beat your team in only '
                    f"{round(100 * beats)}% of the simulated versions of customers it had not learned from. Use it as "
                    "a test, not as a rule.</p>")
        return out

    # ---------- sections ----------
    def personas(self):
        personas = self.result.get("personas") or {}
        if not self.has_winner:
            return None
        if not personas.get("rules"):
            if not personas.get("details"):
                return None
            return ("<section><h2>No persona needs its own line yet</h2><p>We looked for kinds of customers who need a "
                    "different approach, using every detail we had. None did clearly better with their own line. That "
                    "can mean they are alike, or that there are too few cases to see it.</p></section>")

        lift = ""
        if personas.get("own_line"):
            lift = (f' In the simulation, giving each persona its own line lifts the result from '
                    f'{100 * personas["one_line"]:.1f}% to {100 * personas["own_line"]:.1f}%.')
        groups = "".join(self.persona(group) for group in personas["groups"])
        return (f'<section><h2>{len(personas["groups"])} personas, each with its own line</h2><p>We started with one '
                "line for everybody and split only where customers really behaved differently. The data chose this "
                f"number, not us. A red move is special to that persona.{lift}</p>"
                f'<div class="pers">{groups}</div></section>')

    def persona(self, group):
        facts = [f'{percent(group["share"])} of customers', f'{percent(group["win"])} {self.win_label}',
                 f'{group["replies"]:.1f} replies each']
        if group["says"]:
            facts.append(f'most typical: {self.nice(group["says"]).lower()}')
        line = ""
        for x in group["line"]:
            move = self.nice(x["move"]) if x["known"] else "No proven best move"
            line += f'<li class="{"own" if x["own"] else ""}">{move}</li>'
        return (f'<div><h3>{self.persona_name(group["who"])}</h3><small>{", ".join(facts)}</small>'
                f"<ol>{line}</ol></div>")

    def first_test(self):
        test = self.result.get("first_test")
        if not test:
            return None
        after = f', right after: {esc(self.pack["reactions"][test["after"]])}' if test.get("after") else ""
        return (f'<section><div class="two"><div><h2>Test this first</h2><p><b>{self.nice(test["move"])}</b> in the '
                f'{esc(test["where"])}{after}. Give it to every second customer and answer the others as today.</p>'
                f'<p>Today about {percent(test["now"])} move forward at this point. We hope for '
                f'{percent(test["hoped"])}.</p></div><div><div class="big">{test["per_side"]:,}</div><p>customers on '
                "each side are needed to know for sure. Until then this is a strong idea, not proof.</p></div></div>"
                "</section>")

    def hidden_patterns(self):
        found = self.patterns
        if not found:
            return None
        sure, likely = ([r for r in found[level] if "echo_of" not in r] for level in ("confirmed", "likely"))
        out = ("<section><h2>Hidden patterns</h2><p>What moved customers forward or lost them, after allowing for who "
               "they were and where they stood. Dots right of the line help, red dots hurt.</p>")
        if sure:
            out += ('<h3 style="margin-top:22px">Sure</h3><p>Found in one half of your customers and confirmed in the '
                    f'other. Luck alone would give {found["luck"]:.1f}.</p>{self.bars(sure)}')
        if likely:
            out += ('<h3 style="margin-top:30px">Likely</h3><p>True in both halves, less certain. About 1 in 7 of '
                    "these was wrong in our own exams, and more than half when no way of answering works. Luck alone "
                    f'would give {found["luck_likely"]:.1f}.</p>{self.bars(likely[:12])}')
        if found["ideas"]:
            out += ('<h3 style="margin-top:30px">Rare ideas to test</h3><p>Special answers to one customer reaction. '
                    f'Too few cases to prove; luck alone would give {found["luck_ideas"]:.1f}.</p>'
                    f'{self.bars(found["ideas"])}')
        if not (sure or likely or found["ideas"]):
            out += ("<p><b>Nothing held up.</b> Every pattern that looked good in one half of the customers failed in "
                    "the other.</p>")
        return out + "</section>"

    def bars(self, rows):
        """One line per pattern: a dot for the effect and a bar for its likely range."""
        widest = max([abs(r[end]) for r in rows for end in ("low", "high")] + [10])

        def at(value):
            return 50 + 42 * max(-1, min(1, value / widest))

        out = ""
        for r in rows:
            effect, left, width = r["effect"], at(r["low"]), at(r["high"]) - at(r["low"])
            out += (f'<div class="row"><div><b>{self.pattern_name(r["name"])}</b><small>{r["cases"]} customers, likely '
                    f'range {r["low"]:+.0f} to {r["high"]:+.0f}</small></div>'
                    f'<div class="bar" role="img" aria-label="{effect:+.0f} points">'
                    f'<i style="left:{left:.1f}%;width:{width:.1f}%"></i>'
                    f'<u class="{"bad" if effect < 0 else ""}" style="left:{at(effect):.1f}%"></u>'
                    f'<span style="{"left:0" if effect > 0 else "right:0"}">{effect:+.0f}</span></div></div>')
        return out

    def false_friends(self):
        favourites = self.result.get("favourites")
        if not (self.patterns and favourites):
            return None
        items = "".join(
            f"<li><b>{self.nice(move)}</b> went to keen customers {times:.1f} times as often as to cold ones.</li>"
            for move, times in sorted(favourites.items(), key=lambda x: -x[1]))
        return ('<section class="wood"><h2>False friends</h2><p>These look like winners because your team saves them '
                "for customers who were keen anyway. Old data cannot tell whether they work, so they are not in the "
                f"strategy. Only a fair test can.</p><ul>{items}</ul></section>")

    def reality_check(self):
        checks = self.result.get("reality")
        if not checks:
            return None
        passed = sum(x["ok"] for x in checks)
        weak = "" if passed >= .8 * len(checks) else " <b>That is weak: treat the strategy as ideas only.</b>"
        steps = "".join(self.step(step, [x for x in checks if x["step"] == step])
                        for step in dict.fromkeys(x["step"] for x in checks))
        return (f"<section><h2>Do the simulated customers behave like yours?</h2><p>{passed} of {len(checks)} checks "
                "passed. Each compares simulated customers with real ones they were not learned from."
                f'{weak}</p><div class="chk">{steps}</div></section>')

    def step(self, step, checks):
        failed = [f'{percent(x["simulated"])} against {percent(x["real"])}' for x in checks if not x["ok"]]
        problem = f'. Not close enough in one half: {" and ".join(failed)}' if failed else ""
        simulated, real = (percent(sum(x[side] for x in checks) / 2) for side in ("simulated", "real"))
        return (f'<div class="{"f" if failed else ""}"><b>{simulated}</b>simulated, real {real}<br>'
                f'<small>{esc(self.pack.get("step_names", {}).get(step, step))}{problem}</small></div>')

    # ---------- bottom of the page ----------
    def footer(self):
        h = self.health
        sources = "".join(f"<li>{esc(source)}: {n:,}</li>" for source, n in h["read_per_source"].items())
        notes = []
        if h["problems"]:
            notes.append("Could not read: " + "; ".join(f"{esc(what)} ({n})" for what, n in h["problems"].items()))
        if h["wins_not_found_in_chats"]:
            notes.append(f'{h["wins_not_found_in_chats"]} wins had no matching chat.')
        if h.get("wins_not_used"):
            notes.append(f'{h["wins_not_used"]} wins could not be used: we never wrote to them, or it was too recent.')
        if h.get("late_details"):
            details = ", ".join(esc(x.replace("_", " ")) for x in h["late_details"])
            notes.append(f"Left out because it looks filled in after the sale: {details}.")
        if self.pack.get("forbidden"):
            moves = ", ".join(self.nice(m).lower() for m in self.pack["forbidden"])
            notes.append(f"Never recommended, by your own rule: {moves}.")
        exact_gain = ""
        if self.has_winner:
            exact_gain = ("<li>The exact gain. In our exams on invented businesses the true gain was between 60% and "
                          "160% of the simulated one. Expect less in real life.</li>")
        return (f'<footer class="wood"><div class="two"><div><h2>What we read</h2><p>{h["messages"]:,} messages from '
                f'{h["customers"]:,} customers, {h["first"]} to {h["last"]}, {h["wins_seen"]} {self.win_label}.</p>'
                f'<ul>{sources}</ul>{"".join(f"<p>{note}</p>" for note in notes)}</div><div>'
                "<h2>What this cannot tell you</h2><ul><li>What happens if you do something your team has never done."
                "</li><li>Cause for certain. Your team chose who got which message.</li>"
                f"{exact_gain}</ul></div></div></footer>")


def write(result, path):
    with open(path, "w", encoding="utf-8") as f:
        f.write(Report(result).page())


if __name__ == "__main__":
    with open(sys.argv[1]) as f:
        write(json.load(f), sys.argv[2])
