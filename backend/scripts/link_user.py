"""Link a customer to a Clerk account, so that they can sign in.

Usage: python -m scripts.link_user --email EMAIL --clerk-id USER_ID
"""

import argparse
import asyncio
import re
import sys
from collections.abc import Sequence

from sqlalchemy.exc import IntegrityError

from app.config import ConfigurationError, Settings, load_settings
from app.db import DATABASE_ERRORS, Database
from app.repositories.users import get_user_by_clerk_id, get_user_by_email

CLERK_USER_ID = re.compile(r"user_[A-Za-z0-9]{1,100}")


class LinkError(RuntimeError):
    """Nothing was changed. The message is safe to show."""


async def link_user(settings: Settings, email: str, clerk_user_id: str) -> str:
    """Link the two and return what happened."""
    if not CLERK_USER_ID.fullmatch(clerk_user_id):
        raise LinkError("That is not a Clerk user ID. It starts with user_.")
    database = Database(settings)
    try:
        async with database.sessions.begin() as session:
            user = await get_user_by_email(session, email)
            if user is None:
                raise LinkError("No user has that email. Has the demo data been loaded?")
            if user.clerk_user_id == clerk_user_id:
                return "Already linked. Nothing changed."
            if await get_user_by_clerk_id(session, clerk_user_id):
                raise LinkError("That Clerk user is already linked to another customer.")
            replaced = user.clerk_user_id is not None
            user.clerk_user_id = clerk_user_id
        return "Linked, replacing the previous Clerk user." if replaced else "Linked."
    except IntegrityError:  # Someone else linked the same ID at the same moment.
        raise LinkError("That Clerk user is already linked to another customer.") from None
    except DATABASE_ERRORS:
        raise LinkError("The database could not be used. Is it running and migrated?") from None
    finally:
        await database.dispose()


def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Link a customer to a Clerk account.")
    parser.add_argument("--email", required=True)
    parser.add_argument("--clerk-id", required=True, metavar="USER_ID")
    options = parser.parse_args(argv)
    try:
        print(asyncio.run(link_user(load_settings(), options.email, options.clerk_id)))
    except (ConfigurationError, LinkError) as exc:
        print(exc, file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
