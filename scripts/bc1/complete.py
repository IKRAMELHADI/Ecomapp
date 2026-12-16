"""Add business services to prepare.py's private Compose project."""
import base64
import hashlib
import json
from pathlib import Path
import secrets
import sys

here = Path(__file__).resolve().parent
root = here.parents[1]
work = Path(sys.argv[1]).resolve()
recipe = work/"compose.json"
config = json.loads(recipe.read_text())
name = config["name"]
services = config["services"]
if "inventory" in services:
    raise SystemExit("Already configured")


def random():
    return secrets.token_hex(32)


def mount(path, dest):
    return str(path.resolve())+":"+dest+":ro"


def health(port, path="/health"):
    return {"test":["CMD","python","-c",f"import urllib.request; urllib.request.urlopen('http://127.0.0.1:{port}{path}',timeout=3)"],
            "interval":"5s","timeout":"4s","retries":8,"start_period":"15s"}


def deps(*names):
    return {n:{"condition":"service_completed_successfully" if n.endswith("-init") else "service_healthy"} for n in names}


def account(password,role):
    salt=secrets.token_bytes(16)
    digest=hashlib.scrypt(password.encode(),salt=salt,n=16384,r=8,p=1)
    return dict(password=base64.urlsafe_b64encode(salt+digest).decode(),role=role)


private=work/"private"
private.mkdir()
accounts={}
for user,role in dict(operator="order_operator",viewer="viewer",dashboard="logistics_operator",
                      payment="payment_operator").items():
    password=random()
    accounts[user]=account(password,role)
    (private/user).write_text(password)
jwt_key=random()
pg=services["postgres"]
for path in (root/"database/postgres").glob("[0-9][0-9]*.*"):
    if path.suffix==".sh":
        script=private/path.name
        script.write_bytes(path.read_text(encoding="utf8").encode("utf8"))
        path=script
    pg["volumes"].append(mount(path,"/docker-entrypoint-initdb.d/"+path.name))
pg["healthcheck"]["test"]=["CMD","pg_isready","-h","127.0.0.1","-U","aquasave"]
pg["healthcheck"]["start_period"]="30s"
mongo=services["mongodb"]
mongo["healthcheck"]={"test":["CMD","mongosh","--quiet","--eval","db.adminCommand({ping:1}).ok"],"interval":"10s","timeout":"8s","retries":10}
mongoenv=mongo["environment"]
for service in ["gateway","catalog"]:
    env={"AQUASAVE_JWT_SECRET":jwt_key}
    if service=="gateway":
        env.update(AQUASAVE_ACCOUNTS=json.dumps(accounts),ORDERS_API_URL="http://orders:8083",
                   INVENTORY_API_URL="http://inventory:8081",PAYMENTS_API_URL="http://payments:8082",
                   CATALOG_API_URL="http://catalog:8000")
    else:
        env.update(CATALOG_MONGO_URI="mongodb://recipe:"+mongoenv["MONGO_INITDB_ROOT_PASSWORD"]+"@mongodb:27017",
                   CATALOG_MONGO_DB="catalog")
    services[service]=dict(image=name+"-ik",environment=env,healthcheck=health(8000),
        command=["uvicorn",f"services.{service}.app:app","--host","0.0.0.0","--port","8000"],
        depends_on=deps("mongodb") if service=="catalog" else deps("catalog","orders"))

services["inventory-reader"]=dict(image=name+"-ik",depends_on=deps("gateway"),
    command=["uvicorn","inventory_reader:app","--host","0.0.0.0","--port","8000"],
    volumes=[mount(here/"inventory_reader.py","/app/inventory_reader.py")],
    environment={"READER_PASSWORD":(private/"dashboard").read_text()})
services["dashboard-api"]["environment"]["INVENTORY_URL"]="http://inventory-reader:8000"
services["dashboard-api"]["healthcheck"]=health(8000,"/openapi.json")

roles={}
targets=[]
for svc,port in dict(inventory=8081,payments=8082,orders=8083).items():
    prefix=svc.upper()+"_DB_"
    pw=random()
    file=private/(svc+"_db_password")
    file.write_text(pw)
    pg["volumes"].append(mount(file,"/run/secrets/"+file.name))
    env={"AQUASAVE_JWT_SECRET":jwt_key,prefix+"PASSWORD":pw,prefix+"HOST":"postgres",
         prefix+"PORT":"5432","KAFKA_BOOTSTRAP":"kafka:9092"}
    probe=health(port,"/ready")
    if svc=="inventory":
        env.update(OUTBOX_ENABLED="false",INVENTORY_DB_URL="jdbc:postgresql://postgres:5432/aquasave")
        probe["test"]=["CMD","wget","-q","-O","/dev/null","http://127.0.0.1:8081/ready"]
    if svc=="orders":
        env.update(CATALOG_URL="http://catalog:8000",PAYMENTS_URL="http://payments:8082",INVENTORY_URL="http://inventory:8081")
    services[svc]=dict(image=name+"-"+svc,environment=env,healthcheck=probe,depends_on=deps("postgres"))
    if svc=="orders":
        services[svc]["dns_opt"]=["timeout:1","attempts:1"]
    role=svc+"_relay"
    roles[role]=random()
    relay=dict(image=name+"-"+svc+"-relay",depends_on=deps("postgres","kafka-init"),
               environment={"KAFKA_BOOTSTRAP":"kafka:9092"},restart="on-failure")
    if svc=="inventory":
        relay.update(image=name+"-inventory",entrypoint=["java","-Dloader.main=fr.aquasave.inventory.outbox.OutboxRelayMain",
            "-cp","app.jar","org.springframework.boot.loader.launch.PropertiesLauncher"])
        relay["environment"].update(INVENTORY_DB_USER=role,INVENTORY_DB_PASSWORD=roles[role])
    else:
        relay["environment"][prefix+"DSN"]=f"host=postgres dbname=aquasave user={role}"
        relay["environment"][prefix+"PASSWORD_FILE"]="/run/secrets/password"
        file=private/role
        file.write_text(roles[role])
        relay["volumes"]=[mount(file,"/run/secrets/password")]
    services[svc+"-relay"]=relay
    targets.append({"targets":[f"{svc}:{port}"],"labels":{"job":svc}})
roles["olist_loader"]=random()
init=private/"98-roles.sql"
init.write_text("".join(f"ALTER ROLE {role} PASSWORD '{pw}';\n" for role,pw in roles.items()))
pg["volumes"].append(mount(init,"/docker-entrypoint-initdb.d/98-roles.sql"))
target_file=work/"targets.json"
target_file.write_text(json.dumps(targets))
prom=work/"ik/observability/prometheus"
services["prometheus"]=dict(image="prom/prometheus:v3.5.0",volumes=[
    mount(prom/"prometheus.yml","/etc/prometheus/prometheus.yml"),
    mount(prom/"alerts.yml","/etc/prometheus/alerts.yml"),mount(target_file,"/etc/prometheus/targets.json")])
services["loader"]=dict(image=name+"-load",profiles=["batch"],environment={
    **services["stage-olist"]["environment"],"PGHOST":"postgres","PGUSER":"olist_loader",
    "PGDATABASE":"aquasave","PGPASSWORD":roles["olist_loader"]},
    volumes=[mount(here,"/bc1"),mount(work/"quality","/quality")],command=["python","/bc1/load.py"])
services["loader"]["environment"].pop("PSEUDO_KEY")
recipe.write_text(json.dumps(config))
