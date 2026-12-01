import hashlib
import secrets
from datetime import datetime, timedelta, timezone
from urllib.parse import urlparse
from flask import Blueprint, flash, redirect, render_template, request, session, url_for
from flask_login import current_user, login_required, login_user, logout_user
from app.extensions import db, limiter
from app.models import EmployerProfile, JobSeekerProfile, Location, PasswordResetToken, User
from app.services.notifications import create_notification
from app.services.security import log_audit, normalize_indian_phone

auth_bp = Blueprint("auth", __name__, url_prefix="/auth")


def _is_safe_redirect_url(target: str | None) -> bool:
    if not target:
        return False
    parsed = urlparse(target)
    return not parsed.netloc and not parsed.scheme and target.startswith("/")


def _handle_registration(forced_role: str | None = None, template_name: str = "auth/register.html"):
    """Shared registration handler for Job Finder (seeker) and Job Giver (employer)."""
    if current_user.is_authenticated:
        return redirect(url_for("public.dashboard_redirect"))

    states = Location.query.filter_by(level="state").order_by(Location.name.asc()).all()
    selected_role = forced_role or request.args.get("role", "seeker")
    if selected_role not in ("seeker", "employer"):
        selected_role = "seeker"

    if request.method == "POST":
        role = (forced_role or request.form.get("role") or "seeker").strip().lower()
        # Public registration can NEVER create an admin account
        if role not in ("seeker", "employer"):
            flash("Invalid account type selected.", "danger")
            return render_template(template_name, states=states, selected_role="seeker"), 400

        full_name = (request.form.get("full_name") or "").strip()
        raw_phone = (request.form.get("phone") or "").strip()
        email = (request.form.get("email") or "").strip().lower() or None
        password = request.form.get("password") or ""
        confirm_password = request.form.get("confirm_password") or ""
        consent = request.form.get("data_consent") == "on"

        phone = normalize_indian_phone(raw_phone)
        if not full_name or len(full_name) < 2:
            flash("Please enter your full name.", "danger")
            return render_template(template_name, states=states, selected_role=role), 400
        if not phone:
            flash("Please enter a valid 10-digit Indian mobile number.", "danger")
            return render_template(template_name, states=states, selected_role=role), 400
        if len(password) < 8:
            flash("Password must be at least 8 characters long.", "danger")
            return render_template(template_name, states=states, selected_role=role), 400
        if password != confirm_password:
            flash("Passwords do not match.", "danger")
            return render_template(template_name, states=states, selected_role=role), 400
        if not consent:
            flash("Please accept the Privacy Policy and Terms & Conditions to register.", "danger")
            return render_template(template_name, states=states, selected_role=role), 400

        if User.query.filter_by(phone=phone).first():
            flash("An account with this mobile number already exists.", "warning")
            return render_template(template_name, states=states, selected_role=role), 409
        if email and User.query.filter_by(email=email).first():
            flash("An account with this email address already exists.", "warning")
            return render_template(template_name, states=states, selected_role=role), 409

        # Location resolution (most specific provided)
        loc_id = (
            request.form.get("village_id")
            or request.form.get("taluk_id")
            or request.form.get("district_id")
            or request.form.get("state_id")
        )
        resolved_loc_id = int(loc_id) if loc_id and loc_id.isdigit() else None

        now = datetime.now(timezone.utc)
        user = User(
            full_name=full_name,
            phone=phone,
            email=email,
            role=role,
            preferred_language=session.get("lang", "en"),
            data_consent_given=True,
            data_consent_at=now,
        )
        user.set_password(password)
        db.session.add(user)
        db.session.flush()

        if role == "seeker":
            education_level = request.form.get("education_level") or "no_formal"
            work_preference = request.form.get("work_preference") or "any"
            profile = JobSeekerProfile(
                user_id=user.id,
                location_id=resolved_loc_id,
                education_level=education_level,
                work_preference=work_preference,
            )
            db.session.add(profile)
            welcome_msg = "Welcome to RuralConnect! Complete your skills and start applying for jobs or calling employers directly."
            dash_link = "/seeker/dashboard"
        else:
            business_name = (request.form.get("business_name") or full_name).strip()
            employer_type = request.form.get("employer_type") or "company"
            profile = EmployerProfile(
                user_id=user.id,
                business_name=business_name,
                employer_type=employer_type,
                contact_person=full_name,
                contact_phone=phone,
                email=email,
                location_id=resolved_loc_id,
            )
            db.session.add(profile)
            welcome_msg = "Welcome to RuralConnect! Submit verification details to build trust and post your first job vacancy."
            dash_link = "/employer/dashboard"

        db.session.commit()
        create_notification(
            user_id=user.id,
            title="Welcome to RuralConnect",
            message=welcome_msg,
            category="system",
            link_url=dash_link,
        )
        log_audit("auth.register", actor_id=user.id, target_type="user", target_id=user.id, details=f"role={role}")

        login_user(user)
        session["lang"] = user.preferred_language
        flash("Account created successfully! Welcome to RuralConnect.", "success")
        return redirect(url_for("public.dashboard_redirect"))

    return render_template(template_name, states=states, selected_role=selected_role)


@auth_bp.route("/register", methods=["GET", "POST"])
@limiter.limit("10 per minute")
def register():
    if current_user.is_authenticated:
        return redirect(url_for("public.dashboard_redirect"))

    if request.method == "GET":
        role_param = (request.args.get("role") or "").strip().lower()
        if role_param == "seeker":
            return redirect(url_for("auth.register_job_finder"))
        if role_param == "employer":
            return redirect(url_for("auth.register_job_giver"))
        return render_template("auth/register_choice.html")

    return _handle_registration(forced_role=None, template_name="auth/register.html")


