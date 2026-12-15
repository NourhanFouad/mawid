# Mawid | موعد

Booking and front desk for small clinics: one workspace per clinic, branches
with their own hours, services with their own length, slots that cannot
double-book, patients, payments, and a reminder outbox. Arabic first with an
English switch, and built for Egypt and the Gulf rather than one country.

**This is a demonstration build, not a production service.** It runs on SQLite,
billing is a clearly marked mock (no card is taken, no money moves), the hosted
demo is read-only and reseeds itself, and nothing is sent to a patient. Read
"What is real and what is not" before showing it to a clinic.

## What it does

- **Workspaces** - every clinic signs up into its own workspace. Branches,
  services, patients, bookings, payments and the activity log are all scoped to
  it; one clinic cannot read another's rows.
- **Roles** - the owner runs settings, branches, services, the plan, the log and
  backups; staff work bookings, patients and payments.
- **Branches and slots** - each branch has its own opening hours and slot
  length, each service its own duration. Free slots come from those two, and a
  slot that is taken is refused rather than overwritten.
- **The day** - bookings move through booked, confirmed, arrived, completed,
  cancelled and no-show. A completed booking is final.
- **Money** - a price per service, payments in cash, card or transfer, part
  payments, and a refusal for anything larger than what is still owed.
- **Reminders** - a 24-hour WhatsApp reminder and a 2-hour SMS reminder are
  queued for each future booking and shown in an outbox you can queue or skip.
- **Regional settings** - country, currency, VAT rate and calendar are set per
  workspace. Arabic RTL and English LTR on every screen; dates as Gregorian,
  Hijri or both.
- **Plans** - free, starter and pro with real limits (branches, services and
  bookings a month) enforced when records are created.
- **Exports and records** - bookings and patients to CSV that Excel opens with
  Arabic intact, a one-click database backup, and an activity log.

## What is real and what is not

Real: tenant isolation, the role rules, slot arithmetic and clash refusal,
booking states, payment rules, plan limits, CSV export with the Excel
byte-order mark, the audit log, the Arabic RTL interface, per-workspace country,
currency, VAT rate and calendar, and the Hijri conversion.

Not real, and said plainly on the screens that touch them:
- **Billing is a mock.** Switching plan changes the workspace's plan and records
  it; no card is taken and no money moves.
- **Reminders are an outbox, not a sender.** Nothing leaves the application:
  there is no WhatsApp or SMS integration in this build.
- **No payments are taken online.** A payment here is the front desk recording
  cash, card or transfer that already happened. No card is processed and no
  money moves through the app.
- **The hosted demo is read-only, takes no accounts and reseeds.** On the public
  deployment (`PUBLIC_DEMO=1`) `/signup` and `/login` redirect to the demo, the
  signup buttons are hidden, every write is refused, and the backup download
  returns 403. It shows sample data, keeps nothing a visitor types, and its
  sample phone numbers are `0000 000 0000` placeholders that cannot be dialled.
  It is not a place for real patients. `PUBLIC_DEMO` defaults to on when the app
  runs on the hosting platform and off when you run the source yourself, so a
  local instance signs up normally; set it explicitly to override either way.
- **Not tax advice.** Country defaults are examples last checked December 2026
  (Egypt 14%, Saudi Arabia 15%, UAE 5%). The rate is editable per workspace, and
  a real deployment should confirm the current rate before relying on it. This
  build does not claim tax compliance and does not submit anything to a tax
  authority.
- **The Hijri date is arithmetic, not a moon sighting.** It uses the tabular
  Kuwaiti algorithm, so it can be a day away from a printed calendar.
- Sample data is a clinic in Cairo with made-up patients and phone numbers.

## Run it

```bash
python3 -m venv .venv && . .venv/bin/activate
pip install -r requirements.txt
flask --app app seed-demo
flask --app app run
```

Open http://127.0.0.1:5000. `/demo` opens the seeded clinic without a login when
`DEMO_MODE` is on (the default). Set `DEMO_MODE=0` for a real instance and create
your own workspace at `/signup`.

## Tests

```bash
python3 -m pytest -q
```

38 tests: slot arithmetic and clashes, opening hours, booking states, payment
rules, tenant isolation, plan limits, reminders, the day's summary, country and
VAT settings, Hijri dates, signup and login, role refusals, both languages, the
CSV byte-order mark, and the demo's read-only promise.

## Layout

```
app/__init__.py      app factory, schema, routes
app/clinic.py        branches, services, patients, slots, bookings, money
app/demo.py          the seeded Cairo clinic
app/core/            shared core: auth and tenancy, settings, locale and
                     calendars, i18n, activity, CSV, backup, pagination
app/templates/       landing, pricing, auth, today, calendar, bookings,
                     patients, services, branches, reminders, billing, settings
app/static/style.css shared stylesheet plus the product styles
tests/               rules and page tests
```
