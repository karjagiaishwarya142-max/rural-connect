from app.extensions import db
from app.models.user import utcnow

seeker_skills = db.Table(
    "seeker_skills",
    db.Column(
        "seeker_id",
        db.Integer,
        db.ForeignKey("job_seeker_profiles.id", ondelete="CASCADE"),
        primary_key=True,
    ),
    db.Column(
        "skill_id",
        db.Integer,
        db.ForeignKey("skills.id", ondelete="CASCADE"),
        primary_key=True,
    ),
)


class Skill(db.Model):
    """Reusable skills taxonomy covering skilled, unskilled, daily-wage, and technical skills."""

    __tablename__ = "skills"

    id = db.Column(db.Integer, primary_key=True)
    name = db.Column(db.String(100), unique=True, nullable=False, index=True)
    slug = db.Column(db.String(110), unique=True, nullable=False)
    category_hint = db.Column(db.String(80), nullable=True)
    is_active = db.Column(db.Boolean, nullable=False, default=True)
    created_at = db.Column(db.DateTime(timezone=True), nullable=False, default=utcnow)

    def to_dict(self) -> dict:
        return {
            "id": self.id,
            "name": self.name,
            "slug": self.slug,
            "category_hint": self.category_hint,
        }


class JobSeekerProfile(db.Model):
    """Profile for educated, non-formally educated, skilled, and daily-wage job seekers."""

    __tablename__ = "job_seeker_profiles"

    EDUCATION_CHOICES = [
        ("no_formal", "No formal education"),
        ("primary", "Primary education"),
        ("10th", "10th"),
        ("puc_12th", "PUC / 12th"),
        ("iti", "ITI"),
        ("diploma", "Diploma"),
        ("degree", "Degree"),
        ("postgraduate", "Postgraduate"),
        ("other", "Other"),
    ]

    WORK_PREFERENCES = [
        ("any", "Any suitable work"),
        ("full_time", "Full-time"),
        ("part_time", "Part-time"),
        ("daily_wage", "Daily wage"),
        ("weekly_wage", "Weekly wage"),
        ("temporary", "Temporary"),
        ("contract", "Contract"),
        ("seasonal", "Seasonal"),
    ]

    id = db.Column(db.Integer, primary_key=True)
    user_id = db.Column(
        db.Integer, db.ForeignKey("users.id", ondelete="CASCADE"), unique=True, nullable=False
    )
    location_id = db.Column(
        db.Integer, db.ForeignKey("locations.id", ondelete="SET NULL"), nullable=True, index=True
    )
    state_name = db.Column(db.String(100), nullable=True)
    district_name = db.Column(db.String(100), nullable=True)
    taluk_name = db.Column(db.String(100), nullable=True)
    village_city_name = db.Column(db.String(120), nullable=True)

    education_level = db.Column(db.String(40), nullable=False, default="no_formal")
    experience_years = db.Column(db.Integer, nullable=False, default=0)
    experience_summary = db.Column(db.Text, nullable=True)
    preferred_categories = db.Column(db.JSON, nullable=True, default=list)

    expected_salary_min = db.Column(db.Integer, nullable=True)
    expected_salary_max = db.Column(db.Integer, nullable=True)
    salary_period = db.Column(db.String(20), nullable=False, default="monthly")
    work_preference = db.Column(db.String(30), nullable=False, default="any")
    bio = db.Column(db.Text, nullable=True)

    # Optional private document references
    resume_filename = db.Column(db.String(255), nullable=True)
    resume_original_name = db.Column(db.String(255), nullable=True)
    photo_filename = db.Column(db.String(255), nullable=True)
    profile_visibility = db.Column(db.Boolean, nullable=False, default=True)

    created_at = db.Column(db.DateTime(timezone=True), nullable=False, default=utcnow)
    updated_at = db.Column(
        db.DateTime(timezone=True), nullable=False, default=utcnow, onupdate=utcnow
    )

    user = db.relationship("User", back_populates="seeker_profile")
    location = db.relationship("Location")
    skills = db.relationship("Skill", secondary=seeker_skills, lazy="subquery")
    applications = db.relationship(
        "Application", back_populates="seeker", lazy="dynamic", cascade="all, delete-orphan"
    )
    saved_jobs = db.relationship(
        "SavedJob", back_populates="seeker", lazy="dynamic", cascade="all, delete-orphan"
    )

    @property
    def education_label(self) -> str:
        mapping = dict(self.EDUCATION_CHOICES)
        return mapping.get(self.education_level, self.education_level or "Not specified")

    @property
    def location_text(self) -> str:
        if self.location:
            return self.location.display_label()
        parts = [
            p
            for p in [
                self.village_city_name,
                self.taluk_name,
                self.district_name,
                self.state_name,
            ]
            if p
        ]
        return ", ".join(parts) if parts else "Location not set"

    def to_dict(self, include_contact: bool = False) -> dict:
        data = {
            "id": self.id,
            "user_id": self.user_id,
            "full_name": self.user.full_name if self.user else None,
            "education_level": self.education_level,
            "education_label": self.education_label,
            "experience_years": self.experience_years,
            "experience_summary": self.experience_summary,
            "expected_salary_min": self.expected_salary_min,
            "expected_salary_max": self.expected_salary_max,
            "salary_period": self.salary_period,
            "work_preference": self.work_preference,
            "location": self.location_text,
            "skills": [s.name for s in self.skills],
            "has_resume": bool(self.resume_filename),
        }
        if include_contact and self.user:
            data["phone"] = self.user.phone
            data["email"] = self.user.email
        return data
