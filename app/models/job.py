from datetime import datetime, timezone
from app.extensions import db
from app.models.user import utcnow

job_skills = db.Table(
    "job_skills",
    db.Column(
        "job_id",
        db.Integer,
        db.ForeignKey("jobs.id", ondelete="CASCADE"),
        primary_key=True,
    ),
    db.Column(
        "skill_id",
        db.Integer,
        db.ForeignKey("skills.id", ondelete="CASCADE"),
        primary_key=True,
    ),
)


class JobCategory(db.Model):
    """Job categories covering formal roles and Daily Wage / rural opportunities."""

    __tablename__ = "job_categories"

    id = db.Column(db.Integer, primary_key=True)
    name = db.Column(db.String(100), unique=True, nullable=False, index=True)
    slug = db.Column(db.String(110), unique=True, nullable=False)
    description = db.Column(db.String(255), nullable=True)
    icon = db.Column(db.String(50), nullable=True, default="bi-briefcase")
    is_daily_wage = db.Column(db.Boolean, nullable=False, default=False, index=True)
    display_order = db.Column(db.Integer, nullable=False, default=100)
    is_active = db.Column(db.Boolean, nullable=False, default=True)
    created_at = db.Column(db.DateTime(timezone=True), nullable=False, default=utcnow)

    jobs = db.relationship("Job", back_populates="category", lazy="dynamic")

    def to_dict(self) -> dict:
        return {
            "id": self.id,
            "name": self.name,
            "slug": self.slug,
            "description": self.description,
            "icon": self.icon,
            "is_daily_wage": self.is_daily_wage,
        }


