import json
import os
import statistics
import sys
import time
from datetime import datetime, timezone
from pathlib import Path
from urllib.parse import unquote

from delta.exceptions import DeltaConcurrentModificationException
from delta.tables import DeltaTable
from pyspark.sql import functions as F

from build_catalog import lake_tables
from load_olist_raw import minio_client
from spark import AUTO_COMPACT, spark_session

OUT_DIR = Path(os.environ.get("COMPACT_OUT", "/out"))
# Une table est compactée à partir de 10 fichiers d'une taille moyenne sous 32 Mo : en dessous, le gain ne
# couvre pas la réécriture, et les tables Olist réécrites en 3 fichiers de quelques Mo restent telles quelles.
MIN_FILES = 10
MAX_AVG_BYTES = 32 * 1024 * 1024
READS = 3


def needs_compaction(files, size):
    return files >= MIN_FILES and size / files < MAX_AVG_BYTES


def skip_reason(properties, files, size):
    # Une table écrite par un flux est compactée par ce flux : un OPTIMIZE lancé d'ici ferait deux programmes
    # qui écrivent dans la même table, ce que le LogStore S3 par défaut ne protège pas.
    if properties.get(AUTO_COMPACT) == "true":
        return "compactée par son flux"
    if not needs_compaction(files, size):
        return "sous le seuil"
    return None


def object_sizes(client, table):
    # Les noms de fichiers Delta contiennent un UUID : le nom seul identifie un fichier dans la table.
    bucket, prefix = table.split("/", 1)
    return {o.object_name.rsplit("/", 1)[1]: o.size
            for o in client.list_objects(bucket, prefix=f"{prefix}/", recursive=True)
            if "/_delta_log/" not in o.object_name}


def version_df(spark, uri, version):
    return spark.read.format("delta").option("versionAsOf", version).load(uri)


def file_names(spark, uri, version):
    return [unquote(f).rsplit("/", 1)[1] for f in version_df(spark, uri, version).inputFiles()]


def fingerprint(df):
    # Somme des empreintes de lignes : indépendante de l'ordre et du découpage en fichiers, et oblige à tout lire.
    row = df.select(F.count(F.lit(1)).alias("n"), F.sum(F.hash(F.to_json(F.struct(*df.columns)))).alias("h")).first()
    return row.n, row.h


def timed_read(spark, uri, version):
    start = time.perf_counter()
    fp = fingerprint(version_df(spark, uri, version))
    return (time.perf_counter() - start) * 1000, fp


def compact(spark, uri, sizes_fn):
    table = DeltaTable.forPath(spark, uri)
    start = table.history(1).first().version
    for attempt in (1, 2):
        try:
            table.optimize().executeCompaction()
            break
        except DeltaConcurrentModificationException as e:
            # Le MERGE du flux de staging peut réécrire un fichier pendant la compaction : on recommence une fois.
            if attempt == 2:
                raise
            print(f"compaction conflit {uri} : {type(e).__name__}, nouvelle tentative", flush=True)
    done = table.history().where(f"operation = 'OPTIMIZE' and version > {start}").agg(F.max("version")).first()[0]
    if done is None:
        return None

    # Même données, deux découpages : la version d'avant la compaction et celle qu'elle a créée.
    sizes = sizes_fn()
    before, after = file_names(spark, uri, done - 1), file_names(spark, uri, done)
    timed_read(spark, uri, done - 1)
    timed_read(spark, uri, done)
    reads = {"avant": [], "apres": []}
    for _ in range(READS):
        for label, version in (("avant", done - 1), ("apres", done)):
            ms, fp = timed_read(spark, uri, version)
            reads[label].append((ms, fp))
    fp_before, fp_after = reads["avant"][0][1], reads["apres"][0][1]
    return {
        "version_avant": done - 1,
        "version_apres": done,
        "tentatives": attempt,
        "fichiers_avant": len(before),
        "fichiers_apres": len(after),
        "octets_avant": sum(sizes[n] for n in before),
        "octets_apres": sum(sizes[n] for n in after),
        "lecture_avant_ms": round(statistics.median(ms for ms, _ in reads["avant"])),
        "lecture_apres_ms": round(statistics.median(ms for ms, _ in reads["apres"])),
        "lignes": fp_before[0],
        "identique": fp_before == fp_after,
    }


def vacuum(spark, uri, sizes_fn):
    table = DeltaTable.forPath(spark, uri)
    sizes = sizes_fn()
    current = set(file_names(spark, uri, table.history(1).first().version))
    unreferenced = {n: s for n, s in sizes.items() if n not in current}
    # Rétention par défaut de Delta (7 jours) : les versions de la semaine restent lisibles en time travel.
    table.vacuum()
    # Relister coûte moins qu'un VACUUM DRY RUN, qui reparcourt toute la table.
    left = sizes_fn()
    removed = [n for n in sizes if n not in left]
    return {
        "non_references": len(unreferenced),
        "octets_non_references": sum(unreferenced.values()),
        "supprimes": len(removed),
        "octets_supprimes": sum(sizes[n] for n in removed),
    }


def mb(n):
    return f"{n / 1e6:.2f} Mo"


def kb(n):
    return f"{n / 1e3:.1f} Ko"


