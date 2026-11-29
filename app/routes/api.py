from datetime import datetime, timezone
from flask import Blueprint, current_app, jsonify, request, session
from flask_login import current_user, login_required, login_user, logout_user
from app.extensions import csrf, db, limiter
from app.models import (
    Application,
    Complaint,
    EmployerProfile,
    Job,
    JobCategory,
    JobSeekerProfile,
    Location,
    Notification,
    SavedJob,
    User,
)
from app.services.job_search import search_jobs
from app.services.notifications import create_notification
from app.services.security import log_audit, normalize_indian_phone, role_required
from app.services.translation import get_current_language

api_bp = Blueprint("api", __name__, url_prefix="/api")
csrf.exempt(api_bp)


# ---- Authentication APIs ----

@api_bp.route("/auth/register", methods=["POST"])
@limiter.limit("10 per minute")
def api_register():
    data = request.get_json(silent=True) or {}
    role = (data.get("role") or "seeker").strip().lower()
    if role not in ("seeker", "employer"):
        return jsonify({"error": "Role must be 'seeker' or 'employer'"}), 400

    full_name = (data.get("full_name") or "").strip()
    phone = normalize_indian_phone(data.get("phone") or "")
    email = (data.get("email") or "").strip().lower() or None
    password = data.get("password") or ""
    consent = bool(data.get("data_consent", True))

    if not full_name or not phone or len(password) < 8:
        return jsonify({"error": "Valid full_name, 10-digit phone, and password (min 8 chars) are required"}), 400
    if not consent:
        return jsonify({"error": "Consent is required"}), 400
    if User.query.filter_by(phone=phone).first():
        return jsonify({"error": "Phone number already registered"}), 409
    if email and User.query.filter_by(email=email).first():
        return jsonify({"error": "Email already registered"}), 409

    user = User(
        full_name=full_name,
        phone=phone,
        email=email,
        role=role,
        preferred_language=data.get("preferred_language", "en"),
        data_consent_given=True,
        data_consent_at=datetime.now(timezone.utc),
    )
    user.set_password(password)
    db.session.add(user)
    db.session.flush()

    if role == "seeker":
        db.session.add(
            JobSeekerProfile(
                user_id=user.id,
                location_id=data.get("location_id"),
                education_level=data.get("education_level", "no_formal"),
                work_preference=data.get("work_preference", "any"),
            )
        )
    else:
        db.session.add(
            EmployerProfile(
                user_id=user.id,
                business_name=(data.get("business_name") or full_name).strip(),
                employer_type=data.get("employer_type", "company"),
                contact_person=full_name,
                contact_phone=phone,
                email=email,
                location_id=data.get("location_id"),
            )
        )
    db.session.commit()
    login_user(user)
    log_audit("api.auth.register", actor_id=user.id, target_type="user", target_id=user.id)
    return jsonify({"message": "Registered successfully", "user": user.to_dict()}), 201


@api_bp.route("/auth/login", methods=["POST"])
@limiter.limit("15 per minute")
def api_login():
    data = request.get_json(silent=True) or {}
    identifier = (data.get("identifier") or data.get("phone") or data.get("email") or "").strip()
    password = data.get("password") or ""

    user = None
    norm_phone = normalize_indian_phone(identifier)
    if norm_phone:
        user = User.query.filter_by(phone=norm_phone).first()
    if not user and "@" in identifier:
        user = User.query.filter_by(email=identifier.lower()).first()

    if not user or not user.check_password(password):
        return jsonify({"error": "Invalid credentials"}), 401
    if not user.can_authenticate:
        return jsonify({"error": "Account suspended or inactive"}), 403

    user.last_login_at = datetime.now(timezone.utc)
    db.session.commit()
    login_user(user)
    session["lang"] = user.preferred_language
    log_audit("api.auth.login", actor_id=user.id, target_type="user", target_id=user.id)
    return jsonify({"message": "Logged in", "user": user.to_dict()}), 200


@api_bp.route("/auth/logout", methods=["POST"])
@login_required
def api_logout():
    log_audit("api.auth.logout", actor_id=current_user.id, target_type="user", target_id=current_user.id)
    logout_user()
    return jsonify({"message": "Logged out"}), 200


# ---- Jobs APIs ----

