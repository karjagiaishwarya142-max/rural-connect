from app.models import User
from tests.conftest import login_as


def test_registration_and_password_hashing(client, app):
    resp = client.post(
        "/auth/register",
        data={
            "role": "seeker",
            "full_name": "Kavitha Devi",
            "phone": "9123456789",
            "email": "kavitha@example.com",
            "password": "MyPassword123",
            "confirm_password": "MyPassword123",
            "data_consent": "on",
        },
        follow_redirects=True,
    )
    assert resp.status_code == 200
    with app.app_context():
        user = User.query.filter_by(phone="9123456789").first()
        assert user is not None
        assert user.role == "seeker"
        assert user.password_hash != "MyPassword123"
        assert user.check_password("MyPassword123")


def test_duplicate_account_prevention(client, create_users):
    resp = client.post(
        "/auth/register",
        data={
            "role": "seeker",
            "full_name": "Duplicate User",
            "phone": "9876543210",
            "password": "Password123",
            "confirm_password": "Password123",
            "data_consent": "on",
        },
    )
    assert resp.status_code == 409


def test_public_cannot_register_as_admin(client, app):
    resp = client.post(
        "/auth/register",
        data={
            "role": "admin",
            "full_name": "Hacker",
            "phone": "9000000001",
            "password": "Password123",
            "confirm_password": "Password123",
            "data_consent": "on",
        },
    )
    assert resp.status_code == 400
    with app.app_context():
        assert User.query.filter_by(phone="9000000001").first() is None


def test_login_logout_and_rbac(client, create_users):
    # Unauthenticated cannot access seeker/employer/admin dashboards
    assert client.get("/seeker/dashboard").status_code == 302
    assert client.get("/employer/dashboard").status_code == 302
    assert client.get("/admin/dashboard").status_code == 302

    # Seeker login
    resp = login_as(client, "9876543210", "StrongPass123")
    assert resp.status_code == 200
    assert client.get("/seeker/dashboard").status_code == 200
    assert client.get("/employer/dashboard").status_code == 403
    assert client.get("/admin/dashboard").status_code == 403

    # Logout
    client.post("/auth/logout", follow_redirects=True)
    assert client.get("/seeker/dashboard").status_code == 302

    # Employer login
    login_as(client, "9876543211", "StrongPass123")
    assert client.get("/employer/dashboard").status_code == 200
    assert client.get("/seeker/dashboard").status_code == 403
    assert client.get("/admin/dashboard").status_code == 403

    # Admin login
    client.post("/auth/logout")
    resp = client.post(
        "/admin/login",
        data={"identifier": "9999999999", "password": "AdminPass123!"},
        follow_redirects=True,
    )
    assert resp.status_code == 200
    assert client.get("/admin/dashboard").status_code == 200


def test_suspended_user_cannot_login(client, create_users, app):
    login_as(client, "9999999999", "AdminPass123!")
    client.post(
        "/admin/users",
        data={"user_id": create_users["seeker_id"], "action": "suspend", "reason": "Policy violation"},
    )
    client.post("/auth/logout")

    resp = client.post("/auth/login", data={"identifier": "9876543210", "password": "StrongPass123"})
    assert resp.status_code == 403


def test_separate_job_finder_and_job_giver_registration(client, app):
    # Choice page shows both registrations clearly
    choice = client.get("/auth/register")
    assert choice.status_code == 200
    assert b"Job Finder" in choice.data
    assert b"Job Giver" in choice.data

    # Dedicated Job Finder registration
    assert client.get("/auth/register/job-finder").status_code == 200
    r_finder = client.post(
        "/auth/register/job-finder",
        data={
            "full_name": "Arun Gowda",
            "phone": "9845001122",
            "password": "Password123",
            "confirm_password": "Password123",
            "education_level": "10th",
            "work_preference": "daily_wage",
            "data_consent": "on",
        },
        follow_redirects=True,
    )
    assert r_finder.status_code == 200
    client.post("/auth/logout")

    # Dedicated Job Giver registration
    assert client.get("/auth/register/job-giver").status_code == 200
    r_giver = client.post(
        "/auth/register/job-giver",
        data={
            "business_name": "Gowda Dairy Farm",
            "employer_type": "farmer",
            "full_name": "Manjunath Gowda",
            "phone": "9845003344",
            "password": "Password123",
            "confirm_password": "Password123",
            "data_consent": "on",
        },
        follow_redirects=True,
    )
    assert r_giver.status_code == 200

    with app.app_context():
        finder = User.query.filter_by(phone="9845001122").first()
        giver = User.query.filter_by(phone="9845003344").first()
        assert finder is not None and finder.role == "seeker" and finder.seeker_profile is not None
        assert giver is not None and giver.role == "employer" and giver.employer_profile is not None
        assert giver.employer_profile.business_name == "Gowda Dairy Farm"
