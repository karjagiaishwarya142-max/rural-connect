import re
from datetime import datetime, timezone
from flask import Blueprint, abort, flash, redirect, render_template, request, session, url_for
from flask_login import current_user, login_required, login_user
from app.extensions import db, limiter
from app.models import (
    Application,
    AuditLog,
    Complaint,
    ContactMessage,
    EmployerProfile,
    EmployerVerification,
    Job,
    JobCategory,
    Skill,
    User,
)
from app.services.notifications import create_notification
from app.services.security import log_audit, normalize_indian_phone, role_required
from app.services.translation import get_language_registry
from app.services.verification import review_verification

admin_bp = Blueprint("admin", __name__, url_prefix="/admin")


@admin_bp.route("/login", methods=["GET", "POST"])
@limiter.limit("10 per minute")
def login():
    if current_user.is_authenticated:
        if current_user.role == "admin":
            return redirect(url_for("admin.dashboard"))
        abort(403)

    if request.method == "POST":
        identifier = (request.form.get("identifier") or "").strip()
        password = request.form.get("password") or ""

        user = None
        norm_phone = normalize_indian_phone(identifier)
        if norm_phone:
            user = User.query.filter_by(phone=norm_phone, role="admin").first()
        if not user and "@" in identifier:
            user = User.query.filter_by(email=identifier.lower(), role="admin").first()

        if not user or not user.check_password(password) or not user.can_authenticate:
            log_audit("admin.login_failed", details=f"identifier={identifier[:40]}")
            flash("Invalid administrator credentials.", "danger")
            return render_template("admin/login.html"), 401

        user.last_login_at = datetime.now(timezone.utc)
        db.session.commit()
        login_user(user)
        session["lang"] = user.preferred_language or "en"
        log_audit("admin.login_success", actor_id=user.id, target_type="user", target_id=user.id)
        return redirect(url_for("admin.dashboard"))

    return render_template("admin/login.html")


@admin_bp.route("/dashboard")
@login_required
@role_required("admin")
def dashboard():
    stats = {
        "total_users": User.query.count(),
        "seekers": User.query.filter_by(role="seeker").count(),
        "employers": User.query.filter_by(role="employer").count(),
        "verified_employers": EmployerProfile.query.filter_by(is_verified=True).count(),
        "active_jobs": Job.query.filter_by(status="active", moderation_status="approved").count(),
        "daily_wage_jobs": Job.query.filter_by(status="active", is_daily_wage=True).count(),
        "applications": Application.query.count(),
        "pending_verifications": EmployerVerification.query.filter_by(status="pending").count(),
        "open_complaints": Complaint.query.filter_by(status="open").count(),
        "contact_messages": ContactMessage.query.filter_by(is_resolved=False).count(),
    }
    recent_logs = AuditLog.query.order_by(AuditLog.created_at.desc()).limit(10).all()
    pending_verifications = (
        EmployerVerification.query.filter_by(status="pending")
        .order_by(EmployerVerification.submitted_at.asc())
        .limit(5)
        .all()
    )
    return render_template(
        "admin/dashboard.html",
        stats=stats,
        recent_logs=recent_logs,
        pending_verifications=pending_verifications,
    )


@admin_bp.route("/users", methods=["GET", "POST"])
@login_required
@role_required("admin")
def users():
    if request.method == "POST":
        user_id = request.form.get("user_id", type=int)
        action = request.form.get("action")
        target = db.session.get(User, user_id)
        if not target or target.role == "admin":
            flash("Cannot modify that account.", "warning")
            return redirect(url_for("admin.users"))

        if action == "suspend":
            target.is_suspended = True
            target.suspension_reason = (request.form.get("reason") or "Suspended by administrator").strip()
            log_audit("admin.user_suspended", actor_id=current_user.id, target_type="user", target_id=target.id, details=target.suspension_reason)
            flash(f"User {target.full_name} suspended.", "warning")
        elif action == "unsuspend":
            target.is_suspended = False
            target.suspension_reason = None
            log_audit("admin.user_unsuspended", actor_id=current_user.id, target_type="user", target_id=target.id)
            flash(f"User {target.full_name} reactivated.", "success")
        db.session.commit()
        return redirect(url_for("admin.users"))

    role_filter = request.args.get("role", "")
    query = User.query
    if role_filter:
        query = query.filter_by(role=role_filter)
    users_list = query.order_by(User.created_at.desc()).all()
    return render_template("admin/users.html", users=users_list, role_filter=role_filter)


@admin_bp.route("/employers")
@login_required
@role_required("admin")
def employers():
    status_filter = request.args.get("status", "")
    query = EmployerProfile.query
    if status_filter:
        query = query.filter_by(verification_status=status_filter)
    employers_list = query.order_by(EmployerProfile.created_at.desc()).all()
    return render_template("admin/employers.html", employers=employers_list, status_filter=status_filter)


@admin_bp.route("/verifications", methods=["GET", "POST"])
@login_required
@role_required("admin")
def verifications():
    if request.method == "POST":
        ver_id = request.form.get("verification_id", type=int)
        decision = request.form.get("decision")
        notes = request.form.get("reviewer_notes")
        ver = db.session.get(EmployerVerification, ver_id)
        if not ver:
            abort(404)
        review_verification(ver, current_user.id, decision, notes)
        flash(f"Verification request #{ver.id} marked as {decision}.", "success")
        return redirect(url_for("admin.verifications"))

    status_filter = request.args.get("status", "pending")
    query = EmployerVerification.query
    if status_filter and status_filter != "all":
        query = query.filter_by(status=status_filter)
    items = query.order_by(EmployerVerification.submitted_at.desc()).all()
    return render_template("admin/verifications.html", verifications=items, status_filter=status_filter)


