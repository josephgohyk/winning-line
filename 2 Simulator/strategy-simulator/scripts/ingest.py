#!/usr/bin/env python3
"""Messy files in, one clean message list out. Works offline.

python3 ingest.py peek DATA_DIR                     show what is in the folder, so map.json can be written
python3 ingest.py read DATA_DIR map.json WORK_DIR   -> WORK_DIR/messages.jsonl, results.json, health.json
"""
import collections
import csv
import email
import email.policy
import glob
import hashlib
import json
import os
import re
import sys
from datetime import datetime, timedelta, timezone
from email.utils import parsedate_to_datetime
from typing import NamedTuple


class Message(NamedTuple):
    person: str
    at: datetime
    side: str           # "us" or "them"
    text: str
    name: str


# ---------- tables ----------
def decode(raw):
    for encoding in ("utf-8-sig", "cp932", "cp1252", "latin-1"):        # latin-1 reads anything
        try:
            return raw.decode(encoding)
        except UnicodeDecodeError:
            pass


def table(path, sheet=None):
    """The rows of a csv, tsv or xlsx file as dicts."""
    if path.lower().endswith((".xlsx", ".xlsm")):
        from openpyxl import load_workbook
        book = load_workbook(path, read_only=True, data_only=True)
        rows = book[sheet or book.sheetnames[0]].iter_rows(values_only=True)
        head = [str(h).strip() if h is not None else f"col{i}" for i, h in enumerate(next(rows))]
        return [dict(zip(head, row)) for row in rows if any(cell is not None for cell in row)]
    with open(path, "rb") as f:
        text = decode(f.read())
    try:
        dialect = csv.Sniffer().sniff(text[:4000], ",;\t|")
    except csv.Error:
        dialect = csv.excel
    rows = csv.DictReader(text.splitlines(keepends=True), delimiter=dialect.delimiter)
    return [{(key or "").strip(): value for key, value in row.items()} for row in rows]


# ---------- WhatsApp ----------
CHAT_LINE = re.compile(
    r"^\u200e?\[?(\d{1,4}[/.\-]\d{1,2}[/.\-]\d{1,4}),? "                # date
    r"(\d{1,2}[:.]\d{2}(?:[:.]\d{2})?(?:\s?[APap]\.?[Mm]\.?)?)\]?"      # time
    r"(?: -)? (.*)$")                                                   # sender: text
NOTICE = re.compile(r"messages (?:and calls|to this chat|you send).{0,40}end-to-end encrypt", re.I)
DATE_ORDERS = {"dmy": (2, 1, 0), "mdy": (2, 0, 1), "ymd": (0, 1, 2)}    # where year, month and day are


def chat_lines(path):
    """(line, match or None) for every line. Newer phones put a special space before AM and PM."""
    with open(path, encoding="utf-8", errors="replace") as f:
        for line in f:
            line = line.rstrip("\n").replace("\u202f", " ")
            yield line, CHAT_LINE.match(line)


def date_numbers(text):
    return [int(x) for x in re.split(r"[/.\-]", text)]


def day_votes(path):
    """Which date orders do the dates in this file allow? A 15 in second place can only be a day."""
    seen = set()
    for _, match in chat_lines(path):
        if match:
            first, second, _ = date_numbers(match[1])
            if first > 31:
                seen.add("ymd")
            elif first > 12:
                seen.add("dmy")
            elif second > 12:
                seen.add("mdy")
    return seen


def date_orders(files):
    """One date order per file: from the file itself, else from its neighbours. Also: how many files stay a guess."""
    votes = {f: day_votes(f) for f in files}
    everyone = set().union(*votes.values())
    order, guesses = {}, 0
    for f, seen in votes.items():
        seen = seen or everyone
        if len(seen) == 1:
            order[f] = next(iter(seen))
        else:
            order[f] = "dmy"
            guesses += 1
    return order, guesses


def whatsapp(path, order):
    """WhatsApp "export chat" text -> [[time, sender, text], ...]. Lines without a date belong to the message above."""
    out = []
    for line, match in chat_lines(path):
        if not match:
            if out:
                out[-1][2] += "\n" + line
            continue
        numbers = date_numbers(match[1])
        year, month, day = (numbers[i] for i in DATE_ORDERS[order])
        year += 2000 if year < 100 else 0
        hour, minute, second, half = re.match(r"(\d+)[:.](\d+)(?:[:.](\d+))?\s?([AaPp])?", match[2]).groups()
        hour = int(hour) if not half else int(hour) % 12 + (12 if half.lower() == "p" else 0)
        sender, colon, text = match[3].partition(": ")
        if colon and not NOTICE.search(text):
            time = datetime(year, month, day, hour, int(minute), int(second or 0))
            out.append([time, sender.strip("\u200e "), text.strip("\u200e")])
    return out


