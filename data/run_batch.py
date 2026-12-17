import os
import subprocess
import sys
import time
from datetime import datetime, timezone

# Une JVM à la fois : la mémoire reste bornée et chaque étape lit ce que la précédente vient d'écrire.
# Chaque étape garde le compte MinIO limité à ses zones (data/minio/policies).
STEPS = [
    ("load_catalog.py", "lake-ingest", "LAKE_INGEST_SECRET"),
    ("stage_catalog.py", "lake-staging", "LAKE_STAGING_SECRET"),
    ("curate_events.py", "lake-curated", "LAKE_CURATED_SECRET"),
    ("reco_aquasave.py", "lake-features", "LAKE_FEATURES_SECRET"),
    ("build_catalog.py", "lake-maintenance", "LAKE_MAINTENANCE_SECRET"),
]
INTERVAL = int(os.environ.get("BATCH_INTERVAL_MINUTES", "15")) * 60


def run_step(script, account, secret):
    env = {k: v for k, v in os.environ.items() if not k.startswith("LAKE_")}
    env.update(MINIO_ACCESS_KEY=account, MINIO_SECRET_KEY=os.environ[secret])
    start = time.monotonic()
    code = subprocess.run([sys.executable, script], env=env).returncode
    print(f"batch {script} code={code} duree={time.monotonic() - start:.0f}s", flush=True)
    return code


def run_once():
    for script, account, secret in STEPS:
        # Une étape en échec arrête la passe : les suivantes liraient des données incomplètes.
        if run_step(script, account, secret):
            return 1
    return 0


def main():
    once = "--once" in sys.argv
    while True:
        started = datetime.now(timezone.utc)
        code = run_once()
        print(f"batch passe du {started:%Y-%m-%d %H:%M:%S} UTC {'terminee' if code == 0 else 'interrompue'}",
              flush=True)
        if once:
            return code
        time.sleep(INTERVAL)


if __name__ == "__main__":
    sys.exit(main())
