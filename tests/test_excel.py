"""The Excel report: the same numbers as the screen, formulas and charts that hold together, and a file that real Excel opens."""
import base64
import datetime as dt
import faulthandler
import gc
import json
import re
import zipfile
from io import BytesIO
from xml.etree import ElementTree

import pytest

X, R, C, A, D, LINKS = (f"{{http://schemas.openxmlformats.org/{name}}}" for name in ("spreadsheetml/2006/main", "officeDocument/2006/relationships", "drawingml/2006/chart",
                                                                                    "drawingml/2006/main", "drawingml/2006/spreadsheetDrawing", "package/2006/relationships"))
KINDS = ["day", "week", "month", "year", "five"]
TODAY = "2026-12-24"
SAMPLE = f"sampleData('{TODAY}')"
FIRST_YEAR = f"(() => {{ const s = {SAMPLE}; s.orders = s.orders.filter(o => o.date >= '2026-01-01'); return s; }})()"


@pytest.fixture(scope="module")
def app(one_page):
    return one_page


def d(text):
    return dt.date.fromisoformat(text)


def serial(day):
    """A date as Excel counts it."""
    return (d(day) - dt.date(1899, 12, 30)).days


class Book:
    """A saved report, read without Excel. `cells` and `formulas` go by sheet and then by place: cells["Report"]["B12"]."""

    def __init__(self, data):
        self.data, self.file = data, zipfile.ZipFile(BytesIO(data))
        assert self.file.testzip() is None
        self.cells, self.formulas = {}, {}
        links = self.links("xl/workbook.xml")
        for sheet in self.xml("xl/workbook.xml").iter(f"{X}sheet"):
            cells, formulas = self.cells[sheet.get("name")], self.formulas[sheet.get("name")] = {}, {}
            for cell in self.xml(links[sheet.get(f"{R}id")]).iter(f"{X}c"):
                text, value, formula = cell.find(f"{X}is/{X}t"), cell.find(f"{X}v"), cell.find(f"{X}f")
                if text is not None or value is not None:
                    assert cell.get("r") not in cells
                    cells[cell.get("r")] = text.text if text is not None else (value.text or "") if cell.get("t") == "str" else float(value.text)
                if formula is not None:
                    formulas[cell.get("r")] = formula.text

    def xml(self, path):
        return ElementTree.fromstring(self.file.read(path))

    def links(self, path):
        """The parts that a part of the file uses, by the short name it calls them."""
        return {link.get("Id"): link.get("Target").lstrip("/") for link in self.xml(re.sub(r"([^/]+)$", r"_rels/\1.rels", path)).iter(f"{LINKS}Relationship")}

    def at(self, place):
        """The cells of a place such as 'Day by day'!$D$4:$D$27."""
        sheet, col, first, last = re.fullmatch(r"'(.+)'!\$([A-Z]+)\$(\d+):\$\2\$(\d+)", place).groups()
        return [self.cells[sheet].get(f"{col}{row}") or 0 for row in range(int(first), int(last) + 1)]

    def charts(self):
        """The charts by title. Names and values are pairs: the place they come from, and what is saved in the chart itself."""
        def pair(part):
            place = part[0].find(f"{C}f").text
            cache = part[0][1]
            points = {int(p.get("idx")): p.find(f"{C}v").text for p in cache.iter(f"{C}pt")}
            read = str if cache.tag.endswith("strCache") else float
            return place, [read(points.get(i, 0)) for i in range(int(cache.find(f"{C}ptCount").get("val")))]
        links, found = self.links("xl/drawings/drawing1.xml"), {}
        for frame in self.xml("xl/drawings/drawing1.xml").iter(f"{D}graphicFrame"):
            root, about = self.xml(links[frame.find(f".//{C}chart").get(f"{R}id")]), frame.find(f"{D}nvGraphicFramePr/{D}cNvPr")
            title = "".join(t.text for t in root.find(f"{C}chart/{C}title").iter(f"{A}t"))
            found[title] = {"about": about.get("descr"), "root": root, "format": next((f.get("formatCode") for f in root.iter(f"{C}numFmt") if "0" in f.get("formatCode")), None), "series": [
                {"name": s.find(f"{C}tx/{C}v").text, "names": pair(s.find(f"{C}cat")), "values": pair(s.find(f"{C}val"))} for s in root.iter(f"{C}ser")]}
        return found


