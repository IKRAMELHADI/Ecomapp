import os

ORDERS_TABLE = os.environ.get("ORDERS_PER_MINUTE_TABLE", "s3://consumption/orders_per_minute")
ALERTS_TABLE = os.environ.get("ALERTS_TABLE", "s3://consumption/alerts")
ALERTS_STOCK_TABLE = os.environ.get("ALERTS_STOCK_TABLE", "s3://consumption/alerts_stock")
WAREHOUSE_TABLE = os.environ.get("WAREHOUSE_FILL_TABLE", "s3://consumption/warehouse_fill")
PAYMENT_FAILURES_TABLE = os.environ.get("PAYMENT_FAILURES_TABLE", "s3://consumption/payment_failures")
PAYMENT_PEAKS_TABLE = os.environ.get("PAYMENT_PEAKS_TABLE", "s3://consumption/payment_peaks")
CART_SESSIONS_TABLE = os.environ.get("CART_SESSIONS_TABLE", "s3://consumption/cart_sessions")
# Même seuil que l'alerte saturation proche de Spark : un entrepôt affiché en saturation proche est aussi en alerte.
FILL_THRESHOLD_PCT = int(os.environ.get("WAREHOUSE_FILL_THRESHOLD_PCT", "90"))
# Tables AquaSave du lot 5, écrites par le job de recommandation (étape E6) : la route répond 503 tant qu'elles manquent.
RECO_TABLE = os.environ.get("RECO_TABLE", "s3://consumption/reco/aquasave_recommendations")
FEATURES_TABLE = os.environ.get("FEATURES_TABLE", "s3://consumption/features/aquasave_products")
CATALOG_TABLE = os.environ.get("CATALOG_TABLE", "s3://consumption/reco/aquasave_catalog")
# Service Stock d'Ameni, appelé sur le réseau interne pour le taux de rupture (pas via la gateway).
INVENTORY_URL = os.environ.get("INVENTORY_URL", "http://inventory:8081")
# Après un appel en échec, Stock n'est pas rappelé pendant cette durée : le taux de rupture revient au plus
# ce délai après le retour du service. 0 le rappelle à chaque résumé.
INVENTORY_PAUSE_SECONDS = float(os.environ.get("INVENTORY_PAUSE_SECONDS", "10"))
# Même seuil que l'alerte rupture proche de Spark : une ligne listée dans le résumé est aussi en alerte.
LOW_STOCK_THRESHOLD = int(os.environ.get("LOW_STOCK_THRESHOLD", "5"))
# Onglet Observabilité : santé des services lue dans Prometheus, jamais calculée ici.
PROMETHEUS_URL = os.environ.get("PROMETHEUS_URL", "http://prometheus:9090").rstrip("/")
JWT_SECRET = os.environ.get("AQUASAVE_JWT_SECRET", "")
# Émetteur et audience des jetons du service Auth : un jeton fait pour un autre usage est refusé.
JWT_ISSUER = os.environ.get("JWT_ISSUER", "aquasave-auth")
JWT_AUDIENCE = os.environ.get("JWT_AUDIENCE", "aquasave-api")
# Garanti par le job des KPI, qui ne compte que les événements en euros.
CURRENCY = "EUR"


def storage_options(uri):
    if not uri.startswith("s3://"):
        return None
    return {
        "AWS_ENDPOINT_URL": os.environ.get("MINIO_ENDPOINT", "http://minio:9000"),
        "AWS_ACCESS_KEY_ID": os.environ.get("MINIO_ACCESS_KEY", ""),
        "AWS_SECRET_ACCESS_KEY": os.environ.get("MINIO_SECRET_KEY", ""),
        "AWS_REGION": "us-east-1",
        "AWS_ALLOW_HTTP": "true",
        # Sans borne, delta-rs réessaie environ 45 s quand MinIO ne répond pas : la collecte Prometheus
        # (4 s) échouerait au lieu de lire aquasave_service_ready = 0. Mesuré : abandon en 2,1 s ainsi.
        "connect_timeout": "1s",
        "timeout": "2s",
        "max_retries": "1",
        "retry_timeout": "2s",
    }
