from datetime import datetime, timezone
from flask import current_app
from app.extensions import db
from app.models import EmployerProfile, EmployerVerification
from app.services.notifications import create_notification
from app.services.security import log_audit, save_private_file


def submit_verification(
    employer: EmployerProfile,
    document_type: str,
    document_number_masked: str,
    file_storage,
    notes: str | None = None,
) -> EmployerVerification:
    """Submit verification document for an employer and mark status pending."""
    allowed = current_app.config["ALLOWED_DOC_EXTENSIONS"]
    stored_filename, _ = save_private_file(file_storage, "verifications", allowed)

    verification = EmployerVerification(
        employer_id=employer.id,
        document_type=document_type,
        document_number_masked=(document_number_masked or "").strip()[:60],
        document_filename=stored_filename,
        notes=(notes or "").strip(),
        status="pending",
    )
    employer.verification_status = "pending"
    db.session.add(verification)
    db.session.commit()

    log_audit(
        action="employer.verification_submitted",
        actor_id=employer.user_id,
        target_type="employer_verification",
        target_id=verification.id,
        details=f"Document type: {document_type}",
    )
    return verification


def review_verification(
    verification: EmployerVerification,
    admin_user_id: int,
    decision: str,
    reviewer_notes: str | None = None,
) -> EmployerVerification:
    """Admin approval or rejection of an employer verification request."""
    if decision not in ("approved", "rejected"):
        raise ValueError("Decision must be 'approved' or 'rejected'.")

    now = datetime.now(timezone.utc)
    verification.status = decision
    verification.reviewed_by_id = admin_user_id
    verification.reviewer_notes = (reviewer_notes or "").strip()
    verification.reviewed_at = now

    employer = verification.employer
    if decision == "approved":
        employer.is_verified = True
        employer.verification_status = "approved"
        employer.verified_at = now
        notif_title = "Employer Account Verified"
        notif_msg = "Your business verification has been approved. Your job listings now display a Verified Employer badge."
    else:
        employer.is_verified = False
        employer.verification_status = "rejected"
        notif_title = "Verification Needs Attention"
        notif_msg = (
            f"Your verification request was not approved. Reason: {verification.reviewer_notes or 'Please upload clearer documents.'}"
        )

    db.session.commit()

    create_notification(
        user_id=employer.user_id,
        title=notif_title,
        message=notif_msg,
        category="verification",
        link_url="/employer/verification",
    )
    log_audit(
        action=f"admin.verification_{decision}",
        actor_id=admin_user_id,
        target_type="employer_profile",
        target_id=employer.id,
        details=verification.reviewer_notes or decision,
    )
    return verification
