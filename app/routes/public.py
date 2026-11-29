from datetime import datetime, timezone
from pathlib import Path
from urllib.parse import urlparse
from flask import (
    Blueprint,
    abort,
    current_app,
    flash,
    jsonify,
    redirect,
    render_template,
    request,
    send_from_directory,
    session,
    url_for,
)
from flask_login import current_user, login_required
from sqlalchemy import or_, text
from app.extensions import db
from app.models import (
    Application,
    ContactMessage,
    EmployerVerification,
    Job,
    JobCategory,
    JobSeekerProfile,
    Location,
)
from app.services.translation import get_language_registry, get_supported_codes

public_bp = Blueprint("public", __name__)


@public_bp.route("/")
def home():
    now = datetime.now(timezone.utc)
    active_filter = [
        Job.status == "active",
        Job.moderation_status == "approved",
        or_(Job.expires_at.is_(None), Job.expires_at >= now),
    ]

    popular_categories = (
        JobCategory.query.filter_by(is_active=True)
        .order_by(JobCategory.display_order.asc())
        .limit(8)
        .all()
    )
    daily_wage_jobs = (
        Job.query.filter(*active_filter, Job.is_daily_wage.is_(True))
        .order_by(Job.created_at.desc())
        .limit(4)
        .all()
    )
    latest_jobs = (
        Job.query.filter(*active_filter)
        .order_by(Job.created_at.desc())
        .limit(6)
        .all()
    )
    states = Location.query.filter_by(level="state").order_by(Location.name.asc()).all()

    # Real database metrics only (never fabricated)
    live_stats = {
        "active_jobs": Job.query.filter(*active_filter).count(),
        "daily_wage_jobs": Job.query.filter(*active_filter, Job.is_daily_wage.is_(True)).count(),
        "categories": JobCategory.query.filter_by(is_active=True).count(),
        "states_covered": len(states),
    }

    return render_template(
        "home.html",
        popular_categories=popular_categories,
        daily_wage_jobs=daily_wage_jobs,
        latest_jobs=latest_jobs,
        states=states,
        live_stats=live_stats,
    )


@public_bp.route("/dashboard")
@login_required
def dashboard_redirect():
    if current_user.role == "admin":
        return redirect(url_for("admin.dashboard"))
    if current_user.role == "employer":
        return redirect(url_for("employer.dashboard"))
    return redirect(url_for("seeker.dashboard"))


@public_bp.route("/set-language/<lang_code>")
def set_language(lang_code: str):
    """Persist language preference while preserving current page and search query filters."""
    if lang_code in get_supported_codes():
        session["lang"] = lang_code
        if current_user.is_authenticated:
            current_user.preferred_language = lang_code
            db.session.commit()

    next_url = request.args.get("next")
    if next_url:
        parsed = urlparse(next_url)
        if not parsed.netloc and not parsed.scheme and next_url.startswith("/"):
            return redirect(next_url)
    return redirect(request.referrer or url_for("public.home"))


@public_bp.route("/languages")
def languages_page():
    registry = get_language_registry()
    return render_template("pages/languages.html", languages=registry)


@public_bp.route("/about")
def about():
    return render_template("pages/about.html")


@public_bp.route("/help")
def help_centre():
    return render_template("pages/help.html")


@public_bp.route("/privacy")
def privacy():
    return render_template("pages/privacy.html")


@public_bp.route("/terms")
def terms():
    return render_template("pages/terms.html")


@public_bp.route("/contact", methods=["GET", "POST"])
def contact():
    if request.method == "POST":
        name = (request.form.get("name") or "").strip()
        phone = (request.form.get("phone") or "").strip()
        email = (request.form.get("email") or "").strip()
        subject = (request.form.get("subject") or "").strip()
        message = (request.form.get("message") or "").strip()

        if not name or not subject or not message:
            flash("Please fill in your name, subject, and message.", "danger")
            return render_template("pages/contact.html"), 400

        msg = ContactMessage(
            name=name[:120],
            phone=phone[:20] or None,
            email=email[:150] or None,
            subject=subject[:150],
            message=message,
        )
        db.session.add(msg)
        db.session.commit()
        flash("Thank you for contacting RuralConnect. Your message has been received.", "success")
        return redirect(url_for("public.contact"))

    return render_template("pages/contact.html")


@public_bp.route("/files/<subdir>/<filename>")
@login_required
def serve_private_file(subdir: str, filename: str):
    """Serve private resumes, photos, and verification documents only to authorized users."""
    if subdir not in ("resumes", "photos", "verifications"):
        abort(404)

    # Authorization checks per document type
    if subdir == "resumes":
        profile = JobSeekerProfile.query.filter_by(resume_filename=filename).first_or_404()
        allowed = current_user.role == "admin" or profile.user_id == current_user.id
        if not allowed and current_user.role == "employer" and current_user.employer_profile:
            # Employer may view resume only if seeker applied to one of their jobs
            applied = (
                Application.query.join(Application.job)
                .filter(
                    Application.seeker_id == profile.id,
                    Job.employer_id == current_user.employer_profile.id,
                )
                .first()
            )
            allowed = applied is not None
        if not allowed:
            abort(403)
    elif subdir == "verifications":
        ver = EmployerVerification.query.filter_by(document_filename=filename).first_or_404()
        allowed = (
            current_user.role == "admin"
            or (
                current_user.employer_profile
                and ver.employer_id == current_user.employer_profile.id
            )
        )
        if not allowed:
            abort(403)
    elif subdir == "photos":
        profile = JobSeekerProfile.query.filter_by(photo_filename=filename).first_or_404()
        if not (
            current_user.role == "admin"
            or profile.user_id == current_user.id
            or current_user.role == "employer"
        ):
            abort(403)

    target_dir = Path(current_app.config["UPLOAD_FOLDER"]) / subdir
    return send_from_directory(str(target_dir), filename, as_attachment=(subdir == "verifications"))


@public_bp.route("/health")
def health():
    """Render health check endpoint verifying app and database connectivity without leaking secrets."""
    try:
        db.session.execute(text("SELECT 1"))
        return jsonify({"status": "healthy", "database": "connected"}), 200
    except Exception:
        return jsonify({"status": "unhealthy", "database": "disconnected"}), 503
