"""Prépare le fichier .env d'un clone neuf, ou complète un .env existant.

Les valeurs déjà présentes sont conservées ; seules les variables absentes de .env sont ajoutées depuis .env.example.
"""
import base64
import hashlib
import json
import os
from pathlib import Path
import re
import secrets

ROOT = Path(__file__).resolve().parents[1]
PLACEHOLDERS = ("change-me", "replace_with")
# Un compte par rôle de l'énoncé qui se connecte à l'écran ; service_account ne se connecte pas.
DEMO_ROLES = ("admin", "analyst", "logistics", "catalog_manager")
ASSIGNMENT = re.compile(r"^([A-Z][A-Z0-9_]*)=(.*)$")


def verifier(password):
    """Même empreinte que services.security.password_verifier : sel de 16 octets suivi du condensé scrypt."""
    salt = secrets.token_bytes(16)
    digest = hashlib.scrypt(password.encode(), salt=salt, n=16384, r=8, p=1)
    return base64.urlsafe_b64encode(salt + digest).decode()


def accounts(password):
    return json.dumps({role: {"role": role, "password": verifier(password)} for role in DEMO_ROLES},
                      separators=(",", ":"))


def filled(value):
    # Hexadécimal : jamais de tiret en tête (mc le lirait comme une option) et 32 caractères, sous la limite de 40
    # de MinIO pour une clé secrète.
    return secrets.token_hex(16) if any(mark in value for mark in PLACEHOLDERS) else value


def complete(example, current=""):
    """Le texte de .env : les lignes existantes, puis les variables de l'exemple qui manquent, remplies."""
    lines = current.splitlines()
    values = {m[1]: m[2] for m in map(ASSIGNMENT.match, lines) if m}
    added = []
    for line in example.splitlines():
        match = ASSIGNMENT.match(line)
        if match and match[1] not in values:
            values[match[1]] = filled(match[2])
            added.append(f"{match[1]}={values[match[1]]}")
    if values.get("AQUASAVE_ACCOUNTS", "").strip("'\"") in ("", "{}"):
        # Entre apostrophes : Docker Compose lit alors le JSON tel quel.
        entry = f"AQUASAVE_ACCOUNTS='{accounts(values['AQUASAVE_DEMO_PASSWORD'])}'"
        lines = [line for line in lines if not line.startswith("AQUASAVE_ACCOUNTS=")]
        added = [line for line in added if not line.startswith("AQUASAVE_ACCOUNTS=")] + [entry]
    return "\n".join(lines + added) + "\n", len(added)


def main(root=ROOT):
    env = root / ".env"
    example = (root / ".env.example").read_text(encoding="utf-8")
    current = env.read_text(encoding="utf-8") if env.exists() else ""
    text, added = complete(example, current)
    if added:
        env.write_text(text, encoding="utf-8")
        if os.name == "posix":
            env.chmod(0o600)
    print(f"{added} variable(s) ajoutée(s) à .env. Le mot de passe des comptes de démonstration est dans .env.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
