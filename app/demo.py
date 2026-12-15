"""A clinic with a real-looking day, seeded relative to today.

Two branches, five services, a handful of patients and bookings spread from
three weeks ago to next week, with money taken on the ones that happened.
"""

from datetime import date, datetime, timedelta

from app import clinic
from app.core import activity, auth, locale, settings

DEMO_WORKSPACE = "عيادة النيل | Nile Clinic"
DEMO_USER = "demo"

BRANCHES = [
    ("فرع الدقي | Dokki", "١٤ شارع البطل، الدقي، القاهرة", "022 333 4455", "10:00", "20:00", 30),
    ("فرع مدينة نصر | Nasr City", "٨ شارع عباس العقاد، مدينة نصر", "022 444 5566", "11:00", "21:00", 20),
]

SERVICES = [
    ("كشف باطنة | Internal medicine consult", 30, 400, ""),
    ("كشف أطفال | Pediatric consult", 20, 350, ""),
    ("تنظيف أسنان | Dental cleaning", 45, 900, ""),
    ("تحليل دم شامل | Full blood panel", 15, 250, ""),
    ("متابعة | Follow-up visit", 15, 200, ""),
]

PATIENTS = [
    ("منى عبد الرحمن | Mona Abdelrahman", "0100 111 2233", "mona@example.com", ""),
    ("أحمد سيد | Ahmed Sayed", "0100 222 3344", "", ""),
    ("سلمى فتحي | Salma Fathy", "0100 333 4455", "salma@example.com", "حساسية من البنسلين"),
    ("يوسف كامل | Youssef Kamel", "0100 444 5566", "", ""),
    ("هدى مصطفى | Hoda Mostafa", "0100 555 6677", "", "ضغط مرتفع"),
    ("كريم الشريف | Karim El Sherif", "0100 666 7788", "", ""),
    ("نور حسن | Nour Hassan", "0100 777 8899", "nour@example.com", ""),
    ("مريم عادل | Mariam Adel", "0100 888 9900", "", ""),
]

# days from today, branch index, service index, patient index, hour:minute, status, paid fraction
BOOKINGS = [
    (-18, 0, 0, 0, "10:00", "completed", 1.0),
    (-18, 0, 2, 1, "11:00", "completed", 1.0),
    (-14, 0, 1, 2, "12:00", "completed", 1.0),
    (-11, 1, 0, 3, "11:20", "no_show", 0.0),
    (-9, 0, 3, 4, "10:30", "completed", 1.0),
    (-7, 0, 0, 5, "13:00", "completed", 0.5),
    (-4, 1, 2, 6, "12:00", "completed", 1.0),
    (-2, 0, 4, 1, "16:00", "completed", 1.0),
    (0, 0, 0, 0, "10:00", "completed", 1.0),
    (0, 0, 2, 2, "11:30", "arrived", 0.0),
    (0, 0, 1, 3, "12:30", "confirmed", 0.0),
    (0, 1, 0, 6, "13:00", "confirmed", 0.0),
    (0, 0, 4, 7, "17:00", "booked", 0.0),
    (1, 0, 0, 4, "10:30", "confirmed", 0.0),
    (1, 1, 2, 5, "11:40", "booked", 0.0),
    (2, 0, 3, 7, "09:00", "booked", 0.0),
    (2, 0, 1, 0, "15:00", "booked", 0.0),
    (3, 1, 4, 2, "18:20", "booked", 0.0),
]


def seed_tenant(db, tenant_id, as_of=None):
    """Fill a workspace with a clinic's branches, services, patients and day."""
    day = as_of or date.today()
    if tenant_id is None:
        tenant_id = auth.create_tenant(db, DEMO_WORKSPACE, plan="starter")
        auth.create_user(db, tenant_id, DEMO_USER, "demo-workspace-2026", auth.OWNER, "ar")
        settings.save(
            db,
            tenant_id,
            {
                "business_name": DEMO_WORKSPACE,
                "phone": "022 333 4455",
                "address": "١٤ شارع البطل، الدقي، القاهرة",
                "email": "hello@nileclinic.example",
                "country": "EG",
                "currency": "EGP",
                "tax_rate": "14",
                "vat_number": "512-345-678",
                "calendar": "both",
                "is_demo": "1",
            },
        )
        clinic.change_plan(db, tenant_id, "starter", at=day - timedelta(days=60))
    if db.execute("SELECT COUNT(*) AS n FROM patients WHERE tenant_id = ?", (tenant_id,)).fetchone()["n"]:
        return tenant_id

    branch_ids = [clinic.add_branch(db, tenant_id, *row) for row in BRANCHES]
    service_ids = [clinic.add_service(db, tenant_id, *row) for row in SERVICES]
    patient_ids = [clinic.add_patient(db, tenant_id, *row) for row in PATIENTS]

    activity.log(db, tenant_id, DEMO_USER, "workspace.create", "tenant:%d" % tenant_id,
                 "demo clinic seeded", at=day - timedelta(days=60))

    for offset, branch_index, service_index, patient_index, clock, status, paid_fraction in BOOKINGS:
        start = datetime.strptime("%s %s" % ((day + timedelta(days=offset)).isoformat(), clock),
                                  "%Y-%m-%d %H:%M")
        try:
            booking_id = clinic.create_booking(
                db, tenant_id, branch_ids[branch_index], service_ids[service_index],
                patient_ids[patient_index], start, "",
            )
        except clinic.ClinicError:
            continue
        if status != "booked":
            clinic.set_status(db, tenant_id, booking_id, status)
        if paid_fraction:
            row = clinic.booking(db, tenant_id, booking_id)
            clinic.record_payment(
                db, tenant_id, booking_id, int(row["price_cents"] * paid_fraction),
                "cash" if branch_index == 0 else "card",
                at=start + timedelta(minutes=row["duration_minutes"]),
            )
        activity.log(db, tenant_id, DEMO_USER, "booking.create", "booking:%d" % booking_id,
                     "seeded", at=start)
    return tenant_id
