"""PostgreSQL concurrent load benchmark using pgbench inside a disposable container.

No host port is published. pgbench runs through ``docker exec`` against the
temporary PostgreSQL server on localhost inside the container. Results are
saved progressively after each scenario so a timeout cannot erase earlier
measurements.
"""
import argparse
import datetime as dt
import json
import math
import os
import re
import secrets
import statistics
import subprocess
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]

READ_SCRIPT = """SELECT id, total_cents FROM orders.orders
WHERE customer_id = 42
  AND created_at >= TIMESTAMPTZ '2026-06-01 00:00:00+00'
  AND created_at < TIMESTAMPTZ '2026-07-01 00:00:00+00';
"""

WRITE_SCRIPT = """INSERT INTO orders.orders(customer_id, total_cents, created_at)
VALUES (43, 1500, TIMESTAMPTZ '2026-06-15 12:00:00+00');
"""

SEED_SQL = """SET TIME ZONE 'UTC';
INSERT INTO orders.customers(id, name, email)
SELECT n, 'Load ' || n, 'load-' || n || '@example.invalid'
FROM generate_series(1, 10000) AS n;
INSERT INTO orders.orders(customer_id, total_cents, created_at)
SELECT ((n-1) % 10000) + 1, 1500,
       TIMESTAMPTZ '2026-01-15 12:00:00+00'
         + (((n-1) / 10000) * INTERVAL '1 month')
FROM generate_series(1, 240000) AS n;
ANALYZE orders.orders;
"""

INVENTORY_TEST_METHODS = (
    "concurrentUniqueReservationsCannotOversell+"
    "concurrentSameKeyCreatesOneReservation+"
    "concurrentSameTerminalActionChangesStockOnce+"
    "concurrentConfirmAndReleaseHaveOneTerminalWinner+"
    "concurrentAdjustmentsOfOneStockHaveOnlyOneWinner+"
    "concurrentReservationAndStockReductionCannotViolateReservedQuantity"
)


def command(args, stdin=None, env=None, timeout=180):
    process = subprocess.run(
        args,
        input=stdin,
        text=True,
        encoding="utf-8",
        errors="replace",
        capture_output=True,
        timeout=timeout,
        env=env,
    )
    if process.returncode:
        message = (process.stderr or process.stdout or "").strip()
        raise RuntimeError(f"{' '.join(map(str, args))}: {message}")
    return process.stdout.strip()


def percentile(sorted_values, fraction):
    if not sorted_values:
        return 0.0
    rank = max(1, math.ceil(fraction * len(sorted_values)))
    return sorted_values[rank - 1]


def parse_pgbench(output, log_text):
    processed = re.search(r"number of transactions actually processed:\s*(\d+)", output)
    failed = re.search(r"number of failed transactions:\s*(\d+)", output)
    tps = re.search(r"tps\s*=\s*([0-9.]+)", output)
    avg = re.search(r"latency average\s*=\s*([0-9.]+)\s*ms", output)
    if not (processed and failed and tps):
        raise RuntimeError("Unable to parse pgbench output:\n" + output)

    latencies_us = []
    for line in log_text.splitlines():
        fields = line.split()
        if len(fields) >= 6:
            latencies_us.append(int(fields[2]))
    latencies_us.sort()
    samples = len(latencies_us)
    failed_count = int(failed.group(1))
    processed_count = int(processed.group(1))
    total_attempts = processed_count + failed_count
    return {
        "tps": float(tps.group(1)),
        "transactions_processed": processed_count,
        "transactions_failed": failed_count,
        "error_rate": failed_count / total_attempts if total_attempts else 0.0,
        "latency_average_ms": float(avg.group(1)) if avg else 0.0,
        "latency_p50_ms": percentile(latencies_us, 0.50) / 1000.0,
        "latency_p95_ms": percentile(latencies_us, 0.95) / 1000.0,
        "latency_p99_ms": percentile(latencies_us, 0.99) / 1000.0,
        "latency_min_ms": (latencies_us[0] / 1000.0) if latencies_us else 0.0,
        "latency_max_ms": (latencies_us[-1] / 1000.0) if latencies_us else 0.0,
        "log_samples": samples,
        "pgbench_output": output.splitlines(),
    }


