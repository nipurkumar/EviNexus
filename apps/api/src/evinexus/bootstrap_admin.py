"""Create the first administrator with a privately prompted password."""

import os
import sys
from getpass import getpass

from pydantic import SecretStr
from sqlalchemy import select, text
from sqlalchemy.engine import make_url
from sqlalchemy.orm import Session

from .auth import HASHER, normalize_email, valid_email
from .database import engine_for
from .models import User, UserRoleEligibility
from .settings import Settings


def main() -> None:
    if not sys.stdin.isatty():
        raise SystemExit("Administrator bootstrap requires a private interactive terminal.")
    email = normalize_email(input("Administrator email: "))
    password = getpass("Administrator password: ")
    if not valid_email(email) or not 15 <= len(password) <= 128:
        raise SystemExit("Enter a valid email and a 15–128-character password.")
    if password != getpass("Confirm password: "):
        raise SystemExit("Passwords did not match.")
    url = Settings.require_postgres(SecretStr(os.environ["EVINEXUS_MIGRATION_DATABASE_URL"]))
    database_url = url.get_secret_value()
    if (
        os.getenv("EVINEXUS_ENVIRONMENT", "production") not in {"development", "test"}
        and make_url(database_url).query.get("sslmode") != "verify-full"
    ):
        raise SystemExit("Production administrator bootstrap requires sslmode=verify-full.")
    engine = engine_for(database_url)
    try:
        with Session(engine) as db, db.begin():
            db.execute(text("SELECT pg_advisory_xact_lock(630301)"))
            existing = db.scalar(
                select(UserRoleEligibility.id)
                .where(
                    UserRoleEligibility.role_code == "ADMINISTRATOR",
                )
                .limit(1)
            )
            if existing is not None or db.scalar(select(User.id).where(User.email == email)):
                raise SystemExit("Administrator bootstrap is closed or the email is in use.")
            user = User(email=email, status="ACTIVE", password_hash=HASHER.hash(password))
            db.add(user)
            db.flush()
            db.add(UserRoleEligibility(user_id=user.id, role_code="ADMINISTRATOR"))
    finally:
        engine.dispose()
    print("Administrator created.")


if __name__ == "__main__":
    main()
