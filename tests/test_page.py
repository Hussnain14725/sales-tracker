"""Using the page: every test clicks and types the way a person would."""
import json
from decimal import ROUND_HALF_UP, Decimal

import pytest
from conftest import wait_for

ORDER = "[...document.querySelectorAll('.orders li')]"
OUTSIDE = """[...document.querySelectorAll('body *')].filter(e => { const r = e.getBoundingClientRect();
    return r.width && (r.right > innerWidth + 1 || r.left < -1) && !e.closest('.scroll, .sr') }).map(e => e.outerHTML.slice(0, 90))"""
CUT = """[...document.querySelectorAll('nav a, #new-order, .nums th, .nums td, .figures strong, .tabs button, .rows b, .criteria span, .say *, .ring b, .much b, .scale span, .col .name:not(:has(small)), .col small, #sample')]
    .filter(e => !e.matches('.sr') && e.scrollWidth > e.clientWidth + 1).map(e => e.innerText)"""
NO_STORAGE = "Object.defineProperty(window, 'localStorage', { get() { throw new Error('blocked'); } });"
NO_DATABASE = "Object.defineProperty(window, 'indexedDB', { value: undefined });"


def shown(value, places="0.1"):
    """A number the way the page shows it: halves are rounded up, as in Excel."""
    return str(Decimal(str(round(value, 9))).quantize(Decimal(places), ROUND_HALF_UP))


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


def add(app, kind, **fields):
    app.click(f"#add-{kind}")
    for name, value in fields.items():
        app.fill(f"#f-{name}", value)
    app.click("dialog button[value='']")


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
    app.click("#sent")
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
    app.click("#sent")
    app.click("#chip-waiting")
    app.click(f"#open-{no}")
    history = app.text(".path")
    assert history.count("Sent to head office") == 2 and "Disapproved: Credit limit crossed" in history
    assert next(o for o in saved(app)["orders"] if o["no"] == no)["items"][0]["bags"] == 50


def test_orders_that_need_something_come_first(app):
    app.open("orders", today=DAY)
    groups = app.js("[...document.querySelectorAll('.group')].map(g => g.innerText.split('\\n'))")
    assert groups[:4] == [["Not sent yet", "1 order, 9.0 tonnes"], ["Waiting for head office", "3 orders, 30.5 tonnes"], ["Disapproved this month", "1 order, 6.0 tonnes"], ["Approved, not dispatched yet", "2 orders, 19.5 tonnes"]]
    assert groups[4:7] == [["December 2026"], ["November 2026"], ["October 2026"]]
    assert app.js("[...document.querySelectorAll('.stage.waiting')].map(s => s.innerText)") == ["Waiting 6 days", "Waiting 3 days", "Waiting 1 day"], "whoever waits longest is first"
    dates = app.js("[...document.querySelectorAll('.group ~ .orders')].slice(4).flatMap(u => [...u.querySelectorAll('.ref span:last-child')].map(s => Date.parse(s.innerText)))")
    assert dates == sorted(dates, reverse=True) and len(dates) > 30


def test_order_shows_what_comes_next(app):
    path = "[...document.querySelectorAll('.path li')].map(li => [li.className, li.firstChild.data])"
    new_order(app, then="")
    app.click(".orders .open")
    assert app.js(path) == [["done", "Order taken"], ["next", "Send it to head office"], ["", "Head office replies"], ["", "Dispatch"]]
    app.click("dialog .main")
    app.click("#sent")
    app.click("#chip-waiting")
    app.click(".orders li:last-child .open")
    assert app.js(path) == [["done", "Order taken"], ["done", "Sent to head office"], ["next", "Head office replies"], ["", "Dispatch"]]


