"""Prépare un clone neuf : .env, secrets/ et comptes de démonstration.

Crée les fichiers locaux de la recette neuve. Une relance conserve les valeurs existantes.
"""
import base64
import hashlib
import json
import os
from pathlib import Path
import re
import secrets
import stat

ROOT = Path(__file__).resolve().parents[1]
PLACEHOLDERS = ("change-me", "replace_with")
SECRET_FILES = ("pg_admin_password", "inventory_db_password", "payments_db_password", "orders_db_password")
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
    return secrets.token_urlsafe(32) if any(mark in value for mark in PLACEHOLDERS) else value


def complete(example):
    """Le texte de .env : les lignes existantes (ou celles de l'exemple), puis les variables qui manquent."""
    lines, values = [], {}
    for line in example.splitlines():
        match = ASSIGNMENT.match(line)
        if match:
            values[match[1]] = filled(match[2])
            line = f"{match[1]}={values[match[1]]}"
        lines.append(line)
    if values.get("AQUASAVE_ACCOUNTS", "").strip("'\"") in ("", "{}"):
        # Entre apostrophes : Docker Compose lit alors le JSON tel quel.
        entry = f"AQUASAVE_ACCOUNTS='{accounts(values['AQUASAVE_DEMO_PASSWORD'])}'"
        lines = [line for line in lines if not line.startswith("AQUASAVE_ACCOUNTS=")] + [entry]
    return "\n".join(lines) + "\n"


def private_file(path):
    if path.is_symlink() or not path.is_file() or path.stat().st_mode & 0o077:
        raise ValueError(f"{path.name} doit être un fichier privé (chmod 600).")


def create_private(path, value):
    with os.fdopen(os.open(path, os.O_CREAT | os.O_EXCL | os.O_WRONLY, 0o600), "w", encoding="utf-8") as file:
        file.write(value)


def main(root=ROOT):
    env = root / ".env"
    folder = root / "secrets"
    folder.mkdir(mode=0o700, exist_ok=True)
    metadata = folder.lstat()
    if not stat.S_ISDIR(metadata.st_mode) or metadata.st_mode & 0o077:
        raise ValueError("Le dossier secrets doit être privé (chmod 700).")
    if env.exists() or env.is_symlink():
        private_file(env)
    else:
        example = (root / ".env.example").read_text(encoding="utf-8")
        create_private(env, complete(example))
    for name in SECRET_FILES:
        file = folder / f"{name}.txt"
        if file.exists() or file.is_symlink():
            private_file(file)
        else:
            create_private(file, secrets.token_urlsafe(24))
    print("Configuration locale prête. Le mot de passe des comptes de démonstration est dans .env.")
    return 0


if __name__ == "__main__":
    try:
        raise SystemExit(main())
    except (OSError, ValueError) as error:
        raise SystemExit(str(error))
