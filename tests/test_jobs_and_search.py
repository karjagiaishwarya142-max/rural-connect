from app.extensions import db
from app.models import Job, JobCategory, Location
from tests.conftest import login_as


def test_job_creation_update_closure_and_ownership(client, create_users, app):
    with app.app_context():
        cat = JobCategory.query.filter_by(slug="agricultural-workers").first()
        mandya = Location.query.filter_by(name="Mandya", level="district").first()
        cat_id = cat.id
        mandya_id = mandya.id

    login_as(client, "9876543211", "StrongPass123")
    resp = client.post(
        "/employer/post-job",
        data={
            "title": "Sugarcane Harvest Worker",
            "category_id": cat_id,
            "description": "Daily harvest work in Mandya fields. Lunch provided.",
            "vacancies": 10,
            "job_type": "daily_wage",
            "min_education": "no_formal",
            "salary_min": 650,
            "salary_max": 800,
            "payment_period": "daily",
            "working_hours": "7 AM - 3 PM",
            "district_id": mandya_id,
            "contact_phone": "9876543211",
            "show_phone": "on",
            "application_method": "both",
            "is_daily_wage": "on",
        },
        follow_redirects=True,
    )
    assert resp.status_code == 200

    with app.app_context():
        job = Job.query.filter_by(title="Sugarcane Harvest Worker").first()
        assert job is not None
        assert job.is_daily_wage is True
        assert job.resume_required is False
        job_id = job.id

    # Edit by owner
    resp = client.post(
        f"/employer/jobs/{job_id}/edit",
        data={
            "title": "Sugarcane Harvest Worker (Updated)",
            "category_id": cat_id,
            "description": "Updated pay and hours.",
            "vacancies": 12,
            "job_type": "daily_wage",
            "salary_min": 700,
            "salary_max": 850,
            "payment_period": "daily",
            "contact_phone": "9876543211",
            "application_method": "both",
            "is_daily_wage": "on",
            "show_phone": "on",
        },
        follow_redirects=True,
    )
    assert resp.status_code == 200

    # Other employer cannot edit or close this job
    client.post("/auth/logout")
    login_as(client, "9876543212", "StrongPass123")
    assert client.post(f"/employer/jobs/{job_id}/toggle-status").status_code == 403
    assert client.get(f"/employer/jobs/{job_id}/edit").status_code == 403

    # Owner closes job
    client.post("/auth/logout")
    login_as(client, "9876543211", "StrongPass123")
    client.post(f"/employer/jobs/{job_id}/toggle-status", follow_redirects=True)
    with app.app_context():
        assert db.session.get(Job, job_id).status == "closed"


def test_job_search_location_salary_and_daily_wage_filters(client, create_users, app):
    with app.app_context():
        dw_cat = JobCategory.query.filter_by(slug="construction-workers").first()
        office_cat = JobCategory.query.filter_by(slug="accounting-finance").first()
        karnataka = Location.query.filter_by(name="Karnataka", level="state").first()
        mandya = Location.query.filter_by(name="Mandya", level="district").first()
        maharashtra = Location.query.filter_by(name="Maharashtra", level="state").first()
        pune = Location.query.filter_by(name="Pune", level="district").first()

        dw_cat_id = dw_cat.id
        office_cat_id = office_cat.id
        ka_id = karnataka.id
        mandya_id = mandya.id
        mh_id = maharashtra.id
        pune_id = pune.id

    login_as(client, "9876543211", "StrongPass123")
    client.post(
        "/employer/post-job",
        data={
            "title": "Building Mason",
            "category_id": dw_cat_id,
            "description": "Brickwork and plastering.",
            "vacancies": 5,
            "job_type": "daily_wage",
            "salary_min": 800,
            "salary_max": 950,
            "payment_period": "daily",
            "district_id": mandya_id,
            "contact_phone": "9876543211",
            "is_daily_wage": "on",
            "show_phone": "on",
        },
    )
    client.post(
        "/employer/post-job",
        data={
            "title": "Junior Tally Accountant",
            "category_id": office_cat_id,
            "description": "GST billing and accounts.",
            "vacancies": 1,
            "job_type": "full_time",
            "salary_min": 18000,
            "salary_max": 24000,
            "payment_period": "monthly",
            "district_id": pune_id,
            "contact_phone": "9876543211",
            "show_phone": "on",
        },
    )

    # Search by State (Karnataka) returns Building Mason only
    res = client.get(f"/api/jobs?state_id={ka_id}").get_json()
    assert len(res["jobs"]) == 1
    assert res["jobs"][0]["title"] == "Building Mason"

    # Search by Salary Min 15000 returns Accountant only
    res2 = client.get("/api/jobs?salary_min=15000").get_json()
    assert len(res2["jobs"]) == 1
    assert res2["jobs"][0]["title"] == "Junior Tally Accountant"

    # Daily wage endpoint
    dw_html = client.get("/daily-wage-jobs")
    assert dw_html.status_code == 200
    assert b"Building Mason" in dw_html.data
    assert b"Junior Tally Accountant" not in dw_html.data

    # Locations API has all 36 States & UTs
    locs = client.get("/api/locations?level=state").get_json()
    assert len(locs["locations"]) == 36
    assert mh_id is not None

    # Keyword + all sort orders work cleanly without SQL DISTINCT errors
    for sort_key in ("latest", "salary_asc", "salary_desc", "relevant"):
        resp = client.get(f"/jobs?q=Mason&sort={sort_key}")
        assert resp.status_code == 200
        assert b"Building Mason" in resp.data
        api_resp = client.get(f"/api/jobs?q=Mason&sort={sort_key}")
        assert api_resp.status_code == 200
        assert len(api_resp.get_json()["jobs"]) == 1
