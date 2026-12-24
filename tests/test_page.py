"""Using the page: every test clicks and types the way a person would."""
import json

import pytest

ORDER = "[...document.querySelectorAll('.orders li')]"
NO_STORAGE = "Object.defineProperty(window, 'localStorage', { get() { throw new Error('blocked'); } });"
NO_DATABASE = "Object.defineProperty(window, 'indexedDB', { value: undefined });"


def saved(app):
    return app.js("JSON.parse(localStorage.getItem('sales-tracker-v1')).db")


def put_first(text):
    """Puts data in the browser before the page opens."""
    return f"localStorage.setItem('sales-tracker-v1', {json.dumps(text)});"


def new_order(app, bags=100, then="email", dealer="d1", product="p1"):
    app.click("#new-order")
    app.fill("#f-dealer", dealer)
    app.fill(".item [name=product]", product)
    app.fill(".item [name=bags]", bags)
    app.click(f"dialog button[name=then][value='{then}']")


def test_order_goes_from_booking_to_report(app):
    app.go("reports")
    before = app.js("Core.report(sampleData(Core.iso(new Date())), { kind: 'month', anchor: Core.iso(new Date()), basis: 'approved' }, Core.iso(new Date())).total")
    app.go("orders")
    no = app.js("sampleData(Core.iso(new Date())).nextNo")

    new_order(app, bags=200)
    assert "Sunehri Fasal Traders, Okara" in app.js("document.querySelector('#mail-subject').value")
    body = app.js("document.querySelector('#mail-body').value")
    assert "SOP granular 50 kg: 200 bags at Rs 15,000 = Rs 3,000,000" in body and "10.0 tonnes" in body
    app.fill("#mail-to", "office@example.com")
    app.click("dialog button.main")
    assert app.text(f"li:has(#open-{no}) .stage") == "Sent today"

    app.click(f"#next-{no}")
    app.click("#answer-part")
    app.fill("#part-0", 150)
    app.click("dialog button.main")
    assert app.text(f"li:has(#open-{no}) .stage") == "Part approved"
    assert "× 200 (150 approved)" in app.text(f"#open-{no}")

    app.click(f"#next-{no}")
    app.click("dialog button.main")
    assert app.text(f"li:has(#open-{no}) .stage") == "Dispatched"

    app.go("reports")
    after = app.js("Core.report(JSON.parse(localStorage.getItem('sales-tracker-v1')).db, { kind: 'month', anchor: Core.iso(new Date()), basis: 'approved' }, Core.iso(new Date())).total")
    assert after["bags"] - before["bags"] == 150
    assert app.text(".figures div:nth-child(2) strong") == f"{after['bags']:,}"
    assert saved(app)["headOffice"] == "office@example.com"


def test_disapproved_order_can_be_changed_and_sent_again(app):
    app.click("#chip-waiting")
    no = app.js("Number(document.querySelector('.orders .open').dataset.no)")
    app.click(f"#next-{no}")
    app.click("#answer-refused")
    app.fill("#f-why", "Credit limit crossed")
    app.click("dialog button.main")
    app.click("#chip-refused")
    app.click(f"#next-{no}")
    app.fill(".item [name=bags]", 50)
    app.click("dialog button[name=then][value=email]")
    app.click("dialog button.main")
    app.click("#chip-waiting")
    app.click(f"#open-{no}")
    history = app.text(".steps-done")
    assert history.count("Sent to head office") == 2 and "Disapproved: Credit limit crossed" in history
    assert next(o for o in saved(app)["orders"] if o["no"] == no)["items"][0]["bags"] == 50


@pytest.mark.parametrize("fields, message", [
    ({}, "Choose a dealer"),
    ({"#f-dealer": "d1"}, "Choose a product"),
    ({"#f-dealer": "d1", ".item [name=product]": "p1"}, "number of bags"),
    ({"#f-dealer": "d1", ".item [name=product]": "p1", ".item [name=bags]": "0"}, "number of bags"),
    ({"#f-dealer": "d1", ".item [name=product]": "p1", ".item [name=bags]": "2.5"}, "whole number"),
    ({"#f-dealer": "d1", ".item [name=product]": "p1", ".item [name=bags]": "5", "#f-date": "2999-01-01"}, "not in the future"),
])
def test_order_form_explains_what_is_wrong(app, fields, message):
    app.click("#new-order")
    for selector, value in fields.items():
        app.fill(selector, value)
    app.click("dialog button.main")
    assert message in app.text("dialog .err")
    assert app.js("document.querySelector('dialog').open")


