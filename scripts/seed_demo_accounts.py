"""Create the seven demonstration accounts, one per role.

    python -m scripts.seed_demo_accounts

DEMONSTRATION ONLY. The default passwords below are public, so with them one person can hold all
three Gate 2 legs. Set the VINCARA_PW_* environment variables before running this anywhere that
is shared or shown outside the team.

Accounts go in the same users file as the server's: use the same API_DATA_DIR. An account that
already exists is left exactly as it is, password included. To change one, use
`python -m src.api.users add` with the same e-mail.
"""

from __future__ import annotations

import os

from src.api import users

# role: (name, public default password). add_user wants at least 10 characters.
DEMO_ACCOUNTS = {
    "analyst": ("Nandini Krishnan", "analyst@123"),
    "approver": ("Farhan Qureshi", "approver@123"),
    "admin": ("Leela Menon", "admin@1234"),
    "compliance": ("Tara Deshpande", "compliance@123"),
    "risk": ("Joseph Mathew", "risk@12345"),
    "it": ("Harpreet Gill", "it@1234567"),
    "viewer": ("Meenal Joshi", "viewer@123"),
}


def seed() -> None:
    existing = {u["email"].lower(): u["role"] for u in users._load()["users"]}
    for role, (name, default) in DEMO_ACCOUNTS.items():
        email, var = f"{role}@vincara.os", f"VINCARA_PW_{role.upper()}"
        if email in existing:
            print(f"already there  {email}  {existing[email]}")
            continue
        try:
            # `or`: a variable copied from .env.example with no value means "not set".
            users.add_user(email, name, role, os.environ.get(var) or default)
        except SystemExit as e:
            raise SystemExit(f"{var}: {e}") from None
        print(f"added          {email}  {role}")


if __name__ == "__main__":
    print("Demonstration accounts:")
    seed()
