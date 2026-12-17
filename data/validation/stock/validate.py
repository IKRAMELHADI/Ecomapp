"""Taux de rupture et produits bientôt en rupture lus dans le vrai service Stock d'Ameni : chiffres exacts, mis à jour à
chaque mouvement, null si Stock tombe.

Lancer depuis la racine du dépôt : python data/validation/stock/validate.py
Prérequis : AQUASAVE_JWT_SECRET et LAKE_API_SECRET dans l'environnement ou dans .env, MinIO démarré avec ses comptes,
et le service Inventory d'Ameni démarré
depuis sa branche avec son compose d'intégration (conteneur aquasave-integration-inventory, port 18081), avec la
même AQUASAVE_JWT_SECRET dans son environnement :
  docker compose -f docker-compose.integration.yml -p aquasave-integration up -d postgres inventory
Inventory vérifie le jeton : le scénario s'y présente en admin, et l'API Dashboard avec son compte technique.
Le script relie Inventory au réseau du compose racine sous le nom `inventory`, comme après la fusion, puis le détache.
Le stock d'Inventory n'est jamais lu en base : l'oracle passe par sa route produit par produit.
"""
import base64
import hashlib
import hmac
import json
import os
import subprocess
import time
import urllib.error
import urllib.request
from datetime import datetime, timedelta, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parents[3]
OUT = Path(__file__).resolve().parent
STAMP = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ")
RUN = OUT / f"run-{STAMP}"

INVENTORY = "http://127.0.0.1:18081"
INVENTORY_CONTAINER = "aquasave-integration-inventory"
API = "http://127.0.0.1:8010"
SUMMARY = f"{API}/v1/dashboard/summary"
# Borne de l'appel à Stock dans l'API (2 s), plus la marge d'un appel HTTP local.
TARGET_DOWN_S = 3
# Produits propres à ce lancement : un relancement ne retombe pas sur les lignes du précédent.
BASE = 2_000_000 + int(time.time()) % 1_000_000 * 5
# Même seuil que l'API (compose : LOW_STOCK_THRESHOLD, 5 par défaut) ; elle en montre 20 lignes au plus.
LOW = int(os.environ.get("LOW_STOCK_THRESHOLD", "5"))
LOW_SHOWN = 20

ENV = dict(os.environ)
if (ROOT / ".env").exists():
    for line in (ROOT / ".env").read_text(encoding="utf-8").splitlines():
        key, _, value = line.partition("=")
        if key and not key.startswith("#"):
            ENV.setdefault(key.strip(), value.strip())


def quiet(cmd):
    return subprocess.run(cmd, cwd=ROOT, env=ENV, capture_output=True, text=True, encoding="utf-8", errors="replace")


def b64(data):
    return base64.urlsafe_b64encode(data).rstrip(b"=").decode()


def token(role="logistics"):
    header = b64(json.dumps({"alg": "HS256", "typ": "JWT"}).encode())
    # iat, et 900 s au plus : Inventory refuse un jeton sans date d'émission ou plus long.
    now = int(time.time())
    claims = b64(json.dumps({"iss": "aquasave-gateway", "aud": "aquasave-api", "sub": "preuve-stock", "roles": [role],
                             "iat": now, "exp": now + 900}).encode())
    signature = hmac.new(ENV["AQUASAVE_JWT_SECRET"].encode(), f"{header}.{claims}".encode(), hashlib.sha256).digest()
    return f"{header}.{claims}.{b64(signature)}"


def call(method, url, body=None, headers=None):
    data = json.dumps(body).encode() if body is not None else None
    headers = {"Content-Type": "application/json", **(headers or {})}
    if url.startswith(INVENTORY):
        # Le scénario crée des entrepôts, du stock et des réservations : seul admin a tous ces droits.
        headers["Authorization"] = f"Bearer {token('admin')}"
    request = urllib.request.Request(url, data=data, method=method, headers=headers)
    try:
        with urllib.request.urlopen(request, timeout=10) as r:
            return r.status, json.loads(r.read() or b"null")
    except urllib.error.HTTPError as e:
        return e.code, e.read().decode("utf-8", "replace")


def summary(day=None):
    url = SUMMARY + (f"?date={day}" if day else "")
    started = time.perf_counter()
    status, body = call("GET", url, headers={"Authorization": f"Bearer {token()}"})
    return status, body, round((time.perf_counter() - started) * 1000, 1)


