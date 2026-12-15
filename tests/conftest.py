import os
import sys
import tempfile

import pytest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from app import create_app, clinic  # noqa: E402
from app.core import auth, schema, settings  # noqa: E402
from app import db as db_module  # noqa: E402


@pytest.fixture
def app():
    handle, path = tempfile.mkstemp(suffix=".sqlite")
    os.close(handle)
    application = create_app({"DATABASE": path, "TESTING": True, "DEMO_MODE": True,
                              "SECRET_KEY": "test"})
    yield application
    os.unlink(path)


@pytest.fixture
def public_demo_app():
    """The public deployment: demo only, no accounts."""
    handle, path = tempfile.mkstemp(suffix=".sqlite")
    os.close(handle)
    application = create_app({"DATABASE": path, "TESTING": True, "DEMO_MODE": True,
                              "PUBLIC_DEMO": True, "SECRET_KEY": "test"})
    yield application
    os.unlink(path)


@pytest.fixture
def db(app):
    with app.app_context():
        yield db_module.get_db()


@pytest.fixture
def clinic_workspace(db):
    """A workspace with one branch, one service and one patient."""
    tenant_id, _ = auth.sign_up(db, "Nile Clinic", "owner", "password-1234")
    settings.save(db, tenant_id, {"business_name": "Nile Clinic", "country": "EG",
                                  "currency": "EGP", "tax_rate": "14"})
    branch_id = clinic.add_branch(db, tenant_id, "Dokki", open_hour="10:00", close_hour="13:00",
                                 slot_minutes=30)
    service_id = clinic.add_service(db, tenant_id, "Consult", 30, 400)
    patient_id = clinic.add_patient(db, tenant_id, "Mona", "0100 111 2233")
    return {"tenant_id": tenant_id, "branch_id": branch_id, "service_id": service_id,
            "patient_id": patient_id}