@admin_bp.route("/jobs", methods=["GET", "POST"])
@login_required
@role_required("admin")
def moderate_jobs():
    if request.method == "POST":
        job_id = request.form.get("job_id", type=int)
        action = request.form.get("action")
        notes = (request.form.get("moderation_notes") or "").strip()
        job = db.session.get(Job, job_id)
        if not job:
            abort(404)

        if action == "approve":
            job.moderation_status = "approved"
            job.moderation_notes = notes or None
        elif action == "flag":
            job.moderation_status = "flagged"
            job.moderation_notes = notes or "Flagged for review"
        elif action == "remove":
            job.moderation_status = "removed"
            job.status = "removed"
            job.moderation_notes = notes or "Removed by moderator"
            create_notification(
                user_id=job.employer.user_id,
                title=f"Job Listing Removed: {job.title}",
                message=f"Reason: {job.moderation_notes}",
                category="moderation",
            )
        db.session.commit()
        log_audit(f"admin.job_{action}", actor_id=current_user.id, target_type="job", target_id=job.id, details=notes)
        flash(f"Job #{job.id} updated ({action}).", "info")
        return redirect(url_for("admin.moderate_jobs"))

    jobs = Job.query.order_by(Job.created_at.desc()).all()
    return render_template("admin/jobs.html", jobs=jobs)


@admin_bp.route("/categories", methods=["GET", "POST"])
@login_required
@role_required("admin")
def categories():
    if request.method == "POST":
        name = (request.form.get("name") or "").strip()
        desc = (request.form.get("description") or "").strip()
        icon = (request.form.get("icon") or "bi-briefcase").strip()
        is_dw = request.form.get("is_daily_wage") == "on"
        if name:
            slug = re.sub(r"[^a-z0-9]+", "-", name.lower()).strip("-")
            if not JobCategory.query.filter_by(slug=slug).first():
                db.session.add(
                    JobCategory(name=name, slug=slug, description=desc, icon=icon, is_daily_wage=is_dw)
                )
                db.session.commit()
                log_audit("admin.category_created", actor_id=current_user.id, details=name)
                flash("Job category added.", "success")
            else:
                flash("Category already exists.", "warning")
        return redirect(url_for("admin.categories"))

    cats = JobCategory.query.order_by(JobCategory.display_order.asc(), JobCategory.name.asc()).all()
    return render_template("admin/categories.html", categories=cats)


@admin_bp.route("/skills", methods=["GET", "POST"])
@login_required
@role_required("admin")
def skills():
    if request.method == "POST":
        name = (request.form.get("name") or "").strip()
        hint = (request.form.get("category_hint") or "").strip()
        if name:
            slug = re.sub(r"[^a-z0-9]+", "-", name.lower()).strip("-")
            if not Skill.query.filter_by(slug=slug).first():
                db.session.add(Skill(name=name, slug=slug, category_hint=hint or None))
                db.session.commit()
                log_audit("admin.skill_created", actor_id=current_user.id, details=name)
                flash("Skill added.", "success")
            else:
                flash("Skill already exists.", "warning")
        return redirect(url_for("admin.skills"))

    skills_list = Skill.query.order_by(Skill.name.asc()).all()
    return render_template("admin/skills.html", skills=skills_list)


@admin_bp.route("/languages")
@login_required
@role_required("admin")
def languages():
    registry = get_language_registry()
    return render_template("admin/languages.html", languages=registry)


@admin_bp.route("/complaints", methods=["GET", "POST"])
@login_required
@role_required("admin")
def complaints():
    if request.method == "POST":
        comp_id = request.form.get("complaint_id", type=int)
        status = request.form.get("status")
        notes = (request.form.get("admin_notes") or "").strip()
        comp = db.session.get(Complaint, comp_id)
        if not comp:
            abort(404)
        if status in ("open", "under_review", "resolved", "dismissed"):
            comp.status = status
            comp.admin_notes = notes or comp.admin_notes
            comp.resolved_by_id = current_user.id
            db.session.commit()
            log_audit("admin.complaint_updated", actor_id=current_user.id, target_type="complaint", target_id=comp.id, details=status)
            flash("Complaint status updated.", "success")
        return redirect(url_for("admin.complaints"))

    items = Complaint.query.order_by(Complaint.created_at.desc()).all()
    return render_template("admin/complaints.html", complaints=items)


@admin_bp.route("/analytics")
@login_required
@role_required("admin")
def analytics():
    # Real aggregated metrics from database
    categories_breakdown = []
    for cat in JobCategory.query.order_by(JobCategory.display_order.asc()).all():
        cnt = cat.jobs.filter_by(status="active").count()
        if cnt > 0:
            categories_breakdown.append({"name": cat.name, "count": cnt, "is_daily_wage": cat.is_daily_wage})

    app_status_breakdown = {}
    for code, label in Application.STATUSES:
        app_status_breakdown[label] = Application.query.filter_by(status=code).count()

    return render_template(
        "admin/analytics.html",
        categories_breakdown=categories_breakdown,
        app_status_breakdown=app_status_breakdown,
        total_jobs=Job.query.count(),
        total_apps=Application.query.count(),
        total_users=User.query.count(),
    )


@admin_bp.route("/audit-logs")
@login_required
@role_required("admin")
def audit_logs():
    logs = AuditLog.query.order_by(AuditLog.created_at.desc()).limit(150).all()
    return render_template("admin/audit_logs.html", logs=logs)