def test_same_order_again_takes_todays_price(app):
    app.open("lists", today=DAY)
    app.click("#product-p1")
    app.fill("#f-price", 16000)
    app.click("dialog button.main")
    app.click("#new-order")
    assert app.text("#f-last") == "", "nothing to repeat before a dealer is chosen"
    app.fill("#f-dealer", "d1")
    assert "19 Dec 2026: SOP granular 50 kg × 200, Zinc sulphate 10 kg × 40" in app.text("#f-last")
    app.click("#same")
    assert app.js("[...document.querySelectorAll('.item')].map(r => [...r.querySelectorAll('select, input')].map(e => e.value))") == [["p1", "200", "16000"], ["p4", "40", "3200"]]
    assert app.text("#f-total") == "240 bags, 10.4 tonnes, Rs 3,328,000"
    app.click("dialog button[name=then][value='']")
    order = saved(app)["orders"][-1]
    assert order["items"] == [{"product": "p1", "kg": 50, "bags": 200, "price": 16000}, {"product": "p4", "kg": 10, "bags": 40, "price": 3200}] and order["date"] == DAY and order["events"] == []


def test_email_form_leads_to_the_next_step(app):
    main = "document.querySelector('dialog .main').id"
    new_order(app)
    assert app.js(main) == "mail-open"
    app.click("#mail-copy")
    wait_for(lambda: app.js(main) == "sent", "the last step to stand out")
    app.click("#sent")
    assert "is now waiting for head office" in app.text("#toast")


def test_dealer_at_a_glance(app):
    app.open("dashboard", today=DAY)
    app.click("#call-d9")
    this_year, last_year = app.js(f"(() => {{ const c = Core.dealer(sampleData('{DAY}'), 'd9', 'approved', '{DAY}'); return [c.now.tonnes, c.before.tonnes]; }})()")
    assert app.js("[...document.querySelectorAll('.facts dd')].map(e => e.innerText)") == [f"{shown(this_year)} tonnes {this_year / last_year - 1:+.0%}", f"{shown(last_year)} tonnes"]
    count = int(app.text("dialog [data-act=dealer-orders]").split()[1])
    app.click("dialog [data-act=dealer-orders]")
    app.arrived("orders")
    rows = app.js(f"{ORDER}.map(li => li.innerText)")
    assert len(rows) == count == sum(o["dealer"] == "d9" for o in app.js(f"sampleData('{DAY}').orders")) and all("Pehli Baarish Traders" in r for r in rows)
    app.go("lists")
    app.click("#dealer-d9")
    app.click("dialog [data-act=new]")
    assert app.js("document.querySelector('#f-dealer').value") == "d9" and "Last order" in app.text("#f-last")


@pytest.mark.parametrize("kind, fields, message", [
    ("dealer", {}, "dealer's name"),
    ("dealer", {"name": " hari bhari agro", "town": "SAHIWAL "}, "already on the list"),
    ("product", {"price": 100}, "product's name"),
    ("product", {"name": "Urea"}, "above zero"),
    ("product", {"name": "Urea", "price": 100, "kg": 0}, "above zero"),
    ("product", {"name": "sop granular", "price": 100, "kg": 25}, "already on the list"),
])
def test_list_forms_explain_what_is_wrong(app, kind, fields, message):
    app.go("lists")
    add(app, kind, **fields)
    assert message in app.text("dialog .err") and app.js("document.querySelector('dialog').open")
    assert app.js("localStorage.getItem('sales-tracker-v1')") is None, "nothing may be saved"


def test_unused_dealer_and_product_can_be_removed(app):
    app.go("lists")
    before = app.js("sampleData(Core.iso(new Date()))")
    add(app, "dealer", name="Short stay")
    app.click("#dealer-d12")
    app.click("dialog [data-act=edit-dealer]")
    app.click("dialog [data-act=remove]")
    add(app, "product", name="Trial product", price=10)
    app.click("#product-p5")
    app.click("dialog [data-act=remove]")
    assert app.text("#toast span") == "Trial product removed" and saved(app) == before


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


