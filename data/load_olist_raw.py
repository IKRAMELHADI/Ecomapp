import csv
import hashlib
import io
import json
import os
import sys
from datetime import datetime, timezone
from pathlib import Path
from urllib.parse import urlparse

from minio import Minio

SOURCE_DIR = Path(os.environ.get("OLIST_DIR", "/olist"))
BUCKET = "raw"
PREFIX = "olist"

SOURCE = {
    "jeu": "Brazilian E-Commerce Public Dataset by Olist",
    "origine": "https://www.kaggle.com/datasets/olistbr/brazilian-ecommerce",
    "licence": "CC BY-NC-SA 4.0",
    "responsable": "Idriss",
    "frequence": "chargement unique de l'historique, relancé si les fichiers changent",
    "devise": "BRL",
    "fuseau_des_dates": "America/Sao_Paulo",
}


def describe(path):
    sha = hashlib.sha256()
    with path.open("rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            sha.update(chunk)
    # Un vrai lecteur CSV : les commentaires des avis contiennent des retours à la ligne entre guillemets.
    with path.open(encoding="utf-8-sig", newline="") as f:
        reader = csv.reader(f)
        columns = next(reader)
        records = sum(1 for _ in reader)
    return {
        "fichier": path.name,
        "taille_octets": path.stat().st_size,
        "sha256": sha.hexdigest(),
        "colonnes": columns,
        "enregistrements": records,
    }


def to_load(descriptions, known):
    return [d for d in descriptions if d["sha256"] not in known]


def minio_client():
    endpoint = urlparse(os.environ.get("MINIO_ENDPOINT", "http://minio:9000"))
    return Minio(
        endpoint.netloc,
        access_key=os.environ["MINIO_ROOT_USER"],
        secret_key=os.environ["MINIO_ROOT_PASSWORD"],
        secure=endpoint.scheme == "https",
    )


def manifests(client):
    for obj in client.list_objects(BUCKET, prefix=f"{PREFIX}/", recursive=True):
        if obj.object_name.endswith("/_manifest.json"):
            response = client.get_object(BUCKET, obj.object_name)
            try:
                yield obj.object_name.rsplit("/", 1)[0], json.loads(response.read())
            finally:
                response.close()
                response.release_conn()


def known_checksums(client):
    return {f["sha256"] for _, manifest in manifests(client) for f in manifest["fichiers"]}


def main():
    files = sorted(SOURCE_DIR.glob("*.csv"))
    if not files:
        print(f"aucun CSV dans {SOURCE_DIR}")
        return 1

    client = minio_client()
    descriptions = [describe(path) for path in files]
    new = to_load(descriptions, known_checksums(client))
    for d in descriptions:
        status = "à déposer" if d in new else "déjà déposé, ignoré"
        print(f"{d['fichier']} : {d['enregistrements']} enregistrements, {d['taille_octets']} octets, {status}")
    if not new:
        print("rien de nouveau à déposer")
        return 0

    # Un dossier par dépôt, horodaté : un fichier rechargé ne remplace jamais une version déjà déposée.
    now = datetime.now(timezone.utc)
    folder = f"{PREFIX}/ingestion_ts={now:%Y%m%dT%H%M%SZ}"
    for d in new:
        client.fput_object(BUCKET, f"{folder}/{d['fichier']}", str(SOURCE_DIR / d["fichier"]), content_type="text/csv")

    manifest = {**SOURCE, "ingere_le": now.isoformat(), "dossier": f"s3a://{BUCKET}/{folder}/", "fichiers": new}
    body = json.dumps(manifest, ensure_ascii=False, indent=2).encode("utf-8")
    client.put_object(BUCKET, f"{folder}/_manifest.json", io.BytesIO(body), len(body), content_type="application/json")
    print(f"{len(new)} fichiers déposés dans s3a://{BUCKET}/{folder}/")
    return 0


if __name__ == "__main__":
    sys.exit(main())
