"""Back up catalog.products and optionally verify it on an isolated MongoDB server."""

import argparse
from datetime import datetime, timezone
import hashlib
import json
import os
from pathlib import Path
import subprocess
from tempfile import TemporaryDirectory
import time
from urllib.parse import quote
from uuid import uuid4

from bson import json_util

from services.catalog.storage import connect, products_collection


def source_uri():
    if uri := os.getenv("CATALOG_MONGO_URI"):
        return uri
    username = os.getenv("MONGO_ROOT_USER")
    password = os.getenv("MONGO_ROOT_PASSWORD")
    if username is None and password is None:
        return "mongodb://127.0.0.1:27022"
    if not username or not password:
        raise SystemExit("Both MongoDB credentials are required.")
    return f"mongodb://{quote(username, safe='')}:{quote(password, safe='')}@127.0.0.1:27022/?authSource=admin"


def command(args, *, stdin=None, stdout=None):
    result = subprocess.run(args, stdin=stdin, stdout=stdout or subprocess.PIPE,
                            stderr=subprocess.PIPE, timeout=300)
    if result.returncode:
        # Keep connection strings, documents and tool logs out of the audit output.
        raise RuntimeError(f"{args[0]} {args[1] if args[0] == 'docker' else ''} failed ({result.returncode})")
    return result.stdout


def dump(database, collection, archive, workdir):
    config = workdir / "dump-config.json"
    descriptor = os.open(config, os.O_CREAT | os.O_EXCL | os.O_WRONLY, 0o600)
    with os.fdopen(descriptor, "w") as stream:
        json.dump({"uri": source_uri()}, stream)
    archive.parent.mkdir(parents=True, exist_ok=True)
    descriptor = os.open(archive, os.O_CREAT | os.O_EXCL | os.O_WRONLY, 0o600)
    try:
        with os.fdopen(descriptor, "wb") as stream:
            command(["mongodump", "--config", str(config), f"--db={database}",
                     f"--collection={collection}", "--archive", "--gzip"], stdout=stream)
        if archive.stat().st_size == 0:
            raise RuntimeError("The dump archive is empty")
    except BaseException:
        archive.unlink()
        raise


def snapshot(documents, indexes):
    normalized = []
    for index in indexes:
        normalized.append({**index, "key": [[key, value] for key, value in index["key"].items()]})
    return {"documents": documents, "indexes": sorted(normalized, key=lambda index: index["name"])}


def isolated_restore(source, archive, image):
    container = f"aquasave-restore-check-{uuid4().hex[:12]}"
    # A Docker network is unnecessary. The server and tools communicate over
    # loopback inside the container, and both data directories are ephemeral.
    command(["docker", "run", "--pull=never", "--detach", "--rm", "--name", container, "--network", "none",
             "--tmpfs", "/data/db", "--tmpfs", "/data/configdb", image,
             "--bind_ip", "127.0.0.1"])
    try:
        probe = ["docker", "exec", container, "mongosh", "--quiet", "--norc", "--eval",
                 'if (!db.adminCommand({ping: 1}).ok) quit(1)']
        for _ in range(40):
            if subprocess.run(probe, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
                              timeout=3).returncode == 0:
                break
            time.sleep(0.5)
        else:
            raise RuntimeError("The isolated MongoDB server failed to start.")
        target = "aquasave_restore_check.products"
        with archive.open("rb") as stream:
            command(["docker", "exec", "-i", container, "mongorestore", "--archive", "--gzip",
                     f"--nsInclude={source}", f"--nsFrom={source}", f"--nsTo={target}",
                     "--stopOnError"], stdin=stream)
        js = """
const products = db.getSiblingDB('aquasave_restore_check').products;
print(EJSON.stringify({
  documents: products.find().sort({_id: 1}).toArray(),
  indexes: products.getIndexes(),
  version: db.version()
}, { relaxed: false }));
"""
        output = command(["docker", "exec", container, "mongosh", "--quiet", "--norc", "--eval", js])
        result = json.loads(output)
        return snapshot(result["documents"], result["indexes"]), result["version"], target
    finally:
        command(["docker", "stop", container])


def source_snapshot(collection):
    documents = list(collection.find().sort("_id", 1))
    indexes = list(collection.list_indexes())
    return json.loads(json_util.dumps(snapshot(documents, indexes), json_options=json_util.CANONICAL_JSON_OPTIONS))


def verify(collection, archive, workdir, image):
    namespace = collection.full_name
    source = source_snapshot(collection)
    if not source["documents"]:
        raise RuntimeError("Catalogue vide, la vérification des produits serait non concluante.")
    dump(collection.database.name, collection.name, archive, workdir)
    restored, version, target = isolated_restore(namespace, archive, image)
    if source != source_snapshot(collection):
        raise RuntimeError("Le catalogue a changé pendant le test. Relancer pendant une pause des écritures.")
    if source != restored:
        mismatches = [key for key in source if source[key] != restored[key]]
        raise RuntimeError(f"La restauration diffère de la source: {', '.join(mismatches)}")
    documents = source["documents"]
    report = {
        "recorded_at": datetime.now(timezone.utc).isoformat(),
        "source_namespace": namespace,
        "restore_namespace": target,
        "restore_server_version": version,
        "isolation": "temporary Docker container with no network or persistent volume",
        "documents": len(documents),
        "product_ids": [str(next(iter(doc["product_id"].values()))) for doc in documents],
        "active_products": sum(doc["active"] is True for doc in documents),
        "inactive_products": sum(doc["active"] is False for doc in documents),
        "products_with_attributes": sum(isinstance(doc.get("attributes"), dict) for doc in documents),
        "index_names": [item["name"] for item in source["indexes"]],
        "checks": ["documents and BSON types match", "index definitions match", "source snapshot unchanged"],
        "archive_bytes": archive.stat().st_size,
    }
    with archive.open("rb") as stream:
        report["archive_sha256"] = hashlib.file_digest(stream, "sha256").hexdigest()
    return report


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--archive", type=Path, help="New .archive.gz file to retain")
    parser.add_argument("--verify", action="store_true", help="Restore in a new network-isolated container")
    parser.add_argument("--image", default="mongo:8", help="Locally available MongoDB image for verification")
    parser.add_argument("--evidence", type=Path, help="Write the verification summary as JSON")
    args = parser.parse_args()
    if not args.archive and not args.verify:
        parser.error("--archive or --verify is required")
    if args.evidence and not args.verify:
        parser.error("--evidence requires --verify")
    if args.archive and not args.archive.name.endswith(".archive.gz"):
        parser.error("--archive must end in .archive.gz")

    with TemporaryDirectory(prefix="aquasave-backup-") as directory, connect() as client:
        workdir = Path(directory)
        archive = args.archive or workdir / "verification.archive.gz"
        collection = products_collection(client)
        if args.verify:
            report = verify(collection, archive, workdir, args.image)
            rendered = json.dumps(report, ensure_ascii=False, indent=2) + "\n"
            if args.evidence:
                args.evidence.write_text(rendered)
            print(rendered, end="")
        else:
            dump(collection.database.name, collection.name, archive, workdir)
            print(f"Archive créée: {archive}")


if __name__ == "__main__":
    main()
