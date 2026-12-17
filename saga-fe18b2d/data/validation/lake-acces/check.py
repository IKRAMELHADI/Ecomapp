"""Tente lecture, écriture et suppression pour chaque compte du lake et chaque zone, puis sans compte.

Lancé par validate.py dans l'image market-data, avec le compte root pour poser et nettoyer les objets témoins,
et les secrets des comptes. Arguments : l'horodatage du run, puis les chemins testés et les comptes, en JSON.
"""
import io
import json
import os
import sys
import urllib.error
import urllib.request

from minio import Minio
from minio.error import S3Error

BUCKETS = ["raw", "staging", "curated", "consumption", "checkpoints"]


def client(user, secret):
    return Minio("minio:9000", access_key=user, secret_key=secret, secure=False)


def allowed(action):
    try:
        action()
        return True
    except S3Error as e:
        if e.code == "AccessDenied":
            return False
        raise


def get(c, bucket, key):
    response = c.get_object(bucket, key)
    response.read()
    response.close()
    response.release_conn()


def put(c, bucket, key):
    c.put_object(bucket, key, io.BytesIO(b"x"), 1)


def rights(c, root, path, probe, own):
    bucket, prefix = path.split("/", 1)
    read = allowed(lambda: get(c, bucket, f"{prefix}/{probe}"))
    write = allowed(lambda: put(c, bucket, f"{prefix}/{own}"))
    if write:
        delete = allowed(lambda: c.remove_object(bucket, f"{prefix}/{own}"))
    else:
        delete = allowed(lambda: c.remove_object(bucket, f"{prefix}/{probe}"))
        if delete:
            put(root, bucket, f"{prefix}/{probe}")
    return "L" * read + "E" * write + "S" * delete


def anonymous(method, path):
    request = urllib.request.Request(f"http://minio:9000/{path}", method=method, data=b"x" if method == "PUT" else None)
    try:
        return urllib.request.urlopen(request, timeout=10).status
    except urllib.error.HTTPError as e:
        return e.code


def main():
    stamp, paths, accounts = sys.argv[1], json.loads(sys.argv[2]), json.loads(sys.argv[3])
    root = client(os.environ["MINIO_ROOT_USER"], os.environ["MINIO_ROOT_PASSWORD"])
    folder = f"_preuve_acces/{stamp}"
    for path in paths:
        bucket, prefix = path.split("/", 1)
        put(root, bucket, f"{prefix}/{folder}/root")

    objects, lists = {}, {}
    for name, secret_var in accounts.items():
        c = client(name, os.environ[secret_var])
        objects[name] = {p: rights(c, root, p, f"{folder}/root", f"{folder}/{name}") for p in paths}
        lists[name] = {b: allowed(lambda: next(iter(c.list_objects(b)), None)) for b in BUCKETS}

    first = paths[0]
    anon = {
        "lister un bucket": anonymous("GET", f"{first.split('/')[0]}?list-type=2"),
        "lire un objet": anonymous("GET", f"{first}/{folder}/root"),
        "écrire un objet": anonymous("PUT", f"{first}/{folder}/anonyme"),
    }

    left = 0
    for path in paths:
        bucket, prefix = path.split("/", 1)
        for obj in root.list_objects(bucket, prefix=f"{prefix}/{folder}/", recursive=True):
            root.remove_object(bucket, obj.object_name)
            left += obj.object_name.split("/")[-1] != "root"
    # Table Delta écrite par le job de flux pendant la preuve.
    for obj in root.list_objects("consumption", prefix=f"preuve-acces/{stamp}/", recursive=True):
        root.remove_object("consumption", obj.object_name)
    print(json.dumps({"objets": objects, "listes": lists, "anonyme": anon, "temoins_restants": left}))


if __name__ == "__main__":
    main()
