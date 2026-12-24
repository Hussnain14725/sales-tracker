"""The rules behind the page: dates, order stages, report totals and the Excel file."""
import base64
import copy
import datetime as dt
import faulthandler
import gc
import json
import zipfile
from collections import defaultdict
from io import BytesIO
from xml.etree import ElementTree

import pytest

DAY = dt.timedelta(days=1)
XL = "{http://schemas.openxmlformats.org/spreadsheetml/2006/main}"


@pytest.fixture(scope="module")
def app(chrome):
    """The rules never change the page, so one open page serves every test in this file."""
    chrome.errors.clear()
    chrome.size(1280)
    chrome.open("orders")
    yield chrome
    chrome.js("0")
    assert not chrome.errors, chrome.errors


def d(text):
    return dt.date.fromisoformat(text)


def core(app, call):
    return app.js(f"Core.{call}")


def sample(app, today="2026-12-24"):
    return app.js(f"sampleData('{today}')")


# ---------- dates and periods ----------

@pytest.mark.parametrize("kind, day, start, end", [
    ("day", "2026-12-24", "2026-12-24", "2026-12-24"),
    ("week", "2026-12-24", "2026-12-21", "2026-12-27"),     # Thursday
    ("week", "2026-12-27", "2026-12-21", "2026-12-27"),     # Sunday belongs to the week before it
    ("week", "2027-01-01", "2026-12-28", "2027-01-03"),     # a week across two years
    ("month", "2028-02-10", "2028-02-01", "2028-02-29"),    # leap year
    ("month", "2026-12-31", "2026-12-01", "2026-12-31"),
    ("year", "2026-06-01", "2026-01-01", "2026-12-31"),
    ("five", "2026-06-01", "2022-01-01", "2026-12-31"),
])
def test_each_period_starts_and_ends_on_the_right_day(app, kind, day, start, end):
    assert core(app, f"period('{kind}', '{day}')") == {"from": start, "to": end}


@pytest.mark.parametrize("kind, day, today, now, prev, year", [
    # still running: compared with the same days
    ("month", "2026-12-24", "2026-12-24", "2026-12-01 2026-12-24", "2026-11-01 2026-11-24", "2025-12-01 2025-12-24"),
    ("month", "2026-03-31", "2026-03-30", "2026-03-01 2026-03-30", "2026-02-01 2026-02-28", "2025-03-01 2025-03-30"),
    ("week", "2026-12-24", "2026-12-24", "2026-12-21 2026-12-24", "2026-12-14 2026-12-17", "2025-12-22 2025-12-25"),
    ("year", "2026-12-24", "2026-12-24", "2026-01-01 2026-12-24", None, "2025-01-01 2025-12-24"),
    ("year", "2028-02-29", "2028-02-29", "2028-01-01 2028-02-29", None, "2027-01-01 2027-02-28"),
    ("day", "2028-02-29", "2028-02-29", "2028-02-29 2028-02-29", "2028-02-28 2028-02-28", "2027-02-28 2027-02-28"),
    # finished: whole against whole
    ("month", "2026-11-10", "2026-12-24", "2026-11-01 2026-11-30", "2026-10-01 2026-10-31", "2025-11-01 2025-11-30"),
    ("month", "2026-01-10", "2026-12-24", "2026-01-01 2026-01-31", "2025-12-01 2025-12-31", "2025-01-01 2025-01-31"),
    ("month", "2027-02-10", "2028-05-01", "2027-02-01 2027-02-28", "2027-01-01 2027-01-31", "2026-02-01 2026-02-28"),
    ("month", "2028-03-10", "2028-05-01", "2028-03-01 2028-03-31", "2028-02-01 2028-02-29", "2027-03-01 2027-03-31"),
    ("year", "2025-05-05", "2026-12-24", "2025-01-01 2025-12-31", None, "2024-01-01 2024-12-31"),
])
def test_periods_are_compared_like_with_like(app, kind, day, today, now, prev, year):
    result = core(app, f"compare('{kind}', '{day}', '{today}')")
    for name, expected in (("now", now), ("prev", prev), ("year", year)):
        got = result.get(name)
        assert (got and f"{got['from']} {got['to']}") == expected, name


# ---------- orders ----------

