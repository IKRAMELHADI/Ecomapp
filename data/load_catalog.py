import hashlib
import io
import json
import os
import sys
from datetime import datetime, timezone
from pathlib import Path

from load_olist_raw import BUCKET, manifests, minio_client

SOURCE_FILE = Path(os.environ.get("CATALOG_FILE", Path(__file__).resolve().parent / "seed" / "aquasave_catalog.json"))
PREFIX = "catalog"

# En attendant le service Catalogue dans le compose : c'est le fichier chargé dans Catalog et dans Inventory.
SOURCE = {
    "jeu": "Catalogue de départ AquaSave",
    "origine": "data/seed/aquasave_catalog.json",
    "responsable": "Idriss pour le dépôt ; le contenu vient du catalogue de démonstration de l'équipe",
    "frequence": "nouveau dépôt seulement si le fichier change",
    "devise": "EUR",
}


def describe(path):
    raw = path.read_bytes()
    doc = json.loads(raw)
    return {
        "fichier": path.name,
        "taille_octets": len(raw),
        "sha256": hashlib.sha256(raw).hexdigest(),
        "version": doc.get("source"),
        "colonnes": sorted({key for product in doc["products"] for key in product}),
        "enregistrements": len(doc["products"]),
    }


def latest_deposit(client):
    deposits = [(folder, f) for folder, manifest in manifests(client, PREFIX) for f in manifest["fichiers"]]
    return max(deposits, key=lambda d: d[0]) if deposits else None


def main():
    if not SOURCE_FILE.exists():
        print(f"catalogue introuvable : {SOURCE_FILE}")
        return 1

    client = minio_client()
    described = describe(SOURCE_FILE)
    latest = latest_deposit(client)
    # Comparé au dernier dépôt seulement : un retour à une ancienne version du fichier est redéposé.
    known = latest is not None and latest[1]["sha256"] == described["sha256"]
    print(f"{described['fichier']} : {described['enregistrements']} produits, {described['taille_octets']} octets, "
          f"{'déjà déposé, ignoré' if known else 'à déposer'}")
    if known:
        return 0

    now = datetime.now(timezone.utc)
    folder = f"{PREFIX}/ingestion_ts={now:%Y%m%dT%H%M%SZ}"
    client.fput_object(BUCKET, f"{folder}/{described['fichier']}", str(SOURCE_FILE), content_type="application/json")
    manifest = {**SOURCE, "ingere_le": now.isoformat(), "dossier": f"s3a://{BUCKET}/{folder}/", "fichiers": [described]}
    body = json.dumps(manifest, ensure_ascii=False, indent=2).encode("utf-8")
    client.put_object(BUCKET, f"{folder}/_manifest.json", io.BytesIO(body), len(body), content_type="application/json")
    print(f"catalogue déposé dans s3a://{BUCKET}/{folder}/")
    return 0


if __name__ == "__main__":
    sys.exit(main())
