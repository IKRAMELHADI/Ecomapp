"""Read-only Inventory connection check using literal credentials from .env.

Run: python docs/preuves/validation/PG-T06/verify_development.py
Exit code: 0 on success, 1 on failure or missing prerequisites.
"""
import datetime as dt
import hashlib
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys

ROOT = Path(__file__).resolve().parents[4]
SQL = """BEGIN READ ONLY;
SELECT current_user, current_database(), inet_server_addr(), inet_server_port(), current_setting('server_version'), current_setting('transaction_read_only');
SELECT count(*) AS stock_rows FROM inventory.stock;
COMMIT;
"""


def load_settings(path):
    """Read literal KEY=value settings, including quoted values and comments."""
    settings = {}
    for line in path.read_text(encoding="utf-8-sig").splitlines():
        line = line.strip()
        if not line or line.startswith("#"):
            continue
        if line.startswith("export "):
            line = line[7:].lstrip()
        key, separator, value = line.partition("=")
        if not separator:
            raise ValueError("Ligne .env sans affectation KEY=value")
        value = value.strip()
        if value.startswith(("'", '"')):
            closing = value.find(value[0], 1)
            if closing == -1 or (value[closing + 1:].strip() and not value[closing + 1:].strip().startswith("#")):
                raise ValueError("Valeur .env entre guillemets non valide")
            value = value[1:closing]
        else:
            value = value.split(" #", 1)[0].rstrip()
        if "${" in value:
            raise ValueError("Ce contrôle attend des valeurs .env littérales, sans interpolation")
        settings[key.strip()] = value
    return settings


def read_succeeded(stdout, database):
    rows = stdout.strip().splitlines()
    if len(rows) != 4 or rows[0] != "BEGIN" or rows[3] != "COMMIT":
        return False
    identity = rows[1].split("|")
    return (len(identity) == 6 and identity[0] == "inventory_service"
            and identity[1] == database and identity[-1] == "on"
            and rows[2].isdigit())


def main(root=ROOT, output_dir=None):
    output_root = Path(output_dir) if output_dir is not None else Path(__file__).resolve().parent
    out = output_root / ("development-" + dt.datetime.now(dt.timezone.utc).strftime("%Y%m%dT%H%M%S%fZ"))
    out.mkdir(parents=True)
    env_path = Path(root) / ".env"
    before = None
    passwords = []
    attempted = False
    result = {"date_utc": dt.datetime.now(dt.timezone.utc).isoformat(),
              "cible": "PostgreSQL de développement, docker-compose.yml, 127.0.0.1:5433",
              "attendu": "Connexion TCP inventory_service et lecture inventory.stock en READ ONLY",
              "sql": SQL,
              "commande": "python docs/preuves/validation/PG-T06/verify_development.py"}

    def redact(text):
        for password in sorted(passwords, key=len, reverse=True):
            text = text.replace(password, "<secret masqué>")
        return text

    try:
        before = hashlib.sha256(env_path.read_bytes()).hexdigest()
        settings = load_settings(env_path)
        passwords = [value for key, value in settings.items() if "PASSWORD" in key and value]
        if settings.get("INVENTORY_DB_USER") != "inventory_service":
            raise ValueError("INVENTORY_DB_USER doit désigner inventory_service")
        if not settings.get("INVENTORY_DB_PASSWORD") or not settings.get("POSTGRES_DB"):
            raise ValueError("INVENTORY_DB_PASSWORD ou POSTGRES_DB absent")
        psql = shutil.which("psql")
        if not psql:
            raise ValueError("Client psql absent")
        env = os.environ.copy()
        env.update(PGPASSWORD=settings["INVENTORY_DB_PASSWORD"], PGCONNECT_TIMEOUT="5", PGSSLMODE="disable",
                   PGOPTIONS="-c default_transaction_read_only=on -c statement_timeout=10000")
        args = [psql, "-X", "-w", "-h", "127.0.0.1", "-p", "5433", "-U", "inventory_service",
                "-d", settings["POSTGRES_DB"], "-v", "ON_ERROR_STOP=1", "-v", "VERBOSITY=verbose", "-A", "-t"]
        result["arguments_psql"] = [redact(arg) for arg in args]
        result["execution"] = "psql via subprocess ; SQL sur stdin ; PGPASSWORD en mémoire depuis .env"
        attempted = True
        proc = subprocess.run(args, input=SQL, text=True, encoding="utf-8", errors="replace", env=env,
                              stdout=subprocess.PIPE, stderr=subprocess.PIPE, timeout=20)
        result.update(code_retour=proc.returncode, stdout=redact(proc.stdout), stderr=redact(proc.stderr))
        result["statut"] = "OK" if proc.returncode == 0 and read_succeeded(proc.stdout, settings["POSTGRES_DB"]) else "ÉCHEC"
    except subprocess.TimeoutExpired:
        result.update(statut="ÉCHEC", erreur="Délai maximal de 20 secondes dépassé")
    except (OSError, ValueError) as exc:
        result.update(statut="ÉCHEC" if attempted else "NON EXÉCUTÉ", erreur=redact(str(exc)))
    try:
        result["env_inchange"] = before is not None and before == hashlib.sha256(env_path.read_bytes()).hexdigest()
    except OSError:
        result["env_inchange"] = False
    if result["statut"] == "OK" and not result["env_inchange"]:
        result.update(statut="ÉCHEC", erreur="Intégrité de .env non confirmée")
    (out / "results.json").write_text(json.dumps(result, ensure_ascii=False, indent=2), encoding="utf-8")
    report = ["# PG-T06 — Connexion Inventory à la base de développement", "",
              f"Date UTC : {result['date_utc']}", f"Cible : {result['cible']}",
              f"Attendu : {result['attendu']}", f"Statut : **{result['statut']}**", "",
              "Commande PowerShell depuis la racine du projet :", "```powershell", result["commande"], "```",
              "SQL :", "```sql", SQL, "```", f"Code retour : {result.get('code_retour', 'sans objet')}",
              "Observé :", "```text", result.get("stdout", "") + result.get("stderr", "") + result.get("erreur", ""), "```", "",
              f".env inchangé : {result['env_inchange']}. Aucune écriture SQL demandée."]
    (out / "rapport.md").write_text("\n".join(report) + "\n", encoding="utf-8")
    print(json.dumps(result, ensure_ascii=False, indent=2))
    print("Preuves : " + str(out))
    return 0 if result["statut"] == "OK" else 1


if __name__ == "__main__":
    sys.exit(main())
