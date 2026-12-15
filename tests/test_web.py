"""The pages, the languages and the demo's read-only promise."""

import pytest

from app import clinic
from app.core import auth, settings


@pytest.fixture
def client(app):
    with app.test_client() as test_client:
        with test_client.session_transaction() as session:
            session["lang"] = "en"
        yield test_client


def sign_in(client, app, username="owner", password="password-1234", workspace="Nile Clinic"):
    from app import db as db_module

    with app.app_context():
        db = db_module.get_db()
        if auth.find_user(db, username) is None:
            auth.sign_up(db, workspace, username, password)
    client.post("/login", data={"username": username, "password": password},
                follow_redirects=True)
    client.get("/lang/en")
    return client


def test_the_landing_page_sells_the_product(client):
    html = client.get("/").get_data(as_text=True)
    assert "Mawid" in html
    assert "demo" in html.lower()


def test_the_landing_page_opens_in_arabic_right_to_left(app):
    with app.test_client() as fresh:
        html = fresh.get("/").get_data(as_text=True)
    assert 'dir="rtl"' in html
    assert "موعد" in html


def test_pricing_lists_the_three_plans(client):
    html = client.get("/pricing").get_data(as_text=True)
    assert "Free" in html and "Starter" in html and "Pro" in html
    assert "mock" in html.lower()


def test_signup_takes_the_countrys_currency_and_vat(client, app):
    from app import db as db_module

    response = client.post("/signup", data={"workspace": "Riyadh Smile", "username": "riyadh",
                                            "password": "password-1234", "country": "SA",
                                            "lang": "en"}, follow_redirects=True)
    assert response.status_code == 200
    with app.app_context():
        db = db_module.get_db()
        user = auth.find_user(db, "riyadh")
        values = settings.get_all(db, user["tenant_id"])
    assert values["currency"] == "SAR"
    assert values["tax_rate"] == "15"


def test_a_wrong_password_is_refused(client, app):
    sign_in(client, app)
    client.get("/logout")
    response = client.post("/login", data={"username": "owner", "password": "wrong-password"})
    assert response.status_code == 401


def test_the_workspace_needs_a_login(client):
    response = client.get("/app")
    assert response.status_code == 302
    assert "/login" in response.headers["Location"]


def test_the_dashboard_shows_todays_bookings(client, app):
    sign_in(client, app)
    html = client.get("/app").get_data(as_text=True)
    assert "Today" in html
    assert "Plan usage" in html


def test_a_booking_can_be_made_from_the_pages(client, app):
    from app import db as db_module
    from datetime import date, timedelta

    sign_in(client, app)
    with app.app_context():
        db = db_module.get_db()
        user = auth.find_user(db, "owner")
        tenant_id = user["tenant_id"]
        branch_id = clinic.add_branch(db, tenant_id, "Dokki")
        service_id = clinic.add_service(db, tenant_id, "Consult", 30, 400)
        patient_id = clinic.add_patient(db, tenant_id, "Mona", "0100 111 2233")
    day = (date.today() + timedelta(days=2)).isoformat()
    response = client.post("/app/bookings/new", data={
        "branch_id": branch_id, "service_id": service_id, "patient_id": patient_id,
        "day": day, "slot": "10:00", "note": "first visit",
    }, follow_redirects=True)
    assert response.status_code == 200
    html = response.get_data(as_text=True)
    assert "Booked" in html
    assert "400.00" in html


def test_staff_cannot_open_settings(client, app):
    from app import db as db_module

    sign_in(client, app)
    with app.app_context():
        db = db_module.get_db()
        owner = auth.find_user(db, "owner")
        auth.create_user(db, owner["tenant_id"], "frontdesk", "password-1234", auth.STAFF)
    client.get("/logout")
    client.post("/login", data={"username": "frontdesk", "password": "password-1234"},
                follow_redirects=True)
    response = client.get("/app/settings", follow_redirects=False)
    assert response.status_code == 302


def test_the_arabic_screens_are_translated(client, app):
    sign_in(client, app)
    client.get("/lang/ar")
    html = client.get("/app").get_data(as_text=True)
    assert 'dir="rtl"' in html
    assert "حجوزات اليوم" in html
    assert "اليوم" in html


def test_the_calendar_shows_a_day(client, app):
    sign_in(client, app)
    html = client.get("/app/calendar").get_data(as_text=True)
    assert "Calendar" in html