def test_reply_form_refuses_impossible_answers(app):
    app.click("#chip-waiting")
    app.click(".orders li > button:last-child")
    app.fill("dialog [name=date]", "2020-01-01")
    app.click("dialog button.main")
    assert "between" in app.text("dialog .err")
    app.fill("dialog [name=date]", app.js("Core.iso(new Date())"))
    app.click("#answer-part")
    app.fill("#part-0", 99999)
    app.click("dialog button.main")
    assert "not more than the number ordered" in app.text("dialog .err")
    app.fill("#part-0", 0)
    app.click("dialog button.main")
    assert "choose Disapproved" in app.text("dialog .err")


def test_every_change_can_be_undone(app):
    start = app.js("sampleData(Core.iso(new Date()))")
    app.click(".orders .open")
    app.click("dialog .danger")
    assert len(saved(app)["orders"]) == len(start["orders"]) - 1
    app.click("#undo")
    assert saved(app) == start
    app.click("#chip-dispatched")
    no = app.js("Number(document.querySelector('.orders .open').dataset.no)")
    app.click(f"#open-{no}")
    app.click("dialog [data-act=step-back]")
    assert app.js(f"Core.stage(JSON.parse(localStorage.getItem('sales-tracker-v1')).db.orders.find(o => o.no === {no}))") in ("approved", "part")


def test_orders_are_still_there_after_closing_the_page(app):
    new_order(app, bags=77, then="")
    before = saved(app)
    app.reload()
    assert saved(app) == before
    assert "× 77" in app.text(".orders li")


def test_starting_with_an_empty_book(app):
    app.click("#start-empty")
    app.click("dialog button.main")
    assert "Add your products and dealers first" in app.text("#order-list")
    app.click("#none-act")
    app.arrived("lists")
    app.click("#add-product")
    app.fill("#product-p1-name", "Test product")
    app.fill("#product-p1-price", 500)
    app.click("#add-dealer")
    app.fill("#dealer-d1-name", "First dealer")
    app.go("orders")
    new_order(app, bags=10, then="")
    assert "First dealer" in app.text(".orders li") and "Rs 5,000" in app.text(".orders li")
    assert app.text("#chip-all") == "All 1"
    for kind in ("day", "week", "month", "year", "five"):
        app.go("reports")
        app.click(f"#kind-{kind}")
        assert "No orders were approved" in app.text(".report")
    app.go("lists")
    assert app.js("document.querySelector('#remove-p1').disabled") is True


def test_backup_can_be_saved_and_opened_again(app):
    new_order(app, bags=33, then="")
    original = saved(app)
    app.go("lists")
    app.click("#backup")
    text = app.downloaded(".json").read_text("utf-8")
    assert json.loads(text) == original
    open_file = """(async t => { const d = new DataTransfer(); d.items.add(new File([t], 'x.json')); const i = document.querySelector('#restore');
        i.files = d.files; i.dispatchEvent(new Event('change', { bubbles: true })); await new Promise(r => setTimeout(r, 100)); })(%s)"""
    app.click("#empty")
    app.click("dialog button.main")
    assert saved(app)["orders"] == []
    app.js(open_file % json.dumps("this is not a backup"))
    assert "not a sales tracker backup" in app.text("#toast") and saved(app)["orders"] == []
    app.js(open_file % json.dumps(text))
    assert saved(app) == original


def test_excel_button_saves_a_file(app):
    app.go("reports")
    app.click("#excel")
    file = app.downloaded(".xlsx")
    assert file.name.startswith("Sales report ") and file.read_bytes().startswith(b"PK")


