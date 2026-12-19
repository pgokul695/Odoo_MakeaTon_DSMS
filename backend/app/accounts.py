"""Operator-only global account control."""

import argparse
from sqlalchemy import update
from sqlalchemy.orm import Session
from app.db.session import engine
from app.db.models import Token
from app.modules.auth import identity
from app.core.security import lock, audit


def status(db, email, active):
    lock(db, email)
    u = identity(db, email)
    if not u:
        raise ValueError("Unknown user")
    u.active = active
    u.version += 1
    db.execute(update(Token).filter_by(user_id=u.id).values(revoked=True))
    audit(db, "account.activated" if active else "account.deactivated", u)


if __name__ == "__main__":
    p = argparse.ArgumentParser()
    p.add_argument("email")
    p.add_argument("action", choices=["activate", "deactivate"])
    args = p.parse_args()
    with Session(engine) as db, db.begin():
        status(db, args.email.lower(), args.action == "activate")