def make(app, kind="month", anchor=TODAY, basis="approved", db=SAMPLE):
    """A report, its tables as the screen gets them, and the Excel file."""
    report, tables, file = app.js(f"""(async () => {{ const r = Core.report({db}, {{ kind: '{kind}', anchor: '{anchor}', basis: '{basis}' }}, '{TODAY}');
        const b = new Uint8Array(await Xlsx.build(ExcelReport.plan(r)).arrayBuffer()); let s = ''; for (const x of b) s += String.fromCharCode(x); return [r, Core.tables(r), btoa(s)]; }})()""")
    return report, tables, Book(base64.b64decode(file))


# ---------- the numbers ----------

@pytest.mark.parametrize("kind", KINDS)
def test_excel_file_holds_the_same_tables_as_the_screen(app, kind):
    report, tables, book = make(app, kind)
    front = book.cells["Report"]
    assert report["title"] in front["A1"] and front["A2"] == f"{report['about']} {report['rule']}"
    assert [t["title"] for t in tables] == {"year": ["Tonnes month by month"], "five": ["Tonnes year by year"]}.get(kind, []) + ["Tonnes by product", "Tonnes by dealer"]
    for table in tables:
        row = next(int(place[1:]) for place, value in front.items() if value == table["title"]) + 1
        heads = [table["first"]] + [" ".join(filter(None, [c.get("unit"), c["head"]])) for c in table["cols"]]
        assert [front[f"{col}{row}"].replace("\n", " ") for col, _ in zip("ABCDEFG", heads)] == heads
        for line in table["rows"] + [{"name": "Total", "values": table["total"]}]:
            row += 1
            assert front[f"A{row}"] == (serial(line["date"]) if line.get("date") else line["name"])
            for col, value, column in zip("BCDEFG", line["values"], table["cols"]):
                exact = .00501 if column["format"] == "pct" else 1e-5            # the screen gets whole percentages
                assert front.get(f"{col}{row}", "") == (pytest.approx(value, abs=exact) if value is not None else ""), (table["title"], line["name"], column["head"])
        for i, column in enumerate(table["cols"]):
            if column["format"] != "pct":
                assert sum(line["values"][i] for line in table["rows"]) == pytest.approx(table["total"][i])


@pytest.mark.parametrize("kind", KINDS)
def test_orders_behind_the_report_are_listed(app, kind):
    report, _, book = make(app, kind)
    orders, first, last = book.cells["Orders"], 4, len(report["lines"]) + 3
    assert [orders[f"{col}3"] for col in "ABCDEFGHIJ"] == ["Order no", "Date approved", "Dealer", "Town", "Product", "Bag size (kg)", "Bags", "Tonnes", "Price per bag", "Value (Rs)"]
    for row, line in zip(range(first, last + 1), report["lines"]):
        assert [orders[f"{col}{row}"] for col in "ABCDEFGHIJ"] == pytest.approx([line["no"], serial(line["date"]), line["dealer"], line["town"], line["product"], line["kg"], line["bags"], line["tonnes"], line["price"], line["value"]])
    assert f"A{last + 1}" not in orders
    assert [orders[f"{col}2"] for col in "GHJ"] == pytest.approx([report["total"][k] for k in ("bags", "tonnes", "value")])


