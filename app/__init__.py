"""Mawid | موعد - clinic booking for small practices, multi-tenant."""

import os
from datetime import date, datetime, timedelta
from pathlib import Path

from flask import (
    Flask,
    abort,
    flash,
    redirect,
    render_template,
    request,
    send_file,
    session,
    url_for,
)

from app import clinic
from app.core import activity, auth, backup, csv_export, i18n, locale, pagination, schema, settings

SCHEMA = """
CREATE TABLE IF NOT EXISTS branches (
    id INTEGER PRIMARY KEY,
    tenant_id INTEGER NOT NULL REFERENCES tenants(id),
    name TEXT NOT NULL,
    address TEXT,
    phone TEXT,
    open_hour TEXT NOT NULL DEFAULT '10:00',
    close_hour TEXT NOT NULL DEFAULT '20:00',
    slot_minutes INTEGER NOT NULL DEFAULT 30,
    active INTEGER NOT NULL DEFAULT 1
);
CREATE TABLE IF NOT EXISTS services (
    id INTEGER PRIMARY KEY,
    tenant_id INTEGER NOT NULL REFERENCES tenants(id),
    name TEXT NOT NULL,
    duration_minutes INTEGER NOT NULL DEFAULT 30,
    price_cents INTEGER NOT NULL DEFAULT 0,
    note TEXT,
    active INTEGER NOT NULL DEFAULT 1
);
CREATE TABLE IF NOT EXISTS patients (
    id INTEGER PRIMARY KEY,
    tenant_id INTEGER NOT NULL REFERENCES tenants(id),
    name TEXT NOT NULL,
    phone TEXT NOT NULL,
    email TEXT,
    notes TEXT,
    created_at TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS bookings (
    id INTEGER PRIMARY KEY,
    tenant_id INTEGER NOT NULL REFERENCES tenants(id),
    branch_id INTEGER NOT NULL REFERENCES branches(id),
    service_id INTEGER NOT NULL REFERENCES services(id),
    patient_id INTEGER NOT NULL REFERENCES patients(id),
    starts_at TEXT NOT NULL,
    duration_minutes INTEGER NOT NULL,
    price_cents INTEGER NOT NULL DEFAULT 0,
    status TEXT NOT NULL DEFAULT 'booked',
    note TEXT,
    created_at TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS payments (
    id INTEGER PRIMARY KEY,
    tenant_id INTEGER NOT NULL REFERENCES tenants(id),
    booking_id INTEGER NOT NULL REFERENCES bookings(id),
    amount_cents INTEGER NOT NULL,
    method TEXT NOT NULL,
    at TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS reminders (
    id INTEGER PRIMARY KEY,
    tenant_id INTEGER NOT NULL REFERENCES tenants(id),
    booking_id INTEGER NOT NULL REFERENCES bookings(id),
    channel TEXT NOT NULL,
    due_at TEXT NOT NULL,
    status TEXT NOT NULL DEFAULT 'pending',
    message TEXT
);
CREATE TABLE IF NOT EXISTS plan_history (
    id INTEGER PRIMARY KEY,
    tenant_id INTEGER NOT NULL REFERENCES tenants(id),
    plan TEXT NOT NULL,
    at TEXT NOT NULL
);
"""


def today():
    return date.today()


