from sqlalchemy import select
from sqlalchemy.orm import Session
from app.db.session import engine
from app.db.models import School, Guardian, Learner
from app.core.config import settings
from app.core.permissions import join
from app.core.security import audit
from app.modules.auth import identity, create


def seed(db):
    if settings.app_env not in ("development", "test"):
        raise RuntimeError("Only development and test databases may be seeded")
    for slug, name in [
        ("firstgear", "FirstGear Driving School"),
        ("hilltop", "Hilltop Driving School"),
    ]:
        if db.scalar(select(School).filter_by(slug=slug)):
            continue
        s = School(
            slug=slug,
            name=name,
            timezone=settings.default_timezone,
            registration=slug == "firstgear",
        )
        db.add(s)
        db.flush()
        ids = {}
        for alias, role in [
            ("owner", "owner"),
            ("admin", "admin"),
            ("office", "office"),
            ("isha", "instructor"),
            ("rahul", "instructor"),
            ("arya", "student"),
            ("dev", "student"),
            ("maya", "parent"),
            ("sam", "parent"),
        ]:
            email = f"{slug}.{alias}@example.com"
            if identity(db, email):
                raise RuntimeError("Seed identity already exists")
            u = create(
                db, email, alias.title() + " " + slug.title(), "Gear-demo-2026!", True
            )
            if role == "owner":
                owner = u
            ids[alias] = join(db, s.id, u, role, owner).id
        for parent, student, teacher in [
            ("maya", "arya", "isha"),
            ("sam", "dev", "rahul"),
        ]:
            g = Guardian(school_id=s.id, parent_id=ids[parent], learner_id=ids[student])
            db.add(g)
            db.scalar(
                select(Learner).filter_by(school_id=s.id, member_id=ids[student])
            ).instructor_id = ids[teacher]
            audit(db, "guardian.created", g, owner, s.id)


if __name__ == "__main__":
    with Session(engine) as db, db.begin():
        seed(db)