def test_stage_comes_from_what_happened(app):
    order = {"no": 1, "date": "2026-12-01", "items": [{"product": "p1", "kg": 50, "bags": 100, "price": 10}], "events": []}
    steps = [("draft", None), ("waiting", {"type": "sent", "date": "2026-12-02"}), ("part", {"type": "approved", "date": "2026-12-05", "bags": [60]}), ("dispatched", {"type": "dispatched", "date": "2026-12-06"})]
    for stage, event in steps:
        order["events"] += [event] if event else []
        assert core(app, f"stage({json.dumps(order)})") == stage
    order["events"] = [steps[1][1], {"type": "approved", "date": "2026-12-05", "bags": [100]}]
    assert core(app, f"stage({json.dumps(order)})") == "approved"
    order["events"] = [steps[1][1], {"type": "refused", "date": "2026-12-05", "why": ""}]
    assert core(app, f"stage({json.dumps(order)})") == "refused"
    order["events"] = [steps[1][1]]
    assert core(app, f"daysWaiting({json.dumps(order)}, '2026-12-09')") == 7


def test_sample_data_is_sound_on_any_day(app):
    days = ["2026-12-24", "2026-12-31", "2027-01-01", "2027-01-09", "2028-02-29", "2027-03-31", "2027-06-15", "2030-10-05"]
    for day in days:
        db = sample(app, day)
        assert core(app, f"valid(sampleData('{day}'))"), day
        assert db == sample(app, day), "the same day must give the same data"
        stages = set(app.js(f"sampleData('{day}').orders.map(Core.stage)"))
        assert stages == {"draft", "waiting", "approved", "part", "refused", "dispatched"}
        assert max(e["date"] for o in db["orders"] for e in o["events"] + [o]) == day
        assert d(db["orders"][0]["date"]).year == d(day).year - 4
        assert day[:7] in db["targets"] and len(db["targets"]) == 2 and len(db["champion"]) == 5


def damaged_copies(db):
    def change(*path, to):
        x = copy.deepcopy(db)
        at = x
        for step in path[:-1]:
            at = at[step]
        if to == "remove":
            del at[path[-1]]
        else:
            at[path[-1]] = to
        return x
    last = next(i for i, o in enumerate(db["orders"]) if len(o["events"]) == 3)
    yield from (None, [], {}, "text", 5)
    yield change("version", to=2)
    for part in ("products", "dealers", "orders", "nextNo", "headOffice"):
        yield change(part, to="remove")
    yield change("products", 0, "kg", to="50kg")
    yield change("products", 0, "id", to='p1" onclick="x')
    yield change("dealers", 0, "name", to=None)
    yield change("dealers", to=db["dealers"][1:])
    yield change("nextNo", to=1)
    yield change("orders", 1, "no", to=1)
    yield change("orders", last, "date", to="2026-02-30")
    yield change("orders", last, "date", to="not a date")
    yield change("orders", last, "items", to=[])
    yield change("orders", last, "items", 0, "bags", to=-5)
    yield change("orders", last, "events", 0, "date", to="2001-01-01")
    yield change("orders", last, "events", 1, "bags", to=[])
    yield change("orders", last, "events", 1, "bags", to="remove")
    yield change("orders", last, "events", 0, "type", to="lost")
    yield change("orders", last, "events", to=db["orders"][last]["events"][1:])
    yield change("targets", to=[])
    yield change("targets", "2026-12", to=None)
    yield change("targets", "2026-13", to={"unit": "tonnes", "month": 5, "week": None})
    yield change("targets", "2026-12", "unit", to="toString")
    yield change("targets", "2026-12", "month", to=0)
    yield change("targets", "2026-12", "month", to="110")
    yield change("targets", "2026-12", "week", to="remove")
    yield change("counts", "2026-12", "c5", to=-1)
    yield change("counts", "2026-12", to={"x' onclick='x": 1})
    yield change("champion", to={})
    yield change("champion", 0, "id", to='c1" onclick="x')
    yield change("champion", 1, "id", to="c1")
    yield change("champion", 0, "measure", to="constructor")
    yield change("champion", 0, "goal", to=-5)
    yield change("champion", 3, "product", to="p99")
    yield change("champion", 4, "name", to="remove")


