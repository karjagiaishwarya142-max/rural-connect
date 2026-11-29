from datetime import datetime, timezone
from flask import Blueprint, abort, flash, redirect, render_template, request, url_for
from flask_login import current_user, login_required
from app.extensions import db
from app.models import (
    Application,
    EmployerProfile,
    EmployerVerification,
    Job,
    JobCategory,
    JobSeekerProfile,
    JobTranslation,
    Location,
    Notification,
    Skill,
)
from app.services.notifications import create_notification, mark_all_read
from app.services.security import log_audit, normalize_indian_phone, role_required
from app.services.verification import submit_verification

employer_bp = Blueprint("employer", __name__, url_prefix="/employer")


@employer_bp.route("/dashboard")
@login_required
@role_required("employer")
def dashboard():
    employer = current_user.employer_profile
    total_jobs = employer.jobs.count()
    active_jobs = employer.jobs.filter_by(status="active", moderation_status="approved").count()
    total_applications = (
        Application.query.join(Job).filter(Job.employer_id == employer.id).count()
    )
    pending_applications = (
        Application.query.join(Job)
        .filter(Job.employer_id == employer.id, Application.status == "pending")
        .count()
    )
    recent_jobs = employer.jobs.order_by(Job.created_at.desc()).limit(5).all()
    recent_applicants = (
        Application.query.join(Job)
        .filter(Job.employer_id == employer.id)
        .order_by(Application.applied_at.desc())
        .limit(6)
        .all()
    )
    unread_notifs = Notification.query.filter_by(user_id=current_user.id, is_read=False).count()

    return render_template(
        "employer/dashboard.html",
        employer=employer,
        total_jobs=total_jobs,
        active_jobs=active_jobs,
        total_applications=total_applications,
        pending_applications=pending_applications,
        recent_jobs=recent_jobs,
        recent_applicants=recent_applicants,
        unread_notifs=unread_notifs,
    )


@employer_bp.route("/profile", methods=["GET", "POST"])
@login_required
@role_required("employer")
def profile():
    employer = current_user.employer_profile
    states = Location.query.filter_by(level="state").order_by(Location.name.asc()).all()

    if request.method == "POST":
        business_name = (request.form.get("business_name") or "").strip()
        if not business_name:
            flash("Business or employer name is required.", "danger")
            return redirect(url_for("employer.profile"))

        employer.business_name = business_name
        employer.employer_type = request.form.get("employer_type") or employer.employer_type
        employer.description = (request.form.get("description") or "").strip() or None
        employer.contact_person = (request.form.get("contact_person") or "").strip() or current_user.full_name
        phone = normalize_indian_phone(request.form.get("contact_phone") or "")
        if phone:
            employer.contact_phone = phone
        employer.show_phone_publicly = request.form.get("show_phone_publicly") == "on"
        employer.email = (request.form.get("email") or "").strip() or None
        employer.website = (request.form.get("website") or "").strip() or None
        employer.address = (request.form.get("address") or "").strip() or None
        employer.gst_or_reg_number = (request.form.get("gst_or_reg_number") or "").strip() or None

        loc_id = (
            request.form.get("village_id")
            or request.form.get("taluk_id")
            or request.form.get("district_id")
            or request.form.get("state_id")
        )
        if loc_id and loc_id.isdigit():
            employer.location_id = int(loc_id)

        db.session.commit()
        log_audit("employer.profile_updated", actor_id=current_user.id, target_type="employer_profile", target_id=employer.id)
        flash("Employer profile saved successfully.", "success")
        return redirect(url_for("employer.profile"))

    return render_template(
        "employer/profile.html",
        employer=employer,
        states=states,
        employer_types=EmployerProfile.EMPLOYER_TYPES,
    )


