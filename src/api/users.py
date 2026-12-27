"""Manage the users file.

python -m src.api.users add someone@bank.example --name "A Person" --role approver
(password read from --password-stdin, else the API_NEW_PASSWORD env var, else prompted without
echo; with no terminal to prompt on, it stops with a message instead of waiting)
python -m src.api.users list
"""

from __future__ import annotations

import argparse
import getpass
import os
import secrets
import sys
from pathlib import Path

from dotenv import load_dotenv

from src.api.auth import ROLE_RANK, hash_password
from src.db.stores import get_stores

load_dotenv(Path(__file__).resolve().parents[2] / ".env", override=False)


def _load() -> dict:
    return {"users": get_stores().auth.list_users()}


def add_user(email: str, name: str, role: str, password: str) -> dict:
    if role not in ROLE_RANK:
        raise SystemExit(f"role must be one of {sorted(ROLE_RANK)}")
    if len(password) < 10:
        raise SystemExit("password must be at least 10 characters")
    user = {
        "id": "u-" + secrets.token_hex(4),
        "email": email,
        "name": name,
        "role": role,
        "password_hash": hash_password(password),
    }
    try:
        return get_stores().auth.create_user(user)
    except ValueError as exc:
        raise SystemExit(str(exc)) from exc


def set_password(email: str, password: str) -> tuple[dict, int]:
    if len(password) < 10:
        raise SystemExit("password must be at least 10 characters")
    auth_store = get_stores().auth
    updated = auth_store.update_password(email, hash_password(password))
    if updated is None:
        raise SystemExit(f"user not found: {email}")
    revoked = auth_store.delete_user_sessions(updated["id"])
    return updated, revoked


def _can_prompt() -> bool:
    if not sys.stdin.isatty():
        return False
    if os.name != "nt":
        return True
    # Windows calls the null device a terminal; only a real console has a console mode.
    import ctypes
    import msvcrt

    handle = ctypes.c_void_p(msvcrt.get_osfhandle(sys.stdin.fileno()))
    return bool(ctypes.windll.kernel32.GetConsoleMode(handle, ctypes.byref(ctypes.c_ulong())))


def _new_password(from_stdin: bool) -> str:
    if from_stdin:
        # The first line only, without the newline a shell adds.
        return sys.stdin.readline().rstrip("\r\n")
    if pw := os.environ.get("API_NEW_PASSWORD"):
        return pw
    if not _can_prompt():
        raise SystemExit("no terminal to prompt on: use --password-stdin or set API_NEW_PASSWORD")
    return getpass.getpass("Password: ")


def main() -> None:
    ap = argparse.ArgumentParser()
    sub = ap.add_subparsers(dest="cmd", required=True)
    a = sub.add_parser("add")
    a.add_argument("email")
    a.add_argument("--name", required=True)
    a.add_argument("--role", required=True, choices=sorted(ROLE_RANK))
    a.add_argument("--password-stdin", action="store_true", help="read it from standard input")
    sp = sub.add_parser("set-password")
    sp.add_argument("email")
    sp.add_argument("--password-stdin", action="store_true", help="read it from standard input")
    sub.add_parser("list")
    args = ap.parse_args()
    if args.cmd == "add":
        u = add_user(args.email, args.name, args.role, _new_password(args.password_stdin))
        print(f"added {u['email']} ({u['role']}) id={u['id']}")
    elif args.cmd == "set-password":
        u, revoked = set_password(args.email, _new_password(args.password_stdin))
        print(f"updated password for {u['email']} (revoked {revoked} session(s))")
    else:
        for u in _load()["users"]:
            print(f"{u['id']}  {u['role']:9s} {u['email']}  {u['name']}")


if __name__ == "__main__":
    main()
