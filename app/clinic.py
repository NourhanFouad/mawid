"""The clinic's day: branches, services, patients, slots, bookings, money.

No Flask here. Everything takes a db handle and a tenant_id, and every query
filters on tenant_id, so a workspace can only ever touch its own rows.
"""

from datetime import date, datetime, time, timedelta

PLANS = {
    "free": {"branches": 1, "services": 3, "bookings": 50, "label": "Free", "price_cents": 0},
    "starter": {"branches": 3, "services": 20, "bookings": 500, "label": "Starter", "price_cents": 35000},
    "pro": {"branches": 1000, "services": 1000, "bookings": 100000, "label": "Pro", "price_cents": 95000},
}

STATUSES = ("booked", "confirmed", "arrived", "completed", "cancelled", "no_show")
LIVE_STATUSES = ("booked", "confirmed", "arrived", "completed")

METHODS = ("cash", "card", "transfer")


class ClinicError(ValueError):
    """Raised when the clinic cannot record what was asked."""


# ---------- plans ----------

def plan_of(db, tenant_id):
    row = db.execute("SELECT plan FROM tenants WHERE id = ?", (tenant_id,)).fetchone()
    return row["plan"] if row and row["plan"] in PLANS else "free"


def plan_limits(db, tenant_id):
    return PLANS[plan_of(db, tenant_id)]


def month_start(day=None):
    day = day or date.today()
    return day.replace(day=1)


def usage(db, tenant_id, day=None):
    day = day or date.today()
    limits = plan_limits(db, tenant_id)
    branches = db.execute(
        "SELECT COUNT(*) AS n FROM branches WHERE tenant_id = ?", (tenant_id,)
    ).fetchone()["n"]
    services = db.execute(
        "SELECT COUNT(*) AS n FROM services WHERE tenant_id = ?", (tenant_id,)
    ).fetchone()["n"]
    booked = db.execute(
        "SELECT COUNT(*) AS n FROM bookings WHERE tenant_id = ? AND created_at >= ?",
        (tenant_id, month_start(day).isoformat()),
    ).fetchone()["n"]
    return {
        "plan": plan_of(db, tenant_id),
        "branches": branches,
        "branches_limit": limits["branches"],
        "services": services,
        "services_limit": limits["services"],
        "bookings": booked,
        "bookings_limit": limits["bookings"],
    }


def _moment(value):
    """An ISO timestamp from a datetime, a date or nothing."""
    if value is None:
        value = datetime.now()
    if isinstance(value, datetime):
        return value.isoformat(timespec="minutes")
    return value.isoformat() + "T09:00"


def change_plan(db, tenant_id, plan, at=None):
    if plan not in PLANS:
        raise ClinicError("Pick one of the plans on the page.")
    db.execute("UPDATE tenants SET plan = ? WHERE id = ?", (plan, tenant_id))
    db.execute(
        "INSERT INTO plan_history (tenant_id, plan, at) VALUES (?, ?, ?)",
        (tenant_id, plan, _moment(at)),
    )
    db.commit()
    return plan


def subscription_history(db, tenant_id, limit=20):
    return db.execute(
        "SELECT * FROM plan_history WHERE tenant_id = ? ORDER BY at DESC, id DESC LIMIT ?",
        (tenant_id, limit),
    ).fetchall()


# ---------- branches and services ----------

def _clock(value, label):
    text = (value or "").strip()
    try:
        parsed = time.fromisoformat(text if len(text) == 5 else text[:5])
    except ValueError:
        raise ClinicError("The %s must be a time like 09:00." % label)
    return parsed.strftime("%H:%M")


def add_branch(db, tenant_id, name, address="", phone="", open_hour="10:00", close_hour="20:00", slot_minutes=30):
    name = (name or "").strip()
    if not name:
        raise ClinicError("A branch needs a name.")
    limits = plan_limits(db, tenant_id)
    count = db.execute("SELECT COUNT(*) AS n FROM branches WHERE tenant_id = ?", (tenant_id,)).fetchone()["n"]
    if count >= limits["branches"]:
        raise ClinicError("The %s plan allows %d branch(es). Move up to add another." % (limits["label"], limits["branches"]))
    open_hour, close_hour = _clock(open_hour, "opening time"), _clock(close_hour, "closing time")
    if open_hour >= close_hour:
        raise ClinicError("The branch has to close after it opens.")
    try:
        slot_minutes = int(slot_minutes)
    except (TypeError, ValueError):
        raise ClinicError("The slot length must be a number of minutes.")
    if slot_minutes < 5 or slot_minutes > 240:
        raise ClinicError("A slot has to be between 5 and 240 minutes.")
    cur = db.execute(
        "INSERT INTO branches (tenant_id, name, address, phone, open_hour, close_hour, slot_minutes, active)"
        " VALUES (?, ?, ?, ?, ?, ?, ?, 1)",
        (tenant_id, name, (address or "").strip(), (phone or "").strip(), open_hour, close_hour, slot_minutes),
    )
    db.commit()
    return cur.lastrowid


