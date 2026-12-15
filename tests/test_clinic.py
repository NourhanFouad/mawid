"""The rules a clinic's day has to obey."""

from datetime import date, datetime, timedelta

import pytest

from app import clinic
from app.core import auth, locale, settings


def tomorrow():
    return date.today() + timedelta(days=1)


def test_a_booking_lands_on_the_day_at_the_hour(clinic_workspace, db):
    w = clinic_workspace
    booking_id = clinic.create_booking(db, w["tenant_id"], w["branch_id"], w["service_id"],
                                       w["patient_id"], "%s 10:00" % tomorrow())
    row = clinic.booking(db, w["tenant_id"], booking_id)
    assert row["starts_at"] == "%s 10:00" % tomorrow()
    assert row["status"] == "booked"
    assert row["price_cents"] == 40000


def test_a_taken_slot_is_refused(clinic_workspace, db):
    w = clinic_workspace
    clinic.create_booking(db, w["tenant_id"], w["branch_id"], w["service_id"], w["patient_id"],
                          "%s 10:00" % tomorrow())
    with pytest.raises(clinic.ClinicError):
        clinic.create_booking(db, w["tenant_id"], w["branch_id"], w["service_id"],
                              w["patient_id"], "%s 10:15" % tomorrow())


def test_a_slot_outside_opening_hours_is_refused(clinic_workspace, db):
    w = clinic_workspace
    with pytest.raises(clinic.ClinicError):
        clinic.create_booking(db, w["tenant_id"], w["branch_id"], w["service_id"],
                              w["patient_id"], "%s 09:00" % tomorrow())


def test_free_slots_follow_hours_and_service_length(clinic_workspace, db):
    w = clinic_workspace
    slots = clinic.slots_for(db, w["tenant_id"], w["branch_id"], tomorrow(), 30)
    assert slots[0] == "10:00"
    assert slots[-1] == "12:30"
    assert "13:00" not in slots
    clinic.create_booking(db, w["tenant_id"], w["branch_id"], w["service_id"], w["patient_id"],
                          "%s 10:00" % tomorrow())
    assert "10:00" not in clinic.slots_for(db, w["tenant_id"], w["branch_id"], tomorrow(), 30)


def test_a_long_service_needs_room_before_closing(clinic_workspace, db):
    w = clinic_workspace
    slots = clinic.slots_for(db, w["tenant_id"], w["branch_id"], tomorrow(), 90)
    assert slots == ["10:00", "10:30", "11:00", "11:30"]


def test_status_moves_and_completed_is_final(clinic_workspace, db):
    w = clinic_workspace
    booking_id = clinic.create_booking(db, w["tenant_id"], w["branch_id"], w["service_id"],
                                       w["patient_id"], "%s 10:00" % tomorrow())
    clinic.set_status(db, w["tenant_id"], booking_id, "confirmed")
    clinic.set_status(db, w["tenant_id"], booking_id, "arrived")
    clinic.set_status(db, w["tenant_id"], booking_id, "completed")
    with pytest.raises(clinic.ClinicError):
        clinic.set_status(db, w["tenant_id"], booking_id, "cancelled")


def test_payments_cannot_exceed_the_price(clinic_workspace, db):
    w = clinic_workspace
    booking_id = clinic.create_booking(db, w["tenant_id"], w["branch_id"], w["service_id"],
                                       w["patient_id"], "%s 10:00" % tomorrow())
    clinic.record_payment(db, w["tenant_id"], booking_id, 10000, "cash")
    assert clinic.paid(db, w["tenant_id"], booking_id) == 10000
    with pytest.raises(clinic.ClinicError):
        clinic.record_payment(db, w["tenant_id"], booking_id, 40000, "card")
    clinic.record_payment(db, w["tenant_id"], booking_id, 30000, "card")
    assert clinic.paid(db, w["tenant_id"], booking_id) == 40000


def test_a_booking_needs_its_own_workspace_rows(clinic_workspace, db):
    w = clinic_workspace
    other_tenant, _ = auth.sign_up(db, "Other Clinic", "other", "password-1234")
    other_patient = clinic.add_patient(db, other_tenant, "Someone", "0100 999 0000")
    with pytest.raises(clinic.ClinicError):
        clinic.create_booking(db, w["tenant_id"], w["branch_id"], w["service_id"], other_patient,
                              "%s 10:00" % tomorrow())


def test_one_workspace_cannot_read_another(clinic_workspace, db):
    w = clinic_workspace
    booking_id = clinic.create_booking(db, w["tenant_id"], w["branch_id"], w["service_id"],
                                       w["patient_id"], "%s 10:00" % tomorrow())
    other_tenant, _ = auth.sign_up(db, "Other Clinic", "other", "password-1234")
    assert clinic.booking(db, other_tenant, booking_id) is None
    assert clinic.bookings(db, other_tenant) == []
    assert clinic.patients(db, other_tenant) == []


