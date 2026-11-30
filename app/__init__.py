import logging
import os
import sys
from pathlib import Path
from urllib.parse import urlencode
from flask import Flask, jsonify, render_template, request
from flask_login import current_user
from flask_migrate import upgrade as alembic_upgrade
from sqlalchemy import inspect as sa_inspect
from config import config_by_name
from app.extensions import csrf, db, limiter, login_manager, migrate
from app.models import JobCategory, User
from app.services.notifications import get_unread_count
from app.services.seeding import seed_all
from app.services.translation import (
    get_active_starter_languages,
    get_current_language,
    get_language_registry,
    translate,
)


def create_app(config_name: str | None = None) -> Flask:
    """Application factory for RuralConnect."""
    env_name = config_name or os.environ.get("FLASK_ENV", "development")
    cfg = config_by_name.get(env_name, config_by_name["development"])

    app = Flask(__name__, instance_relative_config=True)
    app.config.from_object(cfg)

    if env_name == "production":
        if not app.config.get("SECRET_KEY") or app.config["SECRET_KEY"].startswith("dev-"):
            raise RuntimeError("SECRET_KEY must be set in production.")
        db_uri = app.config.get("SQLALCHEMY_DATABASE_URI") or ""
        if not db_uri or db_uri.startswith("sqlite"):
            raise RuntimeError("Production requires a valid PostgreSQL DATABASE_URL.")

    Path(app.instance_path).mkdir(parents=True, exist_ok=True)
    Path(app.config["UPLOAD_FOLDER"]).mkdir(parents=True, exist_ok=True)

    _configure_logging(app)

    # Initialize extensions
    db.init_app(app)
    migrate.init_app(app, db)
    login_manager.init_app(app)
    csrf.init_app(app)
    limiter.init_app(app)

    @login_manager.user_loader
    def load_user(user_id: str):
        if user_id and user_id.isdigit():
            return db.session.get(User, int(user_id))
        return None

    # Register Blueprints
    from app.routes.public import public_bp
    from app.routes.auth import auth_bp
    from app.routes.jobs import jobs_bp
    from app.routes.applications import applications_bp
    from app.routes.seeker import seeker_bp
    from app.routes.employer import employer_bp
    from app.routes.admin import admin_bp
    from app.routes.api import api_bp

    app.register_blueprint(public_bp)
    app.register_blueprint(auth_bp)
    app.register_blueprint(jobs_bp)
    app.register_blueprint(applications_bp)
    app.register_blueprint(seeker_bp)
    app.register_blueprint(employer_bp)
    app.register_blueprint(admin_bp)
    app.register_blueprint(api_bp)

    # Template context & helpers
    @app.context_processor
    def inject_globals():
        lang = get_current_language()
        unread = 0
        if current_user.is_authenticated:
            unread = get_unread_count(current_user.id)

        def lang_switch_url(target_lang: str) -> str:
            # Preserve path and existing search filters when changing language
            path = request.path or "/"
            args = request.args.to_dict(flat=False)
            args.pop("lang", None)
            qs = urlencode(args, doseq=True)
            next_full = f"{path}?{qs}" if qs else path
            return f"/set-language/{target_lang}?{urlencode({'next': next_full})}"

        return {
            "t": lambda key, **kw: translate(key, lang=lang, **kw),
            "current_lang": lang,
            "starter_languages": get_active_starter_languages(),
            "all_languages": get_language_registry(),
            "lang_switch_url": lang_switch_url,
            "unread_notifications_count": unread,
        }

    # Security response headers
    @app.after_request
    def apply_security_headers(response):
        response.headers.setdefault("X-Content-Type-Options", "nosniff")
        response.headers.setdefault("X-Frame-Options", "SAMEORIGIN")
        response.headers.setdefault("Referrer-Policy", "strict-origin-when-cross-origin")
        return response

    # Error handlers
    @app.errorhandler(403)
    def forbidden(e):
        if request.path.startswith("/api/"):
            return jsonify({"error": "Forbidden"}), 403
        return render_template("pages/error.html", code=403, title="Access Denied", message="You do not have permission to view this page."), 403

    @app.errorhandler(404)
    def not_found(e):
        if request.path.startswith("/api/"):
            return jsonify({"error": "Not found"}), 404
        return render_template("pages/error.html", code=404, title="Page Not Found", message="The page or listing you requested could not be found."), 404

    @app.errorhandler(429)
    def ratelimit_exceeded(e):
        if request.path.startswith("/api/"):
            return jsonify({"error": "Too many requests. Please slow down."}), 429
        return render_template("pages/error.html", code=429, title="Too Many Requests", message="Please wait a moment before trying again."), 429

    @app.errorhandler(500)
    def internal_error(e):
        db.session.rollback()
        if request.path.startswith("/api/"):
            return jsonify({"error": "Internal server error"}), 500
        return render_template("pages/error.html", code=500, title="Something Went Wrong", message="An unexpected error occurred. Please try again shortly."), 500

    _register_cli(app)

    # On Render (or when AUTO_MIGRATE=1), safely run Alembic upgrade + initial seed on a fresh DB.
    if (
        env_name != "testing"
        and "db" not in sys.argv
        and (os.environ.get("RENDER") == "true" or os.environ.get("AUTO_MIGRATE") == "1")
    ):
        _ensure_schema_and_seed(app)

    return app


