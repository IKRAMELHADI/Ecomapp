"""Compare a real query before/after indexing in a disposable PostgreSQL instance.

No project database, credentials, volume or published port is used.
Only one JSON evidence file is written, after cleanup (overwritten on rerun).
"""
import argparse
import datetime as dt
import json
from pathlib import Path
import secrets
import statistics
import subprocess
import sys
import time

ROOT = Path(__file__).resolve().parents[2]
QUERY = """SELECT id, total_cents FROM orders.orders
WHERE customer_id = 42
  AND created_at >= TIMESTAMPTZ '2026-06-01 00:00:00+00'
  AND created_at < TIMESTAMPTZ '2026-07-01 00:00:00+00';"""


def nodes(plan):
    yield plan
    for child in plan.get("Plans", []):
        yield from nodes(child)


def assess(before, after):
    """Require matching nonempty results and genuine planner/index evidence."""
    checks = {}
    for label, samples in (("before", before), ("after", after)):
        checks[label + "_five_samples"] = len(samples) == 5
        checks[label + "_one_row"] = bool(samples) and all(
            sample["Plan"]["Actual Rows"] == 1 for sample in samples)
        checks[label + "_partition_pruning"] = bool(samples) and all(
            [n["Relation Name"] for n in nodes(sample["Plan"]) if "Relation Name" in n]
            == ["orders_2026_06"] for sample in samples)
    checks["before_sequential_scan"] = bool(before) and all(
        any(n["Node Type"] == "Seq Scan" for n in nodes(s["Plan"])) for s in before)
    checks["after_customer_index"] = bool(after) and all(
        any("customer_id_created_at" in n.get("Index Name", "")
            for n in nodes(s["Plan"])) for s in after)
    return checks


def main(output=None):
    name = "aquasave-perf-" + secrets.token_hex(6)
    result = {"started_utc": dt.datetime.now(dt.timezone.utc).isoformat(),
              "container": name, "query": QUERY, "checks": {},
              "scope": "Synthetic data; single client; not an API load test",
              "storage": "tmpfs, no project volumes, no published ports"}
    attempted = False

    def command(args, sql=None):
        process = subprocess.run(args, input=sql, text=True, encoding="utf-8",
                                 errors="replace", capture_output=True, timeout=60)
        if process.returncode:
            raise RuntimeError(process.stderr.strip() or process.stdout.strip())
        return process.stdout.strip()

    def sql(statement):
        return command(["docker", "exec", "-i", name, "psql", "-X", "-qAt",
                        "-U", "aquasave", "-d", "aquasave", "-v", "ON_ERROR_STOP=1"], statement)

    def measure():
        # Warm each case once, then retain all five measured plans and timings.
        explain = "EXPLAIN (ANALYZE, BUFFERS, FORMAT JSON) " + QUERY
        sql(explain)
        return [json.loads(sql(explain))[0] for _ in range(5)]

    try:
        result["image"] = command(["docker", "image", "inspect", "postgres:16",
                                   "--format", "{{.Id}}"])
        attempted = True
        command(["docker", "run", "-d", "--name", name, "--network", "none",
                 "--label", "purpose=aquasave-postgres-performance",
                 "--mount", "type=tmpfs,destination=/var/lib/postgresql/data,tmpfs-size=536870912",
                 "-e", "POSTGRES_HOST_AUTH_METHOD=trust", "-e", "POSTGRES_USER=aquasave",
                 "-e", "POSTGRES_DB=aquasave", "postgres:16"])
        # TCP probe avoids the temporary socket-only initialization server.
        for _ in range(45):
            try:
                command(["docker", "exec", name, "pg_isready", "-h", "127.0.0.1",
                         "-U", "aquasave", "-d", "aquasave"])
                break
            except RuntimeError:
                time.sleep(1)
        else:
            raise RuntimeError("PostgreSQL not ready after 45 seconds")
        result["postgres_version"] = sql("SHOW server_version;")
        for filename in ("00_schema_snapshot.sql", "05_partitioning.sql"):
            sql((ROOT / "database/postgres" / filename).read_text(encoding="utf-8"))
        sql("""SET TIME ZONE 'UTC';
INSERT INTO orders.customers(id, name, email)
SELECT n, 'Benchmark ' || n, 'bench-' || n || '@example.invalid'
FROM generate_series(1, 10000) AS n;
INSERT INTO orders.orders(customer_id, total_cents, created_at)
SELECT ((n-1) % 10000) + 1, 1500,
       TIMESTAMPTZ '2026-01-15 12:00:00+00'
         + (((n-1) / 10000) * INTERVAL '1 month')
FROM generate_series(1, 240000) AS n;
DROP INDEX orders.idx_orders_customer_date;
ANALYZE orders.orders;""")
        result["row_count"] = int(sql("SELECT count(*) FROM orders.orders;"))
        result["rows_before"] = sql(QUERY)
        result["before"] = measure()
        sql("CREATE INDEX idx_orders_customer_date ON orders.orders(customer_id, created_at DESC); ANALYZE orders.orders;")
        result["rows_after"] = sql(QUERY)
        result["after"] = measure()
        result["checks"] = assess(result["before"], result["after"])
        result["checks"].update({"240000_orders": result["row_count"] == 240000,
                                 "identical_results": bool(result["rows_before"]) and
                                 result["rows_before"] == result["rows_after"]})
        for label in ("before", "after"):
            result[label + "_median_ms"] = statistics.median(
                s["Execution Time"] for s in result[label])
        # No timing threshold: local cache and machine load affect the ratio.
    except (OSError, RuntimeError, subprocess.TimeoutExpired, ValueError, KeyError) as exc:
        result["error"] = str(exc)
    finally:
        if attempted:
            try:
                command(["docker", "rm", "-f", name])
                result["checks"]["cleanup"] = True
            except (OSError, RuntimeError, subprocess.TimeoutExpired) as exc:
                result["checks"]["cleanup"] = False
                result["cleanup_error"] = str(exc)
        passed = "error" not in result and bool(result["checks"]) and all(result["checks"].values())
        result["status"] = "OK" if passed else "FAILED"
        destination = Path(output) if output else ROOT / "docs/preuves/validation/postgres_performance.json"
        destination.parent.mkdir(parents=True, exist_ok=True)
        destination.write_text(json.dumps(result, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
        print(f"{result['status']}: {destination}")
        if "before_median_ms" in result:
            print(f"Median execution: {result['before_median_ms']} ms -> {result['after_median_ms']} ms")
        if "error" in result:
            print(result["error"], file=sys.stderr)
    return 0 if passed else 1


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path, help="JSON evidence path (overwritten)")
    sys.exit(main(parser.parse_args().output))