def test_the_free_plan_stops_at_one_branch(db):
    tenant_id, _ = auth.sign_up(db, "Small Clinic", "owner", "password-1234")
    clinic.add_branch(db, tenant_id, "Only one")
    with pytest.raises(clinic.ClinicError):
        clinic.add_branch(db, tenant_id, "Second")


def test_the_free_plan_stops_at_three_services(db):
    tenant_id, _ = auth.sign_up(db, "Small Clinic", "owner", "password-1234")
    for index in range(3):
        clinic.add_service(db, tenant_id, "Service %d" % index, 30, 100)
    with pytest.raises(clinic.ClinicError):
        clinic.add_service(db, tenant_id, "One too many", 30, 100)


def test_a_bigger_plan_lifts_the_limit(db):
    tenant_id, _ = auth.sign_up(db, "Growing Clinic", "owner", "password-1234")
    clinic.change_plan(db, tenant_id, "starter")
    for index in range(3):
        clinic.add_branch(db, tenant_id, "Branch %d" % index)
    assert len(clinic.branches(db, tenant_id)) == 3
    assert clinic.plan_of(db, tenant_id) == "starter"


def test_reminders_are_queued_for_a_future_booking_only(clinic_workspace, db):
    w = clinic_workspace
    future = clinic.create_booking(db, w["tenant_id"], w["branch_id"], w["service_id"],
                                   w["patient_id"], "%s 10:00" % (date.today() + timedelta(days=3)))
    rows = [r for r in clinic.reminders(db, w["tenant_id"]) if r["booking_id"] == future]
    assert len(rows) == 2
    assert {row["channel"] for row in rows} == {"whatsapp", "sms"}
    assert all(row["status"] == "pending" for row in rows)


def test_reminders_can_be_moved_on(clinic_workspace, db):
    w = clinic_workspace
    booking_id = clinic.create_booking(db, w["tenant_id"], w["branch_id"], w["service_id"],
                                       w["patient_id"], "%s 10:00" % (date.today() + timedelta(days=3)))
    reminder = [r for r in clinic.reminders(db, w["tenant_id"]) if r["booking_id"] == booking_id][0]
    clinic.mark_reminder(db, w["tenant_id"], reminder["id"], "queued")
    assert [r["status"] for r in clinic.reminders(db, w["tenant_id"], "queued")] == ["queued"]


def test_todays_summary_counts_the_day(clinic_workspace, db):
    w = clinic_workspace
    first = clinic.create_booking(db, w["tenant_id"], w["branch_id"], w["service_id"],
                                  w["patient_id"], "%s 10:00" % date.today())
    clinic.set_status(db, w["tenant_id"], first, "completed")
    clinic.record_payment(db, w["tenant_id"], first, 40000, "cash")
    summary = clinic.summary(db, w["tenant_id"])
    assert summary["total"] == 1
    assert summary["completed"] == 1
    assert summary["taken_cents"] == 40000
    assert summary["no_show_rate"] == 0.0


def test_the_series_has_one_point_per_day(clinic_workspace, db):
    series = clinic.daily_series(db, clinic_workspace["tenant_id"], 14)
    assert len(series) == 14
    assert series[-1]["day"] == date.today().isoformat()


def test_country_gives_currency_and_vat_rate(db):
    assert locale.country_defaults("EG") == {"currency": "EGP", "tax_rate": "14"}
    assert locale.country_defaults("SA") == {"currency": "SAR", "tax_rate": "15"}
    assert locale.country_defaults("AE") == {"currency": "AED", "tax_rate": "5"}


def test_a_workspace_can_override_the_country_vat_rate(clinic_workspace, db):
    w = clinic_workspace
    values = settings.save(db, w["tenant_id"], {"business_name": "Nile Clinic", "country": "SA",
                                                "currency": "SAR", "tax_rate": "15"})
    assert values["currency"] == "SAR"
    assert values["tax_rate"] == "15"


def test_an_unknown_country_is_refused(clinic_workspace, db):
    with pytest.raises(settings.SettingsError):
        settings.save(db, clinic_workspace["tenant_id"], {"business_name": "Nile", "country": "ZZ"})


def test_hijri_and_gregorian_are_both_available():
    assert locale.hijri_parts("2026-12-15")[0] == 1448
    assert "هـ" in locale.hijri_label("2026-12-15", "ar")
    assert locale.date_label("2026-12-15", "gregorian", "en") == "2026-12-15"
    assert "1448" in locale.date_label("2026-12-15", "both", "en")


def test_money_uses_the_workspace_currency():
    assert locale.money(40000, "EGP") == "EGP 400.00"
    assert locale.money(40000, "SAR") == "SAR 400.00"