def branches(db, tenant_id, only_active=False):
    sql = "SELECT * FROM branches WHERE tenant_id = ?"
    if only_active:
        sql += " AND active = 1"
    return db.execute(sql + " ORDER BY name", (tenant_id,)).fetchall()


def branch(db, tenant_id, branch_id):
    return db.execute(
        "SELECT * FROM branches WHERE tenant_id = ? AND id = ?", (tenant_id, branch_id)
    ).fetchone()


def add_service(db, tenant_id, name, duration_minutes, price_cents, note=""):
    name = (name or "").strip()
    if not name:
        raise ClinicError("A service needs a name.")
    limits = plan_limits(db, tenant_id)
    count = db.execute("SELECT COUNT(*) AS n FROM services WHERE tenant_id = ?", (tenant_id,)).fetchone()["n"]
    if count >= limits["services"]:
        raise ClinicError("The %s plan allows %d service(s). Move up to add another." % (limits["label"], limits["services"]))
    try:
        duration_minutes = int(duration_minutes)
    except (TypeError, ValueError):
        raise ClinicError("The duration must be a number of minutes.")
    if duration_minutes < 5 or duration_minutes > 480:
        raise ClinicError("A service lasts between 5 and 480 minutes.")
    try:
        price_cents = int(round(float(price_cents) * 100))
    except (TypeError, ValueError):
        raise ClinicError("The price must be a number.")
    if price_cents < 0:
        raise ClinicError("The price cannot be negative.")
    cur = db.execute(
        "INSERT INTO services (tenant_id, name, duration_minutes, price_cents, note, active)"
        " VALUES (?, ?, ?, ?, ?, 1)",
        (tenant_id, name, duration_minutes, price_cents, (note or "").strip()),
    )
    db.commit()
    return cur.lastrowid


def services(db, tenant_id, only_active=False):
    sql = "SELECT * FROM services WHERE tenant_id = ?"
    if only_active:
        sql += " AND active = 1"
    return db.execute(sql + " ORDER BY name", (tenant_id,)).fetchall()


def service(db, tenant_id, service_id):
    return db.execute(
        "SELECT * FROM services WHERE tenant_id = ? AND id = ?", (tenant_id, service_id)
    ).fetchone()


# ---------- patients ----------

def add_patient(db, tenant_id, name, phone, email="", notes=""):
    name = (name or "").strip()
    phone = (phone or "").strip()
    if not name:
        raise ClinicError("A patient needs a name.")
    if not phone:
        raise ClinicError("A patient needs a phone number, so the clinic can reach them.")
    cur = db.execute(
        "INSERT INTO patients (tenant_id, name, phone, email, notes, created_at)"
        " VALUES (?, ?, ?, ?, ?, ?)",
        (tenant_id, name, phone, (email or "").strip(), (notes or "").strip(),
         datetime.now().isoformat(timespec="minutes")),
    )
    db.commit()
    return cur.lastrowid


def patients(db, tenant_id, search=""):
    sql = "SELECT * FROM patients WHERE tenant_id = ?"
    values = [tenant_id]
    if search:
        sql += " AND (name LIKE ? OR phone LIKE ?)"
        values += ["%" + search + "%", "%" + search + "%"]
    return db.execute(sql + " ORDER BY name", values).fetchall()


def patient(db, tenant_id, patient_id):
    return db.execute(
        "SELECT * FROM patients WHERE tenant_id = ? AND id = ?", (tenant_id, patient_id)
    ).fetchone()


# ---------- slots and bookings ----------

def _day_bounds(day):
    return datetime.combine(day, time(0, 0)), datetime.combine(day, time(23, 59))


def _stamp(moment):
    return moment.strftime("%Y-%m-%d %H:%M")