def oracle():
    # Recalcul indépendant de l'API : disponibilité de chaque produit relue par GET /v1/inventory?product_id=.
    _, lines = call("GET", f"{INVENTORY}/v1/inventory")
    available, low = {}, []
    for product in sorted({line["product_id"] for line in lines}):
        _, rows = call("GET", f"{INVENTORY}/v1/inventory?product_id={product}")
        available[product] = sum(r["available_quantity"] for r in rows)
        low += [{"product_id": product, "warehouse_id": r["warehouse_id"], "available_quantity": r["available_quantity"]}
                for r in rows if r["available_quantity"] <= LOW]
    out = sum(1 for qty in available.values() if qty <= 0)
    low.sort(key=lambda r: (r["available_quantity"], r["product_id"], r["warehouse_id"]))
    return {"products": len(available), "out_of_stock": out,
            "rate": round(100 * out / len(available), 1) if available else None,
            "mine_out": sorted(p - BASE for p, qty in available.items() if p >= BASE and qty <= 0),
            "low": low[:LOW_SHOWN], "low_lines": len(low),
            "mine_low": [[r["product_id"] - BASE, r["warehouse_id"], r["available_quantity"]] for r in low
                         if r["product_id"] >= BASE]}


def ok(status, body):
    if status not in (200, 201):
        raise SystemExit(f"appel en échec ({status}) : {body}")
    return body


def wait(what, check, timeout):
    deadline = time.monotonic() + timeout
    while not check():
        if time.monotonic() > deadline:
            raise SystemExit(f"{what} : délai dépassé")
        time.sleep(1)


def api_ready():
    try:
        return summary()[0] == 200
    except OSError:
        return False


def inventory_ready():
    try:
        return call("GET", f"{INVENTORY}/v1/warehouses")[0] == 200
    except OSError:
        return False


