import io
from app.extensions import db
from app.models import (
    Application,
    Complaint,
    EmployerProfile,
    EmployerVerification,
    Job,
    JobCategory,
    Notification,
)
from tests.conftest import login_as


def _post_sample_job(client, app, show_phone=True):
    with app.app_context():
        cat = JobCategory.query.filter_by(slug="drivers").first()
        cat_id = cat.id
    client.post("/auth/logout")
    login_as(client, "9876543211", "StrongPass123")
    client.post(
        "/employer/post-job",
        data={
            "title": "Tractor Driver",
            "category_id": cat_id,
            "description": "Drive farm tractor safely.",
            "vacancies": 2,
            "job_type": "daily_wage",
            "salary_min": 750,
            "salary_max": 750,
            "payment_period": "daily",
            "contact_phone": "9876543211",
            "application_method": "both" if show_phone else "online",
            "show_phone": "on" if show_phone else "",
            "is_daily_wage": "on",
        },
    )
    with app.app_context():
        return Job.query.filter_by(title="Tractor Driver").first().id


def test_application_flow_duplicate_prevention_and_phone_visibility(client, create_users, app):
    job_id = _post_sample_job(client, app, show_phone=True)

    # Job details shows tel: link when enabled
    detail_resp = client.get(f"/jobs/{job_id}")
    assert detail_resp.status_code == 200
    assert b"tel:9876543211" in detail_resp.data

    # Seeker applies online
    client.post("/auth/logout")
    login_as(client, "9876543210", "StrongPass123")
    resp = client.post(
        f"/jobs/{job_id}/apply",
        data={"cover_note": "5 years tractor experience"},
        follow_redirects=True,
    )
    assert resp.status_code == 200

    # Duplicate application prevented via API too
    dup_resp = client.post(f"/api/jobs/{job_id}/apply", json={"cover_note": "Retry"})
    assert dup_resp.status_code == 409

    # Save job & unsave job
    assert client.post(f"/api/jobs/{job_id}/save").status_code == 201
    assert client.delete(f"/api/jobs/{job_id}/save").status_code == 200

    # Employer updates status and sends notification
    client.post("/auth/logout")
    login_as(client, "9876543211", "StrongPass123")
    with app.app_context():
        app_id = Application.query.filter_by(job_id=job_id).first().id

    client.post(
        f"/employer/applicants/{app_id}/status",
        data={"status": "shortlisted", "employer_notes": "Call tomorrow at 9 AM"},
        follow_redirects=True,
    )
    with app.app_context():
        updated = db.session.get(Application, app_id)
        assert updated.status == "shortlisted"
        notifs = Notification.query.filter_by(user_id=create_users["seeker_id"]).all()
        assert any("Shortlisted" in n.message for n in notifs)


def test_employer_verification_and_private_file_access(client, create_users, app):
    login_as(client, "9876543211", "StrongPass123")
    resp = client.post(
        "/employer/verification",
        data={
            "document_type": "trade_license",
            "document_number_masked": "KA-TL-9988",
            "notes": "Mandya Panchayat License",
            "document_file": (io.BytesIO(b"%PDF-1.4 sample"), "license.pdf"),
        },
        content_type="multipart/form-data",
        follow_redirects=True,
    )
    assert resp.status_code == 200

    with app.app_context():
        ver = EmployerVerification.query.first()
        assert ver is not None
        assert ver.status == "pending"
        ver_id = ver.id
        doc_name = ver.document_filename

    # Seeker cannot download private employer verification document
    client.post("/auth/logout")
    login_as(client, "9876543210", "StrongPass123")
    assert client.get(f"/files/verifications/{doc_name}").status_code == 403

    # Admin approves verification
    client.post("/auth/logout")
    login_as(client, "9999999999", "AdminPass123!")
    assert client.get(f"/files/verifications/{doc_name}").status_code == 200
    client.post(
        "/admin/verifications",
        data={"verification_id": ver_id, "decision": "approved", "reviewer_notes": "Valid license"},
        follow_redirects=True,
    )
    with app.app_context():
        emp = EmployerProfile.query.filter_by(user_id=create_users["employer_id"]).first()
        assert emp.is_verified is True
        assert emp.verification_status == "approved"


def test_multilingual_switching_fallback_complaints_uploads_and_health(client, create_users, app):
    # Health endpoint
    health = client.get("/health")
    assert health.status_code == 200
    assert health.get_json()["status"] == "healthy"

    # Language switch preserving query filters
    switch = client.get("/set-language/kn?next=/jobs%3Fq%3Ddriver")
    assert switch.status_code == 302
    assert "/jobs?q=driver" in switch.headers["Location"]

    # Kannada home rendering
    home_kn = client.get("/?lang=kn")
    assert home_kn.status_code == 200
    assert "ನಿಮ್ಮ ಮುಂದಿನ ಉದ್ಯೋಗಾವಕಾಶವನ್ನು" in home_kn.get_data(as_text=True)

    # Translation fallback to English for regional starter language missing deep keys
    home_ta = client.get("/?lang=ta")
    assert home_ta.status_code == 200
    assert "Popular Job Categories" in home_ta.get_data(as_text=True)

    # Invalid file upload rejected for seeker resume
    login_as(client, "9876543210", "StrongPass123")
    bad_upload = client.post(
        "/seeker/profile",
        data={
            "full_name": "Ramesh Kumar",
            "resume": (io.BytesIO(b"#!/bin/sh"), "exploit.sh"),
        },
        content_type="multipart/form-data",
        follow_redirects=True,
    )
    assert b"Unsupported file type" in bad_upload.data

    # Complaint submission
    job_id = _post_sample_job(client, app)
    client.post("/auth/logout")
    login_as(client, "9876543210", "StrongPass123")
    comp_resp = client.post(
        "/api/complaints",
        json={"job_id": job_id, "reason": "Suspicious", "description": "Asked for fee"},
    )
    assert comp_resp.status_code == 201
    with app.app_context():
        assert Complaint.query.count() == 1