@api_bp.route("/jobs", methods=["GET"])
def api_list_jobs():
    filters = {
        "q": request.args.get("q", ""),
        "category_id": request.args.get("category_id"),
        "state_id": request.args.get("state_id"),
        "district_id": request.args.get("district_id"),
        "taluk_id": request.args.get("taluk_id"),
        "location_id": request.args.get("location_id"),
        "location_text": request.args.get("location_text", ""),
        "education": request.args.get("education", ""),
        "skill": request.args.get("skill", ""),
        "salary_min": request.args.get("salary_min"),
        "salary_max": request.args.get("salary_max"),
        "payment_period": request.args.get("payment_period", ""),
        "job_type": request.args.get("job_type", ""),
        "verified_only": request.args.get("verified_only") in ("1", "true"),
        "daily_wage_only": request.args.get("daily_wage_only") in ("1", "true"),
    }
    page = request.args.get("page", 1, type=int)
    per_page = min(request.args.get("per_page", 12, type=int), 50)
    sort = request.args.get("sort", "latest")
    lang = request.args.get("lang") or get_current_language()

    pag = search_jobs(filters, page=page, per_page=per_page, sort=sort)
    return jsonify({
        "jobs": [j.to_dict(lang_code=lang) for j in pag.items],
        "pagination": {
            "page": pag.page,
            "per_page": pag.per_page,
            "total": pag.total,
            "pages": pag.pages,
        },
    }), 200


@api_bp.route("/jobs/<int:job_id>", methods=["GET"])
def api_get_job(job_id: int):
    job = db.session.get(Job, job_id)
    if not job or job.moderation_status == "removed":
        return jsonify({"error": "Job not found"}), 404
    lang = request.args.get("lang") or get_current_language()
    return jsonify({"job": job.to_dict(lang_code=lang)}), 200


@api_bp.route("/jobs", methods=["POST"])
@role_required("employer")
def api_create_job():
    data = request.get_json(silent=True) or {}
    employer = current_user.employer_profile
    if not employer:
        return jsonify({"error": "Employer profile required"}), 400

    title = (data.get("title") or "").strip()
    description = (data.get("description") or "").strip()
    category_id = data.get("category_id")
    if not title or not description or not category_id:
        return jsonify({"error": "title, description, and category_id are required"}), 400

    category = db.session.get(JobCategory, int(category_id))
    if not category:
        return jsonify({"error": "Invalid category_id"}), 400

    phone = normalize_indian_phone(data.get("contact_phone") or employer.contact_phone) or employer.contact_phone
    job = Job(
        employer_id=employer.id,
        category_id=category.id,
        location_id=data.get("location_id") or employer.location_id,
        location_text_override=(data.get("location_text_override") or "").strip() or None,
        additional_locations=data.get("additional_locations") or [],
        title=title,
        description=description,
        vacancies=max(1, int(data.get("vacancies", 1))),
        min_education=data.get("min_education", "no_formal"),
        experience_required=data.get("experience_required", "0 years / Freshers welcome"),
        salary_min=data.get("salary_min"),
        salary_max=data.get("salary_max"),
        payment_period=data.get("payment_period", "monthly"),
        working_hours=data.get("working_hours"),
        job_type=data.get("job_type", "full_time"),
        is_daily_wage=bool(data.get("is_daily_wage", category.is_daily_wage)),
        resume_required=bool(data.get("resume_required", False)),
        contact_phone=phone,
        show_phone=bool(data.get("show_phone", True)),
        application_method=data.get("application_method", "both"),
        source_language=data.get("source_language", "en"),
    )
    db.session.add(job)
    db.session.commit()
    log_audit("api.job.created", actor_id=current_user.id, target_type="job", target_id=job.id)
    return jsonify({"message": "Job created", "job": job.to_dict()}), 201


@api_bp.route("/jobs/<int:job_id>", methods=["PUT"])
@role_required("employer", "admin")
def api_update_job(job_id: int):
    job = db.session.get(Job, job_id)
    if not job:
        return jsonify({"error": "Job not found"}), 404
    if current_user.role != "admin" and job.employer_id != current_user.employer_profile.id:
        return jsonify({"error": "Ownership check failed"}), 403

    data = request.get_json(silent=True) or {}
    for field in (
        "title",
        "description",
        "min_education",
        "experience_required",
        "salary_min",
        "salary_max",
        "payment_period",
        "working_hours",
        "job_type",
        "application_method",
        "status",
    ):
        if field in data:
            setattr(job, field, data[field])
    if "vacancies" in data:
        job.vacancies = max(1, int(data["vacancies"]))
    if "show_phone" in data:
        job.show_phone = bool(data["show_phone"])
    if "is_daily_wage" in data:
        job.is_daily_wage = bool(data["is_daily_wage"])

    db.session.commit()
    log_audit("api.job.updated", actor_id=current_user.id, target_type="job", target_id=job.id)
    return jsonify({"message": "Job updated", "job": job.to_dict()}), 200


