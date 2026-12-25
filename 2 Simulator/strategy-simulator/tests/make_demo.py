"""Two invented businesses with planted hidden strategies and traps, written as messy files.
usage: python3 make_demo.py study|property OUT_DIR [customers] [seed]     truth.json goes to OUT_DIR/../truth_<name>.json, away from the data"""
import csv, json, os, random, sys
from datetime import datetime, timedelta
import math
sg = lambda x: 1 / (1 + math.exp(-x))
FIRST = "Ayu Bima Citra Dewa Eka Fajar Gita Hadi Indra Jaya Kirana Laksmi Made Nanda Oki Putri Raka Sinta Tegar Umi Vira Wahyu Yoga Zara Arun Mei Tan Lina Omar Farid".split()
LAST = "Contoh Sampel Misal Example Demo Tester Fiktif Mockson Placeholder Dummy".split()
B = {
 "study": dict(
  moves=dict(ASK_GOAL=["What do you want to study, and what job do you hope to have after it?", "Before I suggest anything: what is your dream after graduating?", "Tell me about your goal. Which field excites you most?", "What made you think about studying abroad now?"],
   BROCHURE=["Here is our full brochure with all universities: www.example.com/brochure", "Please see the attached list of 40 partner universities.", "I am sending our program catalogue, have a look and let me know.", "All information is in this PDF, please read it first."],
   ASK_GRADES=["Could you share your latest grades and English score?", "What is your GPA and do you have an IELTS result?", "Can you send your school transcript when you have time?"],
   FEE=["The total fee for the first year is about USD 14,500.", "Tuition is USD 11,000 per year plus living cost around USD 700 a month.", "Our service fee is USD 900 and tuition depends on the school, usually USD 9,000 to 15,000."],
   STUDENT_CALL=["Would you like to talk with one of our current students there? They can tell you what it is really like.", "I can set up a short call with a student from your city who is studying there now.", "One of our second year students is happy to chat with you and your family. Shall I arrange it?"],
   VISA_INFO=["For the visa you need a passport, bank statement and acceptance letter.", "The student visa takes around 6 weeks. We help you with every form.", "Visa approval is normal if the documents are complete."],
   DISCOUNT=["Good news, we can give you a special discount on our service fee this week.", "Because you are a serious student, I can reduce the service fee by 20 percent.", "I asked my manager and we can offer you a cheaper service fee."],
   INTAKE_DATE=["The April intake has a seat for you. If we send the form by the 20th, your place is confirmed on the 28th.", "Your place can be held for the 7 April start. The deposit confirms it and we file the papers the next day.", "Here is your timeline: form this Friday, acceptance letter in 10 days, class starts 7 April."],
   PRAISE=["You have a great profile, I am sure you will do well!", "That is wonderful, schools love students like you.", "Amazing background, thank you for sharing."],
   CHECK_IN=["Hi, just checking in. Any update from you?", "Hello, are you still interested?", "Hi again, did you see my last message?"]),
  reacts=dict(ASKS_INFO=["Hi, I saw your ad about studying in Japan. Can you tell me more?", "Hello, how does your program work?", "I want information about studying abroad please"],
   GIVES_INFO=["I want to study design, maybe animation", "I finished high school last year, my GPA is 3.4", "My plan is business, I already have IELTS 6"],
   ASKS_PRICE=["How much is it all together?", "What is the cost for one year?", "Can you tell me the price?"],
   WORRY_FAMILY=["My parents are not sure, they are afraid I will be alone there", "My mother thinks it is too far away", "My family worries it is not safe for me"],
   WORRY_COST=["That is expensive for us", "I am afraid we cannot pay that much", "The cost is a problem for my family"],
   AGREES=["Yes, that sounds good", "Okay, let us do that", "Sure, please go ahead"],
   READY=["I want to register. What do I need to do next?", "I have decided, please start my application", "I am ready to apply, tell me the steps"],
   STALLS=["I will think about it first", "Maybe later, I am busy with exams", "Let me discuss it and come back to you"],
   THANKS=["Thank you!", "Ok thanks", "Thanks for the information"],
   PAID=["I have transferred the deposit just now", "Payment done, please check", "I paid the deposit this morning"]),
  worry="WORRY_FAMILY", worry2="WORRY_COST", trap="DISCOUNT", follow=("CHECK_IN", "STUDENT_CALL"),
  up={1: dict(ASK_GOAL=.8, BROCHURE=-.7, FEE=-.4), 2: dict(BROCHURE=-.4, ASK_GRADES=.2, STUDENT_CALL=-.1), 3: dict(INTAKE_DATE=1.0, FEE=-.5, BROCHURE=-.4)}, key=("STUDENT_CALL", 1.5), rep=dict(BROCHURE=-.4), fup=dict(STUDENT_CALL=.0)),
 "property": dict(
  moves=dict(ASK_LIFE=["How do you live now, and what would you like to change with a new home?", "Tell me about a normal weekday: where do you work and who lives with you?", "What do you miss most in the place where you live today?"],
   ASK_BUDGET=["What budget do you have in mind?", "May I know your price range for the apartment?", "How much would you like to spend at most?"],
   OFFER_VIEWING=["We have a viewing slot tomorrow at 3 pm, shall I book you in?", "Can you come to see the unit this Saturday?", "I can show you the apartment today if you like."],
   SEND_ONE=["Based on what you told me, I picked one apartment for you: 2 rooms, 8 minutes from the station, quiet side.", "This is the one I would choose for you: third floor, morning sun, close to the school.", "Only one home fits your list well right now, so I send you just this one."],
   SEND_MANY=["Here are 25 listings in the area, please choose the ones you like.", "I attach our complete list of available units.", "Please see all our apartments on www.example.com/listings"],
   FINANCE_HELP=["Our loan partner can check your monthly payment for free. Many buyers pay less than their rent.", "Let us calculate the monthly payment together, it is often lower than people think.", "I can ask the bank today how much you could borrow, with no obligation."],
   AREA_INFO=["The area has two supermarkets, a park and a good primary school.", "The neighbourhood is quiet and the train takes 20 minutes to the centre.", "Prices in this area were stable in the last years."],
   PARTNER_VISIT=["Let us do a second visit together with your partner, in the evening, so you both feel the place at night.", "Would your wife or husband like to see it too? I keep the key for you on Thursday.", "Bring your family for a second look, then you can decide together."],
   PRESSURE=["Another buyer is interested, you should decide today.", "This price is only valid until tonight.", "If you wait it will be gone, please sign quickly."],
   VIP=["As a valued client you get our premium service, I will take care of you personally.", "You are on our VIP list now, call me any time.", "I will handle your case personally with priority."],
   CHECK_IN=["Hello, any news from your side?", "Hi, did you have time to look at my message?", "Just a quick reminder from me."]),
  reacts=dict(ASKS_INFO=["Hello, is the apartment near the river still available?", "Hi, I am looking for a home in this area", "I saw your listing, can you tell me more?"],
   GIVES_INFO=["We are three people and I work near the main station", "We need two bedrooms and a balcony", "We rent now and the place is too small"],
   ASKS_PRICE=["What is the price?", "How much is it per month?", "Is the price negotiable?"],
   WORRY_PRICE=["That is more than we can afford", "The monthly payment scares me", "I am not sure the bank gives us that much"],
   WORRY_AREA=["Is it noisy at night there?", "I am worried about the school nearby", "The commute looks too long for me"],
   AGREES=["Yes, that works for me", "Okay, sounds good", "Sure, let us do it"],
   READY=["We like it and want to make an offer", "We would like to take the next step, what do you need from us?", "We decided, we want this one"],
   STALLS=["We need more time to think", "Not now, maybe next month", "We are still comparing other places"],
   THANKS=["Thanks", "Ok, thank you", "Great, thanks a lot"],
   PAID=["We signed and paid the reservation fee", "The reservation payment is done", "Contract signed, thank you for everything"]),
  worry="WORRY_PRICE", worry2="WORRY_AREA", trap="VIP", follow=("CHECK_IN", "SEND_ONE"),
  up={1: dict(ASK_LIFE=.8, OFFER_VIEWING=-.7, SEND_MANY=-.3), 2: dict(SEND_ONE=.8, SEND_MANY=-.6, FINANCE_HELP=-.1), 3: dict(PARTNER_VISIT=1.0, PRESSURE=-.9)}, key=("FINANCE_HELP", 1.4), rep=dict(PRESSURE=-.5), fup=dict(SEND_ONE=.9))}

