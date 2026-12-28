from __future__ import annotations

import argparse
import asyncio
import secrets
import sys

from app.config import Settings
from app.db.database import Database
from app.security import hash_secret


async def _run(args: argparse.Namespace) -> int:
    db = Database(Settings())
    await db.connect()
    try:
        if args.command == "show-tv-token":
            print(await db.get_setting("tv_token"))
            return 0
        if args.command == "rotate-tv-token":
            if db.settings.tv_token:
                print("ERROR: PIPO_KIDTV_TV_TOKEN is set in server.env; change it there.", file=sys.stderr)
                return 2
            await db.set_setting("tv_token", secrets.token_hex(24))
            print("TV token changed. Restart pipo-kidtv.service, then pair the TV again.")
            return 0
        if args.command == "reset-password":
            await db.set_setting("admin_password_hash", hash_secret(args.password))
            print("Admin password updated. All devices must log in again.")
            return 0
        if args.command == "reset-pin":
            if not args.pin.isdigit() or not (4 <= len(args.pin) <= 6):
                print("ERROR: PIN must be 4-6 digits.", file=sys.stderr)
                return 2
            await db.set_setting("parent_pin_hash", hash_secret(args.pin))
            await db.set_setting("parent_pin_length", str(len(args.pin)))
            print("Parent PIN updated.")
            return 0
    finally:
        await db.close()
    return 1


def main() -> None:
    parser = argparse.ArgumentParser(prog="pipo-kidtv-admin", description="Pipo KidTV admin CLI")
    sub = parser.add_subparsers(dest="command", required=True)

    sub.add_parser("show-tv-token", help="Print the TV device token")

    sub.add_parser("rotate-tv-token", help="Replace the TV device token (the TV must be paired again)")

    p_pwd = sub.add_parser("reset-password", help="Reset Parent Web PWA password")
    p_pwd.add_argument("password", help="New admin password")

    p_pin = sub.add_parser("reset-pin", help="Reset Parent TV PIN (4-6 digits)")
    p_pin.add_argument("pin", help="New parent PIN")

    args = parser.parse_args()
    raise SystemExit(asyncio.run(_run(args)))


if __name__ == "__main__":
    main()