def test_damaged_data_is_refused(app):
    db = sample(app)
    assert core(app, f"valid({json.dumps(db)})") is True
    for i, bad in enumerate(damaged_copies(db)):
        assert core(app, f"valid({json.dumps(bad)})") is False, f"damaged copy {i} was accepted"


# ---------- reports: every total is worked out again here, separately from the page ----------

def expected(db, basis, start, end):
    products = {p["id"]: p for p in db["products"]}
    dealers = {x["id"]: x for x in db["dealers"]}
    total, by_product, by_dealer, orders = defaultdict(float), defaultdict(float), defaultdict(float), set()
    for order in db["orders"]:
        events = {e["type"]: e for e in order["events"]}
        last = order["events"][-1]["type"] if order["events"] else None
        if basis == "ordered":
            when, bags = order["date"], [i["bags"] for i in order["items"]]
        elif basis == "approved" and last in ("approved", "dispatched"):
            when, bags = events["approved"]["date"], events["approved"]["bags"]
        elif basis == "dispatched" and last == "dispatched":
            when, bags = events["dispatched"]["date"], events["approved"]["bags"]
        else:
            continue
        if not d(start) <= d(when) <= d(end):
            continue
        for item, count in zip(order["items"], bags):
            if count:
                orders.add(order["no"])
                tonnes = count * item["kg"] / 1000
                total["bags"] += count
                total["tonnes"] += tonnes
                total["value"] += count * item["price"]
                by_product[f"{products[item['product']]['name']} {item['kg']} kg"] += tonnes
                by_dealer[f"{dealers[order['dealer']]['name']}, {dealers[order['dealer']]['town']}"] += tonnes
    return total, by_product, by_dealer, orders


@pytest.mark.parametrize("basis", ["ordered", "approved", "dispatched"])
@pytest.mark.parametrize("kind", ["day", "week", "month", "year", "five"])
def test_report_totals_match_a_separate_calculation(app, kind, basis):
    db = sample(app)
    for anchor in ("2026-12-24", "2026-12-20", "2026-10-15", "2025-03-01", "2024-02-29"):
        report = app.js(f"Core.report(sampleData('2026-12-24'), {{ kind: '{kind}', anchor: '{anchor}', basis: '{basis}' }}, '2026-12-24')")
        for column in report["columns"]:
            total, by_product, by_dealer, _ = expected(db, basis, column["from"], column["to"])
            for name in ("bags", "tonnes", "value"):
                assert column["total"][name] == pytest.approx(total[name])
            for rows, right in ((report["products"], by_product), (report["dealers"], by_dealer)):
                shown = {r["name"]: r["cells"][column["key"]]["tonnes"] for r in rows if r["cells"][column["key"]]["bags"]}
                assert shown == pytest.approx(dict(right))
        whole = expected(db, basis, report["columns"][0]["from"], report["columns"][-1]["to"]) if kind == "five" else expected(db, basis, report["columns"][0]["from"], report["columns"][0]["to"])
        assert report["total"]["tonnes"] == pytest.approx(whole[0]["tonnes"])
        assert report["orders"] == len(whole[3])
        if kind == "year":
            for key in ("now", "year"):
                column = next(c for c in report["columns"] if c["key"] == key)
                assert sum(s["cells"][key]["tonnes"] for s in report["steps"]) == pytest.approx(column["total"]["tonnes"])
        if kind == "five":
            for step, column in zip(report["steps"], report["columns"]):
                assert step["cells"]["now"] == column["total"]
                year_before = [f"{int(column[end][:4]) - 1}{column[end][4:]}" for end in ("from", "to")]
                assert step["cells"]["year"]["tonnes"] == pytest.approx(expected(db, basis, *year_before)[0]["tonnes"])


def test_numbers_are_rounded_the_way_excel_rounds_them(app):
    for value, places, shown in ((838.15, 1, "838.2"), (95.95, 1, "96.0"), (1.005, 2, "1.01"), (2.5, 0, "3"), (0.04, 1, "0.0"), (1234567.5, 0, "1,234,568")):
        assert core(app, f"num({value}, {places})") == shown
    assert core(app, "change(99.7, 100)") == 0 and core(app, "change(87.5, 100)") == -0.13 and core(app, "change(5, 0)") is None


