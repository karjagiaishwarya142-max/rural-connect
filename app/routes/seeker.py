from datetime import datetime, timezone
from flask import Blueprint, current_app, flash, redirect, render_template, request, session, url_for
from flask_login import current_user, login_required, logout_user
from app.extensions import db
from app.models import (
    Application,
    Job,
    JobCategory,
    JobSeekerProfile,
    Location,
    Notification,
    SavedJob,
    Skill,
)
from app.services.notifications import mark_all_read
from app.services.security import log_audit, role_required, save_private_file
from app.services.translation import get_language_registry

seeker_bp = Blueprint("seeker", __name__, url_prefix="/seeker")


@seeker_bp.route("/dashboard")
@login_required
@role_required("seeker")
def dashboard():
    seeker = current_user.seeker_profile
    apps_query = Application.query.filter_by(seeker_id=seeker.id)
    total_apps = apps_query.count()
    shortlisted_apps = apps_query.filter(Application.status.in_(["shortlisted", "accepted"])).count()
    saved_count = SavedJob.query.filter_by(seeker_id=seeker.id).count()
    unread_notifs = Notification.query.filter_by(user_id=current_user.id, is_read=False).count()

    recent_applications = (
        apps_query.order_by(Application.applied_at.desc()).limit(5).all()
    )
    recommended_jobs = (
        Job.query.filter(Job.status == "active", Job.moderation_status == "approved")
        .order_by(Job.created_at.desc())
        .limit(4)
        .all()
    )

    return render_template(
        "seeker/dashboard.html",
        seeker=seeker,
        total_apps=total_apps,
        shortlisted_apps=shortlisted_apps,
        saved_count=saved_count,
        unread_notifs=unread_notifs,
        recent_applications=recent_applications,
        recommended_jobs=recommended_jobs,
    )


@seeker_bp.route("/profile", methods=["GET", "POST"])
@login_required
@role_required("seeker")
def profile():
    seeker = current_user.seeker_profile
    states = Location.query.filter_by(level="state").order_by(Location.name.asc()).all()
    all_skills = Skill.query.filter_by(is_active=True).order_by(Skill.name.asc()).all()
    all_categories = JobCategory.query.filter_by(is_active=True).order_by(JobCategory.display_order.asc()).all()

    if request.method == "POST":
        full_name = (request.form.get("full_name") or "").strip()
        if full_name:
            current_user.full_name = full_name

        email = (request.form.get("email") or "").strip().lower() or None
        if email and email != current_user.email:
            from app.models import User
            if User.query.filter(User.email == email, User.id != current_user.id).first():
                flash("That email is already linked to another account.", "warning")
                return redirect(url_for("seeker.profile"))
            current_user.email = email

        seeker.education_level = request.form.get("education_level") or seeker.education_level
        seeker.experience_years = max(0, request.form.get("experience_years", 0, type=int))
        seeker.experience_summary = (request.form.get("experience_summary") or "").strip() or None
        seeker.work_preference = request.form.get("work_preference") or "any"
        seeker.salary_period = request.form.get("salary_period") or "monthly"
        seeker.expected_salary_min = request.form.get("expected_salary_min", type=int)
        seeker.expected_salary_max = request.form.get("expected_salary_max", type=int)
        seeker.bio = (request.form.get("bio") or "").strip() or None
        seeker.profile_visibility = request.form.get("profile_visibility") == "on"

        seeker.state_name = (request.form.get("state_name") or "").strip() or None
        seeker.district_name = (request.form.get("district_name") or "").strip() or None
        seeker.taluk_name = (request.form.get("taluk_name") or "").strip() or None
        seeker.village_city_name = (request.form.get("village_city_name") or "").strip() or None

        loc_id = (
            request.form.get("village_id")
            or request.form.get("taluk_id")
            or request.form.get("district_id")
            or request.form.get("state_id")
        )
        if loc_id and loc_id.isdigit():
            seeker.location_id = int(loc_id)

        selected_skill_ids = [int(sid) for sid in request.form.getlist("skills") if sid.isdigit()]
        seeker.skills = Skill.query.filter(Skill.id.in_(selected_skill_ids)).all() if selected_skill_ids else []

        selected_cats = request.form.getlist("preferred_categories")
        seeker.preferred_categories = selected_cats

        # Optional Resume upload
        resume_file = request.files.get("resume")
        if resume_file and resume_file.filename:
            try:
                stored, orig = save_private_file(
                    resume_file, "resumes", current_app.config["ALLOWED_RESUME_EXTENSIONS"]
                )
                seeker.resume_filename = stored
                seeker.resume_original_name = orig
            except ValueError as exc:
                flash(str(exc), "danger")
                return redirect(url_for("seeker.profile"))

        # Optional Profile Photo upload
        photo_file = request.files.get("photo")
        if photo_file and photo_file.filename:
            try:
                stored_photo, _ = save_private_file(
                    photo_file, "photos", current_app.config["ALLOWED_IMAGE_EXTENSIONS"]
                )
                seeker.photo_filename = stored_photo
            except ValueError as exc:
                flash(str(exc), "danger")
                return redirect(url_for("seeker.profile"))

        db.session.commit()
        log_audit("seeker.profile_updated", actor_id=current_user.id, target_type="seeker_profile", target_id=seeker.id)
        flash("Your profile has been updated.", "success")
        return redirect(url_for("seeker.profile"))

    return render_template(
        "seeker/profile.html",
        seeker=seeker,
        states=states,
        all_skills=all_skills,
        all_categories=all_categories,
        education_choices=JobSeekerProfile.EDUCATION_CHOICES,
        work_preferences=JobSeekerProfile.WORK_PREFERENCES,
    )