def main():
    RUN.mkdir(parents=True)
    if quiet(["docker", "inspect", "-f", "{{.State.Running}}", INVENTORY_CONTAINER]).stdout.strip() != "true":
        raise SystemExit(f"{INVENTORY_CONTAINER} n'est pas démarré : voir l'en-tête du script")

    # Le lake et ses comptes existent déjà : sans --no-deps, minio-init les recréerait avec le compte root.
    if quiet(["docker", "inspect", "-f", "{{.State.Running}}", "market-minio"]).stdout.strip() != "true":
        raise SystemExit("MinIO n'est pas démarré : docker compose up -d dashboard-api")
    if quiet(["docker", "compose", "up", "-d", "--no-deps", "dashboard-api"]).returncode:
        raise SystemExit("démarrage de dashboard-api en échec")
    network = quiet(["docker", "inspect", "-f", "{{range $k, $v := .NetworkSettings.Networks}}{{$k}}{{end}}",
                     "market-dashboard-api"]).stdout.strip()
    attached = network in quiet(["docker", "inspect", "-f", "{{json .NetworkSettings.Networks}}",
                                 INVENTORY_CONTAINER]).stdout
    if not attached:
        quiet(["docker", "network", "connect", "--alias", "inventory", network, INVENTORY_CONTAINER])
    wait("API Dashboard", api_ready, 120)

    stages = []

    def stage(name, expected_mine, expected_low):
        status, body, elapsed = summary()
        body = ok(status, body)
        ref = oracle()
        stock = body["sources"]["stock"]
        got = {"products": stock["products"], "out_of_stock": stock["out_of_stock"], "rate": body["stockout_rate_pct"]}
        exact = got == {k: ref[k] for k in ("products", "out_of_stock", "rate")}
        # Mes lignes basses : (produit 1 à 5, entrepôt a ou b, disponible), dans l'ordre de la liste.
        mine_low = [[p, "ab"[wh.index(w)] if w in wh else w, q] for p, w, q in ref["mine_low"]]
        low_exact = body["low_stock"] == ref["low"] and stock["low_stock_lines"] == ref["low_lines"]
        stages.append({"etape": name, "api": got, "recalcul": {k: ref[k] for k in ("products", "out_of_stock", "rate")},
                       "statut": stock["status"], "mes_produits_en_rupture": ref["mine_out"], "attendus": expected_mine,
                       "lignes_basses_api": stock["low_stock_lines"], "lignes_basses_recalcul": ref["low_lines"],
                       "low_stock_exact": low_exact, "mes_lignes_basses": mine_low, "lignes_basses_attendues": expected_low,
                       "duree_ms": elapsed,
                       "ok": exact and low_exact and stock["status"] == "ok" and ref["mine_out"] == expected_mine
                       and mine_low == expected_low})
        print(f"stock {name} : taux {got['rate']} % ({got['out_of_stock']}/{got['products']}), "
              f"recalcul {ref['rate']} %, mes ruptures {ref['mine_out']}, lignes basses {stock['low_stock_lines']} "
              f"(recalcul {ref['low_lines']}), mes lignes basses {mine_low} en {elapsed} ms", flush=True)

    wh = []
    stage("avant", [], [])

    # Cinq produits, deux entrepôts : 1 a du stock dans un seul, 2 sera entièrement réservé, 3 vendu, 4 vide, 5 normal.
    wh += [ok(*call("POST", f"{INVENTORY}/v1/warehouses", {"name": f"preuve-{STAMP}-{n}", "capacity_units": 1000}))["id"]
           for n in ("a", "b")]
    for offset, warehouse, quantity in [(1, wh[0], 10), (1, wh[1], 0), (2, wh[0], 5), (3, wh[0], 3), (4, wh[0], 0),
                                        (5, wh[0], 8)]:
        status, body = call("POST", f"{INVENTORY}/v1/inventory",
                            {"product_id": BASE + offset, "warehouse_id": warehouse, "quantity": quantity})
        if status != 201:
            raise SystemExit(f"création du stock en échec ({status}) : {body}")
    # Produit 1 : vide dans l'entrepôt b, en stock dans a. Listé dans low_stock, mais pas compté en rupture.
    stage("stock créé", [4], [[1, "b", 0], [4, "a", 0], [3, "a", 3], [2, "a", 5]])

    def reserve(offset, quantity, order):
        status, body = call("POST", f"{INVENTORY}/v1/reservations",
                            {"order_id": order, "product_id": BASE + offset, "warehouse_id": wh[0], "quantity": quantity},
                            {"Idempotency-Key": f"preuve-{STAMP}-{offset}"})
        if status != 201:
            raise SystemExit(f"réservation en échec ({status}) : {body}")
        return body["id"]

    held = reserve(2, 5, 1)
    sold = reserve(3, 3, 2)
    ok(*call("POST", f"{INVENTORY}/v1/reservations/{sold}/confirm"))
    stage("produit 2 réservé en entier, produit 3 vendu", [2, 3, 4], [[1, "b", 0], [2, "a", 0], [3, "a", 0], [4, "a", 0]])

    ok(*call("POST", f"{INVENTORY}/v1/reservations/{held}/release"))
    stage("réservation du produit 2 libérée", [3, 4], [[1, "b", 0], [3, "a", 0], [4, "a", 0], [2, "a", 5]])

    ok(*call("PUT", f"{INVENTORY}/v1/inventory/{BASE + 4}", {"warehouse_id": wh[0], "quantity": 6, "expected_quantity": 0}))
    stage("produit 4 réapprovisionné", [3], [[1, "b", 0], [3, "a", 0], [2, "a", 5]])

    yesterday = (datetime.now(timezone.utc) - timedelta(days=1)).date().isoformat()
    _, past, _ = summary(yesterday)
    other_day = {"taux": past["stockout_rate_pct"], "statut": past["sources"]["stock"]["status"]}
    print(f"stock autre jour : {other_day}", flush=True)

    quiet(["docker", "stop", INVENTORY_CONTAINER])
    status, down, down_ms = summary()
    outage = {"code": status, "taux": down["stockout_rate_pct"], "statut": down["sources"]["stock"]["status"],
              "commandes_toujours_servies": down["sources"]["orders"]["status"] == "ok", "duree_ms": down_ms}
    print(f"stock arrêté : {outage}", flush=True)
    quiet(["docker", "start", INVENTORY_CONTAINER])
    wait("redémarrage d'Inventory", inventory_ready, 180)
    started = time.monotonic()
    wait("taux de nouveau servi", lambda: summary()[1]["sources"]["stock"]["status"] == "ok", 60)
    back_s = round(time.monotonic() - started, 1)
    stage("après redémarrage d'Inventory", [3], [[1, "b", 0], [3, "a", 0], [2, "a", 5]])

    if not attached:
        quiet(["docker", "network", "disconnect", network, INVENTORY_CONTAINER])

    checks = [
        ("à chaque étape, taux, produits et ruptures de l'API égaux au recalcul produit par produit",
         all(s["api"] == s["recalcul"] for s in stages)),
        ("à chaque étape, les ruptures de mes produits sont celles du scénario (réservé = indisponible, tous entrepôts)",
         all(s["mes_produits_en_rupture"] == s["attendus"] for s in stages)),
        (f"à chaque étape, low_stock (20 lignes au plus) et son total égaux au recalcul ligne par ligne, seuil {LOW}",
         all(s["low_stock_exact"] for s in stages)),
        ("à chaque étape, mes lignes basses sont celles du scénario, ligne vide d'un entrepôt comprise",
         all(s["mes_lignes_basses"] == s["lignes_basses_attendues"] for s in stages)),
        ("taux et liste suivent chaque mouvement de stock dès l'appel suivant, source ok", all(s["ok"] for s in stages)),
        ("un autre jour : taux null, source autre_jour", other_day == {"taux": None, "statut": "autre_jour"}),
        (f"Stock arrêté : 200 en moins de {TARGET_DOWN_S} s, taux null, source indisponible, commandes servies",
         outage["code"] == 200 and outage["taux"] is None and outage["statut"] == "indisponible"
         and outage["commandes_toujours_servies"] and down_ms < TARGET_DOWN_S * 1000),
    ]
    state = "OK" if all(c for _, c in checks) else "ECHEC"
    results = {"lance_le": STAMP, "etat": state, "produits_du_lancement": [BASE + i for i in range(1, 6)],
               "controles": [{"controle": c, "ok": v} for c, v in checks], "etapes": stages,
               "autre_jour": other_day, "stock_arrete": outage, "retour_apres_redemarrage_s": back_s}
    (RUN / "results.json").write_text(json.dumps(results, ensure_ascii=False, indent=2), encoding="utf-8")
    lines = [
        "# Taux de rupture et produits bientôt en rupture lus dans le service Stock",
        "",
        f"Lancée le {STAMP} contre `{SUMMARY}` et Inventory (`{INVENTORY}`). État : **{state}**.",
        "",
        "| Contrôle | État |",
        "|---|---|",
        *[f"| {c} | {'OK' if v else 'ÉCHEC'} |" for c, v in checks],
        "",
        f"## Étapes (produits {BASE + 1} à {BASE + 5}, numérotés 1 à 5)",
        "",
        "| Étape | API : taux (ruptures / produits) | Recalcul | Mes produits en rupture (attendus) | Durée de l'appel |",
        "|---|---|---|---|---|",
        *[f"| {s['etape']} | {s['api']['rate']} % ({s['api']['out_of_stock']} / {s['api']['products']}) | "
          f"{s['recalcul']['rate']} % ({s['recalcul']['out_of_stock']} / {s['recalcul']['products']}) | "
          f"{s['mes_produits_en_rupture']} ({s['attendus']}) | {s['duree_ms']} ms |" for s in stages],
        "",
        f"## Produits bientôt en rupture (seuil {LOW}, lignes produit/entrepôt)",
        "",
        "| Étape | API : lignes basses | Recalcul | Liste identique | Mes lignes basses (attendues) |",
        "|---|---|---|---|---|",
        *[f"| {s['etape']} | {s['lignes_basses_api']} | {s['lignes_basses_recalcul']} | "
          f"{'oui' if s['low_stock_exact'] else 'non'} | {s['mes_lignes_basses']} ({s['lignes_basses_attendues']}) |"
          for s in stages],
        "",
        f"Autre jour ({yesterday}) : taux {other_day['taux']}, source `{other_day['statut']}`.",
        "",
        f"Inventory arrêté : code {outage['code']} en {outage['duree_ms']} ms, taux {outage['taux']}, source "
        f"`{outage['statut']}`, KPI des commandes toujours servi. Taux de nouveau servi {back_s} s après qu'Inventory "
        "a répondu.",
    ]
    (RUN / "rapport.md").write_text("\n".join(lines) + "\n", encoding="utf-8")
    for c, v in checks:
        print(f"stock {'OK' if v else 'ECHEC'} {c}", flush=True)
    print(f"stock etat={state} rapport={RUN}", flush=True)
    return 0 if state == "OK" else 1


if __name__ == "__main__":
    raise SystemExit(main())
