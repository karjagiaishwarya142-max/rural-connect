from datetime import datetime, timezone
from sqlalchemy import or_, and_, case
from app.extensions import db
from app.models import Job, EmployerProfile, Location, JobCategory, Skill


def search_jobs(filters: dict, page: int = 1, per_page: int = 12, sort: str = "latest"):
    """Database-backed job search with multi-criteria filters, location hierarchy, and pagination."""
    now = datetime.now(timezone.utc)

    query = (
        Job.query.join(EmployerProfile, Job.employer_id == EmployerProfile.id)
        .join(JobCategory, Job.category_id == JobCategory.id)
        .filter(
            Job.status == "active",
            Job.moderation_status == "approved",
            or_(Job.expires_at.is_(None), Job.expires_at >= now),
        )
    )

    q = (filters.get("q") or "").strip()
    if q:
        like_q = f"%{q}%"
        query = query.outerjoin(Job.skills).filter(
            or_(
                Job.title.ilike(like_q),
                Job.description.ilike(like_q),
                EmployerProfile.business_name.ilike(like_q),
                JobCategory.name.ilike(like_q),
                Skill.name.ilike(like_q),
            )
        )

    category_id = filters.get("category_id")
    if category_id:
        try:
            query = query.filter(Job.category_id == int(category_id))
        except (ValueError, TypeError):
            pass

    if filters.get("daily_wage_only"):
        query = query.filter(
            or_(
                Job.is_daily_wage.is_(True),
                Job.job_type.in_(["daily_wage", "weekly_wage"]),
                JobCategory.is_daily_wage.is_(True),
            )
        )

    # Hierarchical location filter: most specific selected level wins
    loc_id = (
        filters.get("village_id")
        or filters.get("taluk_id")
        or filters.get("district_id")
        or filters.get("state_id")
        or filters.get("location_id")
    )
    if loc_id:
        try:
            loc = db.session.get(Location, int(loc_id))
            if loc:
                ids = loc.descendant_ids()
                query = query.filter(Job.location_id.in_(ids))
        except (ValueError, TypeError):
            pass

    location_text = (filters.get("location_text") or "").strip()
    if location_text:
        like_loc = f"%{location_text}%"
        matching_loc_ids = [
            row[0]
            for row in db.session.query(Location.id)
            .filter(Location.name.ilike(like_loc))
            .all()
        ]
        # Include descendants of matched states/districts too
        expanded_ids = set(matching_loc_ids)
        for mid in matching_loc_ids[:20]:
            loc_obj = db.session.get(Location, mid)
            if loc_obj:
                expanded_ids.update(loc_obj.descendant_ids())
        if expanded_ids:
            query = query.filter(
                or_(
                    Job.location_id.in_(list(expanded_ids)),
                    Job.location_text_override.ilike(like_loc),
                )
            )
        else:
            query = query.filter(Job.location_text_override.ilike(like_loc))

    education = (filters.get("education") or "").strip()
    if education:
        query = query.filter(Job.min_education == education)

    skill = (filters.get("skill") or "").strip()
    if skill:
        query = query.filter(Job.skills.any(Skill.name.ilike(f"%{skill}%")))

    experience = (filters.get("experience") or "").strip()
    if experience:
        query = query.filter(Job.experience_required.ilike(f"%{experience}%"))

    salary_min = filters.get("salary_min")
    if salary_min not in (None, ""):
        try:
            s_min = int(salary_min)
            query = query.filter(
                or_(Job.salary_max >= s_min, Job.salary_min >= s_min)
            )
        except (ValueError, TypeError):
            pass

    salary_max = filters.get("salary_max")
    if salary_max not in (None, ""):
        try:
            s_max = int(salary_max)
            query = query.filter(
                or_(Job.salary_min <= s_max, Job.salary_max <= s_max)
            )
        except (ValueError, TypeError):
            pass

    payment_period = (filters.get("payment_period") or "").strip()
    if payment_period:
        query = query.filter(Job.payment_period == payment_period)

    job_type = (filters.get("job_type") or "").strip()
    if job_type:
        query = query.filter(Job.job_type == job_type)

    if filters.get("verified_only"):
        query = query.filter(EmployerProfile.is_verified.is_(True))

    query = query.distinct()

    if sort == "salary_asc":
        query = query.order_by(
            case((Job.salary_min.is_(None), 1), else_=0),
            Job.salary_min.asc(),
            Job.created_at.desc(),
        )
    elif sort == "salary_desc":
        query = query.order_by(
            case((Job.salary_max.is_(None), 1), else_=0),
            Job.salary_max.desc(),
            Job.salary_min.desc(),
            Job.created_at.desc(),
        )
    elif sort == "relevant":
        query = query.order_by(
            EmployerProfile.is_verified.desc(),
            Job.created_at.desc(),
        )
    else:
        query = query.order_by(Job.created_at.desc())

    return query.paginate(page=page, per_page=per_page, error_out=False)
