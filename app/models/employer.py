from app.extensions import db
from app.models.user import utcnow


class EmployerProfile(db.Model):
    """Employer entity supporting companies, shops, contractors, farmers, factories, hotels, and individuals."""

    __tablename__ = "employer_profiles"

    EMPLOYER_TYPES = [
        ("company", "Registered Company"),
        ("shop", "Shop / Retail Store"),
        ("contractor", "Contractor"),
        ("farmer", "Farmer / Agriculture"),
        ("factory", "Factory / Manufacturing"),
        ("hotel", "Hotel / Restaurant"),
        ("individual", "Individual Employer"),
        ("other", "Other Legitimate Entity"),
    ]

    id = db.Column(db.Integer, primary_key=True)
    user_id = db.Column(
        db.Integer, db.ForeignKey("users.id", ondelete="CASCADE"), unique=True, nullable=False
    )
    business_name = db.Column(db.String(160), nullable=False, index=True)
    employer_type = db.Column(db.String(30), nullable=False, default="company")
    description = db.Column(db.Text, nullable=True)

    contact_person = db.Column(db.String(120), nullable=True)
    contact_phone = db.Column(db.String(20), nullable=False)
    show_phone_publicly = db.Column(db.Boolean, nullable=False, default=True)
    email = db.Column(db.String(150), nullable=True)
    website = db.Column(db.String(255), nullable=True)

    location_id = db.Column(
        db.Integer, db.ForeignKey("locations.id", ondelete="SET NULL"), nullable=True, index=True
    )
    address = db.Column(db.String(255), nullable=True)
    gst_or_reg_number = db.Column(db.String(60), nullable=True)
    logo_filename = db.Column(db.String(255), nullable=True)

    is_verified = db.Column(db.Boolean, nullable=False, default=False, index=True)
    verification_status = db.Column(
        db.String(20), nullable=False, default="unverified", index=True
    )  # unverified, pending, approved, rejected
    verified_at = db.Column(db.DateTime(timezone=True), nullable=True)

    created_at = db.Column(db.DateTime(timezone=True), nullable=False, default=utcnow)
    updated_at = db.Column(
        db.DateTime(timezone=True), nullable=False, default=utcnow, onupdate=utcnow
    )

    user = db.relationship("User", back_populates="employer_profile")
    location = db.relationship("Location")
    jobs = db.relationship(
        "Job", back_populates="employer", lazy="dynamic", cascade="all, delete-orphan"
    )
    verifications = db.relationship(
        "EmployerVerification",
        back_populates="employer",
        lazy="dynamic",
        cascade="all, delete-orphan",
    )

    @property
    def employer_type_label(self) -> str:
        return dict(self.EMPLOYER_TYPES).get(self.employer_type, self.employer_type)

    def to_dict(self) -> dict:
        return {
            "id": self.id,
            "business_name": self.business_name,
            "employer_type": self.employer_type,
            "employer_type_label": self.employer_type_label,
            "is_verified": self.is_verified,
            "verification_status": self.verification_status,
            "location": self.location.display_label() if self.location else self.address,
        }


class EmployerVerification(db.Model):
    """Verification documents and admin review records for employers."""

    __tablename__ = "employer_verifications"

    DOCUMENT_TYPES = [
        ("gst_certificate", "GST Registration Certificate"),
        ("trade_license", "Shop & Establishment / Trade License"),
        ("pan_card", "Business / Proprietor PAN"),
        ("udyam_msme", "Udyam / MSME Certificate"),
        ("panchayat_letter", "Gram Panchayat / Local Authority Letter"),
        ("aadhaar_masked", "Masked Aadhaar (Last 4 digits only)"),
        ("other", "Other Supporting Document"),
    ]

    id = db.Column(db.Integer, primary_key=True)
    employer_id = db.Column(
        db.Integer,
        db.ForeignKey("employer_profiles.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    document_type = db.Column(db.String(50), nullable=False)
    document_number_masked = db.Column(db.String(60), nullable=True)
    document_filename = db.Column(db.String(255), nullable=False)
    notes = db.Column(db.Text, nullable=True)
    status = db.Column(
        db.String(20), nullable=False, default="pending", index=True
    )  # pending, approved, rejected
    reviewed_by_id = db.Column(
        db.Integer, db.ForeignKey("users.id", ondelete="SET NULL"), nullable=True
    )
    reviewer_notes = db.Column(db.Text, nullable=True)
    submitted_at = db.Column(db.DateTime(timezone=True), nullable=False, default=utcnow)
    reviewed_at = db.Column(db.DateTime(timezone=True), nullable=True)

    employer = db.relationship("EmployerProfile", back_populates="verifications")
    reviewed_by = db.relationship("User")