def test_partly_approved_order_counts_only_the_approved_bags(app):
    db = {"version": 1, "sample": False, "headOffice": "", "nextNo": 2, "products": [{"id": "p1", "name": "Urea", "kg": 50, "price": 100}], "dealers": [{"id": "d1", "name": "Test dealer", "town": ""}],
          "orders": [{"no": 1, "date": "2026-11-28", "dealer": "d1", "note": "", "items": [{"product": "p1", "kg": 50, "price": 100, "bags": 200}],
                      "events": [{"type": "sent", "date": "2026-11-29"}, {"type": "approved", "date": "2026-12-02", "bags": [120]}, {"type": "dispatched", "date": "2027-01-03"}]}]}
    def total(basis, month):
        return app.js(f"Core.report({json.dumps(db)}, {{ kind: 'month', anchor: '{month}-10', basis: '{basis}' }}, '2027-02-01').total")
    assert total("ordered", "2026-11") == {"bags": 200, "tonnes": 10, "value": 20000}
    assert total("approved", "2026-11")["bags"] == 0
    assert total("approved", "2026-12") == {"bags": 120, "tonnes": 6, "value": 12000}
    assert total("dispatched", "2026-12")["bags"] == 0
    assert total("dispatched", "2027-01")["bags"] == 120


# ---------- the dashboard: worked out again here, separately from the page ----------

GOALS = [("target", 80), ("tonnes", 60), ("tonnes:p1", 40), ("value", 15), ("growth", 10), ("dealers", 6), ("orders", 9), ("own", 4)]


def dashboard(app, db, basis, day):
    return app.js(f"Core.dashboard({json.dumps(db)}, '{basis}', '{day}')")


@pytest.mark.parametrize("unit", ["tonnes", "value"])
@pytest.mark.parametrize("basis", ["ordered", "approved", "dispatched"])
def test_dashboard_matches_a_separate_calculation(app, basis, unit):
    book = sample(app)
    book["dealers"][0]["town"] = ""
    size = {"tonnes": lambda t: t["tonnes"], "value": lambda t: t["value"] / 1e6}[unit]

    def worth(order, bags):
        return size({"tonnes": sum(n * i["kg"] / 1000 for n, i in zip(bags, order["items"])), "value": sum(n * i["price"] for n, i in zip(bags, order["items"]))})
    book["champion"] = [{"id": f"c{n}", "measure": m.split(":")[0], "goal": g, **({"product": "p1"} if ":" in m else {}), **({"name": "Visits"} if m == "own" else {})} for n, (m, g) in enumerate(GOALS)]
    # a normal day, the first and last day of a month, and a day when a dealer's order from last month is still waiting
    for day in ("2026-12-24", "2026-12-01", "2026-11-30", "2026-03-02"):
        # the book as it was on that day
        db = copy.deepcopy(book)
        db["orders"] = [o | {"events": [e for e in o["events"] if e["date"] <= day]} for o in db["orders"] if o["date"] <= day]
        db["targets"], db["counts"] = {day[:7]: {"unit": unit, "month": 90, "week": None}}, {day[:7]: {"c7": 3}}
        first, last = f"{day[:7]}-01", ((d(f"{day[:7]}-28") + 4 * DAY).replace(day=1) - DAY).isoformat()
        monday = d(day) - DAY * d(day).weekday()
        total, products, dealers, orders = expected(db, basis, first, last)
        year_ago = [f"{int(x[:4]) - 1}{x[4:]}" for x in (first, last)]
        before = expected(db, basis, *year_ago)
        seen = dashboard(app, db, basis, day)

        assert seen["month"]["now"] == pytest.approx(size(total)) and seen["month"]["goal"] == 90
        assert seen["week"]["now"] == pytest.approx(size(expected(db, basis, monday.isoformat(), (monday + 6 * DAY).isoformat())[0]))
        assert seen["week"]["goal"] == pytest.approx(90 * 7 / d(last).day)
        standing = {c["criterion"]["id"]: c for c in seen["champion"]}
        right = [(size(total), 72), (total["tonnes"], 60), (sum(t for name, t in products.items() if name.startswith("SOP granular ")), 40), (total["value"] / 1e6, 15),
                 (total["tonnes"], before[0]["tonnes"] * 1.1), (len(dealers), 6), (len(orders), 9), (3, 4)]
        for n, (now, goal) in enumerate(right):
            got = standing[f"c{n}"]
            assert (got["now"], got["goal"], got["short"]) == pytest.approx((now, goal, max(0, goal - now))), GOALS[n]
            assert got["met"] == (now >= goal)

        # orders that are not sales yet
        stages = defaultdict(list)
        for o in db["orders"]:
            event = o["events"][-1] if o["events"] else {"type": "draft"}
            if event["type"] != "refused" or event["date"] >= first:
                stages[{"sent": "waiting"}.get(event["type"], event["type"])].append(o)
        wanted = {"ordered": ["waiting"], "approved": ["waiting", "draft", "refused"], "dispatched": ["approved", "waiting", "draft", "refused"]}[basis]
        amounts = {s: sum(worth(o, o["events"][-1]["bags"] if s == "approved" else [i["bags"] for i in o["items"]]) for o in stages[s]) for s in wanted}
        assert [(g["stage"], g["count"]) for g in seen["open"]] == [(s, len(stages[s])) for s in wanted if stages[s]]
        assert [g["amount"] for g in seen["open"]] == pytest.approx([amounts[s] for s in wanted if stages[s]])
        assert seen["withOpen"] == (None if basis == "ordered" else pytest.approx(size(total) + sum(amounts.values())))

        # dealers to call
        ordered = {o["dealer"] for o in db["orders"] if o["date"] >= first} | {o["dealer"] for s in ("draft", "waiting") for o in stages[s]}
        name = {x["id"]: f"{x['name']}, {x['town']}" for x in db["dealers"]}
        quiet = [x for x in name if x not in ordered and name[x] not in dealers]
        assert {q["dealer"]["id"] for q in seen["quiet"]} == set(quiet)
        assert [q["amount"] for q in seen["quiet"]] == sorted((q["amount"] for q in seen["quiet"]), reverse=True)
        for q in seen["quiet"]:
            assert q["last"] == max((o["date"] for o in db["orders"] if o["dealer"] == q["dealer"]["id"]), default="")
            if unit == "tonnes":
                assert q["amount"] == pytest.approx(before[2].get(name[q["dealer"]["id"]], 0))