def test_names_are_shown_as_plain_text(app):
    app.go("lists")
    app.fill("#dealer-d1-name", "<img src=x onerror=window.hacked=1>\"'&")
    app.go("orders")
    app.fill("#query", "img src")
    assert "<img src=x onerror" in app.text(".orders li")
    app.click(".orders .open")
    app.js("document.querySelector('dialog').close()")
    app.go("reports")
    app.click("#kind-five")
    assert "<img src=x onerror" in app.text(".report")
    assert app.js("window.hacked") is None


def test_search_and_filters(app):
    app.fill("#query", "burewala zinc")
    rows = app.js(f"{ORDER}.map(li => li.innerText)")
    assert rows and all("Burewala" in r and "Zinc" in r for r in rows)
    app.fill("#query", "no such dealer")
    app.click("#none-act")
    assert app.js(f"{ORDER}.length") == 50
    app.click("#more")
    assert app.js(f"{ORDER}.length") == 100


def test_typing_a_date_is_not_interrupted(app):
    app.go("reports")
    app.js("document.querySelector('#anchor').focus()")
    for digit in app.js("new Date(2024, 10, 22).toLocaleDateString(navigator.language, { day: '2-digit', month: '2-digit', year: 'numeric' }).replace(/\\D/g, '')"):
        app.press(digit, ord(digit))
    assert app.text(".report h2") == "November 2024"
    assert app.js("document.activeElement.id") == "anchor"


def test_stepping_through_periods(app):
    app.open("reports", today="2026-12-24")
    assert app.text(".report h2") == "December 2026 so far"
    assert app.js("document.querySelector('#later').disabled") is True
    app.click("#earlier")
    assert app.text(".report h2") == "November 2026"
    app.click("#later")
    app.click("#kind-day")
    assert "24 December 2026" in app.text(".report h2")
    app.click("#kind-five")
    assert app.text(".report h2") == "2022 to 2026 so far"
    assert app.js("document.querySelector('#later').disabled") is True


@pytest.mark.parametrize("today", ["2026-12-31", "2027-01-01", "2028-02-29", "2027-03-31"])
def test_works_on_awkward_dates(app, today):
    app.open("reports", today=today)
    for kind in ("day", "week", "month", "year", "five"):
        app.click(f"#kind-{kind}")
        assert app.text(".report h2")
        assert "NaN" not in app.text("main") and "undefined" not in app.text("main") and "Invalid" not in app.text("main")
        app.click("#earlier")
        assert "NaN" not in app.text("main")
        app.click("#later")


def test_works_when_the_browser_will_not_save(app):
    app.open("orders", before=NO_STORAGE + NO_DATABASE)
    assert "will not keep your changes" in app.text("main")
    new_order(app, bags=12, then="")
    assert "× 12" in app.text(".orders li")


@pytest.mark.parametrize("width", [320, 360, 414, 700, 1024, 1440])
def test_nothing_is_cut_off_at_any_width(app, width):
    app.size(width)
    outside = """[...document.querySelectorAll('body *')].filter(e => { const r = e.getBoundingClientRect();
        return r.width && (r.right > innerWidth + 1 || r.left < -1) && !e.closest('.scroll, .sr') }).map(e => e.outerHTML.slice(0, 90))"""
    cut = "[...document.querySelectorAll('nav a, .nums th, .nums td, .figures strong, .chips button, .rows b, .criteria span, .goal span')].filter(e => e.scrollWidth > e.clientWidth + 1).map(e => e.innerText)"
    for page in ("dashboard", "orders", "reports", "lists"):
        app.go(page)
        assert app.js(outside) == [], page
        assert app.js("document.documentElement.scrollWidth <= innerWidth"), page
        assert app.js(cut) == [], f"{page}: text does not fit"
    app.go("reports")
    for kind in ("day", "week", "month", "year", "five"):
        app.click(f"#kind-{kind}")
        assert app.js(outside) == [], kind
        assert app.js(cut) == [], f"{kind}: text does not fit"
    app.go("orders")
    for button in ("#new-order", "#chip-draft", "#chip-waiting", "#chip-approved", "#chip-refused"):
        app.click(button)
        if button != "#new-order":
            app.click(".orders li > button:last-child")
        assert app.js(outside) == [], button
        app.js("document.querySelector('dialog').close()")
    app.go("dashboard")
    for button in ("#set-target", "#set-criteria", "#count-c5"):
        app.click(button)
        assert app.js(outside) == [], button
        app.js("document.querySelector('dialog').close()")
    app.click("#month-back")
    assert app.js(outside) == [] and app.js(cut) == []