@pytest.mark.parametrize("kind, anchor, first, last, year", [
    ("day", TODAY, "2026-12-01", "2026-12-24", None),                                   # a daily report lists its month up to that day
    ("week", TODAY, "2026-12-21", "2026-12-24", ("2025-12-22", "2025-12-25")),
    ("week", "2024-12-31", "2024-12-30", "2025-01-05", ("2024-01-01", "2024-01-07")),
    ("month", TODAY, "2026-12-01", "2026-12-24", ("2025-12-01", "2025-12-24")),
    ("month", "2025-02-10", "2025-02-01", "2025-02-28", ("2024-02-01", "2024-02-29")),  # last year had a day more
])
def test_days_are_listed_and_add_up(app, kind, anchor, first, last, year):
    days, sold = make(app, kind, anchor)[2].cells["Day by day"], make(app, "five")[0]["lines"]
    within = lambda a, b: [line for line in sold if a <= line["date"] <= b]
    total = lambda lines, key: pytest.approx(sum(line[key] for line in lines))
    count = serial(last) - serial(first) + 1
    assert [days[f"A{4 + i}"] for i in range(count)] == [serial(first) + i for i in range(count)] and f"A{4 + count}" not in days
    now = within(first, last)
    assert now and [days[f"{col}2"] for col in "BCDE"] == [len({line["no"] for line in now}), total(now, "bags"), total(now, "tonnes"), total(now, "value")]
    assert days[f"F{3 + count}"] == total(now, "tonnes"), "the running total ends at the total"
    assert ("G3" in days) == bool(year)
    if year:
        assert days["G2"] == days[f"H{3 + count}"] == total(within(*year), "tonnes")


# ---------- formulas and charts ----------

def work_out(formula, cells):
    """What one of the report's formulas gives. It uses only these four kinds."""
    if total := re.fullmatch(r"(?:SUM\(|SUBTOTAL\(109,)([A-Z])\$?(\d+):\1(\d+)\)", formula):
        return sum(cells.get(f"{total[1]}{row}") or 0 for row in range(int(total[2]), int(total[3]) + 1))
    if change := re.fullmatch(r'IF\((\w+)=0,"",(\w+)/\1-1\)', formula):
        before = cells.get(change[1]) or 0
        return cells[change[2]] / before - 1 if before else ""
    return cells[re.fullmatch(r"[A-Z]\d+", formula)[0]]


@pytest.mark.parametrize("kind", KINDS)
def test_formulas_give_the_numbers_saved_beside_them(app, kind):
    """A phone or a mail preview shows the saved numbers, and Excel the formulas. They have to agree."""
    book = make(app, kind)[2]
    for sheet, formulas in book.formulas.items():
        for place, formula in formulas.items():
            assert work_out(formula, book.cells[sheet]) == (pytest.approx(book.cells[sheet][place], abs=1e-4) if book.cells[sheet][place] != "" else ""), (sheet, place, formula)
    totals = [place for place, value in book.cells["Report"].items() if value == "Total"]
    assert all(f"{col}{place[1:]}" in book.formulas["Report"] for place in totals for col in "BCD"), "a corrected number has to reach the total"
    assert set(book.formulas["Orders"]) == {"G2", "H2", "J2"}


@pytest.mark.parametrize("kind", KINDS)
def test_charts_show_the_cells_they_point_at(app, kind):
    book = make(app, kind)[2]
    charts = book.charts()
    assert len(charts) == 4
    for title, chart in charts.items():
        for series in chart["series"]:
            (place, names), (values_at, values) = series["names"], series["values"]
            assert values == pytest.approx(book.at(values_at), abs=1e-5) and names == book.at(place), (title, series["name"])
            assert any(values) and len(values) == len(names), (title, series["name"])
        assert title in chart["about"], "a description for people who cannot see the chart"
        assert (chart["root"].find(f".//{C}legend") is not None) == (len(chart["series"]) > 1), title
        assert chart["root"].find(f".//{C}valAx/{C}scaling/{C}min").get("val") == "0", "a bar cut off below makes small differences look large"


