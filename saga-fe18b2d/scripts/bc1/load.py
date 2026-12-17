"""Load the verified historical snapshot. Refuse mutations or incomplete reruns."""
from datetime import datetime, timezone
from pathlib import Path
import json
import os

from deltalake import DeltaTable
import psycopg
import pyarrow as pa
import pyarrow.csv as csv

TABLES = ("customers","products","sellers","orders","order_items","payments")


def check(ok, message):
    if not ok:
        raise ValueError(message)


def load():
    report=json.loads(max(Path("/quality").glob("run-*/results.json")).read_text())
    check(report["etat"]=="OK", "Failed quality report")
    run=datetime.fromisoformat(report["lancement_staging"]).replace(tzinfo=timezone.utc)
    opts=dict(AWS_ENDPOINT_URL=os.environ["MINIO_ENDPOINT"], AWS_REGION="us-east-1",
              AWS_ALLOW_HTTP="true", AWS_ACCESS_KEY_ID=os.environ["MINIO_ACCESS_KEY"],
              AWS_SECRET_ACCESS_KEY=os.environ["MINIO_SECRET_KEY"])
    result={"staging":run.isoformat(),"tables":{}}
    with psycopg.connect() as db:
        db.execute("SET LOCAL TIME ZONE 'UTC'")
        db.execute("SELECT pg_advisory_xact_lock(731,14)")
        for name in TABLES:
            target="olist."+name
            source=DeltaTable("s3://staging/olist/"+name,storage_options=opts)
            columns=[c.name for c in db.execute(f"SELECT * FROM {target} LIMIT 0").description]
            expected=report["tables"][name]["bilan"]["chargees"]
            db.execute(f"CREATE TEMP TABLE incoming (LIKE {target} INCLUDING INDEXES) ON COMMIT DROP")
            dataset=source.to_pyarrow_dataset()
            with db.cursor().copy("COPY incoming FROM STDIN WITH (FORMAT CSV)") as copy:
                for batch in dataset.to_batches(columns=columns+["staged_at"],batch_size=8192):
                    stamps=batch.column(-1).unique().to_pylist()
                    check(stamps==[run], "Stale staging: "+name)
                    output=pa.BufferOutputStream()
                    csv.write_csv(batch.select(columns),output,write_options=csv.WriteOptions(include_header=False))
                    copy.write(output.getvalue().to_pybytes())
            count=db.execute("SELECT count(*) FROM incoming").fetchone()[0]
            check(count==expected and count>0, "Count mismatch: "+name)
            inserted=db.execute(f"INSERT INTO {target} SELECT * FROM incoming ON CONFLICT DO NOTHING").rowcount
            # Refuse a changed source or target even when counts and primary keys agree.
            diff=db.execute(f"""SELECT count(*) FROM (
                (TABLE incoming EXCEPT ALL TABLE {target}) UNION ALL
                (TABLE {target} EXCEPT ALL TABLE incoming)) delta""").fetchone()[0]
            check(diff==0,"Historical content differs: "+name)
            result["tables"][name]=dict(delta_version=source.version(),rows=count,inserted=inserted,differences=diff)
            db.execute("DROP TABLE incoming")
        statuses=dict(db.execute("SELECT order_status,count(*) FROM olist.orders GROUP BY 1"))
        check(statuses==report["croisements"]["statuts"],"Status mismatch")
        result["statuses"]=statuses
        result["period"]=db.execute("SELECT min(order_purchase_ts),max(order_purchase_ts) FROM olist.orders").fetchone()
        result["amounts"]=dict(zip(("no_items","no_payment","equal","higher","lower","price","freight","payments"),
            db.execute("""WITH i AS (SELECT order_id,sum(price_cents) price,sum(freight_cents) freight
                       FROM olist.order_items GROUP BY order_id), p AS (
                       SELECT order_id,sum(payment_cents) paid FROM olist.payments GROUP BY order_id)
                       SELECT count(*) FILTER(WHERE price IS NULL),count(*) FILTER(WHERE paid IS NULL),
                       count(*) FILTER(WHERE paid=price+freight),count(*) FILTER(WHERE paid>price+freight),
                       count(*) FILTER(WHERE paid<price+freight),sum(price)::bigint,sum(freight)::bigint,sum(paid)::bigint
                       FROM olist.orders LEFT JOIN i USING(order_id) LEFT JOIN p USING(order_id)""").fetchone()))
        # Data's amount_case admits one centavo of rounding on either side.
        result["reconciled"]=dict(zip(("montants \u00e9gaux","paiement sup\u00e9rieur aux articles",
            "paiement inf\u00e9rieur aux articles","sans articles","sans paiement"),
            db.execute("""WITH i AS (SELECT order_id,sum(price_cents+freight_cents) total FROM olist.order_items GROUP BY 1),
                   p AS (SELECT order_id,sum(payment_cents) paid FROM olist.payments GROUP BY 1)
                   SELECT count(*) FILTER(WHERE abs(total-paid)<=1),count(*) FILTER(WHERE paid-total>1),
                   count(*) FILTER(WHERE total-paid>1), count(*) FILTER(WHERE total IS NULL),
                   count(*) FILTER(WHERE paid IS NULL)
                   FROM olist.orders LEFT JOIN i USING(order_id) LEFT JOIN p USING(order_id)""").fetchone()))
        check(result["reconciled"]==report["croisements"]["montants"],"Amount mismatch")
    print(json.dumps(result,default=str,sort_keys=True),flush=True)


if __name__=="__main__":
    load()
