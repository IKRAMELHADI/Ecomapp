"""Parcours de recette à travers la gateway : inscription, commande payée, refus avec stock rendu, rejeu, 401 et 403.

Usage : python ci/parcours.py [--url http://127.0.0.1:5190]. Le mot de passe des comptes de démo est lu dans .env.
"""
import argparse
import json
from pathlib import Path
import sys
import urllib.error
import urllib.request
import uuid

ROOT = Path(__file__).resolve().parents[1]
failures = []


def call(base, method, path, token=None, body=None, key=None):
    headers = {"Content-Type": "application/json"}
    if token:
        headers["Authorization"] = f"Bearer {token}"
    if key:
        headers["Idempotency-Key"] = key
    data = json.dumps(body).encode() if body is not None else None
    request = urllib.request.Request(base + path, data=data, headers=headers, method=method)
    try:
        with urllib.request.urlopen(request, timeout=30) as response:
            return response.status, json.loads(response.read() or b"null")
    except urllib.error.HTTPError as error:
        raw = error.read()
        try:
            return error.code, json.loads(raw)
        except ValueError:
            return error.code, raw.decode(errors="replace")


def check(label, ok, detail=""):
    print(f"{'OK  ' if ok else 'ECHEC'} {label}" + (f" : {detail}" if detail and not ok else ""))
    if not ok:
        failures.append(label)


def login(base, username, password):
    status, body = call(base, "POST", "/v1/auth/login", body={"username": username, "password": password})
    if status != 200:
        raise SystemExit(f"Connexion de {username} refusée ({status})")
    return body["access_token"]


def reserved(base, admin, product_id):
    _, rows = call(base, "GET", f"/v1/inventory?product_id={product_id}", admin)
    return sum(row["reserved_quantity"] for row in rows), sum(row["quantity"] for row in rows)


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--url", default="http://127.0.0.1:5190")
    base = parser.parse_args().url.rstrip("/")
    env = dict(line.split("=", 1) for line in (ROOT / ".env").read_text(encoding="utf-8").splitlines()
               if "=" in line and not line.startswith("#"))
    demo = env["AQUASAVE_DEMO_PASSWORD"]

    status, _ = call(base, "GET", "/v1/orders")
    check("sans jeton : 401 par la gateway", status == 401, status)
    status, _ = call(base, "GET", "/v1/orders", token="aaa.bbb.ccc")
    check("jeton falsifié : 401", status == 401, status)

    admin = login(base, "admin", demo)
    analyst = login(base, "analyst", demo)
    user = f"recette-{uuid.uuid4().hex[:8]}"
    status, created = call(base, "POST", "/v1/customers",
                           body={"username": user, "password": "MotDePasse-recette-1", "email": f"{user}@example.invalid"})
    check("inscription d'un client : 201", status == 201, created)
    customer = login(base, user, "MotDePasse-recette-1")
    customer_id = created["customer_id"]

    def order(product_id, quantity, price, key):
        return call(base, "POST", "/v1/orders", customer, key=key,
                    body={"customer_id": customer_id, "product_id": product_id, "warehouse_id": None,
                          "quantity": quantity, "unit_price_cents": price, "currency": "EUR"})

    key = str(uuid.uuid4())
    status, paid = order(1001, 1, 790, key)
    check("commande acceptée : payée", status == 201 and paid.get("status") == "paid", paid)
    status, replay = order(1001, 1, 790, key)
    check("rejeu de la même clé : même commande", replay.get("order_id") == paid.get("order_id"), replay)

    before = reserved(base, admin, 1003)
    status, refused = order(1003, 9, 2490, str(uuid.uuid4()))
    check("paiement au-dessus de 200 € : refusé", refused.get("status") == "payment_failed", refused)
    after = reserved(base, admin, 1003)
    check("stock réservé rendu après le refus", refused.get("stage") == "released" and after == before, (refused, before, after))

    _, mine = call(base, "GET", "/v1/orders", customer)
    ids = {item["order_id"] for item in mine.get("items", [])}
    check("le client ne voit que ses commandes", ids == {paid.get("order_id"), refused.get("order_id")}, ids)
    status, deduced = call(base, "POST", "/v1/orders", customer, key=str(uuid.uuid4()),
                           body={"product_id": 1001, "quantity": 1, "unit_price_cents": 790, "currency": "EUR"})
    _, mine = call(base, "GET", "/v1/orders", customer)
    check("commande sans customer_id : client pris dans le jeton",
          status == 201 and deduced.get("order_id") in {item["order_id"] for item in mine.get("items", [])}, deduced)
    other = f"recette-{uuid.uuid4().hex[:8]}"
    call(base, "POST", "/v1/customers",
         body={"username": other, "password": "MotDePasse-recette-1", "email": f"{other}@example.invalid"})
    status, _ = call(base, "GET", f"/v1/orders/{paid.get('order_id')}", login(base, other, "MotDePasse-recette-1"))
    check("commande d'un autre client : 403", status == 403, status)
    status, _ = call(base, "GET", "/v1/warehouses", customer)
    check("client sur les entrepôts : 403", status == 403, status)
    status, _ = call(base, "POST", "/v1/orders", analyst, key=str(uuid.uuid4()), body={})
    check("analyst qui commande : 403", status == 403, status)

    print(f"{len(failures)} échec(s)")
    sys.exit(1 if failures else 0)


if __name__ == "__main__":
    main()
