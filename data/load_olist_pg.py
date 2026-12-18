"""Charge l'historique Olist de staging dans le schéma PostgreSQL olist, après un rapport de qualité OK.

Les identifiants source, les dates et la devise BRL sont gardés ; les clients sont déjà pseudonymisés en staging.
Rejouer ne modifie rien : une source ou une cible qui diffère de l'autre arrête le chargement.
"""
from datetime import datetime, timezone
from pathlib import Path
import json
import os

from deltalake import DeltaTable
import psycopg
import pyarrow as pa
import pyarrow.csv as csv

# Ordre des clés étrangères : clients, produits et vendeurs avant les commandes, les commandes avant leurs lignes.
TABLES = ("customers", "products", "sellers", "orders", "order_items", "payments")
STAGING = os.environ.get("OLIST_STAGING_S3", "s3://staging/olist")
QUALITY = Path(os.environ.get("QUALITY_DIR", "/quality"))


def check(ok, message):
    if not ok:
        raise SystemExit("chargement refusé : " + message)


def options():
    return {
        "AWS_ENDPOINT_URL": os.environ.get("MINIO_ENDPOINT", "http://minio:9000"),
        "AWS_ACCESS_KEY_ID": os.environ["MINIO_ACCESS_KEY"],
        "AWS_SECRET_ACCESS_KEY": os.environ["MINIO_SECRET_KEY"],
        "AWS_REGION": "us-east-1",
        "AWS_ALLOW_HTTP": "true",
    }


def amounts(db):
    # Même tolérance d'un centavo que amount_case de curate_olist.py.
    row = db.execute("""
        WITH i AS (SELECT order_id, sum(price_cents + freight_cents) total FROM olist.order_items GROUP BY 1),
             p AS (SELECT order_id, sum(payment_cents) paid FROM olist.payments GROUP BY 1)
        SELECT count(*) FILTER (WHERE abs(total - paid) <= 1), count(*) FILTER (WHERE paid - total > 1),
               count(*) FILTER (WHERE total - paid > 1), count(*) FILTER (WHERE total IS NULL),
               count(*) FILTER (WHERE paid IS NULL)
        FROM olist.orders LEFT JOIN i USING (order_id) LEFT JOIN p USING (order_id)""").fetchone()
    return dict(zip(("montants égaux", "paiement supérieur aux articles", "paiement inférieur aux articles",
                     "sans articles", "sans paiement"), row))


def load():
    runs = sorted(QUALITY.glob("run-*/results.json"))
    check(bool(runs), f"aucun rapport de qualité dans {QUALITY}, lancer quality-olist")
    report = json.loads(runs[-1].read_text(encoding="utf-8"))
    check(report["etat"] == "OK", "rapport de qualité en échec")
    staged = datetime.fromisoformat(report["lancement_staging"]).replace(tzinfo=timezone.utc)
    result = {"rapport": runs[-1].parent.name, "staging": staged.isoformat(), "tables": {}}
    with psycopg.connect() as db:
        db.execute("SET LOCAL TIME ZONE 'UTC'")
        # Un seul chargement à la fois.
        db.execute("SELECT pg_advisory_xact_lock(731, 14)")
        for name in TABLES:
            target = "olist." + name
            source = DeltaTable(f"{STAGING}/{name}", storage_options=options())
            columns = [c.name for c in db.execute(f"SELECT * FROM {target} LIMIT 0").description]
            expected = report["tables"][name]["bilan"]["chargees"]
            db.execute(f"CREATE TEMP TABLE incoming (LIKE {target} INCLUDING INDEXES) ON COMMIT DROP")
            with db.cursor().copy("COPY incoming FROM STDIN WITH (FORMAT CSV)") as copy:
                for batch in source.to_pyarrow_dataset().to_batches(columns=columns + ["staged_at"], batch_size=8192):
                    stamps = {v if v.tzinfo else v.replace(tzinfo=timezone.utc)
                              for v in batch.column(-1).unique().to_pylist()}
                    check(stamps == {staged}, f"{name} : staging différent de celui du rapport de qualité")
                    out = pa.BufferOutputStream()
                    csv.write_csv(batch.select(columns), out, write_options=csv.WriteOptions(include_header=False))
                    copy.write(out.getvalue().to_pybytes())
            count = db.execute("SELECT count(*) FROM incoming").fetchone()[0]
            check(count == expected and count > 0, f"{name} : {count} lignes lues, {expected} attendues")
            inserted = db.execute(f"INSERT INTO {target} SELECT * FROM incoming ON CONFLICT DO NOTHING").rowcount
            # Mêmes clés ne suffit pas : le contenu chargé doit être identique à la source.
            diff = db.execute(f"""SELECT count(*) FROM ((TABLE incoming EXCEPT ALL TABLE {target})
                                  UNION ALL (TABLE {target} EXCEPT ALL TABLE incoming)) d""").fetchone()[0]
            check(diff == 0, f"{name} : contenu différent de la source")
            result["tables"][name] = {"version_delta": source.version(), "lignes": count, "ajoutees": inserted}
            db.execute("DROP TABLE incoming")
        statuses = dict(db.execute("SELECT order_status, count(*) FROM olist.orders GROUP BY 1").fetchall())
        check(statuses == report["croisements"]["statuts"], "statuts différents du rapport de qualité")
        result["statuts"] = statuses
        period = db.execute("SELECT min(order_purchase_ts), max(order_purchase_ts) FROM olist.orders").fetchone()
        result["periode"] = [str(v) for v in period]
        result["montants"] = amounts(db)
        check(result["montants"] == report["croisements"]["montants"], "rapprochement des montants différent")
    print(json.dumps(result, ensure_ascii=False, sort_keys=True), flush=True)


if __name__ == "__main__":
    load()
