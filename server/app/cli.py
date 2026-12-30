from __future__ import annotations

import argparse
import asyncio
import secrets
import sys

from app.config import Settings
from app.db.database import OWNER_USERNAME, Database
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
            target_username = (args.username or OWNER_USERNAME).strip().lower()
            user = await db.fetch_one(
                "SELECT id, username FROM users WHERE lower(username) = ?",
                (target_username,),
            )
            if not user:
                print(f"ERROR: User '{target_username}' not found.", file=sys.stderr)
                return 2
            pw_hash = hash_secret(args.password)
            await db.conn.execute(
                "UPDATE users SET password_hash = ? WHERE id = ?",
                (pw_hash, user["id"]),
            )
            if target_username == OWNER_USERNAME:
                await db.conn.execute(
                    """
                    INSERT INTO system_settings (key, value, updated_at)
                    VALUES ('admin_password_hash', ?, datetime('now'))
                    ON CONFLICT(key) DO UPDATE SET value = excluded.value, updated_at = excluded.updated_at
                    """,
                    (pw_hash,),
                )
            await db.conn.commit()
            print(f"Password updated for '{user['username']}'. All sessions for this user must log in again.")
            return 0
        if args.command == "reset-pin":
            if not args.pin.isdigit() or not (4 <= len(args.pin) <= 6):
                print("ERROR: PIN must be 4-6 digits.", file=sys.stderr)
                return 2
            await db.set_setting("parent_pin_hash", hash_secret(args.pin))
            await db.set_setting("parent_pin_length", str(len(args.pin)))
            print("Parent PIN updated.")
            return 0
        if args.command == "set-email":
            target_username = (args.username or OWNER_USERNAME).strip().lower()
            new_email = args.email.strip().lower()
            if "@" not in new_email or "." not in new_email.split("@", 1)[-1]:
                print("ERROR: Invalid email address.", file=sys.stderr)
                return 2
            user = await db.fetch_one(
                "SELECT id, username FROM users WHERE lower(username) = ?",
                (target_username,),
            )
            if not user:
                print(f"ERROR: User '{target_username}' not found.", file=sys.stderr)
                return 2
            dup = await db.fetch_one(
                "SELECT id FROM users WHERE lower(email) = ? AND id != ?",
                (new_email, user["id"]),
            )
            if dup:
                print(f"ERROR: Email '{new_email}' is already used by another user.", file=sys.stderr)
                return 2
            await db.execute(
                "UPDATE users SET email = ?, google_sub = NULL WHERE id = ?",
                (new_email, user["id"]),
            )
            print(f"Email updated for '{user['username']}' -> {new_email}.")
            return 0
        if args.command == "configure-google":
            cid = args.client_id.strip()
            sec = args.client_secret.strip()
            if not cid or not sec:
                print("ERROR: client_id and client_secret must be non-empty.", file=sys.stderr)
                return 2
            await db.set_setting("google_client_id", cid)
            await db.set_setting("google_client_secret", sec)
            if not args.keep_password:
                await db.set_setting("password_login_enabled", "false")
            print("Google OAuth configured." + ("" if args.keep_password else " Password login disabled."))
            return 0
        if args.command == "enable-password-login":
            await db.set_setting("password_login_enabled", "true")
            print("Password login enabled.")
            return 0
    finally:
        await db.close()
    return 1


def main() -> None:
    parser = argparse.ArgumentParser(prog="pipo-kidtv-admin", description="Pipo KidTV admin CLI")
    sub = parser.add_subparsers(dest="command", required=True)

    sub.add_parser("show-tv-token", help="Print the TV device token")

    sub.add_parser("rotate-tv-token", help="Replace the TV device token (the TV must be paired again)")

    p_pwd = sub.add_parser("reset-password", help="Reset a user's Parent Web PWA password")
    p_pwd.add_argument("password", help="New password")
    p_pwd.add_argument(
        "--username",
        default=OWNER_USERNAME,
        help="Target username (defaults to 'admin')",
    )

    p_pin = sub.add_parser("reset-pin", help="Reset Parent TV PIN (4-6 digits)")
    p_pin.add_argument("pin", help="New parent PIN")

    p_email = sub.add_parser("set-email", help="Bind a Google email to a user account")
    p_email.add_argument("email", help="Google email address")
    p_email.add_argument("--username", default=OWNER_USERNAME, help="Target username (defaults to 'admin')")

    p_g = sub.add_parser("configure-google", help="Configure Google OAuth 2.0 credentials")
    p_g.add_argument("client_id", help="Google OAuth Client ID")
    p_g.add_argument("client_secret", help="Google OAuth Client Secret")
    p_g.add_argument("--keep-password", action="store_true", help="Keep password login enabled alongside Google")

    sub.add_parser("enable-password-login", help="Emergency: re-enable password login")

    args = parser.parse_args()
    raise SystemExit(asyncio.run(_run(args)))


if __name__ == "__main__":
    main()