# harder worlds for version 2: who the customer is changes what works, and one move hides a good and a bad version
WHO = dict(who=(["self", "parent", "partner"], [.5, .3, .2]), budget=(["low", "middle", "high"], [.35, .4, .25]), source=(["ad", "friend", "web"], [.5, .2, .3]), city=(["north", "south", "east", "west"], [.25] * 4), device=(["phone", "computer"], [.7, .3]))
RICH = {"study": dict(split=("ASK_GOAL", dict(job=.5, hobby=-.6)), own=[("who=parent", 1, "ASK_GOAL", -1.0), ("who=parent", 1, "VISA_INFO", 1.5), ("budget=low", 2, "FEE", 1.4), ("source=friend", 1, "STUDENT_CALL", 1.4)]),
        "property": dict(split=("ASK_LIFE", dict(family=.5, commute=-.6)), own=[("who=partner", 1, "ASK_LIFE", -1.0), ("who=partner", 1, "AREA_INFO", 1.5), ("budget=low", 2, "SEND_ONE", -.9), ("budget=low", 2, "ASK_BUDGET", 1.4), ("source=friend", 1, "FINANCE_HELP", 1.4)])}
VARIANT = {"ASK_GOAL.job": ["What job do you hope to have after your studies?", "Which career would make you happy in ten years?", "What kind of work do you want to do later?"], "ASK_GOAL.hobby": ["What do you enjoy doing in your free time?", "Do you have any hobbies?", "What are you interested in outside school?"],
           "ASK_LIFE.family": ["Who will live with you, and what do they need most?", "What does your family miss in the home you have now?", "Tell me who the new home is for."], "ASK_LIFE.commute": ["Where do you work, and how long is your commute?", "How do you travel to work now?", "Which station do you use every day?"]}