@employer_bp.route("/verification", methods=["GET", "POST"])
@login_required
@role_required("employer")
def verification():
    employer = current_user.employer_profile
    history = employer.verifications.order_by(EmployerVerification.submitted_at.desc()).all()

    if request.method == "POST":
        doc_type = request.form.get("document_type") or "other"
        doc_num = request.form.get("document_number_masked") or ""
        notes = request.form.get("notes") or ""
        doc_file = request.files.get("document_file")

        try:
            submit_verification(employer, doc_type, doc_num, doc_file, notes)
            flash("Verification documents submitted! Our admin team will review them shortly.", "success")
            return redirect(url_for("employer.verification"))
        except ValueError as exc:
            flash(str(exc), "danger")

    return render_template(
        "employer/verification.html",
        employer=employer,
        history=history,
        document_types=EmployerVerification.DOCUMENT_TYPES,
    )


@employer_bp.route("/post-job", methods=["GET", "POST"])
@login_required
@role_required("employer")
def post_job():
    employer = current_user.employer_profile
    categories = JobCategory.query.filter_by(is_active=True).order_by(JobCategory.display_order.asc()).all()
    states = Location.query.filter_by(level="state").order_by(Location.name.asc()).all()
    skills = Skill.query.filter_by(is_active=True).order_by(Skill.name.asc()).all()

    if request.method == "POST":
        title = (request.form.get("title") or "").strip()
        description = (request.form.get("description") or "").strip()
        category_id = request.form.get("category_id", type=int)

        if not title or not description or not category_id:
            flash("Job title, description, and category are required.", "danger")
            return render_template(
                "employer/post_job.html",
                employer=employer,
                categories=categories,
                states=states,
                skills=skills,
                education_choices=JobSeekerProfile.EDUCATION_CHOICES,
                job_types=Job.JOB_TYPES,
                payment_periods=Job.PAYMENT_PERIODS,
                application_methods=Job.APPLICATION_METHODS,
            ), 400

        category = db.session.get(JobCategory, category_id)
        if not category:
            flash("Invalid job category selected.", "danger")
            return redirect(url_for("employer.post_job"))

        loc_id = (
            request.form.get("village_id")
            or request.form.get("taluk_id")
            or request.form.get("district_id")
            or request.form.get("state_id")
        )
        resolved_loc_id = int(loc_id) if loc_id and loc_id.isdigit() else employer.location_id

        raw_extra = (request.form.get("additional_locations") or "").strip()
        extra_locs = [x.strip() for x in raw_extra.split(",") if x.strip()]

        phone = normalize_indian_phone(request.form.get("contact_phone") or employer.contact_phone) or employer.contact_phone

        expires_at = None
        expiry_str = (request.form.get("expires_at") or "").strip()
        if expiry_str:
            try:
                expires_at = datetime.strptime(expiry_str, "%Y-%m-%d").replace(tzinfo=timezone.utc)
            except ValueError:
                pass

        job_type = request.form.get("job_type") or "full_time"
        is_daily_wage = (
            request.form.get("is_daily_wage") == "on"
            or job_type in ("daily_wage", "weekly_wage")
            or category.is_daily_wage
        )

        job = Job(
            employer_id=employer.id,
            category_id=category.id,
            location_id=resolved_loc_id,
            location_text_override=(request.form.get("location_text_override") or "").strip() or None,
            additional_locations=extra_locs,
            title=title,
            description=description,
            vacancies=max(1, request.form.get("vacancies", 1, type=int)),
            min_education=request.form.get("min_education") or "no_formal",
            experience_required=(request.form.get("experience_required") or "Freshers / No prior experience required").strip(),
            salary_min=request.form.get("salary_min", type=int),
            salary_max=request.form.get("salary_max", type=int),
            payment_period=request.form.get("payment_period") or ("daily" if is_daily_wage else "monthly"),
            working_hours=(request.form.get("working_hours") or "").strip() or None,
            job_type=job_type,
            is_daily_wage=is_daily_wage,
            resume_required=request.form.get("resume_required") == "on",
            contact_phone=phone,
            show_phone=request.form.get("show_phone") == "on",
            application_method=request.form.get("application_method") or "both",
            source_language=request.form.get("source_language") or "en",
            expires_at=expires_at,
        )

        selected_skill_ids = [int(sid) for sid in request.form.getlist("skills") if sid.isdigit()]
        if selected_skill_ids:
            job.skills = Skill.query.filter(Skill.id.in_(selected_skill_ids)).all()

        db.session.add(job)
        db.session.flush()

        # Optional employer-provided regional translation (e.g. Hindi or Kannada)
        for tr_lang in ("hi", "kn"):
            tr_title = (request.form.get(f"title_{tr_lang}") or "").strip()
            tr_desc = (request.form.get(f"description_{tr_lang}") or "").strip()
            if tr_title and tr_desc:
                db.session.add(
                    JobTranslation(
                        job_id=job.id,
                        language_code=tr_lang,
                        title=tr_title,
                        description=tr_desc,
                    )
                )

        db.session.commit()
        log_audit("job.created", actor_id=current_user.id, target_type="job", target_id=job.id)
        flash("Job posted successfully and is now live!", "success")
        return redirect(url_for("employer.manage_jobs"))

    return render_template(
        "employer/post_job.html",
        employer=employer,
        categories=categories,
        states=states,
        skills=skills,
        education_choices=JobSeekerProfile.EDUCATION_CHOICES,
        job_types=Job.JOB_TYPES,
        payment_periods=Job.PAYMENT_PERIODS,
        application_methods=Job.APPLICATION_METHODS,
    )


