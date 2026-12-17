"""Benchmark three PostgreSQL load methods on the same Olist CSV data.

Methods: one INSERT per row, 1000-row multi-row INSERT, and COPY. The
disposable PostgreSQL 16 container uses tmpfs and publishes no port. Every
method loads the exact same 112,650 Olist order-item rows. Three rounds are
run in round-robin order to limit drift between methods.
"""
import argparse
import csv
import datetime as dt
import hashlib
import json
import os
import secrets
import statistics
import subprocess
import sys
import tempfile
import time
from decimal import Decimal
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
CSV_PATH = ROOT / "data/raw/olist/olist_order_items_dataset.csv"
TABLE = "bench.order_items"
BATCH_SIZE = 1000
REPETITIONS = 3

CREATE_SQL = """
CREATE SCHEMA bench;
CREATE TABLE bench.order_items (
    order_id text NOT NULL,
    order_item_id integer NOT NULL,
    product_id text NOT NULL,
    seller_id text NOT NULL,
    shipping_limit_date timestamp NOT NULL,
    price numeric(12,2) NOT NULL,
    freight_value numeric(12,2) NOT NULL
);
"""

FINGERPRINT_SQL = """
SELECT count(*) || '|' ||
       sum(price)::numeric(18,2)::text || '|' ||
       sum(freight_value)::numeric(18,2)::text || '|' ||
       md5(string_agg(
           order_id || '|' || order_item_id::text || '|' || product_id || '|' ||
           seller_id || '|' ||
           to_char(shipping_limit_date, 'YYYY-MM-DD HH24:MI:SS') || '|' ||
           price::text || '|' || freight_value::text,
           E'\\n' ORDER BY order_id COLLATE "C", order_item_id))
FROM bench.order_items;
"""


def command(args, stdin=None, timeout=600):
    process = subprocess.run(
        args,
        input=stdin,
        text=True,
        encoding="utf-8",
        errors="replace",
        capture_output=True,
        timeout=timeout,
    )
    if process.returncode:
        message = (process.stderr or process.stdout or "").strip()
        raise RuntimeError(f"{' '.join(map(str, args))}: {message}")
    return process.stdout.strip()


def quote(value):
    return "'" + value.replace("'", "''") + "'"


def load_rows():
    rows = []
    with CSV_PATH.open(newline="", encoding="utf-8") as stream:
        reader = csv.DictReader(stream)
        expected_header = [
            "order_id",
            "order_item_id",
            "product_id",
            "seller_id",
            "shipping_limit_date",
            "price",
            "freight_value",
        ]
        if reader.fieldnames != expected_header:
            raise ValueError(f"Unexpected CSV header: {reader.fieldnames}")
        for row in reader:
            rows.append(
                (
                    row["order_id"],
                    int(row["order_item_id"]),
                    row["product_id"],
                    row["seller_id"],
                    row["shipping_limit_date"],
                    row["price"],
                    row["freight_value"],
                )
            )
    return rows


def expected_fingerprint(rows):
    ordered = sorted(rows, key=lambda row: (row[0], row[1]))
    lines = []
    price_total = Decimal("0")
    freight_total = Decimal("0")
    for order_id, item_id, product_id, seller_id, stamp, price, freight in ordered:
        price_decimal = Decimal(price).quantize(Decimal("0.01"))
        freight_decimal = Decimal(freight).quantize(Decimal("0.01"))
        price_total += price_decimal
        freight_total += freight_decimal
        lines.append(
            "|".join(
                [
                    order_id,
                    str(item_id),
                    product_id,
                    seller_id,
                    stamp,
                    f"{price_decimal:.2f}",
                    f"{freight_decimal:.2f}",
                ]
            )
        )
    digest = hashlib.md5("\n".join(lines).encode("utf-8")).hexdigest()
    return {
        "rows": len(rows),
        "price_total": f"{price_total.quantize(Decimal('0.01')):.2f}",
        "freight_total": f"{freight_total.quantize(Decimal('0.01')):.2f}",
        "md5": digest,
    }


def value_tuple(row):
    order_id, item_id, product_id, seller_id, stamp, price, freight = row
    return (
        f"({quote(order_id)},{item_id},{quote(product_id)},{quote(seller_id)},"
        f"{quote(stamp)},{price},{freight})"
    )


def write_individual(path, rows):
    with path.open("w", encoding="utf-8", newline="\n") as stream:
        for row in rows:
            stream.write(
                "INSERT INTO bench.order_items "
                "(order_id, order_item_id, product_id, seller_id, "
                "shipping_limit_date, price, freight_value) VALUES "
                + value_tuple(row)
                + ";\n"
            )