def rich(name):
    b = dict(B[name]); m, v = RICH[name]["split"]; mv = {}
    for k, t in b["moves"].items(): mv.update({f"{k}.{x}": VARIANT[f"{k}.{x}"] for x in v} if k == m else {k: t})
    return {**b, "moves": mv, "up": {L: {**{k: x for k, x in u.items() if k != m}, **({f"{m}.{x}": u[m] + d for x, d in v.items()} if m in u else {})} for L, u in b["up"].items()}, "own": RICH[name]["own"]}
# Real-life complications the engine is not told about. Two ordinary moves (SIDE) look good for a reason that has nothing to do with them:
#   season: demand rises over the months while the team also starts using them more
#   star:   one seller wins more by talent and happens to like them
#   sense:  staff feel that a customer is warm today and then use them
STRESS = ""
SIDE = ("ASK_GRADES", "STUDENT_CALL", "ASK_BUDGET", "AREA_INFO")
def simulate(b, n, rnd, policy=None, null=False):
    mv = list(b["moves"]); cases = []; t0 = datetime(2026, 3, 1, 8)
    w = {1: {m: 1 for m in mv}, 2: {m: 1 for m in mv}, 3: {m: 1 for m in mv}}
    for L in w: w[L]["CHECK_IN"] = .3; w[L][b["trap"]] = .5
    for m in b["up"][1]: w[1][m] = 2.2
    for m in b["up"][3]: w[3][m] = 1.6
    for i in range(n):
        who = {k: rnd.choices(*x)[0] for k, x in WHO.items()} if "own" in b else {}; tags = {f"{k}={x}" for k, x in who.items()}; ty = rnd.choices([2, 1, 0], [.17, .38, .45])[0]; sh = (-.9, 0, 1.0)[ty]; L, r = 1, "ASKS_INFO"; t = t0 + timedelta(hours=rnd.random() * 24 * 180); ev = [(t, "them", r)]; fu = 0; won = False; star = STRESS == "star" and rnd.random() < .4
        for k in range(25):
            wait = min(140, math.exp(rnd.gauss(1.0, 1.5))) if not fu else rnd.uniform(48, 120)
            ww = dict(w[L]); ww[b["trap"]] *= (.3, 1, 5)[ty]                       # trap: staff give it to customers who are keen anyway
            month = min(1, (t - t0).total_seconds() / 86400 / 180); warm = rnd.gauss(0, 1) if STRESS == "sense" else 0
            extra = {"season": 1.2 * (month - .5), "star": .6 * star, "sense": .6 * warm}.get(STRESS, 0); push = {"season": 6 ** (2 * month - 1), "star": 3 if star else 1, "sense": math.exp(.8 * warm)}.get(STRESS, 1)
            for q in SIDE:
                if q in ww: ww[q] *= push
            if L < 3 : [ww.__setitem__(m, .25) for m in b["up"][3] if b["up"][3][m] > .5]
            if r == b["worry"]: ww[b["key"][0]] *= 1.5
            m = rnd.choices(b["follow"], [.65, .35])[0] if fu else rnd.choices(list(ww), list(ww.values()))[0]
            if policy: m = (policy(L, r, fu, tags) if "own" in b else policy(L, r, fu)) or m
            t += timedelta(hours=wait); ev.append((t, "us", m))
            p = sg(.75 + sh * .8 + (0 if null else b["rep"].get(m, 0)) + ((0 if null else b["fup"].get(m, 0)) - 1.3 if fu else 0) - (.9 if wait > 24 and not fu else 0) + .25 * (L - 1) + .5 * extra)
            if rnd.random() > p:
                if fu >= 2 or rnd.random() > .4: break
                fu += 1; continue
            fu = 0; t += timedelta(hours=min(60, math.exp(rnd.gauss(.8 - .5 * ty, 1.2))))
            u = {1: -.4, 2: -1.7, 3: -1.7}[L] + sh * .7 + extra + (0 if null else b["up"][L].get(m, 0))
            if not null and L == 2 and m == b["key"][0] and r == b["worry"]: u += b["key"][1]    # the hidden combination
            if not null: u += sum(x for a, l, q, x in b.get("own", ()) if l == L and a in tags and m.split(".")[0] == q)
            if rnd.random() < sg(u):
                L += 1
                if L == 4: ev.append((t, "them", "PAID")); won = True; break
                r = {2: "GIVES_INFO", 3: "READY"}[L]
            else: r = rnd.choices(["GIVES_INFO", "ASKS_PRICE", b["worry"], b["worry2"], "AGREES", "STALLS", "THANKS"] if L > 1 else ["ASKS_INFO", "ASKS_PRICE", "THANKS", "STALLS", b["worry2"]], [1.2, 1, 1.5, .9, (.4, .8, 1.6)[ty], .8, .5] if L > 1 else [2, 1.2, 1, .8, .4])[0]
            ev.append((t, "them", r))
        cases.append(dict(i=i, name=f"{rnd.choice(FIRST)} {rnd.choice(LAST)}", phone=f"+62800{1000000 + i * 37 % 8999999:07d}", ev=ev, won=won, type=ty, who=who))
    return cases

