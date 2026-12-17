"""Provision read-only Delta access in this recipe's MinIO after quality-olist."""
import json
import secrets
from check import conf, dc, work

key=secrets.token_hex(32)
policy={"Version":"2012-10-17","Statement":[
    {"Effect":"Allow","Action":["s3:ListBucket","s3:GetBucketLocation"],"Resource":["arn:aws:s3:::staging"]},
    {"Effect":"Allow","Action":["s3:GetObject"],"Resource":["arn:aws:s3:::staging/olist/"+t+"/*"
        for t in ("orders","customers","order_items","payments","sellers","products")]}]}
dc("run","--rm","--no-deps","-T","--entrypoint","/bin/sh","minio-init","-se",code=
    'mc alias set lake http://minio:9000 "$MINIO_ROOT_USER" "$MINIO_ROOT_PASSWORD" >/dev/null\n'
    +"echo '"+json.dumps(policy)+"' >/tmp/reader.json\n"
    +"mc admin policy create lake olist-read /tmp/reader.json >/dev/null\n"
    +"mc admin user add lake olist-read "+key+" >/dev/null\n"
    +"mc admin policy attach lake olist-read --user olist-read >/dev/null\n")
conf["services"]["loader"]["environment"].update(MINIO_ACCESS_KEY="olist-read",MINIO_SECRET_KEY=key)
(work/"compose.json").write_text(json.dumps(conf))
