"""Private, temporary Compose deployment from the stable tree. Run from repository root."""
import json, os, re, secrets, subprocess, sys, tempfile
from pathlib import Path

root = Path(__file__).resolve().parents[1]
os.chdir(root)
project = "checkout" + secrets.token_hex(6)
work = Path(tempfile.mkdtemp(prefix=project))
config = work / "stack.json"
env = os.environ.copy()
for key in re.findall(r"\$\{(\w+)", Path("docker-compose.yml").read_text(encoding="utf8")):
    if key.endswith(("PASSWORD","SECRET","KEY")):
        env[key] = secrets.token_hex(24)
env.update(POSTGRES_USER="aquasave", MONGO_ROOT_USER="recipe", SHOPPING_MODEL_BASE_URL="", SHOPPING_MODEL_NAME="")
dc = ["docker","compose","-p",project,"-f",str(config)]

def compose(*args):
    subprocess.run([*dc,*args],check=True)

def start():
    cfg=json.loads(subprocess.check_output(["docker","compose","-p",project,"config","--format","json"],env=env))
    keep="postgres mongodb auth catalog inventory orders payments gateway kafka kafka-init inventory-relay orders-relay payments-relay seed collector".split()
    services=cfg["services"]={k:cfg["services"][k] for k in keep}
    for k,v in services.items():
        v.pop("container_name",None)
        v.pop("ports",None)
        if "build" in v:
            v["image"]=project+"-"+{"seed":"catalog","inventory-relay":"inventory"}.get(k,k)
        v["restart"]="no"
    services["gateway"]["ports"]=["127.0.0.1:28818:8080"]
    for group in ("networks","volumes"):
        for k,v in cfg.get(group,{}).items():
            if v.get("external"):raise RuntimeError("External resource")
            v["name"]=project+"_"+k
    services["orders"]["environment"]["SHOP_LOW_STOCK_THRESHOLD"]=os.getenv("SHOP_LOW_STOCK_THRESHOLD","5")
    config.write_text(json.dumps(cfg),encoding="utf8")
    print("Private project",project,flush=True)
    # Use the verified Maven artifact for the runtime image.
    stock=root/"services/stock-service"
    jar,=(stock/"target").glob("inventory-*-app.jar")
    if any(p.stat().st_mtime>jar.stat().st_mtime for p in (stock/"src/main").rglob("*") if p.is_file()):
        raise RuntimeError("Rebuild Inventory first")
    base="FROM eclipse-temurin:21-jre-alpine"
    runtime=base+(stock/"Dockerfile").read_text(encoding="utf8").split(base)[1]
    subprocess.run(["docker","build","-t",project+"-inventory","-f","-",jar.parent],check=True,
                   input=runtime.replace("--from=builder /app/target/","").encode())
    compose("build","postgres","auth","catalog","orders","payments","gateway","orders-relay","payments-relay","collector")
    compose("up","--no-build","-d","--wait","--wait-timeout","200","postgres","mongodb","kafka","inventory","payments","orders","gateway")
    for job in ("kafka-init","seed"):
        compose("run","--rm","--no-deps",job)
    compose("up","--no-build","-d","--no-deps","collector","inventory-relay","payments-relay","orders-relay")
    return subprocess.Popen(["node","node_modules/vite/bin/vite.js","--port","15180"],cwd=root/"ui",
                            env={**os.environ,"GATEWAY_API_TARGET":"http://127.0.0.1:28818"})

if __name__=="__main__":
    app=None
    try:
        app=start()
        if "--test" in sys.argv:
            from verify_checkout import exercise
            exercise(dc,env["AQUASAVE_DEMO_PASSWORD"])
        elif "--show" in sys.argv:
            from verify_checkout import show
            show(env["AQUASAVE_DEMO_PASSWORD"])
        else:
            input("http://127.0.0.1:15180/#boutique — Entrée pour arrêter.")
    finally:
        if app:
            app.terminate()
            app.wait(timeout=10)
        if config.exists():
            compose("down","-v","-t","5")
            config.unlink()
            work.rmdir()