def _ensure_schema_and_seed(app: Flask) -> None:
    """Safely apply pending Alembic migrations and initial seed data without dropping tables."""
    migrations_dir = str(Path(__file__).resolve().parent.parent / "migrations")
    with app.app_context():
        try:
            inspector = sa_inspect(db.engine)
            if not inspector.has_table("job_categories"):
                app.logger.info("Fresh database detected; running Alembic db upgrade...")
                alembic_upgrade(directory=migrations_dir)
            if sa_inspect(db.engine).has_table("job_categories") and JobCategory.query.first() is None:
                app.logger.info("Seeding initial All-India locations, categories, and skills...")
                seed_all()
        except Exception as exc:
            db.session.rollback()
            app.logger.warning("Startup migration/seed check encountered an error: %s", exc)


_wsgi_app = None


def __getattr__(name: str):
    """Support `gunicorn app:app` as well as `gunicorn run:app` lazily."""
    global _wsgi_app
    if name == "app":
        if _wsgi_app is None:
            _wsgi_app = create_app()
        return _wsgi_app
    raise AttributeError(f"module {__name__!r} has no attribute {name!r}")


def _configure_logging(app: Flask) -> None:
    level = logging.DEBUG if app.config.get("DEBUG") else logging.INFO
    logging.basicConfig(
        level=level,
        format="%(asctime)s [%(levelname)s] %(name)s: %(message)s",
    )


def _register_cli(app: Flask) -> None:
    import click
    from getpass import getpass
    from app.services.security import normalize_indian_phone

    @app.cli.command("seed-db")
    def seed_db_command():
        """Seed All-India locations, job categories, and skills."""
        result = seed_all()
        click.echo(f"Seeded successfully: {result}")

    @app.cli.command("create-admin")
    def create_admin_command():
        """Create an administrator account securely via CLI (never via public registration)."""
        full_name = os.environ.get("ADMIN_NAME") or click.prompt("Administrator Full Name")
        raw_phone = os.environ.get("ADMIN_PHONE") or click.prompt("Administrator 10-digit Mobile")
        email = os.environ.get("ADMIN_EMAIL") or click.prompt("Administrator Email", default="", show_default=False)
        password = os.environ.get("ADMIN_PASSWORD") or getpass("Administrator Password (min 8 chars): ")

        phone = normalize_indian_phone(raw_phone)
        if not phone:
            raise click.ClickException("Invalid 10-digit Indian mobile number.")
        if len(password) < 8:
            raise click.ClickException("Password must be at least 8 characters.")
        if User.query.filter_by(phone=phone).first():
            raise click.ClickException("User with this phone already exists.")

        admin = User(
            full_name=full_name.strip(),
            phone=phone,
            email=email.strip().lower() or None,
            role="admin",
            data_consent_given=True,
        )
        admin.set_password(password)
        db.session.add(admin)
        db.session.commit()
        click.echo(f"Admin account created for {admin.full_name} ({admin.phone}).")