@api_bp.route("/jobs/<int:job_id>", methods=["DELETE"])
@role_required("employer", "admin")
def api_delete_job(job_id: int):
    job = db.session.get(Job, job_id)
    if not job:
        return jsonify({"error": "Job not found"}), 404
    if current_user.role != "admin" and job.employer_id != current_user.employer_profile.id:
        return jsonify({"error": "Ownership check failed"}), 403

    job.status = "closed"
    if current_user.role == "admin":
        job.moderation_status = "removed"
    db.session.commit()
    log_audit("api.job.closed", actor_id=current_user.id, target_type="job", target_id=job.id)
    return jsonify({"message": "Job closed"}), 200


# ---- Applications APIs ----

@api_bp.route("/jobs/<int:job_id>/apply", methods=["POST"])
@role_required("seeker")
def api_apply_job(job_id: int):
    job = db.session.get(Job, job_id)
    if not job or not job.is_open_for_applications:
        return jsonify({"error": "Job not available for applications"}), 404
    if not job.can_apply_online:
        return jsonify({"error": "This job accepts phone applications only"}), 400

    seeker = current_user.seeker_profile
    if job.resume_required and not seeker.resume_filename:
        return jsonify({"error": "Resume is required for this job"}), 400

    if Application.query.filter_by(job_id=job.id, seeker_id=seeker.id).first():
        return jsonify({"error": "Duplicate application is not allowed"}), 409

    data = request.get_json(silent=True) or {}
    app_obj = Application(
        job_id=job.id,
        seeker_id=seeker.id,
        cover_note=(data.get("cover_note") or "").strip() or None,
        status="pending",
    )
    db.session.add(app_obj)
    db.session.commit()
    create_notification(
        user_id=job.employer.user_id,
        title=f"New Applicant for {job.title}",
        message=f"{current_user.full_name} applied online.",
        category="application",
        link_url=f"/employer/applicants?job_id={job.id}",
    )
    return jsonify({"message": "Application submitted", "application": app_obj.to_dict()}), 201


@api_bp.route("/applications", methods=["GET"])
@login_required
def api_list_applications():
    if current_user.role == "seeker":
        apps = (
            Application.query.filter_by(seeker_id=current_user.seeker_profile.id)
            .order_by(Application.applied_at.desc())
            .all()
        )
    elif current_user.role == "employer":
        apps = (
            Application.query.join(Job)
            .filter(Job.employer_id == current_user.employer_profile.id)
            .order_by(Application.applied_at.desc())
            .all()
        )
    else:
        apps = Application.query.order_by(Application.applied_at.desc()).limit(100).all()
    return jsonify({"applications": [a.to_dict() for a in apps]}), 200


@api_bp.route("/applications/<int:app_id>", methods=["PUT"])
@login_required
def api_update_application(app_id: int):
    app_obj = db.session.get(Application, app_id)
    if not app_obj:
        return jsonify({"error": "Application not found"}), 404

    data = request.get_json(silent=True) or {}
    new_status = data.get("status")
    valid_statuses = {s[0] for s in Application.STATUSES}
    if new_status not in valid_statuses:
        return jsonify({"error": "Invalid status"}), 400

    if current_user.role == "seeker":
        if app_obj.seeker_id != current_user.seeker_profile.id or new_status != "withdrawn":
            return jsonify({"error": "Seekers can only withdraw their own applications"}), 403
        app_obj.status = "withdrawn"
    elif current_user.role == "employer":
        if app_obj.job.employer_id != current_user.employer_profile.id or new_status == "withdrawn":
            return jsonify({"error": "Permission denied"}), 403
        app_obj.status = new_status
        if "employer_notes" in data:
            app_obj.employer_notes = data["employer_notes"]
        create_notification(
            user_id=app_obj.seeker.user_id,
            title=f"Application Update: {app_obj.job.title}",
            message=f"Your application status is now {app_obj.status_label}.",
            category="application",
            link_url="/seeker/applications",
        )
    elif current_user.role == "admin":
        app_obj.status = new_status
    else:
        return jsonify({"error": "Forbidden"}), 403

    db.session.commit()
    return jsonify({"message": "Application updated", "application": app_obj.to_dict()}), 200


# ---- Profile APIs ----