@pytest.mark.parametrize("basis", ["ordered", "approved", "dispatched"])
def test_months_and_dealers_match_a_separate_calculation(app, basis):
    db = sample(app)
    for day, first in (("2026-12-24", "2026-01-01"), ("2026-02-28", "2025-03-01")):
        for unit, size in (("tonnes", lambda t: t["tonnes"]), ("value", lambda t: t["value"] / 1e6)):
            months = app.js(f"Core.months(sampleData('2026-12-24'), '{basis}', '{day}', '{unit}')")
            assert (len(months), months[0]["from"], months[-1]["from"]) == (12, first, f"{day[:7]}-01")
            for month in months:
                for key, back in (("now", 0), ("before", 1)):
                    start = f"{int(month['from'][:4]) - back}{month['from'][4:]}"
                    end = ((d(f"{start[:7]}-28") + 4 * DAY).replace(day=1) - DAY).isoformat()
                    assert month[key] == pytest.approx(size(expected(db, basis, start, end)[0])), (start, unit)
    this_year, last_year = (expected(db, basis, f"{y}-01-01", f"{y}-12-24")[2] for y in (2026, 2025))
    for dealer in db["dealers"]:
        seen = core(app, f"dealer(sampleData('2026-12-24'), '{dealer['id']}', '{basis}', '2026-12-24')")
        theirs, name = [o for o in db["orders"] if o["dealer"] == dealer["id"]], f"{dealer['name']}, {dealer['town']}"
        assert seen["orders"] == theirs and seen["last"] == max(theirs, key=lambda o: (o["date"], o["no"]))
        assert (seen["now"]["tonnes"], seen["before"]["tonnes"]) == pytest.approx((this_year[name], last_year[name]))