def run_inventory_tests():
    """Run the real Inventory concurrency tests (Spring HTTP + PostgreSQL)."""
    service = ROOT / "services" / "inventory"
    wrapper = service / ("mvnw.cmd" if os.name == "nt" else "mvnw")
    env = os.environ.copy()
    env["OUTBOX_ENABLED"] = "false"
    args = [
        str(wrapper),
        "-B",
        "-ntp",
        f"-Dtest=InventoryIntegrationTest#{INVENTORY_TEST_METHODS}",
        "test",
    ]
    started = time.perf_counter()
    try:
        process = subprocess.run(
            args,
            cwd=service,
            env=env,
            text=True,
            encoding="utf-8",
            errors="replace",
            capture_output=True,
            timeout=600,
        )
        elapsed = time.perf_counter() - started
        output = (process.stdout or "") + (process.stderr or "")
        summary = re.search(
            r"Tests run:\s*(\d+),\s*Failures:\s*(\d+),\s*Errors:\s*(\d+),\s*Skipped:\s*(\d+)",
            output,
        )
        result = {
            "command": " ".join(args),
            "scope": "Real InventoryIntegrationTest concurrency methods",
            "tests": INVENTORY_TEST_METHODS.split("+"),
            "elapsed_sec": round(elapsed, 3),
            "returncode": process.returncode,
            "output_tail": "\n".join(output.splitlines()[-40:]),
        }
        if summary:
            result.update(
                {
                    "tests_run": int(summary.group(1)),
                    "failures": int(summary.group(2)),
                    "errors": int(summary.group(3)),
                    "skipped": int(summary.group(4)),
                }
            )
        result["ok"] = (
            process.returncode == 0
            and summary is not None
            and int(summary.group(2)) == 0
            and int(summary.group(3)) == 0
            and int(summary.group(1)) > 0
        )
        if not result["ok"]:
            result["error"] = "Inventory test suite failed or summary missing"
        return result
    except (OSError, subprocess.TimeoutExpired, ValueError) as exc:
        return {
            "command": " ".join(args),
            "elapsed_sec": round(time.perf_counter() - started, 3),
            "ok": False,
            "error": str(exc),
        }