def _booked_intervals(db, tenant_id, branch_id, day):
    start, end = _day_bounds(day)
    rows = db.execute(
        "SELECT starts_at, duration_minutes FROM bookings"
        " WHERE tenant_id = ? AND branch_id = ? AND starts_at >= ? AND starts_at <= ?"
        " AND status IN ('booked', 'confirmed', 'arrived', 'completed')",
        (tenant_id, branch_id, _stamp(start), _stamp(end)),
    ).fetchall()
    intervals = []
    for row in rows:
        begin = datetime.strptime(row["starts_at"], "%Y-%m-%d %H:%M")
        intervals.append((begin, begin + timedelta(minutes=row["duration_minutes"])))
    return intervals


def slots_for(db, tenant_id, branch_id, day, duration_minutes=30):
    """Free start times for a service of this length on that day, branch hours only."""
    row = branch(db, tenant_id, branch_id)
    if row is None:
        raise ClinicError("That branch is not in this workspace.")
    opens = datetime.combine(day, time.fromisoformat(row["open_hour"]))
    closes = datetime.combine(day, time.fromisoformat(row["close_hour"]))
    taken = _booked_intervals(db, tenant_id, branch_id, day)
    step = timedelta(minutes=row["slot_minutes"])
    length = timedelta(minutes=int(duration_minutes or row["slot_minutes"]))
    free = []
    moment = opens
    while moment + length <= closes:
        end = moment + length
        if not any(moment < other_end and end > other_start for other_start, other_end in taken):
            free.append(moment.strftime("%H:%M"))
        moment += step
    return free


def create_booking(db, tenant_id, branch_id, service_id, patient_id, starts_at, note=""):
    """Book one patient into one slot, refusing clashes and anything outside hours."""
    row_branch = branch(db, tenant_id, branch_id)
    row_service = service(db, tenant_id, service_id)
    row_patient = patient(db, tenant_id, patient_id)
    if row_branch is None or row_service is None or row_patient is None:
        raise ClinicError("Pick a branch, a service and a patient from this workspace.")
    if isinstance(starts_at, str):
        try:
            starts_at = datetime.strptime(starts_at.replace("T", " "), "%Y-%m-%d %H:%M")
        except ValueError:
            raise ClinicError("Pick a date and a time for the booking.")
    limits = plan_limits(db, tenant_id)
    booked_this_month = db.execute(
        "SELECT COUNT(*) AS n FROM bookings WHERE tenant_id = ? AND created_at >= ?",
        (tenant_id, month_start().isoformat()),
    ).fetchone()["n"]
    if booked_this_month >= limits["bookings"]:
        raise ClinicError("The %s plan allows %d bookings a month. Move up to keep booking." % (limits["label"], limits["bookings"]))
    opens = datetime.combine(starts_at.date(), time.fromisoformat(row_branch["open_hour"]))
    closes = datetime.combine(starts_at.date(), time.fromisoformat(row_branch["close_hour"]))
    end = starts_at + timedelta(minutes=row_service["duration_minutes"])
    if starts_at < opens or end > closes:
        raise ClinicError("That time is outside the branch's opening hours.")
    for other_start, other_end in _booked_intervals(db, tenant_id, branch_id, starts_at.date()):
        if starts_at < other_end and end > other_start:
            raise ClinicError("That slot is already taken at this branch.")
    cur = db.execute(
        "INSERT INTO bookings (tenant_id, branch_id, service_id, patient_id, starts_at,"
        " duration_minutes, price_cents, status, note, created_at)"
        " VALUES (?, ?, ?, ?, ?, ?, ?, 'booked', ?, ?)",
        (tenant_id, branch_id, service_id, patient_id, _stamp(starts_at),
         row_service["duration_minutes"], row_service["price_cents"], (note or "").strip(),
         datetime.now().isoformat(timespec="minutes")),
    )
    booking_id = cur.lastrowid
    db.commit()
    schedule_reminders(db, tenant_id, booking_id)
    return booking_id


def booking(db, tenant_id, booking_id):
    return db.execute(
        "SELECT b.*, p.name AS patient_name, p.phone AS patient_phone, s.name AS service_name,"
        " br.name AS branch_name"
        " FROM bookings b"
        " JOIN patients p ON p.id = b.patient_id"
        " JOIN services s ON s.id = b.service_id"
        " JOIN branches br ON br.id = b.branch_id"
        " WHERE b.tenant_id = ? AND b.id = ?",
        (tenant_id, booking_id),
    ).fetchone()