class Job(db.Model):
    """Job posting supporting online applications, direct phone calls, daily wage, and multi-language translations."""

    __tablename__ = "jobs"

    JOB_TYPES = [
        ("full_time", "Full-time"),
        ("part_time", "Part-time"),
        ("daily_wage", "Daily wage"),
        ("weekly_wage", "Weekly wage"),
        ("temporary", "Temporary"),
        ("contract", "Contract"),
        ("seasonal", "Seasonal"),
    ]

    PAYMENT_PERIODS = [
        ("daily", "Per Day"),
        ("weekly", "Per Week"),
        ("monthly", "Per Month"),
        ("piece_rate", "Piece Rate / Task"),
        ("contract", "Fixed Contract"),
    ]

    APPLICATION_METHODS = [
        ("both", "Online Application & Direct Phone Call"),
        ("online", "Online Application Only"),
        ("phone", "Direct Phone Call Only"),
    ]

    id = db.Column(db.Integer, primary_key=True)
    employer_id = db.Column(
        db.Integer,
        db.ForeignKey("employer_profiles.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    category_id = db.Column(
        db.Integer,
        db.ForeignKey("job_categories.id", ondelete="RESTRICT"),
        nullable=False,
        index=True,
    )
    location_id = db.Column(
        db.Integer,
        db.ForeignKey("locations.id", ondelete="SET NULL"),
        nullable=True,
        index=True,
    )
    location_text_override = db.Column(db.String(200), nullable=True)
    additional_locations = db.Column(db.JSON, nullable=True, default=list)

    title = db.Column(db.String(160), nullable=False, index=True)
    description = db.Column(db.Text, nullable=False)
    vacancies = db.Column(db.Integer, nullable=False, default=1)
    min_education = db.Column(db.String(40), nullable=False, default="no_formal")
    experience_required = db.Column(db.String(80), nullable=True, default="0 years / Freshers welcome")

    salary_min = db.Column(db.Integer, nullable=True, index=True)
    salary_max = db.Column(db.Integer, nullable=True, index=True)
    payment_period = db.Column(db.String(20), nullable=False, default="monthly", index=True)
    working_hours = db.Column(db.String(100), nullable=True)

    job_type = db.Column(db.String(25), nullable=False, default="full_time", index=True)
    is_daily_wage = db.Column(db.Boolean, nullable=False, default=False, index=True)
    resume_required = db.Column(db.Boolean, nullable=False, default=False)

    contact_phone = db.Column(db.String(20), nullable=False)
    show_phone = db.Column(db.Boolean, nullable=False, default=True)
    application_method = db.Column(db.String(20), nullable=False, default="both")

    source_language = db.Column(db.String(15), nullable=False, default="en")
    status = db.Column(
        db.String(20), nullable=False, default="active", index=True
    )  # active, closed, expired, removed
    moderation_status = db.Column(
        db.String(20), nullable=False, default="approved", index=True
    )  # approved, flagged, removed
    moderation_notes = db.Column(db.Text, nullable=True)

    expires_at = db.Column(db.DateTime(timezone=True), nullable=True, index=True)
    views_count = db.Column(db.Integer, nullable=False, default=0)
    created_at = db.Column(
        db.DateTime(timezone=True), nullable=False, default=utcnow, index=True
    )
    updated_at = db.Column(
        db.DateTime(timezone=True), nullable=False, default=utcnow, onupdate=utcnow
    )

    employer = db.relationship("EmployerProfile", back_populates="jobs")
    category = db.relationship("JobCategory", back_populates="jobs")
    location = db.relationship("Location")
    skills = db.relationship("Skill", secondary=job_skills, lazy="subquery")
    translations = db.relationship(
        "JobTranslation", back_populates="job", lazy="dynamic", cascade="all, delete-orphan"
    )
    applications = db.relationship(
        "Application", back_populates="job", lazy="dynamic", cascade="all, delete-orphan"
    )
    saved_by = db.relationship(
        "SavedJob", back_populates="job", lazy="dynamic", cascade="all, delete-orphan"
    )

    @property
    def is_open_for_applications(self) -> bool:
        if self.status != "active" or self.moderation_status == "removed":
            return False
        if self.expires_at:
            exp = self.expires_at
            if exp.tzinfo is None:
                exp = exp.replace(tzinfo=timezone.utc)
            if exp < datetime.now(timezone.utc):
                return False
        return True

    @property
    def salary_display(self) -> str:
        period_labels = {
            "daily": "/ day",
            "weekly": "/ week",
            "monthly": "/ month",
            "piece_rate": "/ task",
            "contract": "(contract)",
        }
        suffix = period_labels.get(self.payment_period, "")
        if self.salary_min and self.salary_max and self.salary_min != self.salary_max:
            return f"₹{self.salary_min:,} - ₹{self.salary_max:,} {suffix}".strip()
        if self.salary_min:
            return f"₹{self.salary_min:,} {suffix}".strip()
        if self.salary_max:
            return f"Up to ₹{self.salary_max:,} {suffix}".strip()
        return "Negotiable / As per norms"

    @property
    def location_display(self) -> str:
        if self.location:
            base = self.location.display_label()
            if self.location_text_override:
                return f"{self.location_text_override}, {base}"
            return base
        return self.location_text_override or "All India / Location specified by employer"

    @property
    def job_type_label(self) -> str:
        return dict(self.JOB_TYPES).get(self.job_type, self.job_type)

    @property
    def can_call_employer(self) -> bool:
        return (
            self.show_phone
            and bool(self.contact_phone)
            and self.application_method in ("phone", "both")
        )

    @property
    def can_apply_online(self) -> bool:
        return self.application_method in ("online", "both")

    def get_localized_content(self, lang_code: str) -> dict:
        """Return localized title/description if available, else preserve original content clearly."""
        if lang_code and lang_code != self.source_language:
            tr = self.translations.filter_by(language_code=lang_code).first()
            if tr:
                return {
                    "title": tr.title,
                    "description": tr.description,
                    "is_translated": True,
                    "language_code": lang_code,
                    "original_language": self.source_language,
                }
        return {
            "title": self.title,
            "description": self.description,
            "is_translated": False,
            "language_code": self.source_language,
            "original_language": self.source_language,
        }

    def to_dict(self, lang_code: str = "en") -> dict:
        loc_content = self.get_localized_content(lang_code)
        return {
            "id": self.id,
            "title": loc_content["title"],
            "description": loc_content["description"],
            "is_translated": loc_content["is_translated"],
            "original_language": loc_content["original_language"],
            "category": self.category.name if self.category else None,
            "category_id": self.category_id,
            "employer_id": self.employer_id,
            "employer_name": self.employer.business_name if self.employer else None,
            "employer_verified": self.employer.is_verified if self.employer else False,
            "location": self.location_display,
            "location_id": self.location_id,
            "additional_locations": self.additional_locations or [],
            "vacancies": self.vacancies,
            "min_education": self.min_education,
            "experience_required": self.experience_required,
            "salary_min": self.salary_min,
            "salary_max": self.salary_max,
            "salary_display": self.salary_display,
            "payment_period": self.payment_period,
            "working_hours": self.working_hours,
            "job_type": self.job_type,
            "is_daily_wage": self.is_daily_wage,
            "resume_required": self.resume_required,
            "application_method": self.application_method,
            "contact_phone": self.contact_phone if self.can_call_employer else None,
            "skills": [s.name for s in self.skills],
            "status": self.status,
            "expires_at": self.expires_at.isoformat() if self.expires_at else None,
            "created_at": self.created_at.isoformat() if self.created_at else None,
        }


class JobTranslation(db.Model):
    """Translated job title & description while preserving original employer fields (salary, dates, location)."""

    __tablename__ = "job_translations"

    id = db.Column(db.Integer, primary_key=True)
    job_id = db.Column(
        db.Integer, db.ForeignKey("jobs.id", ondelete="CASCADE"), nullable=False, index=True
    )
    language_code = db.Column(db.String(15), nullable=False, index=True)
    title = db.Column(db.String(160), nullable=False)
    description = db.Column(db.Text, nullable=False)
    is_machine_translated = db.Column(db.Boolean, nullable=False, default=False)
    created_at = db.Column(db.DateTime(timezone=True), nullable=False, default=utcnow)
    updated_at = db.Column(
        db.DateTime(timezone=True), nullable=False, default=utcnow, onupdate=utcnow
    )

    __table_args__ = (
        db.UniqueConstraint("job_id", "language_code", name="uq_job_translation_lang"),
    )

    job = db.relationship("Job", back_populates="translations")
