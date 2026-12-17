# Preuve de l'API Dashboard : chiffres égaux à un recalcul direct depuis la table, refus 401 et 403, latence.
# Depuis la racine du dépôt, API démarrée (docker compose up -d dashboard-api) :
#   docker compose run --rm --no-deps -v ./data/validation/dashboard-api:/validation \
#     --entrypoint python dashboard-api /validation/validate.py
import json
import os
import statistics
import sys
import time
from datetime import datetime, timedelta, timezone
from pathlib import Path

import httpx
import jwt
from deltalake import DeltaTable

API = os.environ.get("DASHBOARD_URL", "http://dashboard-api:8000")
URL = f"{API}/v1/dashboard/summary"
TABLE = "s3://consumption/orders_per_minute"
OUT = Path(__file__).resolve().parent
CALLS = 300
READS = 30
TARGET_P95_MS = 500
STORAGE = {
    "AWS_ENDPOINT_URL": os.environ.get("MINIO_ENDPOINT", "http://minio:9000"),
    "AWS_ACCESS_KEY_ID": os.environ["MINIO_ACCESS_KEY"],
    "AWS_SECRET_ACCESS_KEY": os.environ["MINIO_SECRET_KEY"],
    "AWS_REGION": "us-east-1",
    "AWS_ALLOW_HTTP": "true",
}


def token(roles, minutes=15, secret=None):
    claims = {"iss": "aquasave-gateway", "aud": "aquasave-api", "iat": datetime.now(timezone.utc),
              "sub": "preuve-dashboard", "roles": roles, "exp": datetime.now(timezone.utc) + timedelta(minutes=minutes)}
    return jwt.encode(claims, secret or os.environ["AQUASAVE_JWT_SECRET"], algorithm="HS256")


def reference(rows):
    # Une ligne par mise à jour d'une minute : on garde la plus grande valeur de chaque minute.
    latest = {}
    for r in rows:
        best = latest.get(r["window_start"])
        if best is None or r["orders"] > best["orders"]:
            latest[r["window_start"]] = r
    days = {}
    for r in latest.values():
        start = r["window_start"].astimezone(timezone.utc)
        day = days.setdefault(start.date().isoformat(), {"orders": 0, "revenue_cents": 0, "hours": {}})
        hour = start.strftime("%Y-%m-%dT%H:00:00Z")
        day["orders"] += r["orders"]
        day["revenue_cents"] += r["revenue_cents"]
        h = day["hours"].setdefault(hour, [0, 0])
        h[0] += r["orders"]
        h[1] += r["revenue_cents"]
    return days


def ms(seconds):
    return round(seconds * 1000, 1)


