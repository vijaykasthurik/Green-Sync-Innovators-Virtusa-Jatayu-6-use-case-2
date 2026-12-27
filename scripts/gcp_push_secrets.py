"""Push allowed secrets from local .env to Google Secret Manager via stdin.

Reads exact UTF-8 bytes (no trailing newline, no BOM). Prints secret names only —
NEVER prints, logs, or passes secret values on command lines.
"""

from __future__ import annotations

import os
import shutil
import subprocess
import sys
from pathlib import Path

ALLOWED_SECRETS = (
    "DATABASE_URL",
    "API_SESSION_SECRET",
    "BEDROCK_API_KEY_1",
    "BEDROCK_API_KEY_2",
    "BEDROCK_API_KEY_3",
    "BEDROCK_API_KEY_4",
    "BEDROCK_API_KEY_5",
    "TYPHOON_API_KEY_1",
    "TYPHOON_API_KEY_2",
    "TYPHOON_API_KEY_3",
    "TYPHOON_API_KEY_4",
    "NVIDIA_API_KEY",
    "A2A_BEARER_TOKEN",
)


def _gcloud_exe() -> str:
    if os.name == "nt":
        found = shutil.which("gcloud.cmd") or shutil.which("gcloud")
    else:
        found = shutil.which("gcloud")
    if not found:
        raise SystemExit("gcloud CLI not found in PATH")
    return found


def _parse_env(env_path: Path) -> dict[str, str]:
    out: dict[str, str] = {}
    raw = env_path.read_text(encoding="utf-8-sig")
    for line in raw.splitlines():
        s = line.strip()
        if not s or s.startswith("#") or "=" not in s:
            continue
        k, v = s.split("=", 1)
        k = k.strip()
        v = v.strip()
        if len(v) >= 2 and v[0] == v[-1] and v[0] in ("'", '"'):
            v = v[1:-1]
        if v:
            out[k] = v
    return out


def _secret_exists(gcloud: str, project: str, name: str) -> bool:
    proc = subprocess.run(
        [gcloud, "secrets", "describe", name, f"--project={project}"],
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
        check=False,
    )
    return proc.returncode == 0


def main() -> int:
    repo_root = Path(__file__).resolve().parents[1]
    env_path = repo_root / ".env"
    if not env_path.is_file():
        print("ERROR: .env not found", file=sys.stderr)
        return 1

    gcloud = _gcloud_exe()
    project = os.environ.get("GCP_PROJECT_ID", "").strip()
    if not project:
        res = subprocess.run(
            [gcloud, "config", "get-value", "project"],
            capture_output=True,
            text=True,
            check=True,
        )
        project = res.stdout.strip()
    if not project or project == "(unset)":
        print("ERROR: GCP project not set (pass GCP_PROJECT_ID or run gcloud config set project)", file=sys.stderr)
        return 1

    env_vals = _parse_env(env_path)
    pushed: list[str] = []
    skipped: list[str] = []

    for name in ALLOWED_SECRETS:
        val = env_vals.get(name, "")
        if not val:
            skipped.append(name)
            continue
        payload = val.encode("utf-8")
        if _secret_exists(gcloud, project, name):
            cmd = [gcloud, "secrets", "versions", "add", name, f"--project={project}", "--data-file=-"]
            action = "version_added"
        else:
            cmd = [
                gcloud,
                "secrets",
                "create",
                name,
                f"--project={project}",
                "--replication-policy=automatic",
                "--data-file=-",
            ]
            action = "created"
        proc = subprocess.run(cmd, input=payload, stdout=subprocess.DEVNULL, stderr=subprocess.PIPE, check=False)
        if proc.returncode != 0:
            err = proc.stderr.decode("utf-8", errors="replace").strip()
            print(f"FAILED {name} ({action}): {err}", file=sys.stderr)
            return 1
        print(f"{action}: {name}")
        pushed.append(name)

    print(f"Done. pushed={len(pushed)} skipped={len(skipped)}")
    if skipped:
        print("Skipped (not set in .env): " + ", ".join(skipped))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
