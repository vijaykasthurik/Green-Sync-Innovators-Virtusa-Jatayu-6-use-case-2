"""Manage the users file.

python -m src.api.users add someone@bank.example --name "A Person" --role approver
(password read from the API_NEW_PASSWORD env var, or prompted without echo)
python -m src.api.users list
"""

from __future__ import annotations

import argparse
import getpass
import json
import os
import secrets

from src.api.auth import ROLE_RANK, hash_password
from src.api.config import get_settings
from src.api.storage import write_json_atomic


def _load() -> dict:
    p = get_settings().resolved_users_file
    if p.is_file():
        return json.loads(p.read_text(encoding="utf-8"))
    return {"users": []}


def add_user(email: str, name: str, role: str, password: str) -> dict:
    if role not in ROLE_RANK:
        raise SystemExit(f"role must be one of {sorted(ROLE_RANK)}")
    if len(password) < 10:
        raise SystemExit("password must be at least 10 characters")
    data = _load()
    data["users"] = [u for u in data["users"] if u["email"].lower() != email.lower()]
    user = {
        "id": "u-" + secrets.token_hex(4),
        "email": email,
        "name": name,
        "role": role,
        "password_hash": hash_password(password),
    }
    data["users"].append(user)
    write_json_atomic(get_settings().resolved_users_file, data)
    return user


def main() -> None:
    ap = argparse.ArgumentParser()
    sub = ap.add_subparsers(dest="cmd", required=True)
    a = sub.add_parser("add")
    a.add_argument("email")
    a.add_argument("--name", required=True)
    a.add_argument("--role", required=True, choices=sorted(ROLE_RANK))
    sub.add_parser("list")
    args = ap.parse_args()
    if args.cmd == "add":
        pw = os.environ.get("API_NEW_PASSWORD") or getpass.getpass("Password: ")
        u = add_user(args.email, args.name, args.role, pw)
        print(f"added {u['email']} ({u['role']}) id={u['id']}")
    else:
        for u in _load()["users"]:
            print(f"{u['id']}  {u['role']:9s} {u['email']}  {u['name']}")


if __name__ == "__main__":
    main()