def main():
    client = httpx.Client(timeout=10)
    analyst = {"Authorization": f"Bearer {token(['analyst'])}"}
    access = [
        ("sans jeton", {}, 401),
        ("jeton expiré", {"Authorization": f"Bearer {token(['analyst'], minutes=-1)}"}, 401),
        ("mauvaise signature", {"Authorization": f"Bearer {token(['analyst'], secret='x' * 32)}"}, 401),
        ("service_account", {"Authorization": f"Bearer {token(['service_account'])}"}, 403),
        ("analyst", analyst, 200),
        ("logistics", {"Authorization": f"Bearer {token(['logistics'])}"}, 200),
    ]
    access_results = []
    for name, headers, expected in access:
        status = client.get(URL, headers=headers).status_code
        access_results.append({"cas": name, "attendu": expected, "obtenu": status, "ok": status == expected})

    dt = DeltaTable(TABLE, storage_options=STORAGE)
    expected = reference(dt.to_pyarrow_table(columns=["window_start", "orders", "revenue_cents"]).to_pylist())
    today = datetime.now(timezone.utc).date().isoformat()
    figures = []
    for day in sorted(set(expected) | {today}):
        body = client.get(URL, headers=analyst, params={"date": day}).json()
        ref = expected.get(day, {"orders": 0, "revenue_cents": 0, "hours": {}})
        hours = {h["hour"]: [h["orders"], h["revenue_cents"]] for h in body["orders_by_hour"]}
        ok = (body["orders"], body["revenue_cents"], hours) == (ref["orders"], ref["revenue_cents"], ref["hours"])
        figures.append({"jour": day, "api": [body["orders"], body["revenue_cents"]], "table": [ref["orders"], ref["revenue_cents"]],
                        "heures": len(hours), "version_api": body["sources"]["orders"]["version"], "ok": ok})

    busiest = max(expected, key=lambda d: expected[d]["orders"]) if expected else today
    timings = []
    for _ in range(CALLS):
        start = time.perf_counter()
        client.get(URL, headers=analyst, params={"date": busiest}).raise_for_status()
        timings.append(time.perf_counter() - start)
    timings.sort()
    latency = {"appels": CALLS, "p50_ms": ms(statistics.median(timings)), "p95_ms": ms(timings[int(0.95 * CALLS) - 1]),
               "max_ms": ms(timings[-1])}

    # Lecture de la table seule, telle que l'API la faisait avant (ouverture à chaque appel) et après (objet gardé).
    fresh, cached = [], []
    for _ in range(READS):
        start = time.perf_counter()
        DeltaTable(TABLE, storage_options=STORAGE).to_pyarrow_table()
        fresh.append(time.perf_counter() - start)
        start = time.perf_counter()
        dt.update_incremental()
        dt.to_pyarrow_table()
        cached.append(time.perf_counter() - start)
    reads = {"lectures": READS, "ouverture_a_chaque_appel_ms": ms(statistics.median(fresh)),
             "objet_garde_ms": ms(statistics.median(cached)), "version": dt.version()}

    checks = [
        ("accès refusés et autorisés comme attendu", all(a["ok"] for a in access_results)),
        ("chiffres de l'API égaux au recalcul depuis la table, pour chaque jour", all(f["ok"] for f in figures)),
        (f"latence p95 sous {TARGET_P95_MS} ms", latency["p95_ms"] < TARGET_P95_MS),
    ]
    state = "OK" if all(ok for _, ok in checks) else "ECHEC"
    now = datetime.now(timezone.utc)
    results = {"lance_le": now, "etat": state, "controles": [{"controle": c, "ok": ok} for c, ok in checks],
               "acces": access_results, "chiffres": figures, "latence": latency, "lecture_table": reads}

    run_dir = OUT / f"run-{now:%Y%m%dT%H%M%SZ}"
    run_dir.mkdir(parents=True)
    (run_dir / "results.json").write_text(json.dumps(results, ensure_ascii=False, indent=2, default=str), encoding="utf-8")
    lines = [
        "# Preuve de l'API Dashboard",
        "",
        f"Lancée le {now:%Y-%m-%d %H:%M:%S} UTC contre `{URL}`. État : **{state}**.",
        "",
        "| Contrôle | État |",
        "|---|---|",
        *[f"| {c} | {'OK' if ok else 'ÉCHEC'} |" for c, ok in checks],
        "",
        "## Accès",
        "",
        "| Cas | Attendu | Obtenu |",
        "|---|---|---|",
        *[f"| {a['cas']} | {a['attendu']} | {a['obtenu']} |" for a in access_results],
        "",
        "## Chiffres par jour (commandes, chiffre d'affaires en centimes)",
        "",
        "| Jour | API | Recalcul depuis la table | Heures | État |",
        "|---|---|---|---|---|",
        *[f"| {f['jour']} | {f['api'][0]}, {f['api'][1]} | {f['table'][0]}, {f['table'][1]} | {f['heures']} | "
          f"{'OK' if f['ok'] else 'ÉCART'} |" for f in figures],
        "",
        "## Latence",
        "",
        f"{CALLS} appels successifs sur le jour le plus chargé ({busiest}) : p50 {latency['p50_ms']} ms, "
        f"p95 {latency['p95_ms']} ms, max {latency['max_ms']} ms. Objectif de l'énoncé : p95 < {TARGET_P95_MS} ms.",
        "",
        f"Lecture de la table (version {reads['version']}), médiane de {READS} : {reads['ouverture_a_chaque_appel_ms']} ms en "
        f"rouvrant la table à chaque appel, {reads['objet_garde_ms']} ms avec l'objet gardé en mémoire et rafraîchi.",
    ]
    (run_dir / "rapport.md").write_text("\n".join(lines) + "\n", encoding="utf-8")

    for c, ok in checks:
        print(f"dashboard {'OK' if ok else 'ECHEC'} {c}", flush=True)
    print(f"dashboard etat={state} p50={latency['p50_ms']}ms p95={latency['p95_ms']}ms lecture={reads} rapport={run_dir}",
          flush=True)
    return 0 if state == "OK" else 1


if __name__ == "__main__":
    sys.exit(main())