def create_app(test_config=None):
    app = Flask(__name__, instance_relative_config=True)
    app.config.from_mapping(
        SECRET_KEY=os.environ.get("SECRET_KEY", "demo-only-not-a-secret"),
        DATABASE=os.environ.get("DATABASE", str(Path(app.instance_path) / "mawid.sqlite")),
        DEMO_MODE=os.environ.get("DEMO_MODE", "1") == "1",
        # The public demo deployment takes no accounts and no real data. It is
        # on by default on the hosting platform (which sets RENDER=true) and
        # off when you run the source yourself, where signup works normally.
        PUBLIC_DEMO=os.environ.get(
            "PUBLIC_DEMO", "1" if os.environ.get("RENDER") else "0"
        ) == "1",
    )
    if test_config:
        app.config.update(test_config)
    Path(app.instance_path).mkdir(parents=True, exist_ok=True)

    from app import db as db_module

    app.teardown_appcontext(db_module.close_db)

    with app.app_context():
        db = db_module.get_db()
        schema.ensure_core_schema(db)
        db.executescript(SCHEMA)
        db.commit()

    def demo_workspace(db, tenant_id):
        """True for the seeded demonstration workspace, which is read-only."""
        if tenant_id is None:
            return False
        row = db.execute(
            "SELECT value FROM settings WHERE tenant_id = ? AND key = 'is_demo'", (tenant_id,)
        ).fetchone()
        return bool(row and row["value"] == "1")

    @app.before_request
    def keep_the_demo_read_only():
        """The public demo shows sample data and takes no one's real details.

        Anyone can open it, so it refuses every write and never keeps what a
        visitor types. That is what makes it safe to leave open on the internet.
        """
        if request.method in ("POST", "PUT", "PATCH", "DELETE"):
            from app import db as db_module

            if auth.current_user() is None:
                return None
            if demo_workspace(db_module.get_db(), auth.tenant_id()):
                flash("state.demo_read_only", "error")
                return redirect(request.referrer or url_for("dashboard"))
        return None

    @app.context_processor
    def inject_globals():
        user = auth.current_user()
        lang = session.get("lang") or (user["lang"] if user else i18n.DEFAULT_LANG)
        if lang not in i18n.LANGS:
            lang = i18n.DEFAULT_LANG
        business = {}
        if user:
            business = settings.get_all(db_module.get_db(), user["tenant_id"])
        currency = business.get("currency", "EGP")
        calendar = business.get("calendar", "gregorian")
        return {
            "t": lambda key, **values: i18n.translate(key, lang, **values),
            "action_label": lambda code: i18n.action_label(code, lang),
            "lang": lang,
            "dir": i18n.direction(lang),
            "user": user,
            "business": business,
            "money": lambda cents: locale.money(cents, currency),
            "date_label": lambda day: locale.date_label(day, calendar, lang),
            "country_label": locale.country_name(business.get("country", "EG"), lang),
            "today": today(),
            "statuses": clinic.STATUSES,
            "is_demo": demo_workspace(db_module.get_db(), user["tenant_id"]) if user else False,
            "public_demo": app.config["PUBLIC_DEMO"],
        }

    # ---------- public ----------

    @app.get("/health")
    def health():
        return {"ok": True}

    @app.get("/")
    def landing():
        if "lang" not in session:
            session["lang"] = "ar"
        return render_template("landing.html", plans=clinic.PLANS)

    @app.get("/pricing")
    def pricing():
        return render_template("pricing.html", plans=clinic.PLANS)

    @app.get("/lang/<code>")
    def set_lang(code):
        if code in i18n.LANGS:
            session["lang"] = code
        return redirect(request.referrer or url_for("landing"))

    @app.get("/demo")
    def demo():
        if not app.config["DEMO_MODE"]:
            return redirect(url_for("login"))
        db = db_module.get_db()
        from app.demo import DEMO_USER, seed_tenant

        user = auth.find_user(db, DEMO_USER)
        if user is None:
            seed_tenant(db, None, today())
            user = auth.find_user(db, DEMO_USER)
        auth.sign_in(user)
        session["lang"] = "ar"
        return redirect(url_for("dashboard"))

    @app.route("/signup", methods=("GET", "POST"))
    def signup():
        if app.config["PUBLIC_DEMO"]:
            flash("state.demo_no_signup", "ok")
            return redirect(url_for("demo"))
        if request.method == "POST":
            db = db_module.get_db()
            try:
                tenant_id, user_id = auth.sign_up(
                    db,
                    request.form.get("workspace", ""),
                    request.form.get("username", ""),
                    request.form.get("password", ""),
                    request.form.get("lang", "ar"),
                )
            except auth.AuthError as error:
                flash(str(error), "error")
                return render_template("signup.html"), 400
            country = request.form.get("country", "EG")
            defaults = locale.country_defaults(country if country in locale.COUNTRIES else "EG")
            settings.save(
                db,
                tenant_id,
                {
                    "business_name": request.form.get("workspace", "").strip(),
                    "country": country if country in locale.COUNTRIES else "EG",
                    "currency": defaults["currency"],
                    "tax_rate": defaults["tax_rate"],
                },
            )
            activity.log(db, tenant_id, request.form.get("username", ""), "workspace.create",
                         "tenant:%d" % tenant_id)
            auth.sign_in(auth.find_user(db, request.form.get("username", "")))
            return redirect(url_for("dashboard"))
        return render_template("signup.html", countries=locale.COUNTRIES)

    @app.route("/login", methods=("GET", "POST"))
    def login():
        if app.config["PUBLIC_DEMO"]:
            flash("state.demo_no_signup", "ok")
            return redirect(url_for("demo"))
        db = db_module.get_db()
        if request.method == "POST":
            user = auth.check_login(db, request.form.get("username", ""), request.form.get("password", ""))
            if user is None:
                flash("error.login", "error")
                return render_template("login.html"), 401
            activity.log(db, user["tenant_id"], user["username"], "login")
            auth.sign_in(user)
            return redirect(url_for("dashboard"))
        return render_template("login.html")

    @app.get("/logout")
    def logout():
        auth.sign_out()
        return redirect(url_for("landing"))

    # ---------- the workspace ----------

    @app.get("/app")
    @auth.needs("read")
    def dashboard():
        db = db_module.get_db()
        tenant_id = auth.tenant_id()
        day = today()
        return render_template(
            "dashboard.html",
            summary=clinic.summary(db, tenant_id, day),
            series=clinic.daily_series(db, tenant_id, 14),
            todays=clinic.bookings(db, tenant_id, day=day),
            usage=clinic.usage(db, tenant_id),
            next_up=clinic.bookings(db, tenant_id, limit=6),
        )

    @app.get("/app/calendar")
    @auth.needs("read")
    def calendar_view():
        db = db_module.get_db()
        tenant_id = auth.tenant_id()
        try:
            day = datetime.strptime(request.args.get("day", today().isoformat()), "%Y-%m-%d").date()
        except ValueError:
            day = today()
        branch_rows = clinic.branches(db, tenant_id)
        branch_id = request.args.get("branch", type=int) or (branch_rows[0]["id"] if branch_rows else None)
        rows = clinic.bookings(db, tenant_id, day=day, branch_id=branch_id) if branch_id else []
        return render_template(
            "calendar.html",
            day=day,
            branches=branch_rows,
            branch_id=branch_id,
            bookings=sorted(rows, key=lambda row: row["starts_at"]),
            prev_day=day - timedelta(days=1),
            next_day=day + timedelta(days=1),
        )

    @app.get("/app/bookings")
    @auth.needs("read")
    def bookings():
        db = db_module.get_db()
        tenant_id = auth.tenant_id()
        status_filter = request.args.get("status", "")
        search = request.args.get("q", "").strip()
        rows = clinic.bookings(db, tenant_id, status=status_filter or None, q=search)
        page = pagination.paginate(rows, request.args.get("page", 1))
        return render_template("bookings.html", page=page, status_filter=status_filter,
                               search=search, bookings=page["rows"])

    @app.route("/app/bookings/new", methods=("GET", "POST"))
    @auth.needs("write")
    def new_booking():
        if app.config["PUBLIC_DEMO"]:
            flash("state.demo_view_only", "ok")
            return redirect(url_for("bookings"))
        db = db_module.get_db()
        tenant_id = auth.tenant_id()
        branch_rows = clinic.branches(db, tenant_id, only_active=True)
        service_rows = clinic.services(db, tenant_id, only_active=True)
        patient_rows = clinic.patients(db, tenant_id)
        if request.method == "POST":
            try:
                booking_id = clinic.create_booking(
                    db,
                    tenant_id,
                    request.form.get("branch_id", type=int),
                    request.form.get("service_id", type=int),
                    request.form.get("patient_id", type=int),
                    "%s %s" % (request.form.get("day", ""), request.form.get("slot", "")),
                    request.form.get("note", ""),
                )
            except clinic.ClinicError as error:
                flash(str(error), "error")
                return render_template("new_booking.html", branches=branch_rows,
                                       services=service_rows, patients=patient_rows,
                                       form=request.form), 400
            activity.log(db, tenant_id, auth.current_user()["username"], "booking.create",
                         "booking:%d" % booking_id)
            return redirect(url_for("booking_detail", booking_id=booking_id))
        return render_template("new_booking.html", branches=branch_rows, services=service_rows,
                               patients=patient_rows, form={})

    @app.get("/app/bookings/<int:booking_id>")
    @auth.needs("read")
    def booking_detail(booking_id):
        db = db_module.get_db()
        tenant_id = auth.tenant_id()
        row = clinic.booking(db, tenant_id, booking_id)
        if row is None:
            abort(404)
        return render_template(
            "booking.html",
            booking=row,
            payments=clinic.payments_for(db, tenant_id, booking_id),
            paid=clinic.paid(db, tenant_id, booking_id),
            reminders=[r for r in clinic.reminders(db, tenant_id) if r["booking_id"] == booking_id],
            methods=clinic.METHODS,
        )

    @app.post("/app/bookings/<int:booking_id>/status")
    @auth.needs("write")
    def booking_status(booking_id):
        db = db_module.get_db()
        tenant_id = auth.tenant_id()
        try:
            clinic.set_status(db, tenant_id, booking_id, request.form.get("status", ""))
        except clinic.ClinicError as error:
            flash(str(error), "error")
        else:
            activity.log(db, tenant_id, auth.current_user()["username"], "booking.status",
                         "booking:%d" % booking_id, request.form.get("status", ""))
        return redirect(url_for("booking_detail", booking_id=booking_id))

    @app.post("/app/bookings/<int:booking_id>/payments")
    @auth.needs("write")
    def add_payment(booking_id):
        db = db_module.get_db()
        tenant_id = auth.tenant_id()
        amount = request.form.get("amount", "").replace(",", "")
        try:
            clinic.record_payment(db, tenant_id, booking_id,
                                  int(round(float(amount) * 100)),
                                  request.form.get("method", "cash"),
                                  request.form.get("at") or None)
        except (clinic.ClinicError, ValueError) as error:
            flash(str(error) or "error.amount", "error")
        else:
            activity.log(db, tenant_id, auth.current_user()["username"], "payment.create",
                         "booking:%d" % booking_id)
        return redirect(url_for("booking_detail", booking_id=booking_id))

    @app.get("/app/patients")
    @auth.needs("read")
    def patients():
        db = db_module.get_db()
        tenant_id = auth.tenant_id()
        search = request.args.get("q", "").strip()
        rows = clinic.patients(db, tenant_id, search)
        page = pagination.paginate(rows, request.args.get("page", 1))
        return render_template("patients.html", page=page, search=search, patients=page["rows"])

    @app.route("/app/patients/new", methods=("GET", "POST"))
    @auth.needs("write")
    def new_patient():
        if app.config["PUBLIC_DEMO"]:
            flash("state.demo_view_only", "ok")
            return redirect(url_for("patients"))
        if request.method == "POST":
            db = db_module.get_db()
            tenant_id = auth.tenant_id()
            try:
                patient_id = clinic.add_patient(
                    db, tenant_id,
                    request.form.get("name", ""),
                    request.form.get("phone", ""),
                    request.form.get("email", ""),
                    request.form.get("notes", ""),
                )
            except clinic.ClinicError as error:
                flash(str(error), "error")
                return render_template("new_patient.html", form=request.form), 400
            activity.log(db, tenant_id, auth.current_user()["username"], "patient.create",
                         "patient:%d" % patient_id)
            return redirect(url_for("patient_detail", patient_id=patient_id))
        return render_template("new_patient.html", form={})

    @app.get("/app/patients/<int:patient_id>")
    @auth.needs("read")
    def patient_detail(patient_id):
        db = db_module.get_db()
        tenant_id = auth.tenant_id()
        row = clinic.patient(db, tenant_id, patient_id)
        if row is None:
            abort(404)
        history = [b for b in clinic.bookings(db, tenant_id) if b["patient_id"] == patient_id]
        return render_template("patient.html", patient=row, history=history)

    @app.get("/app/services")
    @auth.needs("read")
    def services():
        db = db_module.get_db()
        tenant_id = auth.tenant_id()
        return render_template("services.html", services=clinic.services(db, tenant_id),
                               usage=clinic.usage(db, tenant_id))

    @app.route("/app/services/new", methods=("GET", "POST"))
    @auth.needs("settings")
    def new_service():
        if request.method == "POST":
            db = db_module.get_db()
            tenant_id = auth.tenant_id()
            try:
                clinic.add_service(db, tenant_id, request.form.get("name", ""),
                                   request.form.get("duration_minutes", 30),
                                   request.form.get("price", 0),
                                   request.form.get("note", ""))
            except clinic.ClinicError as error:
                flash(str(error), "error")
                return render_template("new_service.html", form=request.form), 400
            activity.log(db, tenant_id, auth.current_user()["username"], "service.create")
            return redirect(url_for("services"))
        return render_template("new_service.html", form={})

    @app.get("/app/branches")
    @auth.needs("read")
    def branches():
        db = db_module.get_db()
        tenant_id = auth.tenant_id()
        return render_template("branches.html", branches=clinic.branches(db, tenant_id),
                               usage=clinic.usage(db, tenant_id))

    @app.route("/app/branches/new", methods=("GET", "POST"))
    @auth.needs("settings")
    def new_branch():
        if request.method == "POST":
            db = db_module.get_db()
            tenant_id = auth.tenant_id()
            try:
                clinic.add_branch(db, tenant_id, request.form.get("name", ""),
                                  request.form.get("address", ""), request.form.get("phone", ""),
                                  request.form.get("open_hour", "10:00"),
                                  request.form.get("close_hour", "20:00"),
                                  request.form.get("slot_minutes", 30))
            except clinic.ClinicError as error:
                flash(str(error), "error")
                return render_template("new_branch.html", form=request.form), 400
            activity.log(db, tenant_id, auth.current_user()["username"], "branch.create")
            return redirect(url_for("branches"))
        return render_template("new_branch.html", form={})

    @app.get("/app/reminders")
    @auth.needs("read")
    def reminders():
        db = db_module.get_db()
        tenant_id = auth.tenant_id()
        return render_template("reminders.html", reminders=clinic.reminders(db, tenant_id))

    @app.post("/app/reminders/<int:reminder_id>/<status>")
    @auth.needs("write")
    def reminder_action(reminder_id, status):
        db = db_module.get_db()
        try:
            clinic.mark_reminder(db, auth.tenant_id(), reminder_id, status)
        except clinic.ClinicError as error:
            flash(str(error), "error")
        return redirect(url_for("reminders"))

    @app.get("/app/billing")
    @auth.needs("billing")
    def billing():
        db = db_module.get_db()
        tenant_id = auth.tenant_id()
        return render_template("billing.html", plans=clinic.PLANS, usage=clinic.usage(db, tenant_id),
                               current=clinic.plan_of(db, tenant_id),
                               history=clinic.subscription_history(db, tenant_id))

    @app.post("/app/billing")
    @auth.needs("billing")
    def change_plan():
        db = db_module.get_db()
        tenant_id = auth.tenant_id()
        try:
            clinic.change_plan(db, tenant_id, request.form.get("plan", ""))
        except clinic.ClinicError as error:
            flash(str(error), "error")
        else:
            activity.log(db, tenant_id, auth.current_user()["username"], "plan.change", "",
                         request.form.get("plan", ""))
        return redirect(url_for("billing"))

    @app.route("/app/settings", methods=("GET", "POST"))
    @auth.needs("settings")
    def business_settings():
        db = db_module.get_db()
        tenant_id = auth.tenant_id()
        if request.method == "POST":
            values = {
                key: request.form.get(key, "")
                for key in ("business_name", "phone", "address", "email", "country",
                            "currency", "tax_rate", "vat_number", "calendar")
            }
            try:
                settings.save(db, tenant_id, values)
            except settings.SettingsError as error:
                flash(str(error), "error")
                return render_template("settings.html", values=request.form,
                                       countries=locale.COUNTRIES,
                                       currencies=locale.CURRENCIES,
                                       calendars=locale.CALENDARS), 400
            activity.log(db, tenant_id, auth.current_user()["username"], "settings.save")
            flash("state.saved", "ok")
            return redirect(url_for("business_settings"))
        return render_template("settings.html", values=settings.get_all(db, tenant_id),
                               countries=locale.COUNTRIES, currencies=locale.CURRENCIES,
                               calendars=locale.CALENDARS)

    @app.get("/app/activity")
    @auth.needs("activity")
    def activity_log():
        db = db_module.get_db()
        rows = activity.recent(db, auth.tenant_id(), 200)
        return render_template("activity.html", rows=rows)

    @app.get("/app/export/bookings.csv")
    @auth.needs("export")
    def export_bookings():
        db = db_module.get_db()
        payload = csv_export.to_csv(
            ["id", "starts_at", "patient", "phone", "service", "branch", "status", "price", "paid"],
            clinic.bookings_csv_rows(db, auth.tenant_id()),
        )
        return send_file(
            __import__("io").BytesIO(payload),
            mimetype="text/csv",
            as_attachment=True,
            download_name=csv_export.filename("mawid-bookings"),
        )

    @app.get("/app/export/patients.csv")
    @auth.needs("export")
    def export_patients():
        db = db_module.get_db()
        payload = csv_export.to_csv(
            ["id", "name", "phone", "email", "notes"],
            clinic.patients_csv_rows(db, auth.tenant_id()),
        )
        return send_file(
            __import__("io").BytesIO(payload),
            mimetype="text/csv",
            as_attachment=True,
            download_name=csv_export.filename("mawid-patients"),
        )

    @app.get("/app/backup")
    @auth.needs("settings")
    def download_backup():
        if demo_workspace(db_module.get_db(), auth.tenant_id()):
            abort(403)
        payload = backup.backup_bytes(app.config["DATABASE"])
        activity.log(db_module.get_db(), auth.tenant_id(), auth.current_user()["username"],
                     "backup.download")
        return send_file(
            __import__("io").BytesIO(payload),
            mimetype="application/x-sqlite3",
            as_attachment=True,
            download_name=backup.backup_filename(),
        )

    @app.cli.command("seed-demo")
    def seed_demo_command():
        db = db_module.get_db()
        from app.demo import seed_tenant

        seed_tenant(db, None, today())
        print("seeded the demo clinic")

    return app
