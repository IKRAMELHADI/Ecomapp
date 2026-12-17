"""Fresh local recipe. No host ports, no reuse of existing project names."""
from pathlib import Path
import os
import secrets
import subprocess
import sys
import tempfile
import time

here = Path(__file__).resolve().parent
os.chdir(here.parents[1])
if not __debug__ or os.getenv("PYTHONOPTIMIZE"):
    raise SystemExit("Assertions required")
if len(list(Path("data/raw/olist").glob("*.csv"))) < 9:
    raise SystemExit("Missing Olist CSVs")
name = "bc" + secrets.token_hex(8)
work = Path(tempfile.gettempdir()) / name
work.mkdir(mode=0o700)
print("Private work directory", work, flush=True)
dc = ["docker", "compose", "-p", name, "-f", work/"compose.json"]


def run(*args, stdin=None, output=None):
    if output:
        with (work/output).open("wb") as stream:
            subprocess.run(args, check=True, stdout=stream, input=stdin)
    else:
        subprocess.run(args, check=True, input=stdin)


def script(file, **kwargs):
    run(sys.executable, here/file, work, **kwargs)


def build(tag, context, dockerfile):
    run("docker", "build", "-t", name+tag, "-f", "-", context, stdin=dockerfile.encode())


try:
    script("prepare.py")
    run(*dc, "up", "-d", "--wait", "kafka", "minio")
    for job in ("kafka-init", "minio-init"):
        run(*dc, "run", "--rm", "--no-deps", job, output=job+".log")
    run(*dc, "build", "stage-olist", "dashboard-api")
    for job in ("load-olist", "stage-olist", "quality-olist"):
        run(*dc, "run", "--rm", "--no-deps", job, output=job+".log")
    run("docker", "build", "-t", name+"-inventory", "services/stock-service")
    for service, folder in (("orders", "orders-service"), ("payments", "payment-service")):
        folder = Path("services")/folder
        run("docker", "build", "-t", name+"-"+service, folder)
        run("docker", "build", "-t", name+"-"+service+"-relay", "-f", folder/"Dockerfile.relay", folder)
    build("-ik", work/"ik", """FROM python:3.14-slim
WORKDIR /app
COPY services/catalog/requirements.txt services/catalog/requirements.txt
COPY services/gateway/requirements.txt services/gateway/requirements.txt
RUN pip install --no-cache-dir -r services/gateway/requirements.txt
COPY services services
USER 10001
""")
    run("docker", "build", "-t", name+"-load", "-",
        stdin=f'FROM {name}-data\nRUN pip install --no-cache-dir "psycopg[binary]"\n'.encode())
    script("complete.py")
    script("reader.py")
    run(*dc, "up", "-d", "--wait", "--wait-timeout", "180", "postgres", "mongodb", "prometheus")
    for n in (1, 2):
        run(*dc, "run", "--rm", "--no-deps", "loader", output=f"load{n}.json")
    run(*dc, "up", "-d", "--wait", "--wait-timeout", "180",
        "inventory", "payments", "orders", "catalog", "gateway",
        "inventory-relay", "orders-relay", "payments-relay", "spark-orders",
        "dashboard-api", "ingest-raw", "spark-alerts", "stage-events")
    run(*dc, "ps", "--format", "{{.Service}} {{.State}} {{.Health}}", output="state.txt")
    script("check.py", output="checks.txt")
    for attempt in range(18):
        time.sleep(10)
        try:
            script("evidence.py")
            break
        except subprocess.CalledProcessError:
            if attempt == 17:
                raise
finally:
    if (work/"compose.json").exists():
        run(*dc, "--profile", "*", "logs", "--no-color", output="compose-logs.txt")
        run(*dc, "--profile", "*", "down", "-v", "-t", "5")
        (work/"compose.json").unlink()
    private = work/"private"
    if private.is_dir():
        for file in private.iterdir():
            file.unlink()
        private.rmdir()
