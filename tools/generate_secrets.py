#!/usr/bin/env python3
"""Generate first-install EVIDENCE-X secrets without printing secret material."""
from __future__ import annotations

import base64
import os
import secrets
from pathlib import Path

ENV_FILE = Path(".env")
GENERATORS = {
    "EVIDENCE_X_API_KEY": lambda: secrets.token_urlsafe(48),
    "POSTGRES_PASSWORD": lambda: secrets.token_urlsafe(36),
    "EVIDENCE_X_EVIDENCE_KEY": lambda: base64.urlsafe_b64encode(secrets.token_bytes(32)).decode("ascii"),
}
PLACEHOLDERS = {
    "EVIDENCE_X_API_KEY": "REPLACE_WITH_RANDOM_STRING",
    "POSTGRES_PASSWORD": "REPLACE_WITH_LONG_RANDOM",
    "EVIDENCE_X_EVIDENCE_KEY": "REPLACE_WITH_FERNET_KEY",
}


def main() -> int:
    if not ENV_FILE.is_file():
        raise SystemExit("ERROR: .env not found. Copy .env.example to .env first.")
    lines = ENV_FILE.read_text(encoding="utf-8").splitlines()
    positions: dict[str, int] = {}
    values: dict[str, str] = {}
    for index, line in enumerate(lines):
        if "=" not in line or line.lstrip().startswith("#"):
            continue
        key, _, value = line.partition("=")
        if key in GENERATORS:
            if key in positions:
                raise SystemExit(f"ERROR: duplicate {key} entries in .env")
            positions[key] = index
            values[key] = value.strip()
    missing = set(GENERATORS) - set(positions)
    if missing:
        raise SystemExit("ERROR: missing required entries in .env: " + ", ".join(sorted(missing)))

    generated = []
    for key, make_value in GENERATORS.items():
        current = values[key]
        if current and not current.startswith(PLACEHOLDERS[key]):
            continue
        lines[positions[key]] = f"{key}={make_value()}"
        generated.append(key)

    if not generated:
        print("No changes: all three secrets are already configured. Existing keys were not rotated.")
        return 0

    temporary = ENV_FILE.with_name(".env.tmp")
    temporary.write_text("\n".join(lines) + "\n", encoding="utf-8")
    try:
        os.chmod(temporary, 0o600)
    except OSError:
        pass
    temporary.replace(ENV_FILE)
    try:
        os.chmod(ENV_FILE, 0o600)
    except OSError:
        pass
    print("Generated/updated: " + ", ".join(generated))
    print("Secret values were not printed. Keep .env private and back up EVIDENCE_X_EVIDENCE_KEY securely.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