@pytest.mark.parametrize("day, month_left, month_pace, week_left, week_pace, week_goal", [
    ("2026-12-01", 31, 1 / 31, 6, 2 / 7, 310 * 7 / 31),
    ("2026-12-24", 8, 24 / 31, 4, 4 / 7, 310 * 7 / 31),
    ("2026-12-31", 1, 1, 4, 4 / 7, 310 * 7 / 31),
    ("2028-02-28", 2, 28 / 29, 7, 1 / 7, 310 * 7 / 29),      # leap year, on a Monday
])
def test_days_left_and_steady_pace(app, day, month_left, month_pace, week_left, week_pace, week_goal):
    db = {"version": 1, "sample": False, "headOffice": "", "nextNo": 1, "products": [], "dealers": [], "orders": [], "targets": {day[:7]: {"unit": "tonnes", "month": 310, "week": None}}, "champion": [], "counts": {}}
    seen = dashboard(app, db, "approved", day)
    assert (seen["month"]["left"], seen["month"]["pace"]) == (month_left, pytest.approx(month_pace))
    assert seen["month"]["dawn"] == pytest.approx(month_pace - week_goal / 310 / 7), "one day's share less than tonight"
    assert (seen["week"]["left"], seen["week"]["pace"], seen["week"]["goal"]) == (week_left, pytest.approx(week_pace), pytest.approx(week_goal))
    db["targets"][day[:7]]["week"] = 25
    assert dashboard(app, db, "approved", day)["week"]["goal"] == 25


def test_goal_is_met_exactly_when_it_is_reached(app):
    def seen(bags, goal):
        db = {"version": 1, "sample": False, "headOffice": "", "nextNo": 4, "products": [{"id": "p1", "name": "Urea", "kg": 10, "price": 1}], "dealers": [{"id": "d1", "name": "Test dealer", "town": ""}], "targets": {"2026-12": {"unit": "tonnes", "month": goal, "week": None}}, "champion": [], "counts": {},
              "orders": [{"no": n + 1, "date": "2026-12-02", "dealer": "d1", "note": "", "items": [{"product": "p1", "kg": 10, "price": 1, "bags": b}], "events": []} for n, b in enumerate(bags)]}
        return dashboard(app, db, "ordered", "2026-12-24")["month"]
    assert seen([10, 20], 0.3)["met"] is True           # 0.1 + 0.2 is not quite 0.3 to a computer
    assert seen([10, 19], 0.3)["met"] is False
    assert seen([10, 21], 0.3)["short"] == 0


def test_nearly_empty_book_still_gives_every_report(app):
    for kind in ("day", "week", "month", "year", "five"):
        report = app.js(f"Core.report({{ version: 1, products: [], dealers: [], orders: [] }}, {{ kind: '{kind}', anchor: '2026-12-24', basis: 'approved' }}, '2026-12-24')")
        assert report["total"] == {"bags": 0, "tonnes": 0, "value": 0} and report["products"] == []


# ---------- the Excel file ----------

def excel_bytes(app, kind="month", anchor="2026-12-24", basis="approved", db="sampleData('2026-12-24')"):
    code = f"""(async () => {{ const r = Core.report({db}, {{ kind: '{kind}', anchor: '{anchor}', basis: '{basis}' }}, '2026-12-24');
        const b = new Uint8Array(await Xlsx.build(Core.sheets(r)).arrayBuffer()); let s = ''; for (const x of b) s += String.fromCharCode(x); return btoa(s); }})()"""
    return base64.b64decode(app.js(code))


def read_sheet(data, number):
    book = zipfile.ZipFile(BytesIO(data))
    assert book.testzip() is None
    rows = {}
    for cell in ElementTree.fromstring(book.read(f"xl/worksheets/sheet{number}.xml")).iter(f"{XL}c"):
        value = cell.find(f"{XL}is/{XL}t") if cell.get("t") == "inlineStr" else cell.find(f"{XL}v")
        rows[cell.get("r")] = value.text if cell.get("t") == "inlineStr" else float(value.text)
    return rows