def test_five_thousand_orders_stay_quick(app):
    app.open("orders", before=put_first(app.js("""(() => { const db = sampleData(Core.iso(new Date())), first = db.orders.slice();
        while (db.orders.length < 5000) first.forEach(o => db.orders.push({ ...o, no: db.nextNo++ })); return JSON.stringify({ db }); })()""")))
    new_order(app, bags=9, then="")
    assert len(saved(app)["orders"]) > 5000
    app.click(".orders li .open")
    took = app.js("(() => { const t = performance.now(); document.querySelector('dialog [data-act=delete]').click(); document.body.offsetHeight; return performance.now() - t; })()")
    assert took < 1000, f"saving took {took:.0f} ms"
    for page, button in (("orders", "#chip-all"), ("reports", "#kind-five"), ("dashboard", "#month-back")):
        app.go(page)
        took = app.js(f"(() => {{ const t = performance.now(); document.querySelector('{button}').click(); document.body.offsetHeight; return performance.now() - t; }})()")
        assert took < 1000, f"{page} took {took:.0f} ms"


# ---------- the dashboard ----------

DAY = "2026-12-24"
OLD = "(() => { const db = sampleData('2026-12-24'); delete db.targets; delete db.champion; delete db.counts; %s return db; })()"


def rings(app):
    return app.js("[...document.querySelectorAll('.goal')].map(g => g.innerText.split(/\\n+/).map(s => s.replace(/\\s*›/, '').trim()).filter(Boolean))")


def criteria(app):
    return app.js("[...document.querySelectorAll('.criteria li')].map(li => [li.querySelector('b').innerText, li.querySelector('b + span').innerText, li.querySelector('.bar + span').innerText])")


def now(app, call="month.now"):
    return app.js(f"Core.dashboard(JSON.parse(localStorage.getItem('sales-tracker-v1'))?.db ?? sampleData('{DAY}'), 'approved', '{DAY}').{call}")


def pick(app, line, measure, goal, name=None):
    row = f"#criteria .criterion:nth-child({line})"
    app.fill(f"{row} [name=measure]", measure)
    app.fill(f"{row} [name=goal]", goal)
    if name is not None:
        app.fill(f"{row} [name=name]", name)


def test_dashboard_is_the_first_page(app):
    app.open(today=DAY)
    assert app.js("document.querySelector('nav [aria-current]').hash") == "#dashboard"
    assert rings(app) == [["62%", "This month", "68.7 of 110 tonnes", "41.3 tonnes to go"], ["83%", "This week", "29.9 of 36 tonnes", "6.1 tonnes to go"], ["3/5", "Champion", "2 more to meet"]]
    assert app.text(".notice p") == "41.3 tonnes to go for December's target. That is 5.2 tonnes a day for 8 days, counting today."
    drawn = app.js("""(async () => { await Promise.all(document.getAnimations().map(a => a.finished));
        return [...document.querySelectorAll('.goal circle.fill[style*=from]')].map(c => parseFloat(getComputedStyle(c).strokeDasharray)).concat([...document.querySelectorAll('.bar')].map(b => 100 * b.firstChild.offsetWidth / b.offsetWidth)); })()""")
    assert drawn == pytest.approx([62.5, 83.1, 62.5, 100, 100, 100, 75], abs=0.5)


