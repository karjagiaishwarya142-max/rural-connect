import tempfile
from pathlib import Path
import pytest
from app import create_app
from app.extensions import db
from app.models import EmployerProfile, JobSeekerProfile, User
from app.services.seeding import seed_all


@pytest.fixture
def app():
    tmp_uploads = tempfile.mkdtemp(prefix="rc_uploads_")
    app = create_app("testing")
    app.config.update(
        UPLOAD_FOLDER=tmp_uploads,
        SERVER_NAME="localhost",
    )
    with app.app_context():
        db.create_all()
        seed_all()
        yield app
        db.session.remove()
        db.drop_all()


@pytest.fixture
def client(app):
    return app.test_client()


@pytest.fixture
def create_users(app):
    """Create seeker, employer, and admin users for role & ownership tests."""
    with app.app_context():
        seeker_u = User(full_name="Ramesh Kumar", phone="9876543210", email="ramesh@example.com", role="seeker", data_consent_given=True)
        seeker_u.set_password("StrongPass123")
        db.session.add(seeker_u)
        db.session.flush()
        seeker_p = JobSeekerProfile(user_id=seeker_u.id, education_level="no_formal", work_preference="daily_wage")
        db.session.add(seeker_p)

        emp_u = User(full_name="Suresh Shetty", phone="9876543211", email="suresh@example.com", role="employer", data_consent_given=True)
        emp_u.set_password("StrongPass123")
        db.session.add(emp_u)
        db.session.flush()
        emp_p = EmployerProfile(user_id=emp_u.id, business_name="Shetty Farms & Agro", employer_type="farmer", contact_person="Suresh Shetty", contact_phone="9876543211")
        db.session.add(emp_p)

        emp2_u = User(full_name="Anita Rao", phone="9876543212", email="anita@example.com", role="employer", data_consent_given=True)
        emp2_u.set_password("StrongPass123")
        db.session.add(emp2_u)
        db.session.flush()
        emp2_p = EmployerProfile(user_id=emp2_u.id, business_name="Rao Textiles", employer_type="factory", contact_person="Anita Rao", contact_phone="9876543212")
        db.session.add(emp2_p)

        admin_u = User(full_name="Platform Admin", phone="9999999999", email="admin@ruralconnect.in", role="admin", data_consent_given=True)
        admin_u.set_password("AdminPass123!")
        db.session.add(admin_u)
        db.session.commit()

        return {
            "seeker_id": seeker_u.id,
            "employer_id": emp_u.id,
            "employer2_id": emp2_u.id,
            "admin_id": admin_u.id,
        }


def login_as(client, identifier, password):
    return client.post(
        "/auth/login",
        data={"identifier": identifier, "password": password},
        follow_redirects=True,
    )