@api_bp.route("/profile", methods=["GET", "PUT"])
@login_required
def api_profile():
    if request.method == "GET":
        payload = {"user": current_user.to_dict()}
        if current_user.role == "seeker" and current_user.seeker_profile:
            payload["profile"] = current_user.seeker_profile.to_dict(include_contact=True)
        elif current_user.role == "employer" and current_user.employer_profile:
            payload["profile"] = current_user.employer_profile.to_dict()
        return jsonify(payload), 200

    data = request.get_json(silent=True) or {}
    if "full_name" in data and data["full_name"].strip():
        current_user.full_name = data["full_name"].strip()
    if "preferred_language" in data:
        current_user.preferred_language = data["preferred_language"]

    if current_user.role == "seeker" and current_user.seeker_profile:
        sp = current_user.seeker_profile
        for f in ("education_level", "experience_summary", "work_preference", "bio", "salary_period"):
            if f in data:
                setattr(sp, f, data[f])
        if "experience_years" in data:
            sp.experience_years = max(0, int(data["experience_years"]))
    elif current_user.role == "employer" and current_user.employer_profile:
        ep = current_user.employer_profile
        for f in ("business_name", "employer_type", "description", "address", "gst_or_reg_number"):
            if f in data:
                setattr(ep, f, data[f])

    db.session.commit()
    return jsonify({"message": "Profile updated", "user": current_user.to_dict()}), 200


# ---- Saved Jobs APIs ----

@api_bp.route("/jobs/<int:job_id>/save", methods=["POST", "DELETE"])
@role_required("seeker")
def api_save_job(job_id: int):
    job = db.session.get(Job, job_id)
    if not job:
        return jsonify({"error": "Job not found"}), 404
    seeker = current_user.seeker_profile
    existing = SavedJob.query.filter_by(seeker_id=seeker.id, job_id=job.id).first()

    if request.method == "POST":
        if not existing:
            db.session.add(SavedJob(seeker_id=seeker.id, job_id=job.id))
            db.session.commit()
        return jsonify({"message": "Job saved", "saved": True}), 201

    if existing:
        db.session.delete(existing)
        db.session.commit()
    return jsonify({"message": "Job unsaved", "saved": False}), 200


# ---- Locations, Categories, Notifications, Complaints, Admin ----

@api_bp.route("/locations", methods=["GET"])
def api_locations():
    level = request.args.get("level")
    parent_id = request.args.get("parent_id", type=int)
    q = (request.args.get("q") or "").strip()

    query = Location.query.filter_by(is_active=True)
    if level:
        query = query.filter_by(level=level)
    if parent_id is not None:
        query = query.filter_by(parent_id=parent_id)
    if q:
        query = query.filter(Location.name.ilike(f"%{q}%"))

    locs = query.order_by(Location.name.asc()).limit(250).all()
    return jsonify({"locations": [loc.to_dict() for loc in locs]}), 200


@api_bp.route("/categories", methods=["GET"])
def api_categories():
    cats = (
        JobCategory.query.filter_by(is_active=True)
        .order_by(JobCategory.display_order.asc())
        .all()
    )
    return jsonify({"categories": [c.to_dict() for c in cats]}), 200


@api_bp.route("/notifications", methods=["GET"])
@login_required
def api_notifications():
    notifs = (
        Notification.query.filter_by(user_id=current_user.id)
        .order_by(Notification.created_at.desc())
        .limit(50)
        .all()
    )
    return jsonify({
        "notifications": [n.to_dict() for n in notifs],
        "unread_count": Notification.query.filter_by(user_id=current_user.id, is_read=False).count(),
    }), 200


@api_bp.route("/complaints", methods=["POST"])
@login_required
def api_create_complaint():
    data = request.get_json(silent=True) or {}
    reason = (data.get("reason") or "").strip()
    description = (data.get("description") or "").strip()
    if not reason or not description:
        return jsonify({"error": "reason and description are required"}), 400

    complaint = Complaint(
        reporter_id=current_user.id,
        job_id=data.get("job_id"),
        reported_user_id=data.get("reported_user_id"),
        reason=reason[:100],
        description=description,
    )
    db.session.add(complaint)
    db.session.commit()
    log_audit("api.complaint.created", actor_id=current_user.id, target_type="complaint", target_id=complaint.id)
    return jsonify({"message": "Complaint filed", "id": complaint.id}), 201


@api_bp.route("/admin/dashboard", methods=["GET"])
@role_required("admin")
def api_admin_dashboard():
    from app.models import EmployerVerification
    return jsonify({
        "stats": {
            "total_users": User.query.count(),
            "seekers": User.query.filter_by(role="seeker").count(),
            "employers": User.query.filter_by(role="employer").count(),
            "active_jobs": Job.query.filter_by(status="active", moderation_status="approved").count(),
            "applications": Application.query.count(),
            "pending_verifications": EmployerVerification.query.filter_by(status="pending").count(),
            "open_complaints": Complaint.query.filter_by(status="open").count(),
        }
    }), 200
