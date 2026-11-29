from flask import Blueprint, abort, current_app, flash, redirect, render_template, request, url_for
from flask_login import current_user, login_required
from app.extensions import db
from app.models import (
    Application,
    Complaint,
    Job,
    JobCategory,
    JobSeekerProfile,
    Location,
    SavedJob,
    Skill,
)
from app.services.job_search import search_jobs
from app.services.security import log_audit

jobs_bp = Blueprint("jobs", __name__)


def _extract_job_filters(force_daily_wage: bool = False) -> dict:
    return {
        "q": request.args.get("q", ""),
        "category_id": request.args.get("category_id", ""),
        "state_id": request.args.get("state_id", ""),
        "district_id": request.args.get("district_id", ""),
        "taluk_id": request.args.get("taluk_id", ""),
        "village_id": request.args.get("village_id", ""),
        "location_text": request.args.get("location_text", ""),
        "education": request.args.get("education", ""),
        "skill": request.args.get("skill", ""),
        "experience": request.args.get("experience", ""),
        "salary_min": request.args.get("salary_min", ""),
        "salary_max": request.args.get("salary_max", ""),
        "payment_period": request.args.get("payment_period", ""),
        "job_type": request.args.get("job_type", ""),
        "verified_only": request.args.get("verified_only") == "1",
        "daily_wage_only": force_daily_wage or request.args.get("daily_wage_only") == "1",
    }


def _render_job_listing(template: str, force_daily_wage: bool = False):
    filters = _extract_job_filters(force_daily_wage=force_daily_wage)
    sort = request.args.get("sort", "latest")
    page = request.args.get("page", 1, type=int)
    per_page = current_app.config.get("JOBS_PER_PAGE", 12)

    pagination = search_jobs(filters, page=page, per_page=per_page, sort=sort)
    categories = JobCategory.query.filter_by(is_active=True).order_by(JobCategory.display_order.asc()).all()
    states = Location.query.filter_by(level="state").order_by(Location.name.asc()).all()
    skills = Skill.query.filter_by(is_active=True).order_by(Skill.name.asc()).all()

    districts = []
    if filters["state_id"] and filters["state_id"].isdigit():
        districts = Location.query.filter_by(level="district", parent_id=int(filters["state_id"])).order_by(Location.name.asc()).all()
    taluks = []
    if filters["district_id"] and filters["district_id"].isdigit():
        taluks = Location.query.filter_by(level="taluk", parent_id=int(filters["district_id"])).order_by(Location.name.asc()).all()

    saved_job_ids = set()
    if current_user.is_authenticated and current_user.role == "seeker" and current_user.seeker_profile:
        saved_job_ids = {
            s.job_id for s in SavedJob.query.filter_by(seeker_id=current_user.seeker_profile.id).all()
        }

    return render_template(
        template,
        pagination=pagination,
        jobs=pagination.items,
        filters=filters,
        sort=sort,
        categories=categories,
        states=states,
        districts=districts,
        taluks=taluks,
        skills=skills,
        education_choices=JobSeekerProfile.EDUCATION_CHOICES,
        job_types=Job.JOB_TYPES,
        payment_periods=Job.PAYMENT_PERIODS,
        saved_job_ids=saved_job_ids,
    )


@jobs_bp.route("/jobs")
def browse_jobs():
    return _render_job_listing("jobs.html", force_daily_wage=False)


@jobs_bp.route("/daily-wage-jobs")
def daily_wage_jobs():
    return _render_job_listing("daily_wage.html", force_daily_wage=True)


@jobs_bp.route("/categories")
def categories_page():
    categories = JobCategory.query.filter_by(is_active=True).order_by(JobCategory.display_order.asc()).all()
    daily_categories = [c for c in categories if c.is_daily_wage]
    other_categories = [c for c in categories if not c.is_daily_wage]
    return render_template(
        "categories.html",
        daily_categories=daily_categories,
        other_categories=other_categories,
    )


@jobs_bp.route("/jobs/<int:job_id>")
def job_details(job_id: int):
    job = db.session.get(Job, job_id)
    if not job:
        abort(404)
    if job.moderation_status == "removed":
        if not (current_user.is_authenticated and current_user.role == "admin"):
            abort(404)

    job.views_count = (job.views_count or 0) + 1
    db.session.commit()

    existing_application = None
    is_saved = False
    if current_user.is_authenticated and current_user.role == "seeker" and current_user.seeker_profile:
        existing_application = Application.query.filter_by(
            job_id=job.id, seeker_id=current_user.seeker_profile.id
        ).first()
        is_saved = (
            SavedJob.query.filter_by(
                job_id=job.id, seeker_id=current_user.seeker_profile.id
            ).first()
            is not None
        )

    show_original = request.args.get("original") == "1"
    from app.services.translation import get_current_language
    lang = job.source_language if show_original else get_current_language()
    localized = job.get_localized_content(lang)

    similar_jobs = (
        Job.query.filter(
            Job.id != job.id,
            Job.category_id == job.category_id,
            Job.status == "active",
            Job.moderation_status == "approved",
        )
        .order_by(Job.created_at.desc())
        .limit(3)
        .all()
    )

    return render_template(
        "job_details.html",
        job=job,
        localized=localized,
        existing_application=existing_application,
        is_saved=is_saved,
        similar_jobs=similar_jobs,
    )


@jobs_bp.route("/jobs/<int:job_id>/report", methods=["POST"])
@login_required
def report_job(job_id: int):
    job = db.session.get(Job, job_id)
    if not job:
        abort(404)

    reason = (request.form.get("reason") or "Suspicious / Fraudulent Listing").strip()
    description = (request.form.get("description") or "").strip()
    if not description:
        flash("Please describe why you are reporting this job listing.", "danger")
        return redirect(url_for("jobs.job_details", job_id=job.id))

    complaint = Complaint(
        reporter_id=current_user.id,
        job_id=job.id,
        reported_user_id=job.employer.user_id if job.employer else None,
        reason=reason[:100],
        description=description,
        status="open",
    )
    db.session.add(complaint)
    db.session.commit()
    log_audit("job.reported", actor_id=current_user.id, target_type="job", target_id=job.id, details=reason)
    flash("Thank you. Your report has been sent to RuralConnect moderators for review.", "info")
    return redirect(url_for("jobs.job_details", job_id=job.id))