def phone_in(name):
    """The phone number in a file name such as "WhatsApp Chat with +62 812-3456-7890 (2).txt", or None.
    Dates are not phones."""
    copy_number = r"\s*\(\d{1,3}\)(?=\.\w+$|$)"
    date_and_time = r"(?:19|20)\d\d[-_.]\d\d[-_.]\d\d(?:[ _T]+(?:at )?\d\d[.:\-]\d\d(?:[.:\-]\d\d)?)?"
    name = re.sub(date_and_time, " ", re.sub(copy_number, "", name))
    match = re.search(r"\+?\d[\d\s().\-]{5,}\d", name)
    return match[0] if match and len(re.sub(r"\D", "", match[0])) >= 7 else None


# ---------- who, and when ----------
def person(value, country_code=""):
    """One key per customer: e-mail if there is one, else phone, else name."""
    text = re.sub(r"^(\d{7,})\.0$", r"\1", str(value or "").strip())    # Excel may turn a phone into 812...0
    address = re.search(r"[\w.+-]+@[\w-]+\.[\w.]+", text)
    if address:
        return address[0].lower()
    phone = re.search(r"\+?\d[\d\s().\-]{6,}\d", text)
    if phone:
        digits = re.sub(r"\D", "", phone[0])
        digits = digits[2:] if digits.startswith("00") else digits
        return country_code + digits[1:] if digits.startswith("0") and country_code else digits
    return re.sub(r"\s+", " ", text).lower()


def same_person(key, known, country_code):
    """The key under which we already know this person. Excel turns 0812.. into 812.., so also look with and without
    the country code."""
    if key in known or not key.isdigit() or not country_code:
        return key
    if country_code + key in known:
        return country_code + key
    shorter = key.removeprefix(country_code)
    return shorter if shorter in known else key


def shape(value):
    """What a value looks like, without showing it: 3/4/2026 -> 0/0/0000. Problems are printed on the report, so no
    names or numbers."""
    return re.sub(r"[^\W\d_]", "x", re.sub(r"\d", "0", str(value)[:30]))


def when(value, fmt=None):
    if isinstance(value, datetime):
        return value
    text = str(value).strip()
    if fmt:
        try:
            return datetime.strptime(text, fmt)
        except ValueError:
            raise ValueError(f"time looks like {shape(text)!r}, not like the format in map.json") from None
    try:
        return datetime.fromisoformat(text.replace("Z", "+00:00"))
    except ValueError:
        pass
    for common in ("%Y/%m/%d %H:%M:%S", "%Y/%m/%d %H:%M"):
        try:
            return datetime.strptime(text, common)
        except ValueError:
            pass
    raise ValueError(f'time not understood, it looks like {shape(text)!r}. Add "format" to this source in map.json')


def clean_mail(text):
    """Only the new part of an e-mail: no signature and no quoted history."""
    text = re.split(r"\n--\s*\n|\nOn .{5,80} wrote:|\n-+ ?Original Message|\nSent from my ", text)[0]
    return "\n".join(line for line in text.splitlines() if not line.startswith(">")).strip()


# ---------- reading all sources ----------
class Twins:
    """Two chats with the same contact name are one customer only when they share messages (the same chat exported
    twice). Otherwise they are kept apart."""

    def __init__(self):
        self.chats = collections.defaultdict(list)      # name -> the message sets of its different chats

    def key(self, name, messages):
        chats = self.chats[name]
        for i, known in enumerate(chats):
            if known & messages:
                known |= messages
                return name, i
        chats.append(messages)
        return name, len(chats) - 1

    def shared_names(self):
        return {name for name, chats in self.chats.items() if len(chats) > 1}


