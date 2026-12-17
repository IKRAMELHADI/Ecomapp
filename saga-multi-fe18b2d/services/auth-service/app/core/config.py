import os

ISSUER = "aquasave-auth"
AUDIENCE = "aquasave-api"
# Énoncé : jeton d'accès de 15 minutes, renouvelable.
ACCESS_SECONDS = 900
REFRESH_DAYS = int(os.environ.get("AUTH_REFRESH_DAYS", "7"))
ROLES = ("admin", "catalog_manager", "analyst", "logistics", "service_account", "customer")
# Comptes créés au démarrage avec AQUASAVE_DEMO_PASSWORD ; service_account et customer ne se connectent pas ainsi.
DEMO_ROLES = ("admin", "analyst", "logistics", "catalog_manager")
# Services autorisés à créer un compte client : Commandes, qui détient l'identité du client.
CUSTOMER_PROVISIONERS = frozenset({"orders"})

JWT_SECRET = os.environ.get("AQUASAVE_JWT_SECRET", "")
DEMO_PASSWORD = os.environ.get("AQUASAVE_DEMO_PASSWORD", "")
DB = {
    "host": os.environ.get("AUTH_DB_HOST", "postgres"),
    "port": int(os.environ.get("AUTH_DB_PORT", "5432")),
    "dbname": os.environ.get("AUTH_DB_NAME", "aquasave"),
    "user": os.environ.get("AUTH_DB_USER", "auth_service"),
    "password": os.environ.get("AUTH_DB_PASSWORD", ""),
}
