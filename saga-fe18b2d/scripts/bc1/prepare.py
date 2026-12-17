"""Create a private, isolated Compose project from fetched Data and Gateway trees."""
from pathlib import Path
import json
import os
import re
import secrets
import subprocess
import sys

ROOT = Path(__file__).resolve().parents[2]
work = Path(sys.argv[1]).resolve()
data = work / "data-root"
ik = work / "ik"
name = work.name.lower()
recipe = work / "compose.json"
if recipe.exists() or not re.fullmatch("bc[a-z0-9]+", name):
    raise SystemExit("Use a new private directory named bc<id>")
for tree, ref, paths in [(ik,"origin/ikram-feature",["services","observability","docs"]),
                         (data,"origin/feat/data-platform",["data","docs","docker-compose.yml"])]:
    tree.mkdir(parents=True,exist_ok=True)
    archive=work/(tree.name+".tar")
    subprocess.run(["git","archive","-o",archive,ref,*paths],check=True,cwd=ROOT)
    subprocess.run(["tar","-xf",archive,"-C",tree],check=True)

def secret():
    return secrets.token_hex(32)

env = os.environ.copy()
for key in re.findall(r"\$\{(\w+)\}", (data/"docker-compose.yml").read_text(encoding="utf8")):
    env[key] = secret()
env.update(POSTGRES_DB="aquasave", POSTGRES_USER="aquasave", MONGO_ROOT_USER="recipe")
config=json.loads(subprocess.check_output(
    ["docker","compose","-p",name,"--profile","*","config","--format","json"],cwd=data,env=env))
services=config["services"]
keep="postgres mongodb kafka kafka-init minio minio-init spark-orders spark-alerts ingest-raw stage-events dashboard-api load-olist stage-olist quality-olist".split()
for key in list(services):
    if key not in keep:
        del services[key]
        continue
    service=services[key]
    for attr in ("container_name","ports","profiles"):
        service.pop(attr,None)
    if "build" in service:
        service["image"]=name+("-api" if key=="dashboard-api" else "-data")
services["load-olist"]["volumes"]=[str(ROOT/"data/raw/olist")+":/olist:ro"]
(work/"quality").mkdir(exist_ok=True)
services["quality-olist"]["volumes"]=[str(work/"quality")+":/out"]
recipe.write_text(json.dumps(config),encoding="utf8")