@pytest.mark.parametrize("kind", KINDS)
def test_charts_show_what_their_titles_say(app, kind):
    report, tables, book = make(app, kind)
    rows, main = {t["part"]: t["rows"] for t in tables}, 4 if kind == "five" else 0
    shown = {title: [(s["name"], dict(zip(s["names"][1], s["values"][1]))) for s in chart["series"]] for title, chart in book.charts().items()}
    column = lambda part, i, most, all=False: pytest.approx({r["name"]: r["values"][i] for r in rows[part][:most] if all or r["values"][main]}, abs=1e-5)
    labels = [k["label"] for k in report["columns"]]
    now, total = labels[main], {k["key"]: k["total"]["tonnes"] for k in report["columns"]}
    if kind == "five":
        years = [r["name"] for r in rows["steps"]]
        assert years == ["2022", "2023", "2024", "2025", "2026 so far"]
        assert shown == {
            "Tonnes year by year": [(now, pytest.approx(dict(zip(years, total.values()))))],
            "Value year by year, in Rs million": [(now, pytest.approx({y: k["total"]["value"] / 1e6 for y, k in zip(years, report["columns"])}))],
            "Tonnes by product": [(label, column("products", i, 4, all=True)) for i, label in enumerate(labels)],
            f"Tonnes by dealer in {now}, the 10 largest": [(now, column("dealers", 4, 10))]}
        return
    many = ", the 10 largest" if kind == "year" else ""
    assert shown[f"Tonnes by dealer{many}"] == [(now, column("dealers", 0, 10))]
    assert shown["Value by product, in Rs million"] == [(now, column("products", 2, 6, all=kind != "day"))], "the same products as in the chart beside it"
    assert book.charts()["Value by product, in Rs million"]["format"].startswith("#,##0.0,,;"), "two commas show rupees in millions"
    assert shown["Tonnes by product"] == [(now, column("products", 0, 6, all=kind != "day"))] + ([(labels[-1], column("products", len(labels) + 1, 6, all=True))] if kind != "day" else [])
    time = {"day": "Tonnes each day in December 2026", "week": "Tonnes day by day", "month": "Running total of tonnes", "year": "Tonnes month by month"}[kind]
    assert [name for name, _ in shown[time]] == ([now] if kind == "day" else [now, labels[-1]])
    values = [list(points.values()) for _, points in shown[time]]
    if kind == "month":
        assert all(a <= b for line in values for a, b in zip(line, line[1:]))
        assert [line[-1] for line in values] == pytest.approx([total["now"], total["year"]])
    else:
        assert values[0][-1] == pytest.approx(total["now"]) if kind == "day" else [sum(v) for v in values] == pytest.approx([total["now"], total["year"]])


@pytest.mark.parametrize("kind", KINDS)
def test_first_year_is_not_compared_with_nothing(app, kind):
    report, _, book = make(app, kind, db=FIRST_YEAR)
    assert report["total"]["tonnes"] > 0
    assert all(len(chart["series"]) == 1 for chart in book.charts().values())
    front = book.cells["Report"]
    assert front["A4"] == "Tonnes" and front["A5"] == pytest.approx(report["total"]["tonnes"]) and "A6" not in front, "no empty line for last year below the main numbers"
    if kind in ("day", "week", "month"):
        assert "F3" in book.cells["Day by day"] and "G3" not in book.cells["Day by day"]


# ---------- the file ----------

NASTY = 'A & B <b>"Agro"</b> \u0632\u0631\u0639\u06cc \U0001F33E\u0007 =1+1'


def test_excel_file_copes_with_any_name(app):
    names = [NASTY, "=1+1", " two  blanks ", "'quoted'", "x" * 300]
    db = f"(() => {{ const s = {SAMPLE}; {json.dumps(names)}.forEach((n, i) => {{ s.dealers.forEach((d, k) => {{ if (k % 5 === i) d.name = d.town = n; }}); if (s.products[i]) s.products[i].name = n; }}); return s; }})()"
    book, saved = make(app, "year", db=db)[2], [n.replace("\u0007", "") for n in names]
    assert {book.cells["Orders"][f"C{row}"] for row in range(4, 90)} == set(saved)
    charted = [name for chart in book.charts().values() for name in chart["series"][0]["names"][1] if isinstance(name, str)]
    assert any(name.startswith(saved[0]) for name in charted) and any(name.startswith("=1+1") for name in charted)
    assert not any("1+1" in formula for formulas in book.formulas.values() for formula in formulas.values())