def write(name, out, n, seed, rich_world=False):
    rnd = random.Random(seed); b = rich(name) if rich_world else B[name]; cs = simulate(b, n, rnd); os.makedirs(out, exist_ok=True)
    say = lambda who, c, x: (rnd.choice(["", "", f"Hi {x['name'].split()[0]}, ", f"{x['name'].split()[0]}, "]) if who == "us" else "") + rnd.choice((b["moves"] if who == "us" else b["reacts"])[c])
    def phone(p): return rnd.choice([p, p.replace("+62", "0"), p[:3] + " " + p[3:6] + "-" + p[6:10] + "-" + p[10:], p[1:]])
    if name == "study":
        os.makedirs(f"{out}/whatsapp exports", exist_ok=True); os.makedirs(f"{out}/mail", exist_ok=True)
        for x in cs:
            if x["i"] % 5:
                with open(f"{out}/whatsapp exports/WhatsApp Chat with {x['name']} {x['phone']}.txt", "w") as f:
                    f.write(f"{x['ev'][0][0]:%d/%m/%y, %H:%M} - Messages and calls are end-to-end encrypted. No one outside of this chat can read them.\n")
                    for t, who, c in x["ev"]:
                        s = say(who, c, x)
                        if rnd.random() < .15 and ". " in s: s = s.replace(". ", ".\n", 1)      # line breaks inside a message
                        f.write(f"{t:%d/%m/%y, %H:%M} - {'Global Steps Office' if who == 'us' else x['name']}: {s}\n")
            else:
                for j, (t, who, c) in enumerate(x["ev"]):
                    me, you = "office@globalsteps.example", f"{x['name'].lower().replace(' ', '.')}{x['i']}@mail.example"
                    with open(f"{out}/mail/{x['i']:05d}_{j:02d}.eml", "w") as f: f.write(f"From: {me if who == 'us' else you}\nTo: {you if who == 'us' else me}\nDate: {t:%a, %d %b %Y %H:%M:%S} +0900\nSubject: {'Re: ' if j else ''}Studying abroad\nX-Phone: {x['phone']}\n\n{say(who, c, x)}\n\n--\nSent from my phone\n")
        with open(f"{out}/enrolled students FINAL v2.csv", "w", newline="") as f:
            w = csv.writer(f, delimiter=";"); w.writerow(["No", "Student Name", "Phone no.", "Deposit?", "remark"])
            for x in rnd.sample([x for x in cs if x["won"]], sum(x["won"] for x in cs)): w.writerow([x["i"], x["name"].upper() if rnd.random() < .3 else x["name"], phone(x["phone"]), rnd.choice(["yes", "PAID", "Y", "paid"]), rnd.choice(["", "", "nice family"])])
    else:
        rows = []
        for x in cs:
            for t, who, c in x["ev"]: rows.append([t, x["phone"], x["name"], who, say(who, c, x)])
        rows.sort(key=lambda r: r[0]); half = len(rows) // 2
        with open(f"{out}/chat_dump_old_system.csv", "w", newline="") as f:
            w = csv.writer(f); w.writerow(["timestamp", "contact_phone", "contact_name", "direction", "body"])
            for r in rows[:half]: w.writerow([f"{r[0]:%Y-%m-%d %H:%M:%S}", phone(r[1]), r[2], "OUT" if r[3] == "us" else "IN", r[4]])
        from openpyxl import Workbook
        wb = Workbook(); s = wb.active; s.title = "messages new tool"; s.append(["Date", "Time", "Client tel", "From", "Message text"])
        for r in rows[half:]: s.append([f"{r[0]:%d.%m.%Y}", f"{r[0]:%H:%M}", phone(r[1]), "agent" if r[3] == "us" else "client", r[4]])
        d = wb.create_sheet("deals"); d.append(["client tel", "status", "fee"])
        for x in cs:
            if x["won"]: d.append([phone(x["phone"]), rnd.choice(["Closed won", "won"]), 3000])
            elif rnd.random() < .1: d.append([phone(x["phone"]), "lost", None])
        wb.save(f"{out}/new tool export.xlsx")
    if rich_world:                                                              # a separate customer list, with the usual gaps and mixed spelling
        with open(f"{out}/customer list.csv", "w", newline="") as f:
            w = csv.writer(f); w.writerow(["Mobile", "Who is asking", "Budget", "Lead source", "City", "Device"])
            for x in rnd.sample(cs, len(cs)): w.writerow([phone(x["phone"])] + [("" if rnd.random() < .05 else z.upper() if rnd.random() < .1 else z.capitalize() if rnd.random() < .2 else z) for z in x["who"].values()])
    truth = dict(customers=n, wins=sum(x["won"] for x in cs), turns=sum(len(x["ev"]) for x in cs), up=b["up"], hidden=dict(move=b["key"][0], after=b["worry"], effect=b["key"][1]), trap=b["trap"], follow_up=b["fup"], text={**{t: m for m, v in b["moves"].items() for t in v}, **{t: m for m, v in b["reacts"].items() for t in v}}, moves=list(b["moves"]), reacts=list(b["reacts"]))
    json.dump(truth, open(os.path.join(os.path.dirname(os.path.abspath(out)), f"truth_{name}.json"), "w"), indent=1); return truth
if __name__ == "__main__":
    a = sys.argv; r = write(a[1], a[2], int(a[3]) if len(a) > 3 else 2000, int(a[4]) if len(a) > 4 else 1); print(a[1], {k: r[k] for k in ("customers", "wins", "turns")})
