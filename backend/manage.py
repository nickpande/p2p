from __future__ import annotations

import argparse
import asyncio
import sys

from sqlalchemy import select

from backend.config import BackendSettings
from backend.db import AccountRecord, Database


async def promote_operator(email: str) -> int:
    settings = BackendSettings()
    db = Database(settings.database_url)
    await db.init_models()
    clean_email = email.strip().lower()
    async with db.session_factory() as session:
        res = await session.execute(select(AccountRecord).where(AccountRecord.email == clean_email))
        account = res.scalar_one_or_none()
        if account is None:
            print(f"Account not found: {clean_email}", file=sys.stderr)
            return 1
        account.role = "operator"
        account.status = "active"
        await session.commit()
    print(f"Promoted {clean_email} to operator.")
    return 0


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="backend.manage", description="P2P Compute Platform management CLI")
    sub = parser.add_subparsers(dest="command", required=True)

    p_prom = sub.add_parser("promote-operator", help="Promote an existing account to operator role")
    p_prom.add_argument("email", help="Account email address")

    args = parser.parse_args(argv)
    if args.command == "promote-operator":
        return asyncio.run(promote_operator(args.email))
    return 1


if __name__ == "__main__":
    raise SystemExit(main())
