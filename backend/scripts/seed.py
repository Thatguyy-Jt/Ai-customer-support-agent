"""Load the fictional demo data. Safe to run more than once.

Usage: python -m scripts.seed [--as-of YYYY-MM-DD]
"""

import argparse
import asyncio
import logging
import sys
from collections.abc import Sequence
from datetime import UTC, date, datetime

from sqlalchemy import delete
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.exc import DBAPIError, IntegrityError

from app.config import ConfigurationError, Settings, load_settings
from app.db import create_engine
from app.models import DocumentChunk
from app.observability.logging import configure_logging
from scripts.seed_data.records import build_records

logger = logging.getLogger("scripts.seed")

UNDEFINED_TABLE = "42P01"
UNDEFINED_COLUMN = "42703"


class SeedError(RuntimeError):
    """Seeding stopped. The message is safe to log."""


async def seed(settings: Settings, as_of: date) -> dict[str, int]:
    """Write every demo row in one transaction and return the row count per table."""
    if settings.app_env == "production":
        raise SeedError("Refusing to load demo data when APP_ENV is production.")

    records = build_records(as_of)
    engine = create_engine(settings)
    try:
        async with engine.begin() as connection:
            for model, rows in records:
                if model is DocumentChunk:
                    # Remove sections that are no longer in a seeded policy.
                    await connection.execute(
                        delete(DocumentChunk).where(
                            DocumentChunk.document_id.in_({row["document_id"] for row in rows}),
                            DocumentChunk.id.not_in([row["id"] for row in rows]),
                        )
                    )
                statement = insert(model).values(rows)
                await connection.execute(
                    statement.on_conflict_do_update(
                        index_elements=["id"],
                        set_={
                            column: statement.excluded[column]
                            for column in rows[0]
                            if column != "id"
                        },
                    )
                )
    except IntegrityError as exc:
        # The driver's message contains row values, so only the type is reported.
        raise SeedError(
            "Existing rows conflict with the demo data, for example by using the same email "
            "or reference. Nothing was changed."
        ) from exc
    except DBAPIError as exc:
        if getattr(exc.orig, "sqlstate", None) in (UNDEFINED_TABLE, UNDEFINED_COLUMN):
            raise SeedError(
                "The database tables are missing or out of date. Run: alembic upgrade head"
            ) from exc
        raise SeedError("The database reported an error. Nothing was changed.") from exc
    except OSError as exc:  # Includes TimeoutError.
        raise SeedError("Could not connect to the database.") from exc
    finally:
        await engine.dispose()
    return {model.__tablename__: len(rows) for model, rows in records}


def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Load the fictional demo data.")
    parser.add_argument(
        "--as-of",
        type=date.fromisoformat,
        default=datetime.now(UTC).date(),
        metavar="YYYY-MM-DD",
        help="date that order dates are relative to (default: today in UTC)",
    )
    as_of: date = parser.parse_args(argv).as_of

    try:
        settings = load_settings()
    except ConfigurationError as exc:
        print(exc, file=sys.stderr)
        return 1

    configure_logging(settings.log_level)
    try:
        counts = asyncio.run(seed(settings, as_of))
    except SeedError as exc:
        cause = type(exc.__cause__).__name__ if exc.__cause__ else None
        logger.error(str(exc), extra={"fields": {"exception_type": cause}})
        return 1
    logger.info("Demo data loaded", extra={"fields": {"as_of": as_of, "rows": counts}})
    return 0


if __name__ == "__main__":
    sys.exit(main())