def test_the_csv_export_starts_with_a_byte_order_mark(client, app):
    sign_in(client, app)
    response = client.get("/app/export/bookings.csv")
    assert response.status_code == 200
    assert response.data.startswith("\ufeff".encode("utf-8"))


def test_settings_can_switch_the_calendar_to_hijri(client, app):
    sign_in(client, app)
    response = client.post("/app/settings", data={
        "business_name": "Nile Clinic", "phone": "", "address": "", "email": "",
        "country": "EG", "currency": "EGP", "tax_rate": "14", "vat_number": "",
        "calendar": "hijri",
    }, follow_redirects=True)
    assert response.status_code == 200
    assert "AH" in client.get("/app").get_data(as_text=True)
    client.get("/lang/ar")
    assert "هـ" in client.get("/app").get_data(as_text=True)


def test_the_activity_log_names_what_happened(client, app):
    sign_in(client, app)
    html = client.get("/app/activity").get_data(as_text=True)
    assert "Signed in" in html


def test_the_demo_is_read_only(app):
    """A shared public demo must not keep anything a visitor types."""
    with app.test_client() as demo_client:
        demo_client.get("/demo")
        demo_client.get("/lang/en")
        page = demo_client.get("/app").get_data(as_text=True)
        assert "Demo clinic" in page
        response = demo_client.post("/app/patients/new", data={
            "name": "Real Person", "phone": "0100 000 0000",
        }, follow_redirects=True)
        html = response.get_data(as_text=True)
        assert "read-only" in html
        assert "Real Person" not in demo_client.get("/app/patients").get_data(as_text=True)


def test_the_demo_opens_again_and_again(app):
    """Visitors land on /demo repeatedly; the second visit must not crash."""
    with app.test_client() as demo_client:
        assert demo_client.get("/demo").status_code == 302
        assert demo_client.get("/demo").status_code == 302
        assert demo_client.get("/app").status_code == 200


def test_the_public_demo_closes_the_entry_forms(public_demo_app):
    """No blank patient or booking form for a visitor to type real details into."""
    with public_demo_app.test_client() as demo_client:
        demo_client.get("/demo")
        assert demo_client.get("/app/patients/new").status_code == 302
        assert demo_client.get("/app/bookings/new").status_code == 302
        assert demo_client.get("/app/patients/new").headers["Location"].endswith("/app/patients")
        for path in ("/app/patients", "/app/bookings", "/app/calendar"):
            html = demo_client.get(path).get_data(as_text=True)
            assert "/app/patients/new" not in html
            assert "/app/bookings/new" not in html


def test_the_source_app_still_opens_the_entry_forms(app):
    with app.test_client() as source_client:
        source_client.get("/demo")
        source_client.get("/lang/en")
        assert source_client.get("/app/patients/new").status_code == 200
        assert source_client.get("/app/bookings/new").status_code == 200


def test_the_demo_has_no_backup_download(app):
    with app.test_client() as demo_client:
        demo_client.get("/demo")
        assert demo_client.get("/app/backup").status_code == 403


def test_the_public_demo_takes_no_new_accounts(public_demo_app):
    with public_demo_app.test_client() as demo_client:
        assert demo_client.get("/signup").status_code == 302
        assert "/demo" in demo_client.get("/signup").headers["Location"]
        assert demo_client.get("/login").status_code == 302
        response = demo_client.post("/signup", data={"workspace": "Real Clinic",
                                                     "username": "someone",
                                                     "password": "password-1234"})
        assert response.status_code == 302


def test_the_public_demo_offers_no_signup_button(public_demo_app):
    with public_demo_app.test_client() as demo_client:
        html = demo_client.get("/").get_data(as_text=True)
        assert "signup" not in html
        assert "/demo" in html


def test_the_source_app_still_opens_signup(app):
    with app.test_client() as source_client:
        assert source_client.get("/signup").status_code == 200


def test_the_sample_phone_numbers_cannot_be_dialled(app):
    with app.test_client() as demo_client:
        demo_client.get("/demo")
        demo_client.get("/lang/en")
        html = demo_client.get("/app/patients").get_data(as_text=True)
        assert "0100" not in html
        assert "0000 000 0000" in html


def test_health_says_ok(client):
    assert client.get("/health").get_json() == {"ok": True}
