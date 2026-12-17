import fnmatch
import json
import os
import sys
from datetime import datetime, timezone
from pathlib import Path

from delta.tables import DeltaTable

from load_olist_raw import manifests, minio_client
from spark import clear_delta_cache, spark_session

CATALOG_FILE = Path(__file__).with_name("catalog.json")
CATALOG_TABLE = os.environ.get("DATA_CATALOG_TABLE", "consumption/data_catalog")
OUT_DIR = Path(os.environ.get("CATALOG_OUT", "/out"))
BUCKETS = ["raw", "staging", "curated", "consumption"]
FILES = ("csv", "json")
FIELDS = ["chemin", "zone", "format", "description", "origine", "responsable", "frequence", "produit_par",
          "transformations", "cle", "donnees_personnelles", "exposition", "conservation"]
REQUIRED = ["origine", "responsable", "frequence", "exposition", "conservation"]
SCHEMA = (
    "chemin string, zone string, format string, description string, origine string, responsable string, "
    "frequence string, produit_par string, transformations string, cle string, donnees_personnelles string, "
    "exposition string, conservation string, "
    "tables int, lignes long, version long, derniere_ecriture timestamp, fichiers long, octets long, "
    "partitions string, schema string, catalogue_le timestamp"
)
COLUMNS = [c.split()[0] for c in SCHEMA.split(", ")]


def load_entries(path=CATALOG_FILE):
    return json.loads(path.read_text(encoding="utf-8"))["datasets"]


def lake_tables(client):
    found = set()
    for bucket in BUCKETS:
        for obj in client.list_objects(bucket, recursive=True):
            if "/_delta_log/" in obj.object_name:
                found.add(f"{bucket}/{obj.object_name.split('/_delta_log/')[0]}")
    return found


def matches(entry, found):
    return sorted(p for p in found if fnmatch.fnmatchcase(p, entry["chemin"]))


def coverage(entries, found, csv_present):
    delta = [e for e in entries if e["format"] == "delta"]
    undescribed = sorted(p for p in found if not any(fnmatch.fnmatchcase(p, e["chemin"]) for e in delta))
    missing = [e["chemin"] for e in delta if not matches(e, found)]
    missing += [e["chemin"] for e in entries if e["format"] in FILES and e["chemin"] not in csv_present]
    return undescribed, missing


def incomplete(entries):
    return [f"{e['chemin']} : {field}" for e in entries for field in REQUIRED if not str(e.get(field) or "").strip()]


def delta_metadata(spark, uri):
    table = DeltaTable.forPath(spark, uri)
    detail = table.detail().first()
    last = table.history(1).first()
    df = spark.read.format("delta").load(uri)
    meta = {
        "lignes": df.count(),
        "version": last.version,
        "derniere_ecriture": last.timestamp,
        "operation": last.operation,
        "fichiers": detail.numFiles,
        "octets": detail.sizeInBytes,
        "partitions": list(detail.partitionColumns),
        "schema": [f"{f.name} {f.dataType.simpleString()}" for f in df.schema.fields],
    }
    clear_delta_cache(spark)
    return meta


def csv_metadata(found_manifests):
    latest, deposits = {}, []
    for folder, manifest in sorted(found_manifests, key=lambda m: m[0]):
        deposits.append(datetime.fromisoformat(manifest["ingere_le"]).astimezone(timezone.utc).replace(tzinfo=None))
        for f in manifest["fichiers"]:
            latest[f["fichier"]] = f
    return {
        "lignes": sum(f["enregistrements"] for f in latest.values()),
        "version": len(deposits),
        "derniere_ecriture": max(deposits) if deposits else None,
        "operation": "dépôt",
        "fichiers": len(latest),
        "octets": sum(f["taille_octets"] for f in latest.values()),
        "partitions": ["ingestion_ts"],
        "schema": [f"{name} ({f['enregistrements']} enregistrements)" for name, f in sorted(latest.items())],
    }


def summarize(entry, metas, now):
    row = {k: entry[k] for k in FIELDS}
    row["cle"] = ", ".join(entry["cle"])
    row.update(
        tables=len(metas),
        lignes=sum(m["lignes"] for m in metas) if metas else None,
        version=max(m["version"] for m in metas) if metas else None,
        derniere_ecriture=max(m["derniere_ecriture"] for m in metas) if metas else None,
        fichiers=sum(m["fichiers"] for m in metas) if metas else None,
        octets=sum(m["octets"] for m in metas) if metas else None,
        partitions=", ".join(metas[0]["partitions"]) if metas else None,
        schema=", ".join(metas[0]["schema"]) if metas else None,
        catalogue_le=now,
    )
    return row


