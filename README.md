# Sales tracker (prototype)

A small tool for a field sales officer: it shows how close the month's targets are, tracks dealer orders through head office approval, and turns them into sales reports. It is one HTML file. It needs no installation and no internet.

**Every dealer, order, price and target in it is made up.** The point of this version is to show it to the person who will use it and hear what is wrong or missing.

## Open it

Double-click `sales-tracker.html`, or use the [online copy](https://tso-sales-tracker.netlify.app/). It opens in Chrome, Edge or any other recent browser.

## What it does

- **Dashboard.** Rings for this month's and this week's target: how much is still to go, how much that is per day, and whether it is ahead of or behind a steady pace. The third ring counts the criteria for the monthly champion and names the nearest one still open, and a list shows each of them with a progress bar. Below that is what can still help this month: orders not counted yet, and dealers who have not ordered. A chart sets the last twelve months against the same months a year earlier. The arrows show how earlier months ended.
- **Orders.** Whatever needs something done comes first: orders not sent yet, then those waiting for head office, the longest wait on top. Take an order with one or more products, or repeat the dealer's last one at today's prices. Then prepare the approval email, record the reply (approved, approved in part, disapproved) and mark it dispatched. Each order shows what has been done and what comes next. Every change can be undone, and an approval says how far it moved the month's target.
- **Reports.** Daily, weekly (Monday to Sunday), monthly, yearly and 5 years, by product and by dealer, compared with the period before and with last year. Each report downloads as an Excel file that is ready to print or send, with charts.
- **Lists.** Dealers with their last order and this year's sales, products and prices, the head office email address, and backups.

On a phone the menu and the New order button are at the bottom, and forms come up from below with their buttons always in view. The colours follow the device's light or dark setting.

## What it leaves out on purpose

Sales outlook suggestions, importing old Excel sheets, reading replies from the mailbox, payments, stock, and more than one user. These depend on how the company really works, so they wait for the user's answers.

## Rules that affect the numbers

- An order counts as a sale on the day it is **approved**, with the approved number of bags. The report page can switch this to ordered or dispatched, for the dashboard too.
- A target is set for one month, in tonnes or in Rs million. A week without a target of its own gets an equal share of the month: 7 of its days.
- The mark on a ring is a steady pace: on day 24 of 31 it stands at 24/31 of the target.
- The champion criteria stay the same every month until they are changed. The tracker works out sales, dealers, orders, growth on last year and tonnes of one product (every bag size together). Anything else, such as farmer meetings, is a number typed in by hand each month.
- A goal is only shown as reached when it is. 99.9% is shown as 99%, never as 100%.
- A period that is still running is compared with the same days of the earlier one: 1 to 24 December against 1 to 24 November, never against the whole month.
- The price is copied onto the order when it is taken, so a later price change does not alter old reports.

## The Excel report

| Sheet | What is on it |
|---|---|
| Report | The main numbers next to last year's, four charts, and the same tables as on the screen. It usually prints on one or two sheets of A4, and a table that fits on one sheet is not cut in two. |
| Day by day | Every day of the period with its orders, bags, tonnes and value, and a running total beside last year's. In daily, weekly and monthly reports. |
| Orders | The orders behind the numbers, newest first, with filter buttons. The totals above the list are those of the rows that are shown. |

- The charts follow the period: the days of a month as a running total, the months of a year, the years of five. Then come dealers and products, the largest first.
- Totals and changes are formulas, and the charts read the cells. If a number is corrected in Excel, everything that depends on it changes too.
- Green is this period and grey is last year. In the first year there is nothing to compare with, so the grey part is left out.
- Every scale starts at zero, so a small difference never looks like a large one.

The file is written by the page itself, in the standard format for spreadsheets (ISO/IEC 29500).

## How the data is kept

Every change is saved twice on the device: in localStorage, which is quick, and in IndexedDB, which confirms that the data was written. Both copies carry a time stamp that only goes up. The page opens the newest copy and repairs the other one.

This is there because a browser can lose the quick copy without saying so. With Chrome 159 on Linux and the page opened as a file, it did so in 44 of 360 tries, and the second copy had the order every time. From a web address it never happened.

## Online copy

https://tso-sales-tracker.netlify.app/

To put a new version there, run the tests, make the folder and send it with [Netlify's command-line tool](https://cli.netlify.com/):

```
python -m pytest
python make_site.py
netlify deploy --prod --dir site --no-build
```

`make_site.py` puts everything a web host needs into `site`, so any other host that uses https works too. Every push to `main` also runs the tests on GitHub (`.github/workflows/online.yml`).

- The host only hands out the page. Orders stay in the browser of the person who types them, so a phone and a laptop each keep their own. **Lists, Save a backup** moves them from one to the other.
- After the first visit it opens without a signal. When there is a signal it opens the newest version. It keeps two copies of itself for this, because a browser that is closed while it writes can lose the file it was writing.
- It can be added to a phone's home screen. On an iPhone this matters: Safari may delete what a page has saved after seven days without a visit.

This repository is public. Real orders, dealers and prices must never be added to it.

## Before anyone enters real orders

Get the manager's permission first. Everything is kept in one browser on one device, so clearing the browser's data deletes it. Use **Lists, Save a backup**.

## How the code is laid out

`sales-tracker.html` has four script blocks: the rules (dates, stages, totals, targets, report tables), the Excel report (one part knows the file format, the other what goes where), the sample data, and the screens. The rules never touch the screen, so they can be tested alone and reused in a later version. `web` holds what only the online copy needs: the icons, the home screen details, the script that keeps a copy on the device, and the font's licence.

Headings and large numbers are set in Barlow Semi Condensed by The Barlow Project Authors, under the [SIL Open Font License 1.1](web/font-license.txt). The letters needed are kept inside the page, so it looks the same without internet.

## Tests

The tests drive the page in a hidden Chrome window with the internet switched off. One test also opens every kind of report in Microsoft Excel, and is skipped if Excel is not installed.

```
python -m pip install pytest websocket-client pywin32
python -m pytest
```

| The tool must | Tested by |
|---|---|
| Show correct progress towards targets and champion criteria | `test_dashboard_matches_a_separate_calculation` (works every number out again in Python), `test_days_left_and_steady_pace`, `test_goal_is_met_exactly_when_it_is_reached` |
| Show correct sales for each month and each dealer | `test_months_and_dealers_match_a_separate_calculation` (also worked out again in Python), `test_chart_tells_about_every_month`, `test_dealer_at_a_glance` |
| Let targets, criteria and lists be changed, and explain a wrong entry | `test_new_target_is_used_straight_away`, `test_champion_criteria_can_be_changed`, `test_target_form_explains_what_is_wrong`, `test_criteria_form_explains_what_is_wrong`, `test_list_forms_explain_what_is_wrong` |
| Keep each finished month as it ended | `test_earlier_month_is_kept_as_it_ended` |
| Move an order through every stage, and only in the right order | `test_order_goes_from_booking_to_report`, `test_disapproved_order_can_be_changed_and_sent_again`, `test_reply_form_refuses_impossible_answers` |
| Show what needs doing first, and what comes next | `test_orders_that_need_something_come_first`, `test_order_shows_what_comes_next`, `test_email_form_leads_to_the_next_step`, `test_message_says_how_far_an_order_moved_the_month` |
| Save typing | `test_same_order_again_takes_todays_price`, `test_first_steps_lead_to_the_first_order` |
| Give correct totals for every period | `test_report_totals_match_a_separate_calculation` (works every total out again in Python) |
| Compare like with like | `test_periods_are_compared_like_with_like`, `test_each_day_is_set_against_the_same_day_a_year_earlier` |
| Show the same numbers on screen and in Excel | `test_excel_file_holds_the_same_tables_as_the_screen`, `test_orders_behind_the_report_are_listed`, `test_days_are_listed_and_add_up` |
| Make an Excel report that opens well, fits its columns and stays right when a number is corrected | `test_opens_in_real_excel_and_matches_the_screen`, `test_formulas_give_the_numbers_saved_beside_them`, `test_every_part_of_the_file_is_in_place`, `test_excel_file_copes_with_any_name` |
| Draw charts that show what their titles say | `test_charts_show_the_cells_they_point_at`, `test_charts_show_what_their_titles_say`, `test_first_year_is_not_compared_with_nothing` |
| Keep the data, and let mistakes be undone | `test_orders_are_still_there_after_closing_the_page`, `test_coming_back_keeps_what_was_typed_and_a_new_day_moves_on`, `test_no_order_is_lost_when_the_browser_loses_one_copy`, `test_two_tabs_do_not_overwrite_each_other`, `test_every_change_can_be_undone`, `test_backup_can_be_saved_and_opened_again`, `test_damaged_data_is_refused`, `test_data_saved_before_there_were_targets_still_opens` |
| Work online without a signal, and update itself | `test_opens_and_keeps_orders_without_a_signal`, `test_opens_without_a_signal_when_one_copy_of_the_page_is_lost`, `test_kept_files_are_only_written_when_they_changed`, `test_new_version_is_shown_when_there_is_a_signal`, `test_can_be_put_on_the_home_screen` |
| Work on a phone and a laptop | `test_nothing_is_cut_off_at_any_width`, `test_thirty_times_larger_sales_fit_too`, `test_everything_is_within_reach_on_a_phone`, `test_fields_stay_in_view_above_a_phone_keyboard` |
| Be readable, and usable without a mouse | `test_text_is_readable_and_every_control_has_a_name`, `test_works_with_the_keyboard_alone` |
| Stay quick with 5,000 orders, the Excel file included | `test_five_thousand_orders_stay_quick` |
