from datetime import datetime, timezone

from app.core import config
from app.repositories import lake
from app.services.freshness import table_source


def build(product_id=None, limit=4, now=None):
    now = now or datetime.now(timezone.utc)
    found = lake.recommendations(config.RECO_TABLE, config.FEATURES_TABLE, config.CATALOG_TABLE, product_id)
    if found["as_of"] is None or not found["rows"]:
        raise LookupError("aucune recommandation calculée")
    features = {f["product_id"]: f for f in found["features"]}
    first = found["rows"][0]
    window = first["window_days"]
    # Un produit désactivé depuis le calcul n'est pas servi : la liste peut alors compter moins de limit produits.
    kept = [r for r in found["rows"] if r["recommended_id"] in found["active"]][:limit]
    items = []
    for rank, r in enumerate(kept, start=1):
        f = features[r["recommended_id"]]
        items.append({
            "rank": rank, "product_id": r["recommended_id"], "reason": r["reason"], "category": f["category"],
            "avg_price_cents": f["avg_price_cents"], "currency": f["currency"],
            "orders_in_window": f[f"orders_{window}d"],
        })
    return {
        "product_id": product_id,
        "fallback": found["fallback"],
        "model": first["model"],
        "window_days": window,
        "as_of": found["as_of"],
        "recommendations": items,
        "source": table_source(config.RECO_TABLE, found["version"], found["last"], now),
    }
