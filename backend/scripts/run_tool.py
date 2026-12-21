"""Run one agent tool as a demo user. For local use only: there is no sign-in.

Usage: python -m scripts.run_tool --as EMAIL TOOL ARGUMENTS_AS_JSON
"""

import argparse
import asyncio
import json
import sys
from collections.abc import Sequence

from sqlalchemy import select

from app.config import ConfigurationError, Settings, load_settings
from app.db import Database
from app.models import User
from app.observability.logging import configure_logging
from app.security.identity import Caller
from app.tools.registry import ToolRegistry, ToolResult, failure_from_exception


async def run_tool(
    settings: Settings, email: str, name: str, arguments: object
) -> ToolResult | None:
    """Return the tool's result, or None if no user has this email."""
    database = Database(settings)
    try:
        try:
            async with (
                asyncio.timeout(settings.tool_timeout_seconds),
                database.sessions() as session,
            ):
                user = await session.scalar(select(User).where(User.email == email))
        except Exception as exc:
            return failure_from_exception(exc)
        if user is None:
            return None
        registry = ToolRegistry(database.sessions, settings.tool_timeout_seconds)
        return await registry.run(name, arguments, Caller(user_id=user.id, role=user.role))
    finally:
        await database.dispose()


def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Run one agent tool as a demo user.")
    parser.add_argument("--as", dest="email", required=True, metavar="EMAIL")
    parser.add_argument("tool")
    parser.add_argument("arguments", help="tool arguments as a JSON object")
    options = parser.parse_args(argv)

    try:
        settings = load_settings()
    except ConfigurationError as exc:
        print(exc, file=sys.stderr)
        return 1
    if settings.app_env == "production":
        print("Refusing to run without sign-in when APP_ENV is production.", file=sys.stderr)
        return 1
    try:
        arguments = json.loads(options.arguments)
    except ValueError:
        print("The arguments are not valid JSON.", file=sys.stderr)
        return 1

    # Logs go to stderr so that stdout holds only the result.
    configure_logging(settings.log_level, sys.stderr)
    result = asyncio.run(run_tool(settings, options.email, options.tool, arguments))
    if result is None:
        print("No user has that email. Has the demo data been loaded?", file=sys.stderr)
        return 1
    print(result.model_dump_json(indent=2))
    return 0 if result.ok else 1


if __name__ == "__main__":
    sys.exit(main())