class Reader:
    """Reads the sources of map.json. Collects messages, counts per source, and problems in plain words."""

    def __init__(self, folder, plan):
        self.folder = folder
        self.us = [u.lower() for u in plan["us"]]
        self.country_code = str(plan.get("country_code", ""))
        self.zone = timezone(timedelta(hours=float(plan.get("utc_offset", 0))))
        self.messages, self.twins = [], Twins()
        self.per_source, self.problems = collections.Counter(), collections.Counter()

    def is_us(self, sender):
        sender = str(sender).lower()
        return any(u == sender.strip() or ("@" in u and u in sender) for u in self.us)

    def side(self, sender):
        return "us" if self.is_us(sender) else "them"

    def add(self, key, time, side, text, name, source):
        time = time if time.tzinfo else time.replace(tzinfo=self.zone)
        self.messages.append(Message(key, time, side, text, name))
        self.per_source[source] += 1

    def read(self, source):
        pattern = source["files"]
        files = sorted(glob.glob(os.path.join(self.folder, pattern), recursive=True))
        if not files:
            self.problems[f"no file matches {pattern}"] += 1
        order = {f: source.get("date_order") for f in files}
        if source["type"] == "whatsapp" and not source.get("date_order") and files:
            order, guesses = date_orders(files)
            if guesses:
                self.problems[f"{pattern}: day or month first? Not clear from the dates, read as day first. Ask, "
                              "then set date_order"] += guesses
        for f in files:
            try:
                if source["type"] == "whatsapp":
                    self.read_chat(f, order[f], source)
                elif source["type"] == "email":
                    self.read_mail(f, source)
                elif source["type"] == "table":
                    self.read_table(f, source)
                elif source["type"] == "events":
                    self.read_events(f, source)
            except (KeyError, ValueError, TypeError) as error:
                self.problems[f"{pattern}: file skipped, {type(error).__name__} {error}"[:140]] += 1

    def read_chat(self, path, order, source):
        chat, file = whatsapp(path, order), os.path.basename(path)
        senders = [sender for _, sender, _ in chat if not self.is_us(sender)]
        if len(set(senders)) > 1:
            self.problems['chats with more than one sender who is not us: a colleague missing in "us", or a group '
                          "chat to leave out"] += 1
        phone = phone_in(file)
        key = person(phone or (senders[0] if senders else file), self.country_code)
        if not phone:
            key = self.twins.key(key, {(time, text) for time, _, text in chat})
        self.per_source[source["files"]] += 0               # shown in the health report, also when nothing was read
        for time, sender, text in chat:
            self.add(key, time, self.side(sender), text, sender, source["files"])

    def read_mail(self, path, source):
        with open(path, "rb") as f:
            mail = email.message_from_binary_file(f, policy=email.policy.default)
        sender, receiver = str(mail["From"]), str(mail["To"])
        ours = self.is_us(sender) or any(u in sender.lower() for u in self.us)
        body = mail.get_body(preferencelist=("plain", "html"))
        text = body.get_content() if body else ""
        if body and body.get_content_type() == "text/html":
            text = re.sub(r"<[^>]+>", " ", text)
        header = source.get("person_header")
        customer = mail[header] if header and mail[header] else receiver if ours else sender
        self.add(person(customer, self.country_code), parsedate_to_datetime(str(mail["Date"])),
                 "us" if ours else "them", clean_mail(text), sender, source["files"])

    def read_table(self, path, source):
        name = source["files"] + (":" + source["sheet"] if source.get("sheet") else "")
        for row in table(path, source.get("sheet")):
            try:
                columns = source["time"]
                time = row[columns[0]] if len(columns) == 1 else " ".join(str(row[c]) for c in columns)
                self.add(person(row[source["person"]], self.country_code), when(time, source.get("format")),
                         self.side(row[source["side"]]), str(row[source["text"]] or ""),
                         str(row.get(source.get("name", ""), "") or ""), name)
            except (ValueError, TypeError) as error:
                self.problems[f"{source['files']}: {error}"[:120]] += 1

    def read_events(self, path, source):
        """Free text (call notes, PDFs) that the AI turned into lines: {"person", "at", "side", "text"}"""
        with open(path, encoding="utf-8") as f:
            for line in f:
                event = json.loads(line)
                self.add(person(event["person"], self.country_code), when(event["at"]), event["side"],
                         event["text"], "", source["files"])

    def finish(self):
        """One key per customer, in time order, without duplicates."""
        shared = self.twins.shared_names()
        if shared:
            self.problems["chats whose contacts have the same name: kept apart, and a win under that name is not "
                          "counted. Use phone numbers"] += sum(len(self.twins.chats[name]) for name in shared)

        def plain(key):
            if not isinstance(key, tuple):
                return key
            name, number = key
            return f"{name} #{number + 1}" if name in shared else name

        found = [m._replace(person=plain(m.person)) for m in self.messages]
        known, code = {m.person for m in found}, self.country_code
        if code:                                        # 812.. joins 62812.. when both are in the messages
            found = [m._replace(person=code + m.person) if m.person.isdigit() and code + m.person in known else m
                     for m in found]

        seen, out = set(), []
        for m in sorted(found, key=lambda m: (m.person, m.at)):
            same = (m.person, m.at.strftime("%Y%m%d%H%M"), m.side, m.text.strip())
            if m.text.strip() and same not in seen:
                seen.add(same)
                out.append(m)
        return out


UNDONE = ("refunded", "refund", "cancelled", "canceled", "chargeback", "returned", "voided")


