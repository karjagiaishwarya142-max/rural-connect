from flask import Blueprint, abort, flash, redirect, request, url_for
from flask_login import current_user, login_required
from app.extensions import db
from app.models import Application, Job, SavedJob
from app.services.notifications import create_notification
from app.services.security import log_audit, role_required

applications_bp = Blueprint("applications", __name__)


@applications_bp.route("/jobs/<int:job_id>/apply", methods=["POST"])
@login_required
@role_required("seeker")
def apply_to_job(job_id: int):
    job = db.session.get(Job, job_id)
    if not job:
        abort(404)

    if not job.is_open_for_applications:
        flash("This job is no longer accepting applications.", "warning")
        return redirect(url_for("jobs.job_details", job_id=job.id))

    if not job.can_apply_online:
        flash("This employer prefers direct phone calls for this listing.", "info")
        return redirect(url_for("jobs.job_details", job_id=job.id))

    seeker = current_user.seeker_profile
    if not seeker:
        flash("Please complete your job seeker profile first.", "warning")
        return redirect(url_for("seeker.profile"))

    if job.resume_required and not seeker.resume_filename:
        flash("This specific job requires a resume. Please upload one in your profile first.", "warning")
        return redirect(url_for("seeker.profile"))

    existing = Application.query.filter_by(job_id=job.id, seeker_id=seeker.id).first()
    if existing:
        flash("You have already applied for this job.", "info")
        return redirect(url_for("jobs.job_details", job_id=job.id))

    cover_note = (request.form.get("cover_note") or "").strip()
    application = Application(
        job_id=job.id,
        seeker_id=seeker.id,
        cover_note=cover_note or None,
        status="pending",
        contact_method_used="online",
    )
    db.session.add(application)
    db.session.commit()

    create_notification(
        user_id=job.employer.user_id,
        title=f"New Applicant for {job.title}",
        message=f"{current_user.full_name} applied for your job posting '{job.title}'.",
        category="application",
        link_url=f"/employer/applicants?job_id={job.id}",
    )
    log_audit(
        "application.created",
        actor_id=current_user.id,
        target_type="application",
        target_id=application.id,
        details=f"job_id={job.id}",
    )

    flash("Application submitted successfully! You can track its status from My Applications.", "success")
    return redirect(url_for("jobs.job_details", job_id=job.id))


@applications_bp.route("/jobs/<int:job_id>/save", methods=["POST"])
@login_required
@role_required("seeker")
def toggle_save_job(job_id: int):
    job = db.session.get(Job, job_id)
    if not job:
        abort(404)

    seeker = current_user.seeker_profile
    existing = SavedJob.query.filter_by(seeker_id=seeker.id, job_id=job.id).first()
    if existing:
        db.session.delete(existing)
        db.session.commit()
        flash("Removed from Saved Jobs.", "info")
    else:
        db.session.add(SavedJob(seeker_id=seeker.id, job_id=job.id))
        db.session.commit()
        flash("Job saved to your list.", "success")

    return redirect(request.referrer or url_for("jobs.job_details", job_id=job.id))


@applications_bp.route("/applications/<int:application_id>/withdraw", methods=["POST"])
@login_required
@role_required("seeker")
def withdraw_application(application_id: int):
    app_record = db.session.get(Application, application_id)
    if not app_record:
        abort(404)

    if app_record.seeker_id != current_user.seeker_profile.id:
        abort(403)

    if app_record.status in ("accepted", "rejected", "withdrawn"):
        flash(f"Cannot withdraw an application that is already {app_record.status}.", "warning")
        return redirect(url_for("seeker.applications"))

    app_record.status = "withdrawn"
    db.session.commit()
    log_audit("application.withdrawn", actor_id=current_user.id, target_type="application", target_id=app_record.id)
    flash("Your application has been withdrawn.", "info")
    return redirect(url_for("seeker.applications"))
