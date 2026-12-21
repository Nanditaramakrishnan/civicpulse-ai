"""Create a government account. Public signup can only create citizens.

Run from backend/:
    python -m scripts.create_government_user --name "Jane Doe" --email jane@city.gov

The password is prompted for (never passed as an argument, so it stays out of
shell history and process listings).
"""

import argparse
import sys
from collections.abc import Callable, Sequence
from getpass import getpass

from pydantic import ValidationError
from sqlalchemy.orm import Session

from models.enums import UserRole
from schemas.user import UserCreate
from services import users as user_service


def main(
    argv: Sequence[str] | None = None,
    *,
    session_factory: Callable[[], Session] | None = None,
    prompt: Callable[[str], str] = getpass,
) -> int:
    parser = argparse.ArgumentParser(description="Create a government user account.")
    parser.add_argument("--name", required=True)
    parser.add_argument("--email", required=True)
    args = parser.parse_args(argv)

    password = prompt("Password: ")
    if prompt("Repeat password: ") != password:
        print("Passwords do not match.", file=sys.stderr)
        return 1

    # Same validation rules as public signup (email format, password length).
    try:
        data = UserCreate(name=args.name, email=args.email, password=password)
    except ValidationError as exc:
        for error in exc.errors():
            print(f"{error['loc'][0]}: {error['msg']}", file=sys.stderr)
        return 1

    if session_factory is None:
        from database import SessionLocal

        session_factory = SessionLocal

    with session_factory() as db:
        try:
            user = user_service.create_user(
                db,
                name=data.name,
                email=data.email,
                password=data.password,
                role=UserRole.GOVERNMENT,
            )
        except user_service.EmailAlreadyRegisteredError:
            print(f"An account with email {data.email} already exists.", file=sys.stderr)
            return 1

    print(f"Created government user id={user.id} email={user.email}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