def test_new_target_is_used_straight_away(app):
    app.open("dashboard", today=DAY)
    app.click("#set-target")
    app.fill("#f-month", 200)
    app.fill("#f-week", "")
    app.click("dialog button.main")
    assert saved(app)["targets"]["2026-12"] == {"unit": "tonnes", "month": 200, "week": None}
    month, week, _ = rings(app)
    assert month == ["34%", "This month", "68.7 of 200 tonnes", "131.3 tonnes to go"]
    assert week == ["66%", "This week", "29.9 of 45.2 tonnes", "15.3 tonnes to go"]        # 200 x 7 / 31
    app.click("#set-target")
    app.fill("#f-unit", "value")
    app.fill("#f-month", 18)
    app.fill("#f-week", 9)
    app.click("dialog button.main")
    assert 17.95 < now(app, "sold.value") / 1e6 < 18
    assert rings(app)[0] == ["99%", "This month", "Rs 17.9 of 18 million", "Rs 0.1 million to go"], "it must not look reached before it is"
    app.click("#set-target")
    app.fill("#f-month", 17)
    app.click("dialog button.main")
    assert rings(app)[0] == ["105%", "This month", "Rs 18 of 17 million", "Target met"] and "December's target is met. 7 more days to add to it." == app.text(".notice p")
    app.click("#undo")
    assert rings(app)[0][0] == "99%"
    app.click("#set-target")
    app.fill("#f-unit", "tonnes")
    app.fill("#f-month", 200)
    app.fill("#f-week", "")
    app.click("dialog button.main")
    app.reload()
    assert rings(app)[0][0] == "34%"


@pytest.mark.parametrize("fields, message", [
    ({"#f-month": ""}, "above zero"),
    ({"#f-month": "0"}, "above zero"),
    ({"#f-month": "50", "#f-week": "60"}, "not more than the month's"),
    ({"#f-unit": "value", "#f-month": "35000000"}, "in millions"),
])
def test_target_form_explains_what_is_wrong(app, fields, message):
    app.go("dashboard")
    app.click("#set-target")
    for selector, value in fields.items():
        app.fill(selector, value)
    app.click("dialog button.main")
    assert message in app.text("dialog .err") and app.js("document.querySelector('dialog').open")


def test_approved_order_moves_the_rings(app):
    app.open("dashboard", today=DAY)
    before, week = now(app), now(app, "week.now")
    app.click("#see-waiting")
    app.arrived("orders")
    assert app.js("document.querySelector('#chip-waiting').ariaPressed") == "true"
    no = app.js("Number(document.querySelector('.orders .open').dataset.no)")
    app.click(f"#next-{no}")
    app.click("dialog button.main")
    order = next(o for o in saved(app)["orders"] if o["no"] == no)
    tonnes = sum(i["bags"] * i["kg"] for i in order["items"]) / 1000
    assert now(app) == pytest.approx(before + tonnes) and now(app, "week.now") == pytest.approx(week + tonnes)
    app.go("dashboard")
    assert rings(app)[0][2] == f"{round(before + tonnes, 1):g} of 110 tonnes"


def test_champion_criteria_can_be_changed(app):
    app.open("dashboard", today=DAY)
    assert [name for name, *_ in criteria(app)] == ["Month's target", "Dealers who bought", "Orders approved", "SOP granular", "Farmer meetings"]
    app.click("#set-criteria")
    for _ in range(3):
        app.click("#criteria .criterion:nth-child(2) button")       # dealers, orders and the product
    pick(app, 1, "target", 60)
    app.click("#add-criterion")
    pick(app, 3, "growth", 10)
    app.click("#add-criterion")
    pick(app, 4, "tonnes:p4", 2)
    app.click("#add-criterion")
    pick(app, 5, "value", 40)
    app.click("dialog button.main")
    sold, last_year = now(app, "sold.tonnes"), now(app, "before.tonnes")
    lines = criteria(app)
    assert [name for name, *_ in lines] == ["60% of the month's target", "Farmer meetings", "10% more than December 2025", "Zinc sulphate", "Sales value"]
    assert lines[0][1:] == ["68.7 of 66 tonnes", "Met"]
    assert lines[1][1:] == ["3 of 4", "1 to go"], "a number counted by hand must survive a change to the other lines"
    assert lines[2][1:] == [f"{sold:.1f} of {last_year * 1.1:.1f} tonnes", "Met"]
    assert lines[3][1] == f"{now(app, 'champion[3].now'):g} of 2 tonnes"
    assert lines[4][1] == f"Rs {now(app, 'sold.value') / 1e6:.1f} of 40 million".replace(".0 of", " of")
    app.click("#set-criteria")
    assert app.js("[...document.querySelectorAll('#criteria [name=measure]')].map(s => s.value)") == ["target", "own", "growth", "tonnes:p4", "value"]
    app.click("dialog [data-act=close]")
    app.click("#undo")
    assert [name for name, *_ in criteria(app)][1] == "Dealers who bought"
    app.go("lists")
    assert app.js("document.querySelector('#remove-p1').disabled") is True