def checks(entries, found, csv_present):
    undescribed, missing = coverage(entries, found, csv_present)
    # Le profil olist et les scripts de preuve ne tournent qu'à la demande : sur un lake neuf, leurs tables
    # manquent sans que ce soit une panne.
    on_demand = {e["chemin"] for e in entries if e.get("a_la_demande")}
    pending = [p for p in missing if p in on_demand]
    missing = [p for p in missing if p not in on_demand]
    expected = len(entries) - len(on_demand)
    empty = incomplete(entries)
    return [
        {"controle": "toute table Delta du lake est décrite", "valeur": ", ".join(undescribed) or f"{len(found)} tables, toutes décrites",
         "etat": "ALERTE" if undescribed else "OK"},
        {"controle": "toute entrée attendue au démarrage existe dans le lake", "valeur": ", ".join(missing) or f"{expected} entrées présentes",
         "etat": "ALERTE" if missing else "OK"},
        {"controle": "entrées produites à la demande (profil olist, scripts de preuve)",
         "valeur": f"{len(on_demand) - len(pending)} présentes sur {len(on_demand)}"
                   + (f", pas encore produites : {', '.join(pending)}" if pending else ""),
         "etat": "INFO"},
        {"controle": "origine, responsable, fréquence, exposition et conservation renseignés", "valeur": ", ".join(empty) or "tous renseignés",
         "etat": "ALERTE" if empty else "OK"},
    ]


def render(rows, results, now):
    state = "ALERTE" if any(c["etat"] == "ALERTE" for c in results) else "OK"
    out = [
        "# Catalogue de données du lake",
        "",
        f"Généré le {now:%Y-%m-%d %H:%M:%S} UTC. État des contrôles : **{state}**.",
        "",
        "## Contrôles de recette",
        "",
        "| Contrôle | Valeur | État |",
        "|---|---|---|",
        *[f"| {c['controle']} | {c['valeur']} | {c['etat']} |" for c in results],
        "",
        "## Vue d'ensemble",
        "",
        "| Zone | Jeu de données | Description | Origine | Responsable | Fréquence | Lignes | Dernière écriture (UTC) |",
        "|---|---|---|---|---|---|---|---|",
    ]
    for r in rows:
        written = f"{r['derniere_ecriture']:%Y-%m-%d %H:%M:%S}" if r["derniere_ecriture"] else "absent"
        out.append(f"| {r['zone']} | `{r['chemin']}` | {r['description']} | {r['origine']} | {r['responsable']} | "
                   f"{r['frequence']} | {r['lignes'] if r['lignes'] is not None else ''} | {written} |")
    out += ["", "## Détail", ""]
    for r in rows:
        size = f"{r['octets'] / 1e6:.1f} Mo" if r["octets"] is not None else "?"
        out += [
            f"### `{r['chemin']}`",
            "",
            f"- Format : {r['format']}. Produit par : {r['produit_par']}.",
            f"- Transformations : {r['transformations']}",
            f"- Clé : {r['cle'] or 'aucune (ligne entière)'}.",
            f"- Données personnelles : {r['donnees_personnelles']}",
            f"- Exposition : {r['exposition']}",
            f"- Conservation : {r['conservation']}",
            f"- Tables : {r['tables']}, version {r['version']}, {r['fichiers']} fichiers, {size}, "
            f"partitions : {r['partitions'] or 'aucune'}.",
            f"- Schéma : {r['schema'] or 'absent'}",
            "",
        ]
    return "\n".join(out)


def main():
    entries = load_entries()
    client = minio_client()
    spark = spark_session("build_catalog")
    spark.sparkContext.setLogLevel("WARN")
    now = datetime.now(timezone.utc).replace(tzinfo=None, microsecond=0)

    def describe(entry, found):
        if entry["format"] in FILES:
            # Fichiers déposés tels quels en zone raw (Olist, catalogue) : décrits par leurs manifestes.
            found_manifests = list(manifests(client, entry["chemin"].removeprefix("raw/")))
            return summarize(entry, [csv_metadata(found_manifests)] if found_manifests else [], now)
        return summarize(entry, [delta_metadata(spark, f"s3a://{p}") for p in matches(entry, found)], now)

    found = lake_tables(client)
    rows = [describe(e, found) for e in entries]
    catalog_df = spark.createDataFrame([tuple(r[c] for c in COLUMNS) for r in rows], SCHEMA).coalesce(1)
    catalog_df.write.format("delta").mode("overwrite").option("overwriteSchema", "true").save(f"s3a://{CATALOG_TABLE}")

    # Relue après l'écriture : au premier lancement, la table du catalogue n'existait pas encore.
    found = lake_tables(client)
    rows = [describe(e, found) if e["chemin"] == CATALOG_TABLE else r for e, r in zip(entries, rows)]
    csv_present = {r["chemin"] for r in rows if r["format"] in FILES and r["tables"]}
    results = checks(entries, found, csv_present)

    run_dir = OUT_DIR / f"run-{now:%Y%m%dT%H%M%SZ}"
    run_dir.mkdir(parents=True, exist_ok=True)
    (run_dir / "catalogue.md").write_text(render(rows, results, now), encoding="utf-8")
    payload = {"genere_le": now, "controles": results, "jeux_de_donnees": rows}
    (run_dir / "catalogue.json").write_text(json.dumps(payload, ensure_ascii=False, indent=2, default=str), encoding="utf-8")

    for c in results:
        print(f"catalogue {c['etat']} {c['controle']} : {c['valeur']}", flush=True)
    print(f"catalogue entrees={len(rows)} tables_delta={len(found)} rapport={run_dir} table=s3a://{CATALOG_TABLE}", flush=True)
    spark.stop()
    return 1 if any(c["etat"] == "ALERTE" for c in results) else 0


if __name__ == "__main__":
    sys.exit(main())