def write_batch(path, rows):
    with path.open("w", encoding="utf-8", newline="\n") as stream:
        stream.write("BEGIN;\n")
        for start in range(0, len(rows), BATCH_SIZE):
            chunk = rows[start : start + BATCH_SIZE]
            stream.write(
                "INSERT INTO bench.order_items "
                "(order_id, order_item_id, product_id, seller_id, "
                "shipping_limit_date, price, freight_value) VALUES\n"
            )
            stream.write(",\n".join(value_tuple(row) for row in chunk))
            stream.write(";\n")
        stream.write("COMMIT;\n")


def main(output=None):
    name = "aquasave-etl-" + secrets.token_hex(6)
    destination = (
        Path(output) if output else ROOT / "docs/preuves/validation/etl_benchmark.json"
    )
    result = {
        "started_utc": dt.datetime.now(dt.timezone.utc).isoformat(),
        "container": name,
        "scope": "Three PostgreSQL load methods on identical Olist order-item data",
        "storage": "tmpfs, no project volumes, no published ports, network none",
        "source": {
            "path": str(CSV_PATH.relative_to(ROOT)).replace("\\", "/"),
            "sha256": hashlib.sha256(CSV_PATH.read_bytes()).hexdigest(),
        },
        "method": {
            "table": TABLE,
            "columns": [
                "order_id",
                "order_item_id",
                "product_id",
                "seller_id",
                "shipping_limit_date",
                "price",
                "freight_value",
            ],
            "repetitions": REPETITIONS,
            "order": "round-robin: insert_individual, insert_batch_1000, copy",
            "insert_individual": "one INSERT per row, psql autocommit",
            "insert_batch_1000": "1000-row multi-row INSERT, one transaction",
            "copy": "single psql \\copy from the same CSV, one transaction",
            "timing": "wall clock around docker exec of the load command only",
        },
        "runs": [],
        "checks": {},
    }
    attempted = False
    workdir = Path(tempfile.mkdtemp(prefix="aquasave-etl-"))
    individual_sql = workdir / "individual.sql"
    batch_sql = workdir / "batch.sql"

    def save(status="IN_PROGRESS"):
        result["status"] = status
        result["updated_utc"] = dt.datetime.now(dt.timezone.utc).isoformat()
        destination.parent.mkdir(parents=True, exist_ok=True)
        destination.write_text(
            json.dumps(result, indent=2, ensure_ascii=False) + "\n",
            encoding="utf-8",
        )

    def sql(statement):
        return command(
            [
                "docker",
                "exec",
                "-i",
                name,
                "psql",
                "-X",
                "-qAt",
                "-U",
                "aquasave",
                "-d",
                "aquasave",
                "-v",
                "ON_ERROR_STOP=1",
            ],
            stdin=statement,
            timeout=180,
        )

    def run_load(method, path=None):
        if method == "insert_individual":
            args = [
                "docker",
                "exec",
                name,
                "psql",
                "-X",
                "-q",
                "-U",
                "aquasave",
                "-d",
                "aquasave",
                "-v",
                "ON_ERROR_STOP=1",
                "-f",
                "/tmp/individual.sql",
            ]
        elif method == "insert_batch_1000":
            args = [
                "docker",
                "exec",
                name,
                "psql",
                "-X",
                "-q",
                "-U",
                "aquasave",
                "-d",
                "aquasave",
                "-v",
                "ON_ERROR_STOP=1",
                "-f",
                "/tmp/batch.sql",
            ]
        else:
            args = [
                "docker",
                "exec",
                name,
                "psql",
                "-X",
                "-q",
                "-U",
                "aquasave",
                "-d",
                "aquasave",
                "-v",
                "ON_ERROR_STOP=1",
                "-c",
                "\\copy bench.order_items FROM '/tmp/order_items.csv' "
                "WITH (FORMAT csv, HEADER true)",
            ]
        started = time.perf_counter()
        command(args, timeout=1800)
        return time.perf_counter() - started

    def measure_integrity():
        raw = sql(FINGERPRINT_SQL)
        rows, price, freight, digest = raw.split("|", 3)
        return {
            "rows": int(rows),
            "price_total": price,
            "freight_total": freight,
            "md5": digest,
        }

    try:
        rows = load_rows()
        expected = expected_fingerprint(rows)
        result["source"]["rows"] = expected["rows"]
        result["expected"] = expected
        result["image"] = command(
            ["docker", "image", "inspect", "postgres:16", "--format", "{{.Id}}"]
        )
        print(f"Generating SQL for {len(rows)} rows...", flush=True)
        write_individual(individual_sql, rows)
        write_batch(batch_sql, rows)
        result["generated"] = {
            "individual_sql_bytes": individual_sql.stat().st_size,
            "batch_sql_bytes": batch_sql.stat().st_size,
            "batch_size": BATCH_SIZE,
        }

        attempted = True
        command(
            [
                "docker",
                "run",
                "-d",
                "--name",
                name,
                "--network",
                "none",
                "--label",
                "purpose=aquasave-etl-benchmark",
                "--mount",
                "type=tmpfs,destination=/var/lib/postgresql/data,tmpfs-size=1073741824",
                "-e",
                "POSTGRES_HOST_AUTH_METHOD=trust",
                "-e",
                "POSTGRES_USER=aquasave",
                "-e",
                "POSTGRES_DB=aquasave",
                "postgres:16",
            ]
        )
        for _ in range(45):
            try:
                command(
                    [
                        "docker",
                        "exec",
                        name,
                        "pg_isready",
                        "-h",
                        "127.0.0.1",
                        "-U",
                        "aquasave",
                        "-d",
                        "aquasave",
                    ],
                    timeout=15,
                )
                break
            except RuntimeError:
                time.sleep(1)
        else:
            raise RuntimeError("PostgreSQL not ready after 45 seconds")

        result["postgres_version"] = sql("SHOW server_version;")
        sql(CREATE_SQL)
        command(["docker", "cp", str(individual_sql), f"{name}:/tmp/individual.sql"])
        command(["docker", "cp", str(batch_sql), f"{name}:/tmp/batch.sql"])
        command(["docker", "cp", str(CSV_PATH), f"{name}:/tmp/order_items.csv"])

        for repetition in range(1, REPETITIONS + 1):
            for method in ("insert_individual", "insert_batch_1000", "copy"):
                sql("TRUNCATE bench.order_items;")
                elapsed = run_load(method)
                integrity = measure_integrity()
                run = {
                    "repetition": repetition,
                    "method": method,
                    "elapsed_sec": round(elapsed, 6),
                    "rows": integrity["rows"],
                    "rows_per_sec": round(integrity["rows"] / elapsed, 2)
                    if elapsed
                    else 0,
                    "integrity": integrity,
                    "integrity_ok": integrity == expected,
                }
                result["runs"].append(run)
                save("IN_PROGRESS")
                print(
                    f"round {repetition} {method}: {elapsed:.3f}s "
                    f"{run['rows_per_sec']:.0f} rows/s integrity={run['integrity_ok']}",
                    flush=True,
                )

        summary = {}
        for method in ("insert_individual", "insert_batch_1000", "copy"):
            samples = [run for run in result["runs"] if run["method"] == method]
            times = [run["elapsed_sec"] for run in samples]
            median_time = statistics.median(times)
            summary[method] = {
                "samples_sec": times,
                "median_sec": round(median_time, 6),
                "min_sec": round(min(times), 6),
                "max_sec": round(max(times), 6),
                "median_rows_per_sec": round(expected["rows"] / median_time, 2)
                if median_time
                else 0,
                "integrity_all_ok": all(run["integrity_ok"] for run in samples),
            }
        result["summary"] = summary
        result["checks"].update(
            {
                "source_rows_112650": expected["rows"] == 112650,
                "three_methods_three_rounds": len(result["runs"]) == 9,
                "all_integrity_checks_pass": all(
                    run["integrity_ok"] for run in result["runs"]
                ),
                "copy_fastest_on_median": summary["copy"]["median_sec"]
                < min(
                    summary["insert_individual"]["median_sec"],
                    summary["insert_batch_1000"]["median_sec"],
                ),
            }
        )
    except (
        OSError,
        RuntimeError,
        subprocess.TimeoutExpired,
        ValueError,
        KeyError,
        csv.Error,
    ) as exc:
        result["error"] = str(exc)
    finally:
        if attempted:
            try:
                command(["docker", "rm", "-f", name], timeout=60)
                result["checks"]["cleanup"] = True
            except (OSError, RuntimeError, subprocess.TimeoutExpired) as exc:
                result["checks"]["cleanup"] = False
                result["cleanup_error"] = str(exc)
        try:
            individual_sql.unlink(missing_ok=True)
            batch_sql.unlink(missing_ok=True)
            workdir.rmdir()
        except OSError:
            pass
        passed = (
            "error" not in result
            and bool(result["checks"])
            and all(result["checks"].values())
        )
        save("OK" if passed else "FAILED")
        print(f"{result['status']}: {destination}")
        if "error" in result:
            print(result["error"], file=sys.stderr)
    return 0 if passed else 1


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path, help="JSON evidence path (overwritten)")
    sys.exit(main(parser.parse_args().output))