@employer_bp.route("/jobs")
@login_required
@role_required("employer")
def manage_jobs():
    employer = current_user.employer_profile
    jobs = employer.jobs.order_by(Job.created_at.desc()).all()
    return render_template("employer/manage_jobs.html", jobs=jobs, employer=employer)


@employer_bp.route("/jobs/<int:job_id>/edit", methods=["GET", "POST"])
@login_required
@role_required("employer")
def edit_job(job_id: int):
    job = db.session.get(Job, job_id)
    if not job:
        abort(404)
    if job.employer_id != current_user.employer_profile.id:
        abort(403)

    categories = JobCategory.query.filter_by(is_active=True).order_by(JobCategory.display_order.asc()).all()
    states = Location.query.filter_by(level="state").order_by(Location.name.asc()).all()
    skills = Skill.query.filter_by(is_active=True).order_by(Skill.name.asc()).all()

    if request.method == "POST":
        job.title = (request.form.get("title") or job.title).strip()
        job.description = (request.form.get("description") or job.description).strip()
        cat_id = request.form.get("category_id", type=int)
        if cat_id:
            job.category_id = cat_id
        job.vacancies = max(1, request.form.get("vacancies", job.vacancies, type=int))
        job.min_education = request.form.get("min_education") or job.min_education
        job.experience_required = (request.form.get("experience_required") or "").strip()
        job.salary_min = request.form.get("salary_min", type=int)
        job.salary_max = request.form.get("salary_max", type=int)
        job.payment_period = request.form.get("payment_period") or job.payment_period
        job.working_hours = (request.form.get("working_hours") or "").strip() or None
        job.job_type = request.form.get("job_type") or job.job_type
        job.is_daily_wage = request.form.get("is_daily_wage") == "on"
        job.resume_required = request.form.get("resume_required") == "on"
        job.show_phone = request.form.get("show_phone") == "on"
        job.application_method = request.form.get("application_method") or job.application_method
        phone = normalize_indian_phone(request.form.get("contact_phone") or "")
        if phone:
            job.contact_phone = phone

        loc_id = (
            request.form.get("village_id")
            or request.form.get("taluk_id")
            or request.form.get("district_id")
            or request.form.get("state_id")
        )
        if loc_id and loc_id.isdigit():
            job.location_id = int(loc_id)

        selected_skill_ids = [int(sid) for sid in request.form.getlist("skills") if sid.isdigit()]
        job.skills = Skill.query.filter(Skill.id.in_(selected_skill_ids)).all() if selected_skill_ids else []

        db.session.commit()
        log_audit("job.updated", actor_id=current_user.id, target_type="job", target_id=job.id)
        flash("Job updated successfully.", "success")
        return redirect(url_for("employer.manage_jobs"))

    return render_template(
        "employer/edit_job.html",
        job=job,
        categories=categories,
        states=states,
        skills=skills,
        education_choices=JobSeekerProfile.EDUCATION_CHOICES,
        job_types=Job.JOB_TYPES,
        payment_periods=Job.PAYMENT_PERIODS,
        application_methods=Job.APPLICATION_METHODS,
    )