def test_coming_back_keeps_what_was_typed_and_a_new_day_moves_on(app):
    come_back = "document.dispatchEvent(new Event('visibilitychange'))"
    app.open("lists", today=DAY)
    app.js("document.querySelector('#head-office').focus()")
    app.send("Input.insertText", text="office@")
    app.js(come_back)
    assert app.js("document.querySelector('#head-office').value") == "office@"
    app.go("dashboard")
    app.click("label:has(#bar-2026-10)")
    app.js(come_back)
    assert app.js("document.querySelector('.chart :checked').id") == "bar-2026-10"
    app.js("scrollTo(0, 0)")
    app.js("{ const Before = Date, at = Date.now() + 864e5; Date = class extends Before { constructor(...a) { a.length ? super(...a) : super(at); } static now() { return at; } }; }")
    app.js(come_back)
    assert app.text(".plan p") == "That is 5.9 tonnes a day for 7 days, counting today."
    assert app.js("scrollY") == 0, "the page must not jump to what was tapped last"
    app.go("reports")
    app.click("#kind-day")
    assert "25 December 2026" in app.text(".report h2")


def test_starting_with_an_empty_book(app):
    app.click("#start-empty")
    app.click("dialog button.main")
    assert "Add your products and dealers first" in app.text("#order-list")
    app.click("#none-act")
    app.arrived("lists")
    add(app, "product", name="Test product", price=500)
    add(app, "dealer", name="First dealer")
    app.go("orders")
    new_order(app, bags=10, then="")
    assert "First dealer" in app.text(".orders li") and "Rs 5,000" in app.text(".orders li")
    assert app.text("#chip-all") == "1\nAll"
    for kind in ("day", "week", "month", "year", "five"):
        app.go("reports")
        app.click(f"#kind-{kind}")
        assert "No orders were approved" in app.text(".report")
    app.go("lists")
    app.click("#product-p1")
    assert "1 order needs it" in app.text("dialog") and app.js("document.querySelector('dialog [data-act=remove]')") is None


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
    assert file.name.startswith("Sales report ") and file.read_bytes().startswith(b"PK") and b"xl/charts/chart4.xml" in file.read_bytes()


def test_names_are_shown_as_plain_text(app):
    bad = "<img src=x onerror=window.hacked=1>\"'&"
    app.go("lists")
    app.click("#dealer-d1")
    app.click("dialog [data-act=edit-dealer]")
    app.fill("#f-name", bad)
    app.fill("#f-town", bad)
    app.click("dialog button.main")
    assert bad in app.text("#toast") and bad in app.text("#dealer-d1")
    app.click("#product-p1")
    app.fill("#f-name", bad)
    app.click("dialog button.main")
    app.click("#dealer-d1")
    assert app.text("dialog h2") == bad and bad in app.text("dialog p")
    app.click("dialog [data-act=new]")
    assert bad in app.text("#f-last")
    app.js("document.querySelector('dialog').close()")
    app.go("dashboard")
    assert bad in app.text(".criteria")
    app.go("orders")
    app.fill("#query", "img src")
    assert bad in app.text(".orders li")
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


@pytest.mark.parametrize("width, letters", [(320, ""), (360, ""), (414, ""), (700, ""), (1024, ""), (1440, ""), (320, "Verdana"), (360, "Verdana"), (900, "Verdana")])
def test_nothing_is_cut_off_at_any_width(app, width, letters):
    """Every phone brings its own letters. The page has to have room for wide ones too."""
    app.size(width)
    app.js(f"document.body.style.fontFamily = {json.dumps(letters)}")
    for page in ("dashboard", "orders", "reports", "lists"):
        app.go(page)
        assert app.js(OUTSIDE) == [], page
        assert app.js("document.documentElement.scrollWidth <= innerWidth"), page
        assert app.js(CUT) == [], f"{page}: text does not fit"
    app.go("reports")
    for kind in ("day", "week", "month", "year", "five"):
        app.click(f"#kind-{kind}")
        assert app.js(OUTSIDE) == [], kind
        assert app.js(CUT) == [], f"{kind}: text does not fit"
    app.go("orders")
    for button in ("#new-order", "#chip-draft", "#chip-waiting", "#chip-approved", "#chip-refused"):
        app.click(button)
        if button != "#new-order":
            app.click(".orders li > button:last-child")
        assert app.js(OUTSIDE) == [], button
        app.js("document.querySelector('dialog').close()")
    app.go("dashboard")
    for button in ("#set-target", "#set-criteria", "#count-c5", ".rows [data-act=dealer]"):
        app.click(button)
        assert app.js(OUTSIDE) == [], button
        app.js("document.querySelector('dialog').close()")
    app.click("#month-back")
    assert app.js(OUTSIDE) == [] and app.js(CUT) == []