def bookings(db, tenant_id, day=None, status=None, branch_id=None, q="", limit=None):
    sql = (
        "SELECT b.*, p.name AS patient_name, p.phone AS patient_phone, s.name AS service_name,"
        " br.name AS branch_name"
        " FROM bookings b"
        " JOIN patients p ON p.id = b.patient_id"
        " JOIN services s ON s.id = b.service_id"
        " JOIN branches br ON br.id = b.branch_id"
        " WHERE b.tenant_id = ?"
    )
    values = [tenant_id]
    if day is not None:
        sql += " AND b.starts_at >= ? AND b.starts_at <= ?"
        start, end = _day_bounds(day)
        values += [_stamp(start), _stamp(end)]
    if status:
        sql += " AND b.status = ?"
        values.append(status)
    if branch_id:
        sql += " AND b.branch_id = ?"
        values.append(branch_id)
    if q:
        sql += " AND (p.name LIKE ? OR p.phone LIKE ?)"
        values += ["%" + q + "%", "%" + q + "%"]
    sql += " ORDER BY b.starts_at DESC"
    if limit:
        sql += " LIMIT %d" % int(limit)
    return db.execute(sql, values).fetchall()


def set_status(db, tenant_id, booking_id, status):
    row = booking(db, tenant_id, booking_id)
    if row is None:
        raise ClinicError("That booking is not in this workspace.")
    if status not in STATUSES:
        raise ClinicError("Unknown booking state.")
    if row["status"] in ("completed", "cancelled") and status != row["status"]:
        raise ClinicError("A %s booking stays as it is." % row["status"].replace("_", " "))
    db.execute("UPDATE bookings SET status = ? WHERE tenant_id = ? AND id = ?", (status, tenant_id, booking_id))
    db.commit()
    return status


def record_payment(db, tenant_id, booking_id, amount_cents, method="cash", at=None):
    row = booking(db, tenant_id, booking_id)
    if row is None:
        raise ClinicError("That booking is not in this workspace.")
    try:
        amount_cents = int(round(float(amount_cents)))
    except (TypeError, ValueError):
        raise ClinicError("The amount must be a number.")
    if amount_cents <= 0:
        raise ClinicError("A payment has to be more than zero.")
    if method not in METHODS:
        raise ClinicError("Pick cash, card or transfer.")
    owed = row["price_cents"] - paid(db, tenant_id, booking_id)
    if amount_cents > owed:
        raise ClinicError("That is more than the %s still owed." % (owed / 100))
    moment = at or datetime.now()
    if isinstance(moment, datetime):
        moment = _stamp(moment)
    elif hasattr(moment, "isoformat"):
        moment = moment.isoformat() + " 09:00"
    db.execute(
        "INSERT INTO payments (tenant_id, booking_id, amount_cents, method, at)"
        " VALUES (?, ?, ?, ?, ?)",
        (tenant_id, booking_id, amount_cents, method, moment),
    )
    db.commit()
    return amount_cents


def payments_for(db, tenant_id, booking_id):
    return db.execute(
        "SELECT * FROM payments WHERE tenant_id = ? AND booking_id = ? ORDER BY at DESC, id DESC",
        (tenant_id, booking_id),
    ).fetchall()


def paid(db, tenant_id, booking_id):
    row = db.execute(
        "SELECT COALESCE(SUM(amount_cents), 0) AS total FROM payments"
        " WHERE tenant_id = ? AND booking_id = ?",
        (tenant_id, booking_id),
    ).fetchone()
    return int(row["total"] or 0)


def payments_between(db, tenant_id, start, end):
    return db.execute(
        "SELECT * FROM payments WHERE tenant_id = ? AND at >= ? AND at <= ? ORDER BY at DESC",
        (tenant_id, _stamp(start), _stamp(end)),
    ).fetchall()


# ---------- reminders (an outbox, nothing is sent) ----------

def schedule_reminders(db, tenant_id, booking_id):
    row = booking(db, tenant_id, booking_id)
    if row is None:
        raise ClinicError("That booking is not in this workspace.")
    start = datetime.strptime(row["starts_at"], "%Y-%m-%d %H:%M")
    created = []
    for hours, channel in ((24, "whatsapp"), (2, "sms")):
        due = start - timedelta(hours=hours)
        if due <= datetime.now():
            continue
        cur = db.execute(
            "INSERT INTO reminders (tenant_id, booking_id, channel, due_at, status, message)"
            " VALUES (?, ?, ?, ?, 'pending', ?)",
            (tenant_id, booking_id, channel, due.strftime("%Y-%m-%d %H:%M"),
             "reminder:%d:%d" % (booking_id, hours)),
        )
        created.append(cur.lastrowid)
    db.commit()
    return created