@pytest.mark.parametrize("line, message", [
    (("", 5), "Choose what counts"),
    (("dealers", ""), "goal above zero"),
    (("dealers", 2.5), "whole numbers"),
    (("own", 5, ""), "count yourself"),
    (("value", 35000000), "in millions"),
])
def test_criteria_form_explains_what_is_wrong(app, line, message):
    app.go("dashboard")
    app.click("#set-criteria")
    app.click("#add-criterion")
    pick(app, 6, *line)
    app.click("dialog button.main")
    assert message in app.text("dialog .err") and app.js("document.querySelector('dialog').open")


def test_something_counted_by_hand(app):
    app.open("dashboard", today=DAY)
    app.click("#count-c5")
    app.fill("#f-count", -1)
    app.click("dialog button.main")
    assert "zero or more" in app.text("dialog .err")
    app.fill("#f-count", 4)
    app.click("dialog button.main")
    assert criteria(app)[4] == ["Farmer meetings", "4 of 4", "Met"] and rings(app)[2][:1] == ["4/5"]
    # a criterion that takes the place of a removed one starts from zero
    app.click("#set-criteria")
    app.click("#criteria .criterion:nth-child(5) button")
    app.click("dialog button.main")
    app.click("#set-criteria")
    app.click("#add-criterion")
    pick(app, 5, "own", 10, "Payments collected")
    app.click("dialog button.main")
    assert criteria(app)[4] == ["Payments collected", "0 of 10", "10 to go"]


def test_earlier_month_is_kept_as_it_ended(app):
    app.open("dashboard", today=DAY)
    app.click("#month-back")
    ended = app.js("Core.dashboard(sampleData('2026-12-24'), 'approved', '2026-11-30')")
    assert app.text("main h2") == "November 2026" and len(rings(app)) == 2
    assert rings(app)[0] == [f"{int(round(ended['month']['share'] * 100, 6))}%", "Whole month", f"{ended['month']['now']:.1f} of 110 tonnes", f"{ended['month']['short']:.1f} tonnes short"]
    assert app.text(".notice p").startswith("November ended")
    app.click("#count-c5")
    app.fill("#f-count", 1)
    app.click("dialog button.main")
    assert saved(app)["counts"] == {"2026-11": {"c5": 1}, "2026-12": {"c5": 3}}
    app.click("nav a[href='#dashboard']")
    assert app.text("main h2") == "December 2026"
    app.click("#month-back")
    app.click("#month-back")
    assert "No target was set for October." in app.text(".notice p")
    app.click("#set-target")
    assert "October 2026" in app.text("dialog h2")
    app.fill("#f-month", 90)
    app.click("dialog button.main")
    assert saved(app)["targets"]["2026-10"]["month"] == 90 and saved(app)["targets"]["2026-12"]["month"] == 110
    app.click("#see-month")
    app.arrived("reports")
    assert app.text(".report h2") == "October 2026"
    app.go("dashboard")
    assert app.text("main h2") == "December 2026" and app.js("document.querySelector('#month-on').disabled") is True


def test_dashboard_of_an_empty_book(app):
    app.open("dashboard", today=DAY)
    app.click("#start-empty")
    app.click("dialog button.main")
    assert "No target for December yet." in app.text(".notice p")
    assert rings(app) == [["–", "This month", "0 tonnes so far"], ["–", "This week", "0 tonnes so far"], ["–", "Champion", "No criteria yet"]]
    app.click("#set-criteria")
    pick(app, 1, "target", 100)
    app.click("#add-criterion")
    pick(app, 2, "growth", 10)
    app.click("dialog button.main")
    assert [left for *_, left in criteria(app)] == ["Set the month's target first", "Nothing was sold in December 2025 to compare with"]
    app.click("#set-target")
    app.fill("#f-month", 50)
    app.click("dialog button.main")
    assert criteria(app)[0] == ["Month's target", "0 of 50 tonnes", "50 tonnes to go"] and rings(app)[0][0] == "0%"
    app.click("#go-lists")
    app.arrived("lists")


