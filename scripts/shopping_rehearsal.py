"""Measure the AquaSave assistant and compare its results in read-only mode."""

import argparse
from datetime import datetime, timezone
import json
from pathlib import Path
from statistics import median
from time import perf_counter

import httpx

from services.catalog.storage import connect, products_collection


FIELDS = ("product_id", "name", "category", "description", "price_cents", "active", "attributes")
QUERY = "{ products { " + " ".join(FIELDS) + " } }"
CASES = (
    ("fuite_evier", "Quel produit me prévient d'une fuite sous mon évier pour moins de 35 € ?",
     {}, "search", (None, 3499), True),
    ("economies_robinet", "Je veux réduire le débit de mon robinet pour économiser de l’eau, que choisir ?",
     {"category": "Robinetterie"}, "search", (None, None), True),
    ("fourchette_budget", "Je cherche un mousseur pour un budget entre 5 et 15 €.",
     {}, "search", (500, 1500), True),
    ("comparaison", "Compare le détecteur de fuite et le mousseur pour moins de 35 €.",
     {}, "compare", (None, 3499), True),
    ("comparaison_budget_max", "Compare le détecteur de fuite et le mousseur pour moins de 35 €.",
     {"max_price_cents": 1500}, "compare", (None, 1500), True),
    ("budget_sans_resultat", "Y a-t-il un mousseur pour moins de 1 € ?",
     {}, "search", (None, 99), False),
    ("recherche_archive", "Je cherche un programmateur d’arrosage.",
     {}, "search", (None, None), None),
)


def mongo_snapshot(collection):
    rows = {}
    for document in collection.find({}, {field: 1 for field in FIELDS}):
        row = {field: document.get(field) for field in FIELDS}
        row["product_id"] = str(row["product_id"])
        rows[row["product_id"]] = row
    return rows


def graphql_snapshot(client, gateway):
    response = client.post(gateway + "/graphql", json={"query": QUERY}).raise_for_status().json()
    return {row["product_id"]: row for row in response["data"]["products"]}


def require(condition, label):
    if not condition:
        raise RuntimeError(label)


def run(args):
    gateway = args.gateway_url.rstrip("/")
    samples = []
    with httpx.Client(timeout=20, trust_env=False) as client, connect() as mongo:
        collection = products_collection(mongo)
        source = mongo_snapshot(collection)
        require(source and graphql_snapshot(client, gateway) == source, "Catalogue GraphQL différent de MongoDB.")
        require(any(row["active"] is False for row in source.values()), "La recette exige au moins une fiche archivée.")

        for iteration in range(1, args.repeat + 1):
            for name, question, options, intent, bounds, expect_results in CASES:
                started = perf_counter()
                response = client.post(gateway + "/assistant/shopping", json={"question": question, **options})
                elapsed_ms = round((perf_counter() - started) * 1000, 1)
                result = response.raise_for_status().json()
                products = [item["product"] for item in result["items"]]
                ids = [row["product_id"] for row in products]
                filters = result["filters"]
                lower, upper = bounds
                require(result["mode"] == args.expect_mode, f"{name}: mode {result['mode']}, {result['fallback']}")
                if args.expect_fallback:
                    require(result["fallback"] == args.expect_fallback, f"{name}: motif de repli inattendu")
                require(result["intent"] == intent, f"{name}: intention inattendue")
                require(
                    (filters["min_price_cents"], filters["max_price_cents"]) == bounds,
                    f"{name}: bornes de prix inattendues",
                )
                if expect_results is not None:
                    require(bool(products) == expect_results, f"{name}: nombre de produits inattendu")
                require(len(set(ids)) == len(ids), f"{name}: produit en double")
                for row in products:
                    identifier = row["product_id"]
                    require(source.get(identifier) == row and row["active"] is True,
                            f"{name}: fiche inconnue, inactive ou différente de MongoDB")
                    require(lower is None or row["price_cents"] >= lower, f"{name}: prix inférieur au minimum")
                    require(upper is None or row["price_cents"] <= upper, f"{name}: prix supérieur au maximum")
                    require(not options.get("category") or row["category"] == options["category"],
                            f"{name}: catégorie différente de la demande")
                samples.append({
                    "case": name, "iteration": iteration, "question": question, "options": options,
                    "mode": result["mode"], "fallback": result["fallback"], "intent": result["intent"],
                    "filters": filters, "latency_ms": elapsed_ms,
                    "catalog_results": [{"product_id": row["product_id"], "price_cents": row["price_cents"]}
                                        for row in products],
                })
        require(mongo_snapshot(collection) == source, "Le catalogue source a évolué pendant la recette.")

    timings = [sample["latency_ms"] for sample in samples]
    return {
        "recorded_at": datetime.now(timezone.utc).isoformat(),
        "provider_label": args.provider_label,
        "catalog_namespace": collection.full_name,
        "catalog_products": len(source),
        "catalog_active": sum(row["active"] is True for row in source.values()),
        "verification": ["all fields match MongoDB", "only active products", "source snapshot unchanged"],
        "latency_ms": {"samples": len(timings), "min": min(timings),
                       "median": round(median(timings), 1), "max": max(timings)},
        "samples": samples,
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--gateway-url", default="http://127.0.0.1:8080")
    parser.add_argument("--expect-mode", choices=("model", "classic"), required=True)
    parser.add_argument("--expect-fallback", choices=("model_unavailable", "not_configured"))
    parser.add_argument("--provider-label", help="Identification facultative du modèle pour le relevé")
    parser.add_argument("--repeat", type=int, default=1)
    parser.add_argument("--evidence", type=Path)
    args = parser.parse_args()
    if args.repeat < 1:
        parser.error("--repeat doit être positif")
    if args.expect_fallback and args.expect_mode != "classic":
        parser.error("--expect-fallback requiert --expect-mode classic")
    report = json.dumps(run(args), ensure_ascii=False, indent=2) + "\n"
    if args.evidence:
        args.evidence.write_text(report)
    print(report, end="")


if __name__ == "__main__":
    main()
