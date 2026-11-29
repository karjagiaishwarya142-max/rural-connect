from app.extensions import db
from app.models.user import utcnow


class Application(db.Model):
    """Job application linking a job seeker to a job posting with duplicate prevention."""

    __tablename__ = "applications"

    STATUSES = [
        ("pending", "Pending"),
        ("viewed", "Viewed"),
        ("shortlisted", "Shortlisted"),
        ("accepted", "Accepted"),
        ("rejected", "Rejected"),
        ("withdrawn", "Withdrawn"),
    ]

    id = db.Column(db.Integer, primary_key=True)
    job_id = db.Column(
        db.Integer, db.ForeignKey("jobs.id", ondelete="CASCADE"), nullable=False, index=True
    )
    seeker_id = db.Column(
        db.Integer,
        db.ForeignKey("job_seeker_profiles.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    cover_note = db.Column(db.Text, nullable=True)
    status = db.Column(db.String(20), nullable=False, default="pending", index=True)
    employer_notes = db.Column(db.Text, nullable=True)
    contact_method_used = db.Column(db.String(20), nullable=False, default="online")
    applied_at = db.Column(
        db.DateTime(timezone=True), nullable=False, default=utcnow, index=True
    )
    updated_at = db.Column(
        db.DateTime(timezone=True), nullable=False, default=utcnow, onupdate=utcnow
    )

    __table_args__ = (
        db.UniqueConstraint("job_id", "seeker_id", name="uq_application_job_seeker"),
    )

    job = db.relationship("Job", back_populates="applications")
    seeker = db.relationship("JobSeekerProfile", back_populates="applications")

    @property
    def status_label(self) -> str:
        return dict(self.STATUSES).get(self.status, self.status.title())

    def to_dict(self) -> dict:
        return {
            "id": self.id,
            "job_id": self.job_id,
            "job_title": self.job.title if self.job else None,
            "employer_name": (
                self.job.employer.business_name
                if self.job and self.job.employer
                else None
            ),
            "seeker_id": self.seeker_id,
            "seeker_name": (
                self.seeker.user.full_name
                if self.seeker and self.seeker.user
                else None
            ),
            "status": self.status,
            "status_label": self.status_label,
            "cover_note": self.cover_note,
            "applied_at": self.applied_at.isoformat() if self.applied_at else None,
            "updated_at": self.updated_at.isoformat() if self.updated_at else None,
        }


class SavedJob(db.Model):
    """Bookmarked jobs for a job seeker."""

    __tablename__ = "saved_jobs"

    id = db.Column(db.Integer, primary_key=True)
    seeker_id = db.Column(
        db.Integer,
        db.ForeignKey("job_seeker_profiles.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    job_id = db.Column(
        db.Integer, db.ForeignKey("jobs.id", ondelete="CASCADE"), nullable=False, index=True
    )
    saved_at = db.Column(db.DateTime(timezone=True), nullable=False, default=utcnow)

    __table_args__ = (
        db.UniqueConstraint("seeker_id", "job_id", name="uq_saved_job_seeker"),
    )

    seeker = db.relationship("JobSeekerProfile", back_populates="saved_jobs")
    job = db.relationship("Job", back_populates="saved_by")