@seeker_bp.route("/saved-jobs")
@login_required
@role_required("seeker")
def saved_jobs():
    saved = (
        SavedJob.query.filter_by(seeker_id=current_user.seeker_profile.id)
        .order_by(SavedJob.saved_at.desc())
        .all()
    )
    return render_template("seeker/saved_jobs.html", saved_items=saved)


@seeker_bp.route("/applications")
@login_required
@role_required("seeker")
def applications():
    apps = (
        Application.query.filter_by(seeker_id=current_user.seeker_profile.id)
        .order_by(Application.applied_at.desc())
        .all()
    )
    return render_template("seeker/applications.html", applications=apps)


@seeker_bp.route("/notifications", methods=["GET", "POST"])
@login_required
@role_required("seeker")
def notifications():
    if request.method == "POST":
        mark_all_read(current_user.id)
        flash("All notifications marked as read.", "info")
        return redirect(url_for("seeker.notifications"))

    notifs = (
        Notification.query.filter_by(user_id=current_user.id)
        .order_by(Notification.created_at.desc())
        .limit(50)
        .all()
    )
    return render_template("seeker/notifications.html", notifications=notifs)


@seeker_bp.route("/settings", methods=["GET", "POST"])
@login_required
@role_required("seeker")
def settings():
    languages = get_language_registry()
    if request.method == "POST":
        action = request.form.get("action")
        if action == "update_preferences":
            lang = request.form.get("preferred_language", "en")
            current_user.preferred_language = lang
            session["lang"] = lang
            db.session.commit()
            flash("Language and account preferences saved.", "success")
            return redirect(url_for("seeker.settings"))

        if action == "change_password":
            curr_pw = request.form.get("current_password") or ""
            new_pw = request.form.get("new_password") or ""
            conf_pw = request.form.get("confirm_password") or ""
            if not current_user.check_password(curr_pw):
                flash("Current password is incorrect.", "danger")
                return redirect(url_for("seeker.settings"))
            if len(new_pw) < 8 or new_pw != conf_pw:
                flash("New password must be at least 8 characters and match confirmation.", "danger")
                return redirect(url_for("seeker.settings"))
            current_user.set_password(new_pw)
            db.session.commit()
            log_audit("auth.password_changed", actor_id=current_user.id, target_type="user", target_id=current_user.id)
            flash("Password updated successfully.", "success")
            return redirect(url_for("seeker.settings"))

        if action == "delete_account":
            confirm_text = (request.form.get("confirm_delete") or "").strip().upper()
            if confirm_text != "DELETE":
                flash("Please type DELETE to confirm account deletion.", "warning")
                return redirect(url_for("seeker.settings"))
            uid = current_user.id
            user_obj = current_user._get_current_object()
            log_audit("seeker.account_deleted", actor_id=uid, target_type="user", target_id=uid)
            logout_user()
            db.session.delete(user_obj)
            db.session.commit()
            flash("Your account and personal data have been permanently deleted.", "info")
            return redirect(url_for("public.home"))

    return render_template("seeker/settings.html", languages=languages)
