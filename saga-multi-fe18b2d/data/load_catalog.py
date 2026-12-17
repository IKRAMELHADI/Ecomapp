import hashlib
import io
import json
import os
import sys
import urllib.request
from datetime import datetime, timezone
from pathlib import Path

from load_olist_raw import BUCKET, manifests, minio_client

SOURCE_FILE = Path(os.environ.get("CATALOG_FILE", Path(__file__).resolve().parent / "seed" / "aquasave_catalog.json"))
SERVICE_URL = os.environ.get("CATALOG_GRAPHQL_URL")
PREFIX = "catalog"
FILE_NAME = "aquasave_catalog.json"
QUERY = "{ products { product_id name category price_cents status description attributes } }"

SERVICE = {
    "jeu": "Catalogue AquaSave",
    "origine": "service Catalogue, lecture GraphQL publique (query products)",
    "responsable": "Idriss pour le dépôt ; Ikram pour le service Catalogue",
    "frequence": "à chaque passe du batch, nouveau dépôt seulement si le catalogue a changé",
    "devise": "EUR",
}
# Premier démarrage (catalogue encore vide) ou lancement sans le service : le fichier chargé par le seed.
FILE = {
    "jeu": "Catalogue de départ AquaSave",
    "origine": "data/seed/aquasave_catalog.json",
    "responsable": "Idriss pour le dépôt ; le contenu vient du catalogue de démonstration de l'équipe",
    "frequence": "nouveau dépôt seulement si le fichier change",
    "devise": "EUR",
}


def fetch_service(url):
    request = urllib.request.Request(url, data=json.dumps({"query": QUERY}).encode(),
                                     headers={"Content-Type": "application/json"})
    with urllib.request.urlopen(request, timeout=30) as response:
        body = json.load(response)
    if body.get("errors"):
        raise RuntimeError(body["errors"][0].get("message"))
    # Le service ne porte pas de devise : les prix du catalogue AquaSave sont en euros.
    products = [{**p, "currency": "EUR"} for p in body["data"]["products"]]
    products.sort(key=lambda p: (len(p["product_id"]), p["product_id"]))
    # Clés et produits triés : le même catalogue donne les mêmes octets, donc la même empreinte.
    return json.dumps({"source": "catalog-service", "products": products}, ensure_ascii=False, sort_keys=True,
                      indent=2).encode("utf-8")


def describe(raw, name):
    doc = json.loads(raw)
    return {
        "fichier": name,
        "taille_octets": len(raw),
        "sha256": hashlib.sha256(raw).hexdigest(),
        "version": doc.get("source"),
        "colonnes": sorted({key for product in doc["products"] for key in product}),
        "enregistrements": len(doc["products"]),
    }


def latest_deposit(client):
    deposits = [(folder, f) for folder, manifest in manifests(client, PREFIX) for f in manifest["fichiers"]]
    return max(deposits, key=lambda d: d[0]) if deposits else None


def read_source(latest):
    if SERVICE_URL:
        try:
            raw = fetch_service(SERVICE_URL)
            if json.loads(raw)["products"]:
                return raw, SERVICE
            print("service Catalogue vide")
        except (OSError, ValueError, RuntimeError, KeyError) as error:
            print(f"service Catalogue injoignable : {error}")
        if latest:
            return None, None
    if not SOURCE_FILE.exists():
        print(f"catalogue introuvable : {SOURCE_FILE}")
        return None, None
    return SOURCE_FILE.read_bytes(), FILE


def main():
    client = minio_client()
    latest = latest_deposit(client)
    raw, source = read_source(latest)
    if raw is None:
        if latest:
            print(f"dernier dépôt gardé : {latest[0]}")
        return 0 if latest else 1
    described = describe(raw, FILE_NAME)
    # Comparé au dernier dépôt seulement : un retour à une ancienne version du fichier est redéposé.
    known = latest is not None and latest[1]["sha256"] == described["sha256"]
    print(f"{source['origine']} : {described['enregistrements']} produits, {described['taille_octets']} octets, "
          f"{'déjà déposé, ignoré' if known else 'à déposer'}")
    if known:
        return 0

    now = datetime.now(timezone.utc)
    folder = f"{PREFIX}/ingestion_ts={now:%Y%m%dT%H%M%SZ}"
    client.put_object(BUCKET, f"{folder}/{FILE_NAME}", io.BytesIO(raw), len(raw), content_type="application/json")
    manifest = {**source, "ingere_le": now.isoformat(), "dossier": f"s3a://{BUCKET}/{folder}/", "fichiers": [described]}
    body = json.dumps(manifest, ensure_ascii=False, indent=2).encode("utf-8")
    client.put_object(BUCKET, f"{folder}/_manifest.json", io.BytesIO(body), len(body), content_type="application/json")
    print(f"catalogue déposé dans s3a://{BUCKET}/{folder}/")
    return 0


if __name__ == "__main__":
    sys.exit(main())
