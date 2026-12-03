import os

ORDERS_TABLE = os.environ.get("ORDERS_PER_MINUTE_TABLE", "s3://consumption/orders_per_minute")
ALERTS_TABLE = os.environ.get("ALERTS_TABLE", "s3://consumption/alerts")
JWT_SECRET = os.environ.get("JWT_SECRET", "")
# Les événements de commande n'ont pas de champ devise : hypothèse à confirmer en équipe.
CURRENCY = "EUR"


def storage_options(uri):
    if not uri.startswith("s3://"):
        return None
    return {
        "AWS_ENDPOINT_URL": os.environ.get("MINIO_ENDPOINT", "http://minio:9000"),
        "AWS_ACCESS_KEY_ID": os.environ.get("MINIO_ROOT_USER", ""),
        "AWS_SECRET_ACCESS_KEY": os.environ.get("MINIO_ROOT_PASSWORD", ""),
        "AWS_REGION": "us-east-1",
        "AWS_ALLOW_HTTP": "true",
    }