@auth_bp.route("/register/job-finder", methods=["GET", "POST"])
@limiter.limit("10 per minute")
def register_job_finder():
    """Dedicated Job Finder (Job Seeker) registration page."""
    return _handle_registration(forced_role="seeker", template_name="auth/register_finder.html")


@auth_bp.route("/register/job-giver", methods=["GET", "POST"])
@limiter.limit("10 per minute")
def register_job_giver():
    """Dedicated Job Giver (Employer) registration page."""
    return _handle_registration(forced_role="employer", template_name="auth/register_giver.html")


@auth_bp.route("/login", methods=["GET", "POST"])
@limiter.limit("12 per minute")
def login():
    if current_user.is_authenticated:
        return redirect(url_for("public.dashboard_redirect"))

    if request.method == "POST":
        identifier = (request.form.get("identifier") or "").strip()
        password = request.form.get("password") or ""
        remember = request.form.get("remember_me") == "on"

        user = None
        norm_phone = normalize_indian_phone(identifier)
        if norm_phone:
            user = User.query.filter_by(phone=norm_phone).first()
        if not user and "@" in identifier:
            user = User.query.filter_by(email=identifier.lower()).first()

        if not user or not user.check_password(password):
            log_audit("auth.login_failed", details=f"identifier={identifier[:40]}")
            flash("Invalid mobile number/email or password.", "danger")
            return render_template("auth/login.html"), 401

        if not user.can_authenticate:
            flash(
                f"Your account is suspended or inactive. {user.suspension_reason or 'Contact support for assistance.'}",
                "danger",
            )
            return render_template("auth/login.html"), 403

        user.last_login_at = datetime.now(timezone.utc)
        db.session.commit()
        login_user(user, remember=remember)
        session["lang"] = user.preferred_language or "en"
        log_audit("auth.login_success", actor_id=user.id, target_type="user", target_id=user.id)

        next_url = request.args.get("next") or request.form.get("next")
        if _is_safe_redirect_url(next_url):
            return redirect(next_url)
        return redirect(url_for("public.dashboard_redirect"))

    return render_template("auth/login.html")


@auth_bp.route("/logout", methods=["POST"])
@login_required
def logout():
    uid = current_user.id
    log_audit("auth.logout", actor_id=uid, target_type="user", target_id=uid)
    logout_user()
    flash("You have been logged out safely.", "info")
    return redirect(url_for("public.home"))


@auth_bp.route("/forgot-password", methods=["GET", "POST"])
@limiter.limit("5 per minute")
def forgot_password():
    """Generate a time-limited password reset token (displayed for local testing when SMTP is unconfigured)."""
    reset_link = None
    if request.method == "POST":
        identifier = (request.form.get("identifier") or "").strip()
        norm_phone = normalize_indian_phone(identifier)
        user = None
        if norm_phone:
            user = User.query.filter_by(phone=norm_phone).first()
        elif "@" in identifier:
            user = User.query.filter_by(email=identifier.lower()).first()

        if user:
            raw_token = secrets.token_urlsafe(32)
            token_hash = hashlib.sha256(raw_token.encode()).hexdigest()
            prt = PasswordResetToken(
                user_id=user.id,
                token_hash=token_hash,
                expires_at=datetime.now(timezone.utc) + timedelta(minutes=30),
            )
            db.session.add(prt)
            db.session.commit()
            log_audit("auth.password_reset_requested", actor_id=user.id, target_type="user", target_id=user.id)
            # Without external paid SMS/email gateway configured, only show diagnostic link in DEBUG mode
            from flask import current_app
            if current_app.config.get("DEBUG"):
                reset_link = url_for("auth.reset_password", token=raw_token, _external=False)

        flash(
            "If an account matches those details, password reset instructions have been prepared.",
            "info",
        )
    return render_template("auth/forgot_password.html", reset_link=reset_link)


@auth_bp.route("/reset-password/<token>", methods=["GET", "POST"])
@limiter.limit("10 per minute")
def reset_password(token: str):
    token_hash = hashlib.sha256(token.encode()).hexdigest()
    prt = PasswordResetToken.query.filter_by(token_hash=token_hash).first()
    now = datetime.now(timezone.utc)
    if not prt or prt.used_at is not None:
        flash("This password reset link is invalid or has already been used.", "danger")
        return redirect(url_for("auth.login"))
    exp = prt.expires_at
    if exp.tzinfo is None:
        exp = exp.replace(tzinfo=timezone.utc)
    if exp < now:
        flash("This password reset link has expired.", "danger")
        return redirect(url_for("auth.forgot_password"))

    if request.method == "POST":
        password = request.form.get("password") or ""
        confirm = request.form.get("confirm_password") or ""
        if len(password) < 8 or password != confirm:
            flash("Passwords must match and be at least 8 characters.", "danger")
            return render_template("auth/reset_password.html", token=token), 400
        prt.user.set_password(password)
        prt.used_at = now
        db.session.commit()
        log_audit("auth.password_reset_completed", actor_id=prt.user_id, target_type="user", target_id=prt.user_id)
        flash("Your password has been updated. Please log in.", "success")
        return redirect(url_for("auth.login"))

    return render_template("auth/reset_password.html", token=token)