def main(output=None, skip_inventory_tests=False):
    name = "aquasave-load-" + secrets.token_hex(6)
    destination = (
        Path(output) if output else ROOT / "docs/preuves/validation/postgres_load.json"
    )
    result = {
        "started_utc": dt.datetime.now(dt.timezone.utc).isoformat(),
        "container": name,
        "scope": "pgbench inside disposable PostgreSQL 16; tmpfs; no published ports",
        "storage": "tmpfs, no project volumes, no published ports, network none",
        "method": {
            "tool": "pgbench shipped with postgres:16",
            "duration_sec": 10,
            "smoke_duration_sec": 3,
            "clients": [1, 10, 25, 50],
            "modes": ["read", "write"],
            "read_query": READ_SCRIPT.strip(),
            "write_statement": WRITE_SCRIPT.strip(),
            "latency_percentiles": "from pgbench per-transaction log (microseconds)",
        },
        "checks": {},
        "scenarios": [],
    }
    attempted = False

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

    def pgbench(clients, duration, script_path, mode):
        script_sql = READ_SCRIPT if mode == "read" else WRITE_SCRIPT
        command(
            [
                "docker",
                "exec",
                "-i",
                name,
                "sh",
                "-c",
                f"cat > {script_path}",
            ],
            stdin=script_sql,
            timeout=60,
        )
        command(
            [
                "docker",
                "exec",
                name,
                "sh",
                "-c",
                "rm -f /tmp/pgb.*",
            ],
            timeout=60,
        )
        output = command(
            [
                "docker",
                "exec",
                name,
                "pgbench",
                "-h",
                "127.0.0.1",
                "-U",
                "aquasave",
                "-n",
                "-M",
                "simple",
                "-c",
                str(clients),
                "-j",
                str(clients),
                "-T",
                str(duration),
                "-f",
                script_path,
                "-l",
                "--log-prefix=/tmp/pgb",
                "--max-tries=1",
                "aquasave",
            ],
            timeout=duration + 120,
        )
        log_text = command(
            [
                "docker",
                "exec",
                name,
                "sh",
                "-c",
                "cat /tmp/pgb.* 2>/dev/null || true",
            ],
            timeout=60,
        )
        return parse_pgbench(output, log_text)

    def run_scenario(clients, mode, duration, smoke=False):
        rows_before = int(sql("SELECT count(*) FROM orders.orders;"))
        parsed = pgbench(clients, duration, f"/tmp/bench_{mode}.sql", mode)
        rows_after = int(sql("SELECT count(*) FROM orders.orders;"))
        delta = rows_after - rows_before
        scenario = {
            "label": "smoke" if smoke else f"{mode}_{clients}c",
            "smoke": smoke,
            "clients": clients,
            "threads": clients,
            "duration_sec": duration,
            "mode": mode,
            "rows_before": rows_before,
            "rows_after": rows_after,
            "row_delta": delta,
        }
        scenario.update(parsed)
        if mode == "write":
            scenario["integrity_rows_match"] = (
                delta == parsed["transactions_processed"]
                and parsed["transactions_failed"] == 0
            )
        else:
            scenario["integrity_rows_match"] = delta == 0
        result["scenarios"].append(scenario)
        save("IN_PROGRESS")
        print(
            f"{scenario['label']}: tps={scenario['tps']:.1f} "
            f"p50={scenario['latency_p50_ms']:.2f}ms "
            f"p95={scenario['latency_p95_ms']:.2f}ms "
            f"p99={scenario['latency_p99_ms']:.2f}ms "
            f"errors={scenario['transactions_failed']} "
            f"rows_delta={delta}",
            flush=True,
        )
        return scenario

    try:
        result["image"] = command(
            ["docker", "image", "inspect", "postgres:16", "--format", "{{.Id}}"]
        )
        pgbench_version = None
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
                "purpose=aquasave-postgres-load",
                "--mount",
                "type=tmpfs,destination=/var/lib/postgresql/data,tmpfs-size=6442450944",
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
        pgbench_version = command(["docker", "exec", name, "pgbench", "--version"])
        result["pgbench_version"] = pgbench_version

        for filename in ("00_schema_snapshot.sql", "05_partitioning.sql"):
            sql((ROOT / "database/postgres" / filename).read_text(encoding="utf-8"))
        sql(SEED_SQL)

        result["row_count"] = int(sql("SELECT count(*) FROM orders.orders;"))
        result["customers"] = int(sql("SELECT count(*) FROM orders.customers;"))
        result["read_query_rows"] = int(
            sql(
                "SELECT count(*) FROM ("
                + READ_SCRIPT.strip().rstrip(";")
                + ") AS read_query;"
            )
        )
        result["partitions"] = sql(
            "SELECT count(*) FROM pg_inherits "
            "WHERE inhparent = 'orders.orders'::regclass;"
        )

        # Smoke test: one client, three seconds.
        run_scenario(1, "read", 3, smoke=True)

        for clients in [1, 10, 25, 50]:
            for mode in ("read", "write"):
                run_scenario(clients, mode, 10)

        after_all = int(sql("SELECT count(*) FROM orders.orders;"))
        result["read_query_rows_after"] = int(
            sql(
                "SELECT count(*) FROM ("
                + READ_SCRIPT.strip().rstrip(";")
                + ") AS read_query;"
            )
        )
        write_scenarios = [
            s for s in result["scenarios"] if s["mode"] == "write" and not s["smoke"]
        ]
        expected_writes = sum(s["row_delta"] for s in write_scenarios)
        actual_writes = after_all - result["row_count"]
        result["integrity_check"] = {
            "initial_row_count": result["row_count"],
            "final_row_count": after_all,
            "expected_writes_from_scenarios": expected_writes,
            "actual_writes": actual_writes,
            "all_write_scenarios_consistent": all(
                s["integrity_rows_match"] for s in write_scenarios
            ),
            "read_scenarios_do_not_write": all(
                s["row_delta"] == 0
                for s in result["scenarios"]
                if s["mode"] == "read"
            ),
            "no_negative_counts": sql(
                "SELECT count(*) FROM orders.orders WHERE total_cents < 0;"
            )
            == "0",
        }
        result["checks"].update(
            {
                "smoke_completed": result["scenarios"][0]["transactions_failed"] == 0,
                "four_client_levels": sorted(
                    {s["clients"] for s in result["scenarios"] if not s["smoke"]}
                )
                == [1, 10, 25, 50],
                "read_and_write_measured": {
                    s["mode"] for s in result["scenarios"] if not s["smoke"]
                }
                == {"read", "write"},
                "all_scenarios_zero_errors": all(
                    s["transactions_failed"] == 0 for s in result["scenarios"]
                ),
                "read_query_stable": result["read_query_rows"]
                == result["read_query_rows_after"]
                == 1,
                "data_integrity": result["integrity_check"][
                    "all_write_scenarios_consistent"
                ]
                and result["integrity_check"]["read_scenarios_do_not_write"]
                and result["integrity_check"]["no_negative_counts"],
            }
        )

    except (
        OSError,
        RuntimeError,
        subprocess.TimeoutExpired,
        ValueError,
        KeyError,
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

        if skip_inventory_tests:
            result["inventory_oversell_tests"] = {
                "skipped": True,
                "reason": "--skip-inventory-tests requested",
                "ok": False,
            }
        else:
            print("Running real Inventory concurrency tests...", flush=True)
            result["inventory_oversell_tests"] = run_inventory_tests()
            result["checks"]["inventory_no_oversell_tests"] = result[
                "inventory_oversell_tests"
            ]["ok"]
            if not result["inventory_oversell_tests"]["ok"]:
                print(
                    result["inventory_oversell_tests"].get("error", "Inventory tests failed"),
                    file=sys.stderr,
                )

        passed = (
            "error" not in result
            and bool(result["checks"])
            and all(
                v for k, v in result["checks"].items() if k != "inventory_no_oversell_tests"
            )
            and result["checks"].get("inventory_no_oversell_tests", False)
        )
        save("OK" if passed else "FAILED")
        print(f"{result['status']}: {destination}")
        if "error" in result:
            print(result["error"], file=sys.stderr)
    return 0 if passed else 1


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path, help="JSON evidence path (overwritten)")
    parser.add_argument(
        "--skip-inventory-tests",
        action="store_true",
        help="Skip the real Maven Inventory concurrency tests",
    )
    args = parser.parse_args()
    sys.exit(main(args.output, args.skip_inventory_tests))