@pytest.mark.parametrize("kind", ["day", "week", "month", "year", "five"])
def test_excel_file_holds_the_same_tables_as_the_screen(app, kind):
    make = f"Core.report(sampleData('2026-12-24'), {{ kind: '{kind}', anchor: '2026-12-24', basis: 'approved' }}, '2026-12-24')"
    report, tables = app.js(make), app.js(f"Core.tables({make})")
    data = excel_bytes(app, kind)
    front, orders = read_sheet(data, 1), read_sheet(data, 2)
    assert report["title"] in front["A1"]
    assert [t["title"] for t in tables] == {"year": ["Tonnes month by month"], "five": ["Tonnes year by year"]}.get(kind, []) + ["Tonnes by product", "Tonnes by dealer"]
    for table in tables:
        row = next(int(ref[1:]) for ref, value in front.items() if value == table["title"]) + 1
        assert front[f"A{row}"] == table["first"]
        for line in table["rows"] + [{"name": "Total", "values": table["total"]}]:
            row += 1
            assert front[f"A{row}"] == line["name"]
            for place, value in zip("BCDEFG", line["values"]):
                assert (front.get(f"{place}{row}") or None) == (None if value is None else pytest.approx(value, abs=1e-5) if value else None)
        for i, column in enumerate(table["cols"]):
            if column["format"] != "pct":
                assert sum(line["values"][i] for line in table["rows"]) == pytest.approx(table["total"][i])
    last = len(report["lines"]) + 1
    assert orders["A1"] == "Order no" and orders["B1"] == "Date approved"
    assert sum(orders[f"H{r}"] for r in range(2, last + 1)) == pytest.approx(report["total"]["tonnes"], abs=1e-4)
    assert dt.date(1899, 12, 30) + DAY * orders["B2"] == d(report["lines"][0]["date"])
    assert f"A{last + 1}" not in orders


NASTY = 'A & B <b>"Agro"</b> \u0632\u0631\u0639\u06cc \U0001F33E\u0007 =1+1'


def test_excel_file_copes_with_any_name(app):
    db = f"(() => {{ const s = sampleData('2026-12-24'); s.dealers.forEach(d => d.name = {json.dumps(NASTY)}); return s; }})()"
    assert NASTY.replace("\u0007", "") in read_sheet(excel_bytes(app, db=db), 2).values()


def look_inside(excel, file):
    book = excel.Workbooks.Open(str(file), ReadOnly=True)
    report, orders = book.Worksheets("Report"), book.Worksheets("Orders")
    rows = orders.UsedRange.Rows.Count
    seen = {"sheets": [s.Name for s in book.Worksheets], "rows": rows, "bags": excel.WorksheetFunction.Sum(orders.Range(f"G2:G{rows}")),
            "date": orders.Range("B2").Value.date(), "date as shown": orders.Range("B2").Text,
            "text": [[report.Cells(r, c).Text for c in range(1, 7)] for r in range(1, report.UsedRange.Rows.Count + 1)]}
    book.Close(False)
    return seen


def text_on_screen(app, kind):
    app.open("reports", today="2026-12-24")
    app.click(f"#kind-{kind}")
    return app.js("""[...document.querySelectorAll('.nums')].flatMap(t => [...t.rows].slice(1).map(r =>
        [...r.cells].map(c => (c.querySelector('span:not(.up, .down)') ?? c).innerText.trim().replace('\u2212', '-'))))""")


def test_opens_in_real_excel_and_matches_the_screen(app, tmp_path):
    client = pytest.importorskip("win32com.client")
    try:
        excel = client.DispatchEx("Excel.Application")
    except Exception:
        pytest.skip("Microsoft Excel is not installed")
    seen = {}
    faulthandler.disable()      # it would report Excel's normal goodbye as a crash
    try:
        excel.DisplayAlerts = False
        for kind in ("month", "year", "five"):
            file = tmp_path / f"{kind}.xlsx"
            file.write_bytes(excel_bytes(app, kind))
            seen[kind] = look_inside(excel, file)
        gc.collect()            # let go of the workbooks before Excel closes
    finally:
        excel.Quit()
    in_excel = [[cell for cell in row] for row in seen["five"].pop("text")]
    for line in text_on_screen(app, "five"):
        assert line + [""] * (6 - len(line)) in in_excel, line
    for kind, found in seen.items():
        found.pop("text", None)
        report = app.js(f"Core.report(sampleData('2026-12-24'), {{ kind: '{kind}', anchor: '2026-12-24', basis: 'approved' }}, '2026-12-24')")
        latest = d(report["lines"][0]["date"])
        assert found == {"sheets": ["Report", "Orders"], "rows": len(report["lines"]) + 1, "bags": report["total"]["bags"],
                         "date": latest, "date as shown": latest.strftime("%d %b %Y")}