@pytest.mark.parametrize("width", [320, 360, 1024])
def test_thirty_times_larger_sales_fit_too(app, width):
    large = """(() => { const db = sampleData('2026-12-24'), more = n => n * 30;
        for (const o of db.orders) { for (const i of o.items) i.bags *= 30; for (const e of o.events) if (e.bags) e.bags = e.bags.map(more); }
        for (const t of Object.values(db.targets)) { t.month = 3300; t.week = 1080; } db.champion[3].goal = 1500; return JSON.stringify({ db }); })()"""
    app.size(width)
    app.open("dashboard", today=DAY, before=put_first(app.js(large)))
    assert "2,061 of 3,300 tonnes" in app.text(".goal") and app.text(".scale i:last-child") == "4,000"
    for page in ("dashboard", "orders", "reports", "lists"):
        app.go(page)
        assert app.js(OUTSIDE) == [] and app.js(CUT) == [], page
    app.go("reports")
    for kind in ("day", "week", "month", "year", "five"):
        app.click(f"#kind-{kind}")
        assert app.js(OUTSIDE) == [] and app.js(CUT) == [], kind
    app.size(480)
    app.size(320)
    wait_for(lambda: app.js("[...document.querySelectorAll('.figures strong, .nums td')].every(e => e.scrollWidth <= e.clientWidth)"), "the figures to fit again after the screen got narrower", 2)
    assert app.js("Math.min(...[...document.querySelectorAll('.nums td')].map(e => parseFloat(getComputedStyle(e).fontSize)))") >= 9, "small, but never unreadable"
    app.size(1280)
    wait_for(lambda: app.js("getComputedStyle(document.querySelector('.nums td')).fontSize") == "16px", "the figures to grow back", 2)


@pytest.mark.parametrize("page, opener", [("orders", "#new-order"), ("orders", "#next-553"), ("lists", "#add-product"), ("dashboard", "#set-criteria")])
def test_fields_stay_in_view_above_a_phone_keyboard(app, page, opener):
    """The keyboard leaves only part of the screen. However much that is, the field being filled in has to be in it, and not behind the title or the buttons."""
    hidden = """[...document.querySelectorAll('dialog :is(input, select, textarea)')].filter(e => e.checkVisibility()).filter(e => { document.activeElement.blur(); e.focus(); const r = e.getBoundingClientRect();
        return r.top < 0 || r.bottom > innerHeight || ![r.top + 3, Math.min(r.bottom - 3, r.top + 40)].every(y => e.contains(document.elementFromPoint(r.x + r.width / 2, y))); }).map(e => e.name || e.id)"""
    in_view = "[...document.querySelectorAll('dialog .x, dialog .foot button')].every(e => { const r = e.getBoundingClientRect(); return r.top >= 0 && r.bottom <= innerHeight; })"
    app.size(360, 740)
    app.open(page, today=DAY)
    app.click(opener)
    app.middle("dialog h2")
    for height in range(700, 250, -30):
        app.size(360, height)
        assert app.js(hidden) == [], f"{height} px left"
        assert height <= 340 or app.js(in_view), f"the buttons have to stay in view with {height} px left"