def find_wins(folder, sources, ids, country_code):
    """Who bought, from the results lists. A refund takes one win away. Also: buyers without any message."""
    wins, not_found = collections.Counter(), set()
    for source in sources:
        undone = [w.lower() for w in source.get("undone", UNDONE)]
        won = [w.lower() for w in source.get("won") or []]
        for row in table(os.path.join(folder, source["file"]), source.get("sheet")):
            key = same_person(person(row[source["person"]], country_code), ids, country_code)
            status = str(row.get(source["status"], "")).strip().lower() if source.get("status") else "won"
            is_undone = status in undone
            is_win = not is_undone and (status in won if won else True)
            if key in ids:
                wins[ids[key]] += is_win - is_undone
            elif is_win:
                not_found.add(key)
    return {case for case, n in wins.items() if n > 0}, not_found


def find_traits(folder, sources, ids, country_code):
    """Details from customer lists: "customers": [{"file", "sheet", "person", "traits": {"source": "Lead source"}}]"""
    traits = {}
    for source in sources:
        for row in table(os.path.join(folder, source["file"]), source.get("sheet")):
            key = same_person(person(row[source["person"]], country_code), ids, country_code)
            if key in ids:
                traits.setdefault(ids[key], {}).update({
                    trait: re.sub(r"\s+", "_", str(row[column]).strip().lower())
                    for trait, column in source["traits"].items() if row.get(column) not in (None, "")})
    return traits


# ---------- commands ----------
def peek(folder):
    """Show the start of one file of every kind in every folder."""
    groups = collections.defaultdict(list)
    for place, _, names in os.walk(folder):
        for name in sorted(names):
            ending = os.path.splitext(name)[1].lower()
            groups[(os.path.relpath(place, folder), ending)].append(os.path.join(place, name))
    for (place, ending), files in sorted(groups.items()):
        print(f"\n## {place}/*{ending}  {len(files)} file(s), e.g. {os.path.basename(files[0])}")
        if ending in (".xlsx", ".xlsm"):
            from openpyxl import load_workbook
            for sheet in load_workbook(files[0], read_only=True):
                print(f"  sheet {sheet.title!r}:", list(sheet.iter_rows(max_row=4, values_only=True)))
        else:
            with open(files[0], "rb") as f:
                print("  " + f.read(700).decode("utf-8", "replace").replace("\n", "\n  "))


def read(folder, plan, out):
    """Read everything in map.json and write the work folder."""
    os.makedirs(out, exist_ok=True)
    reader = Reader(folder, plan)
    for source in plan["sources"]:
        reader.read(source)
    messages = reader.finish()
    problems = reader.problems.most_common(12)
    if not messages:
        sys.exit("No messages could be read. Check the file names, sides and dates in map.json.\n"
                 + "\n".join(f"- {problem} ({n})" for problem, n in problems))

    # Customers get a code. The file that links codes to people stays in the work folder.
    ids = {key: "c" + hashlib.sha256(key.encode()).hexdigest()[:10] for key in {m.person for m in messages}}
    wins, not_found = find_wins(folder, plan.get("results", []), ids, reader.country_code)
    traits = find_traits(folder, plan.get("customers", []), ids, reader.country_code)

    def write(name, content, **how):
        with open(f"{out}/{name}", "w") as f:
            json.dump(content, f, **how)

    with open(f"{out}/messages.jsonl", "w", encoding="utf-8") as f:
        for m in messages:
            line = dict(case=ids[m.person], at=m.at.isoformat(), who=m.side, text=m.text.strip(),
                        name=m.name if m.side == "them" else "")
            f.write(json.dumps(line, ensure_ascii=False) + "\n")
    write("customers.json", traits)
    write("results.json", sorted(wins))
    write("PRIVATE_customer_keys.json", {code: key for key, code in ids.items()})

    sides = collections.defaultdict(set)
    for m in messages:
        sides[m.person].add(m.side)
    first, last = min(m.at for m in messages), max(m.at for m in messages)
    health = dict(
        messages=len(messages), customers=len(ids), wins=len(wins),
        first=first.date().isoformat(), last=last.date().isoformat(), end=last.isoformat(),
        read_per_source=dict(reader.per_source), duplicates_removed=len(reader.messages) - len(messages),
        wins_not_found_in_chats=len(not_found),
        only_us=sum(s == {"us"} for s in sides.values()), only_them=sum(s == {"them"} for s in sides.values()),
        problems=dict(problems))
    write("health.json", health, indent=1)
    print(json.dumps(health, indent=1, ensure_ascii=False))


if __name__ == "__main__":
    if sys.argv[1] == "peek":
        peek(sys.argv[2])
    else:
        with open(sys.argv[3], encoding="utf-8") as f:
            read(sys.argv[2], json.load(f), sys.argv[4])