def render(now, compacted, skipped, vacuumed, durations):
    state = "ALERTE" if any(r["etat"] != "OK" for r in compacted) else "OK"
    out = [
        "# Compaction du lake",
        "",
        f"Lancée le {now:%Y-%m-%d %H:%M:%S} UTC. État : **{state}**.",
        "",
        f"Règle : au moins {MIN_FILES} fichiers et une taille moyenne sous {MAX_AVG_BYTES // 2**20} Mo. "
        f"Lecture complète de chaque version, médiane de {READS} lectures après une lecture de chauffe.",
        "",
        f"Durées : compaction et mesures {durations['compaction_s']} s, VACUUM {durations['vacuum_s']} s.",
        "",
        "## Tables compactées",
        "",
        "| Table | Versions | Fichiers | Taille moyenne | Lecture (médiane) | Lignes | Contenu | État |",
        "|---|---|---|---|---|---|---|---|",
    ]
    for r in compacted:
        if "fichiers_avant" not in r:
            out.append(f"| `{r['table']}` | | | | | | | {r['etat']} : {r.get('detail', '')} |")
            continue
        avg_before = r["octets_avant"] / max(r["fichiers_avant"], 1)
        avg_after = r["octets_apres"] / max(r["fichiers_apres"], 1)
        out.append(
            f"| `{r['table']}` | {r['version_avant']} → {r['version_apres']} | {r['fichiers_avant']} → {r['fichiers_apres']} | "
            f"{kb(avg_before)} → {kb(avg_after)} | {r['lecture_avant_ms']} → {r['lecture_apres_ms']} ms | {r['lignes']} | "
            f"{'identique' if r['identique'] else 'DIFFÉRENT'} | {r['etat']} |"
        )
    out += ["", "## Tables laissées telles quelles", "", "| Table | Fichiers | Taille moyenne | Raison |", "|---|---|---|---|"]
    out += [f"| `{s['table']}` | {s['fichiers']} | {kb(s['octets'] / max(s['fichiers'], 1))} | {s['raison']} |" for s in skipped]
    out += [
        "",
        "## VACUUM (rétention de 7 jours)",
        "",
        "Les fichiers non référencés restent sur le disque tant qu'une version de moins de 7 jours peut en avoir besoin.",
        "",
        "| Table | Non référencés | Supprimés |",
        "|---|---|---|",
    ]
    out += [f"| `{v['table']}` | {v['non_references']} ({mb(v['octets_non_references'])}) | "
            f"{v['supprimes']} ({mb(v['octets_supprimes'])}) |" for v in vacuumed]
    return "\n".join(out)


def main():
    client = minio_client()
    spark = spark_session("compact_lake")
    spark.sparkContext.setLogLevel("WARN")
    now = datetime.now(timezone.utc).replace(tzinfo=None, microsecond=0)

    compacted, skipped = [], []
    start = time.perf_counter()
    for table in sorted(lake_tables(client)):
        uri = f"s3a://{table}"
        detail = DeltaTable.forPath(spark, uri).detail().first()
        reason = skip_reason(detail.properties, detail.numFiles, detail.sizeInBytes)
        if reason:
            skipped.append({"table": table, "fichiers": detail.numFiles, "octets": detail.sizeInBytes, "raison": reason})
            continue
        try:
            result = compact(spark, uri, lambda: object_sizes(client, table))
        except DeltaConcurrentModificationException as e:
            compacted.append({"table": table, "etat": "ECHEC", "detail": type(e).__name__})
            continue
        if result is None:
            compacted.append({"table": table, "etat": "OK", "detail": "rien à compacter"})
            continue
        result.update(table=table, etat="OK" if result["identique"] else "ALERTE")
        compacted.append(result)
        print(f"compaction {result['etat']} {table} fichiers={result['fichiers_avant']}->{result['fichiers_apres']} "
              f"lecture_ms={result['lecture_avant_ms']}->{result['lecture_apres_ms']} lignes={result['lignes']}", flush=True)

    durations = {"compaction_s": round(time.perf_counter() - start)}

    vacuumed = []
    start = time.perf_counter()
    for table in sorted(lake_tables(client)):
        v = vacuum(spark, f"s3a://{table}", lambda: object_sizes(client, table))
        vacuumed.append({"table": table, **v})
        print(f"vacuum {table} non_references={v['non_references']} supprimes={v['supprimes']}", flush=True)

    durations["vacuum_s"] = round(time.perf_counter() - start)

    run_dir = OUT_DIR / f"run-{now:%Y%m%dT%H%M%SZ}"
    run_dir.mkdir(parents=True, exist_ok=True)
    (run_dir / "rapport.md").write_text(render(now, compacted, skipped, vacuumed, durations), encoding="utf-8")
    payload = {"lance_le": now, "durees": durations, "compactees": compacted, "laissees": skipped, "vacuum": vacuumed}
    (run_dir / "results.json").write_text(json.dumps(payload, ensure_ascii=False, indent=2, default=str), encoding="utf-8")

    failed = [r["table"] for r in compacted if r["etat"] != "OK"]
    print(f"compaction compactees={len(compacted)} laissees={len(skipped)} echecs={len(failed)} durees={durations} rapport={run_dir}", flush=True)
    spark.stop()
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main())