def test_everything_is_within_reach_on_a_phone(app):
    app.size(360, 600)
    app.open("dashboard", today=DAY)
    seen = "(s => { const r = document.querySelector(s).getBoundingClientRect(); return r.top >= 0 && r.bottom <= innerHeight && r.height >= 44; })"
    for page in ("dashboard", "orders", "reports", "lists"):
        app.go(page)
        app.js("scrollTo(0, 1e6)")
        for button in ("nav a[href='#dashboard']", "nav a[href='#lists']", "#new-order"):
            assert app.js(f"{seen}({json.dumps(button)})"), (page, button)
        end = app.js("Math.max(...[...document.querySelectorAll('main :is(button, input, summary, p, .btn)')].filter(e => e.checkVisibility()).map(e => e.getBoundingClientRect().bottom))")
        assert end < app.js("document.querySelector('nav').getBoundingClientRect().top") - 76, f"{page}: the message above the menu would hide the end of the page"
    forms = {"dashboard": ["#set-target", "#set-criteria", "#count-c5", "#call-d9"], "orders": ["#new-order", "#next-552", "#next-551", "#open-549", "#open-548"], "lists": ["#add-dealer", "#product-p1", "#backup ~ [data-act=ask-empty]"]}
    for page, openers in forms.items():
        app.go(page)
        for opener in openers:
            app.click(opener)
            app.middle("dialog .x")                              # waits until the form has come up
            for button in ("dialog .x", "dialog .foot button:first-child", "dialog .foot button:last-child"):
                assert app.js(f"{seen}({json.dumps(button)})"), (opener, button)
            app.click("dialog .x")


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
    app.go("reports")
    took = app.js("(() => { const t = performance.now(); document.querySelector('#excel').click(); return performance.now() - t; })()")
    assert app.downloaded(".xlsx") and took < 2000, f"the Excel file took {took:.0f} ms"


# ---------- the dashboard ----------

DAY = "2026-12-24"
OLD = "(() => { const db = sampleData('2026-12-24'); delete db.targets; delete db.champion; delete db.counts; %s return db; })()"


def rings(app):
    return app.js("[...document.querySelectorAll('.goal')].map(g => [g.querySelector('.ring b'), ...g.querySelectorAll('.say > *')].map(e => e.innerText))")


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
    assert rings(app) == [["62%", "This month", "41.3 tonnes to go", "68.7 of 110 tonnes, behind pace"], ["83%", "This week", "6.1 tonnes to go", "29.9 of 36 tonnes, ahead of pace"], ["3/5", "Champion", "2 more to meet", "Next: Farmer meetings, 1 to go"]]
    assert app.text(".plan p") == "That is 5.2 tonnes a day for 8 days, counting today."
    drawn = app.js("""(async () => { await Promise.all(document.getAnimations().map(a => a.finished));
        return [...document.querySelectorAll('.goal circle.fill[style*=from]')].map(c => parseFloat(getComputedStyle(c).strokeDasharray)).concat([...document.querySelectorAll('.bar')].map(b => 100 * b.firstChild.offsetWidth / b.offsetWidth)); })()""")
    assert drawn == pytest.approx([62.5, 83.1, 62.5, 100, 100, 100, 75], abs=0.5)


def test_chart_tells_about_every_month(app):
    app.open("dashboard", today=DAY)
    months = app.js(f"Core.months(sampleData('{DAY}'), 'approved', '{DAY}', 'tonnes')")
    height, bars, marks = app.js("""(() => { const all = [...document.querySelectorAll('.plot')], base = all[0].getBoundingClientRect().bottom;
        return [all[0].offsetHeight, all.map(p => p.children[0].getBoundingClientRect().height), all.map(p => { const r = p.children[1].getBoundingClientRect(); return base - (r.top + r.bottom) / 2; })]; })()""")
    top = app.js("Number([...document.querySelectorAll('.scale span')].at(-1).innerText)")
    assert bars == pytest.approx([m["now"] / top * height for m in months], abs=0.6)
    assert marks == pytest.approx([m["before"] / top * height for m in months], abs=0.8)
    assert app.text("#trend-says") == f"68.7 tonnes in December 2026 so far. December 2025 ended with {months[-1]['before']:g} tonnes."
    october, september = months[-3], months[-4]
    says = f"{shown(october['now'])} tonnes in October 2026. That is {october['now'] / october['before'] - 1:.0%} more than in October 2025 ({shown(october['before'])} tonnes)."
    app.point("label:has(#bar-2026-10)")
    assert app.text("#trend-says") == says
    app.point("#trend-report")
    assert "December 2026" in app.text("#trend-says"), "back to the chosen month"
    app.click("label:has(#bar-2026-10)")
    app.point("#trend-report")
    assert app.text("#trend-says") == says
    app.press("ArrowLeft", 37)
    assert "in September 2026." in app.text("#trend-says")
    app.click("#trend-report")
    app.arrived("reports")
    assert app.text(".report h2") == "September 2026" and app.text(".figures strong") == shown(september["now"])


