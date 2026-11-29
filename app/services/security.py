import re
import uuid
from functools import wraps
from pathlib import Path
from flask import abort, current_app, flash, jsonify, redirect, request, url_for
from flask_login import current_user
from werkzeug.utils import secure_filename
from app.extensions import db
from app.models import AuditLog


def role_required(*roles: str):
    """Enforce authenticated user with one of the permitted roles and non-suspended status."""

    def decorator(fn):
        @wraps(fn)
        def wrapper(*args, **kwargs):
            is_api = request.path.startswith("/api/")
            if not current_user.is_authenticated:
                if is_api:
                    return jsonify({"error": "Authentication required"}), 401
                return redirect(url_for("auth.login", next=request.full_path))

            if not current_user.can_authenticate:
                if is_api:
                    return jsonify({"error": "Account suspended or inactive"}), 403
                flash("Your account is suspended or inactive.", "danger")
                return redirect(url_for("public.home"))

            if current_user.role not in roles:
                if is_api:
                    return jsonify({"error": "Insufficient permissions"}), 403
                abort(403)
            return fn(*args, **kwargs)

        return wrapper

    return decorator


def log_audit(
    action: str,
    actor_id: int | None = None,
    target_type: str | None = None,
    target_id: int | None = None,
    details: str | None = None,
    commit: bool = True,
) -> AuditLog:
    """Record security or administrative action in audit_logs."""
    if actor_id is None and current_user and getattr(current_user, "is_authenticated", False):
        actor_id = current_user.id
    entry = AuditLog(
        actor_id=actor_id,
        action=action[:80],
        target_type=target_type,
        target_id=target_id,
        details=details,
        ip_address=request.headers.get("X-Forwarded-For", request.remote_addr or "")[:45],
        user_agent=(request.user_agent.string if request.user_agent else "")[:255],
    )
    db.session.add(entry)
    if commit:
        db.session.commit()
    return entry


def normalize_indian_phone(raw_phone: str) -> str | None:
    """Normalize Indian mobile/phone numbers and validate 10-digit mobile or STD format."""
    if not raw_phone:
        return None
    digits = re.sub(r"\D", "", raw_phone)
    if len(digits) == 12 and digits.startswith("91"):
        digits = digits[2:]
    elif len(digits) == 11 and digits.startswith("0"):
        digits = digits[1:]
    if len(digits) == 10 and digits[0] in "6789":
        return digits
    if 10 <= len(digits) <= 13:
        return digits
    return None


def save_private_file(file_storage, subdir: str, allowed_extensions: set[str]) -> tuple[str, str]:
    """Validate and store uploaded files outside static folder with randomized UUID filenames."""
    if not file_storage or not file_storage.filename:
        raise ValueError("No file selected.")

    original_name = secure_filename(file_storage.filename)
    if "." not in original_name:
        raise ValueError("File must have a valid extension.")

    ext = original_name.rsplit(".", 1)[1].lower()
    if ext not in allowed_extensions:
        allowed_str = ", ".join(sorted(allowed_extensions))
        raise ValueError(f"Unsupported file type. Allowed: {allowed_str}")

    # Peek content to ensure non-empty
    file_storage.stream.seek(0, 2)
    size = file_storage.stream.tell()
    file_storage.stream.seek(0)
    if size <= 0:
        raise ValueError("Uploaded file is empty.")
    max_len = current_app.config.get("MAX_CONTENT_LENGTH", 5 * 1024 * 1024)
    if size > max_len:
        raise ValueError("File exceeds maximum allowed size (5 MB).")

    unique_name = f"{uuid.uuid4().hex}.{ext}"
    dest_dir = Path(current_app.config["UPLOAD_FOLDER"]) / subdir
    dest_dir.mkdir(parents=True, exist_ok=True)
    file_storage.save(str(dest_dir / unique_name))
    return unique_name, original_name