@employer_bp.route("/jobs/<int:job_id>/toggle-status", methods=["POST"])
@login_required
@role_required("employer")
def toggle_job_status(job_id: int):
    job = db.session.get(Job, job_id)
    if not job:
        abort(404)
    if job.employer_id != current_user.employer_profile.id:
        abort(403)

    job.status = "closed" if job.status == "active" else "active"
    db.session.commit()
    log_audit(f"job.status_{job.status}", actor_id=current_user.id, target_type="job", target_id=job.id)
    flash(f"Job marked as {job.status}.", "info")
    return redirect(url_for("employer.manage_jobs"))


@employer_bp.route("/applicants")
@login_required
@role_required("employer")
def applicants():
    employer = current_user.employer_profile
    job_id = request.args.get("job_id", type=int)
    status_filter = request.args.get("status", "")

    query = Application.query.join(Job).filter(Job.employer_id == employer.id)
    if job_id:
        query = query.filter(Application.job_id == job_id)
    if status_filter:
        query = query.filter(Application.status == status_filter)

    apps = query.order_by(Application.applied_at.desc()).all()
    employer_jobs = employer.jobs.order_by(Job.created_at.desc()).all()
    return render_template(
        "employer/applicants.html",
        applications=apps,
        employer_jobs=employer_jobs,
        selected_job_id=job_id,
        status_filter=status_filter,
        statuses=Application.STATUSES,
    )


@employer_bp.route("/applicants/<int:app_id>/status", methods=["POST"])
@login_required
@role_required("employer")
def update_application_status(app_id: int):
    app_record = db.session.get(Application, app_id)
    if not app_record:
        abort(404)
    if app_record.job.employer_id != current_user.employer_profile.id:
        abort(403)

    new_status = request.form.get("status")
    allowed = {"pending", "viewed", "shortlisted", "accepted", "rejected"}
    if new_status not in allowed:
        flash("Invalid status selected.", "danger")
        return redirect(url_for("employer.applicants"))

    app_record.status = new_status
    notes = request.form.get("employer_notes")
    if notes is not None:
        app_record.employer_notes = notes.strip() or None
    db.session.commit()

    create_notification(
        user_id=app_record.seeker.user_id,
        title=f"Application Update: {app_record.job.title}",
        message=f"{current_user.employer_profile.business_name} updated your application status to {app_record.status_label}.",
        category="application",
        link_url="/seeker/applications",
    )
    log_audit(
        "application.status_updated",
        actor_id=current_user.id,
        target_type="application",
        target_id=app_record.id,
        details=f"status={new_status}",
    )
    flash(f"Applicant status updated to {app_record.status_label}.", "success")
    return redirect(request.referrer or url_for("employer.applicants"))


@employer_bp.route("/candidates/<int:app_id>")
@login_required
@role_required("employer")
def candidate_details(app_id: int):
    """View candidate details only if they applied to one of this employer's jobs."""
    app_record = db.session.get(Application, app_id)
    if not app_record:
        abort(404)
    if app_record.job.employer_id != current_user.employer_profile.id:
        abort(403)

    if app_record.status == "pending":
        app_record.status = "viewed"
        db.session.commit()

    return render_template(
        "employer/candidate_details.html",
        application=app_record,
        seeker=app_record.seeker,
        statuses=Application.STATUSES,
    )


@employer_bp.route("/notifications", methods=["GET", "POST"])
@login_required
@role_required("employer")
def notifications():
    if request.method == "POST":
        mark_all_read(current_user.id)
        flash("All notifications marked as read.", "info")
        return redirect(url_for("employer.notifications"))

    notifs = (
        Notification.query.filter_by(user_id=current_user.id)
        .order_by(Notification.created_at.desc())
        .limit(50)
        .all()
    )
    return render_template("employer/notifications.html", notifications=notifs)