def reminders(db, tenant_id, status=None):
    sql = (
        "SELECT r.*, b.starts_at, p.name AS patient_name, p.phone AS patient_phone"
        " FROM reminders r"
        " JOIN bookings b ON b.id = r.booking_id"
        " JOIN patients p ON p.id = b.patient_id"
        " WHERE r.tenant_id = ?"
    )
    values = [tenant_id]
    if status:
        sql += " AND r.status = ?"
        values.append(status)
    return db.execute(sql + " ORDER BY r.due_at", values).fetchall()


def mark_reminder(db, tenant_id, reminder_id, status):
    if status not in ("pending", "queued", "skipped"):
        raise ClinicError("Unknown reminder state.")
    db.execute(
        "UPDATE reminders SET status = ? WHERE tenant_id = ? AND id = ?",
        (status, tenant_id, reminder_id),
    )
    db.commit()
    return status


# ---------- the numbers on the dashboard ----------

def summary(db, tenant_id, day=None):
    day = day or date.today()
    start, end = _day_bounds(day)
    rows = db.execute(
        "SELECT * FROM bookings WHERE tenant_id = ? AND starts_at >= ? AND starts_at <= ?",
        (tenant_id, _stamp(start), _stamp(end)),
    ).fetchall()
    by_status = {key: 0 for key in STATUSES}
    for row in rows:
        by_status[row["status"]] = by_status.get(row["status"], 0) + 1
    taken = db.execute(
        "SELECT COALESCE(SUM(amount_cents), 0) AS total FROM payments"
        " WHERE tenant_id = ? AND at >= ? AND at <= ?",
        (tenant_id, _stamp(start), _stamp(end)),
    ).fetchone()["total"]
    upcoming = db.execute(
        "SELECT COUNT(*) AS n FROM bookings WHERE tenant_id = ? AND starts_at > ?"
        " AND status IN ('booked', 'confirmed')",
        (tenant_id, datetime.now().strftime("%Y-%m-%d %H:%M")),
    ).fetchone()["n"]
    seen = len(rows)
    no_shows = by_status.get("no_show", 0)
    return {
        "day": day.isoformat(),
        "total": seen,
        "by_status": by_status,
        "completed": by_status.get("completed", 0),
        "no_shows": no_shows,
        "no_show_rate": round(100.0 * no_shows / seen, 1) if seen else 0.0,
        "taken_cents": int(taken or 0),
        "upcoming": upcoming,
    }


def daily_series(db, tenant_id, days=14, until=None):
    until = until or date.today()
    series = []
    for offset in range(days - 1, -1, -1):
        day = until - timedelta(days=offset)
        start, end = _day_bounds(day)
        booked = db.execute(
            "SELECT COUNT(*) AS n FROM bookings WHERE tenant_id = ? AND starts_at >= ? AND starts_at <= ?",
            (tenant_id, _stamp(start), _stamp(end)),
        ).fetchone()["n"]
        taken = db.execute(
            "SELECT COALESCE(SUM(amount_cents), 0) AS total FROM payments"
            " WHERE tenant_id = ? AND at >= ? AND at <= ?",
            (tenant_id, _stamp(start), _stamp(end)),
        ).fetchone()["total"]
        series.append({"day": day.isoformat(), "label": day.strftime("%d/%m"),
                       "bookings": booked, "taken_cents": int(taken or 0)})
    return series


def bookings_csv_rows(db, tenant_id):
    rows = bookings(db, tenant_id)
    return [
        (
            row["id"],
            row["starts_at"],
            row["patient_name"],
            row["patient_phone"],
            row["service_name"],
            row["branch_name"],
            row["status"],
            "%.2f" % (row["price_cents"] / 100),
            "%.2f" % (paid(db, tenant_id, row["id"]) / 100),
        )
        for row in rows
    ]


def patients_csv_rows(db, tenant_id):
    return [
        (row["id"], row["name"], row["phone"], row["email"], row["notes"])
        for row in patients(db, tenant_id)
    ]