def test_message_says_how_far_an_order_moved_the_month(app):
    app.open("orders", today=DAY)
    app.click("#next-546")
    app.click("dialog button.main")
    assert app.text("#toast span") == "Order 546: reply saved. December is now at 76% of its target"
    app.go("dashboard")
    assert rings(app)[0][2:] == ["26.3 tonnes to go", "83.7 of 110 tonnes, on pace"]
    app.click("#set-target")
    app.fill("#f-month", 85)
    app.click("dialog button.main")
    app.go("orders")
    app.click("#next-550")
    app.click("dialog button.main")
    assert app.text("#toast span") == "Order 550: reply saved. December's target is met!"
    app.go("dashboard")
    app.click("#add-c5")
    assert app.text("#toast span") == "Farmer meetings: 4 of 4. You now meet every champion criterion for December!"
    assert rings(app)[2] == ["5/5", "Champion", "Every criterion met"]
    app.click("#undo")
    assert criteria(app)[4] == ["Farmer meetings", "3 of 4", "1 to go"]


def test_new_target_is_used_straight_away(app):
    app.open("dashboard", today=DAY)
    app.click("#set-target")
    app.fill("#f-month", 200)
    app.fill("#f-week", "")
    app.click("dialog button.main")
    assert saved(app)["targets"]["2026-12"] == {"unit": "tonnes", "month": 200, "week": None}
    month, week, _ = rings(app)
    assert month == ["34%", "This month", "131.3 tonnes to go", "68.7 of 200 tonnes, behind pace"]
    assert week == ["66%", "This week", "15.3 tonnes to go", "29.9 of 45.2 tonnes, ahead of pace"]        # 200 x 7 / 31
    app.click("#set-target")
    app.fill("#f-unit", "value")
    app.fill("#f-month", 18)
    app.fill("#f-week", 9)
    app.click("dialog button.main")
    assert 17.95 < now(app, "sold.value") / 1e6 < 18
    assert rings(app)[0] == ["99%", "This month", "Rs 0.1 million to go", "Rs 17.9 of 18 million, ahead of pace"], "it must not look reached before it is"
    app.click("#set-target")
    app.fill("#f-month", 17)
    app.click("dialog button.main")
    assert rings(app)[0] == ["105%", "This month", "Target met", "Rs 18 of 17 million"] and app.text(".plan p") == "7 more days to add to it."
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
    assert rings(app)[0][3].startswith(f"{round(before + tonnes, 1):g} of 110 tonnes")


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
    app.click("#product-p1")
    assert app.js("document.querySelector('dialog [data-act=remove]')") is None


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
    assert app.text(".head h2") == "November 2026" and len(rings(app)) == 2
    assert rings(app)[0] == [f"{int(round(ended['month']['share'] * 100, 6))}%", "Whole month", f"{ended['month']['short']:.1f} tonnes short", f"{ended['month']['now']:.1f} of 110 tonnes"]
    grown = ended["sold"]["tonnes"] / ended["before"]["tonnes"] - 1
    assert grown > 0 and app.text(".plan p") == f"That is {grown:.0%} more than in November 2025 ({shown(ended['before']['tonnes'])} tonnes)."
    app.click("#count-c5")
    app.fill("#f-count", 1)
    app.click("dialog button.main")
    assert saved(app)["counts"] == {"2026-11": {"c5": 1}, "2026-12": {"c5": 3}}
    app.click("nav a[href='#dashboard']")
    assert app.text(".head h2") == "December 2026"
    app.click("#month-back")
    app.click("#month-back")
    assert "No target was set for October." in app.text(".plan p")
    app.click("#set-target")
    assert "October 2026" in app.text("dialog h2")
    app.fill("#f-month", 90)
    app.click("dialog button.main")
    assert saved(app)["targets"]["2026-10"]["month"] == 90 and saved(app)["targets"]["2026-12"]["month"] == 110
    app.click("#see-month")
    app.arrived("reports")
    assert app.text(".report h2") == "October 2026"
    app.go("dashboard")
    assert app.text(".head h2") == "December 2026" and app.js("document.querySelector('#month-on').disabled") is True