@pytest.mark.parametrize("mine", [False, True])
def test_data_saved_before_there_were_targets_still_opens(app, mine):
    app.open(today=DAY)
    old = OLD % ("db.sample = false;" if mine else "")
    app.open(today=DAY, before=put_first(app.js(f"JSON.stringify({{ db: {old} }})")))
    month, _, champion = rings(app)
    assert (month[0], champion[0]) == (("–", "–") if mine else ("62%", "3/5"))
    new_order(app, bags=10, then="")
    assert len(saved(app)["orders"]) == app.js(f"{old}.orders.length") + 1 and saved(app)["champion"] == ([] if mine else app.js("sampleGoals('2026-12-24').champion"))


# ---------- readable by everyone ----------

LOW_CONTRAST = """(() => {
    const rgb = s => s.match(/[\\d.]+/g).map(Number), light = c => { const [r, g, b] = c.map(v => (v /= 255) <= .03928 ? v / 12.92 : ((v + .055) / 1.055) ** 2.4); return .2126 * r + .7152 * g + .0722 * b; };
    const behind = e => { for (; e; e = e.parentElement) { const c = rgb(getComputedStyle(e).backgroundColor); if (c.length < 4 || c[3]) return c.slice(0, 3); } return [255, 255, 255]; };
    return [...document.querySelectorAll('body *')].filter(e => e.checkVisibility() && !e.closest(':disabled, .sr, datalist, option') && (e.matches('input, select, textarea') || [...e.childNodes].some(n => n.nodeType === 3 && n.data.trim()))).flatMap(e => {
        const s = getComputedStyle(e), a = light(rgb(s.color).slice(0, 3)), b = light(behind(e)), ratio = (Math.max(a, b) + .05) / (Math.min(a, b) + .05), size = parseFloat(s.fontSize);
        return ratio < (size >= 24 || (size >= 18.6 && s.fontWeight >= 700) ? 3 : 4.5) ? [`${ratio.toFixed(1)} ${e.outerHTML.slice(0, 70)}`] : []; });
})()"""
UNNAMED = """[...document.querySelectorAll('button, a, input, select, textarea')].filter(e => e.checkVisibility() && !(e.innerText?.trim() && e.matches('button, a')) && !e.ariaLabel && !e.labels?.length).map(e => e.outerHTML.slice(0, 80))"""


@pytest.mark.parametrize("dark", [False, True])
def test_text_is_readable_and_every_control_has_a_name(app, dark):
    app.size(1280, dark=dark)
    for page in ("dashboard", "orders", "reports", "lists"):
        app.go(page)
        assert app.js(LOW_CONTRAST) == [], page
        assert app.js(UNNAMED) == [], page
    app.go("dashboard")
    for button in ("#set-target", "#set-criteria", "#count-c5"):
        app.click(button)
        assert app.js(LOW_CONTRAST) == [], button
        assert app.js(UNNAMED) == [], button
        app.js("document.querySelector('dialog').close()")
    app.go("orders")
    for chip in ("", "draft", "waiting", "approved", "refused", "dispatched"):
        app.click("#new-order" if not chip else f"#chip-{chip}")
        if chip:
            app.click(".orders .open" if chip == "dispatched" else ".orders li > button:last-child")
        assert app.js(LOW_CONTRAST) == [], chip
        assert app.js(UNNAMED) == [], chip
        app.js("document.querySelector('dialog').close()")


def test_works_with_the_keyboard_alone(app):
    app.js("document.querySelector('#new-order').focus()")
    app.press("Enter", 13)
    assert app.js("document.activeElement.id") == "f-dealer"
    app.press("Escape", 27)
    assert app.js("document.querySelector('dialog').open") is False
    assert app.js("document.activeElement.id") == "new-order"