@pytest.mark.parametrize("kind", KINDS)
def test_every_part_of_the_file_is_in_place(app, kind):
    """Excel offers to repair a file if one of these is wrong."""
    book = make(app, kind)[2]
    parts = set(book.file.namelist())
    assert len(parts) == len(book.file.namelist())
    typed = {part.get("PartName").lstrip("/") for part in book.xml("[Content_Types].xml") if part.get("PartName")}
    linked = {target for part in parts if part.endswith(".rels") for target in (link.get("Target").lstrip("/") for link in book.xml(part))}
    assert typed == linked == {part for part in parts if not part.endswith(".rels")} - {"[Content_Types].xml"}
    looks = len(book.xml("xl/styles.xml").find(f"{X}cellXfs"))
    for number, (sheet, cells) in enumerate(book.cells.items(), 1):
        root = book.xml(f"xl/worksheets/sheet{number}.xml")
        assert all(int(cell.get("s")) < looks for cell in root.iter(f"{X}c"))
        assert all(0 < float(row.get("ht")) < 409 for row in root.iter(f"{X}row")) and all(0 < float(col.get("width")) < 255 for col in root.iter(f"{X}col"))
        assert len(sheet) <= 31
    table = book.xml(f"xl/tables/table{len(book.cells)}.xml")
    columns = [c.get("name") for c in table.iter(f"{X}tableColumn")]
    assert columns == [book.cells["Orders"][f"{col}3"] for col in "ABCDEFGHIJ"] and len(set(columns)) == 10
    assert table.get("ref") == f"A3:J{max(int(place[1:]) for place in book.cells['Orders'])}"


# ---------- in real Excel ----------

@pytest.fixture(scope="module")
def excel():
    client = pytest.importorskip("win32com.client")
    try:
        program = client.DispatchEx("Excel.Application")
    except Exception:
        pytest.skip("Microsoft Excel is not installed")
    faulthandler.disable()      # it would report Excel's normal goodbye as a crash
    program.DisplayAlerts = False
    yield program
    gc.collect()                # let go of the workbooks before Excel closes
    program.Quit()


def text_on_screen(app, kind):
    app.open("reports", today=TODAY)
    app.click(f"#kind-{kind}")
    return app.js("""[...document.querySelectorAll('.nums')].flatMap(t => [...t.rows].slice(1).map(r =>
        [...r.cells].map(c => (c.querySelector('span:not(.up, .down)') ?? c).innerText.trim().replace('\u2212', '-'))))""")


@pytest.mark.parametrize("kind", KINDS)
def test_opens_in_real_excel_and_matches_the_screen(app, excel, tmp_path, kind):
    report, _, saved = make(app, kind)
    file = tmp_path / f"{kind}.xlsx"
    file.write_bytes(saved.data)
    book = excel.Workbooks.Open(str(file), ReadOnly=True)
    try:
        assert "epaired" not in excel.ActiveWindow.Caption and book.Saved, "opened as it is, and closed without a question"
        assert [sheet.Name for sheet in book.Worksheets] == ["Report", *(["Day by day"] if kind in ("day", "week", "month") else []), "Orders"]
        front, orders = book.Worksheets("Report"), book.Worksheets("Orders")
        assert front.ChartObjects().Count == 4

        excel.CalculateFull()
        for sheet, formulas in saved.formulas.items():
            for place in formulas:
                assert (book.Worksheets(sheet).Range(place).Value or "") == (pytest.approx(saved.cells[sheet][place], abs=1e-4) if saved.cells[sheet][place] else ""), (sheet, place)

        rows = [[front.Cells(row, col).Text.strip() for col in range(1, 8)] for row in range(1, front.UsedRange.Rows.Count + 1)]
        assert not any("#" in cell for row in rows for cell in row), "a number did not fit"
        if kind == "five":
            for line in text_on_screen(app, kind):
                assert line + [""] * (7 - len(line)) in rows, line

        # The lists: every text fits its column, and the totals follow the filter.
        for sheet in list(book.Worksheets)[1:]:
            last, wide = sheet.UsedRange.Rows.Count, sheet.UsedRange.Columns.Count
            widths = [sheet.Columns(col).ColumnWidth for col in range(1, wide + 1)]
            sheet.Range(sheet.Cells(4, 1), sheet.Cells(last, wide)).Columns.AutoFit()
            assert all(sheet.Columns(col).ColumnWidth <= width + .1 for col, width in enumerate(widths, 1)), sheet.Name
        dealer = report["lines"][0]["dealer"]
        orders.ListObjects(1).Range.AutoFilter(3, dealer)
        assert orders.Range("G2").Value == sum(line["bags"] for line in report["lines"] if line["dealer"] == dealer)
        assert orders.Range("B4").Text == d(report["lines"][0]["date"]).strftime("%d %b %Y")
    finally:
        book.Close(False)
        book = front = orders = sheet = None