def test_dashboard_of_an_empty_book(app):
    app.open("dashboard", today=DAY)
    app.click("#start-empty")
    app.click("dialog button.main")
    assert "No target for December yet." in app.text(".plan p")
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


def test_first_steps_lead_to_the_first_order(app):
    done = "[...document.querySelectorAll('.rows [id^=first]')].map(b => b.innerText.includes('(done)'))"
    app.open("dashboard", today=DAY)
    app.click("#start-empty")
    app.click("dialog button.main")
    assert app.js(done) == [False] * 4
    app.click("#first-add-product")
    app.fill("#f-name", "Test product")
    app.fill("#f-price", 500)
    app.click("dialog button[value='']")
    app.click("#first-add-dealer")
    app.fill("#f-name", "First dealer")
    app.click("dialog button[value=more]")
    assert "First dealer saved" in app.text("dialog .foot") and app.js("document.querySelector('#f-name').value") == "", "ready for the next dealer"
    app.fill("#f-name", "Second dealer")
    app.click("dialog button[value='']")
    app.click("#first-set-target")
    app.fill("#f-month", 50)
    app.click("dialog button.main")
    assert app.js(done) == [True, True, True, False]
    app.click("#first-new")
    app.fill("#f-dealer", "d2")
    app.fill(".item [name=product]", "p1")
    app.fill(".item [name=bags]", 100)
    app.click("dialog button[name=then][value='']")
    assert app.js(done) == [] and "not sent yet" in app.text("#see-draft")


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
    // the browser paints every colour behind a text over each other, so that see-through colours count for what they are
    const pen = Object.assign(document.createElement('canvas'), { width: 1, height: 1 }).getContext('2d', { willReadFrequently: true }), known = {};
    const light = layers => known[layers.join()] ??= (() => { layers.forEach(c => { pen.fillStyle = c; pen.fillRect(0, 0, 1, 1); });
        const [r, g, b] = [...pen.getImageData(0, 0, 1, 1).data].map(v => (v /= 255) <= .03928 ? v / 12.92 : ((v + .055) / 1.055) ** 2.4); return .2126 * r + .7152 * g + .0722 * b; })();
    const behind = e => e ? [...behind(e.parentElement), getComputedStyle(e).backgroundColor, ...(e.matches('.head') ? ['rgb(255 255 255 / .035)'] : [])] : ['#fff'];     // .035: the furrows
    return [...document.querySelectorAll('body *')].filter(e => e.checkVisibility() && !e.closest(':disabled, .sr, datalist, option') && (e.matches('input, select, textarea') || [...e.childNodes].some(n => n.nodeType === 3 && n.data.trim()))).flatMap(e => {
        const s = getComputedStyle(e), under = behind(e), a = light([...under, s.color]), b = light(under), ratio = (Math.max(a, b) + .05) / (Math.min(a, b) + .05), size = parseFloat(s.fontSize);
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
    for button in ("#set-target", "#set-criteria", "#count-c5", ".rows [data-act=dealer]"):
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
