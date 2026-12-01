"""Promote (or demote) an existing account. Run locally, never on Vercel.

    uv run python scripts/make_admin.py someone@example.com          # -> ADMIN
    uv run python scripts/make_admin.py someone@example.com --revoke # -> LEARNER

The account must exist first (register it in the app or with POST /auth/register).
There is deliberately no seeded admin: a known password on the production DB would
let anyone edit the curriculum.
"""

import argparse
import asyncio

from legaloo.core.config import get_settings
from legaloo.repositories.user_repository import set_role


async def main() -> None:
    p = argparse.ArgumentParser()
    p.add_argument("email")
    p.add_argument("--revoke", action="store_true", help="demote back to LEARNER")
    args = p.parse_args()
    if not get_settings().database_url:
        raise SystemExit("DATABASE_URL must be set (see .env)")

    user = await set_role(args.email, "LEARNER" if args.revoke else "ADMIN")
    if user is None:
        raise SystemExit(f"no account with email {args.email}")
    print(f"{user.email} ({user.name}) is now {user.role}")


if __name__ == "__main__":
    asyncio.run(main())
