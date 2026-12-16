import os
import secrets

SECRET_KEY = os.environ.get("ORDERS_SECRET_KEY") or secrets.token_urlsafe(32)
DEBUG = False
ALLOWED_HOSTS = ["127.0.0.1", "localhost", "testserver", "orders"]
ROOT_URLCONF = "orders.routers.urls"
INSTALLED_APPS = []
MIDDLEWARE = ["django.middleware.security.SecurityMiddleware", "orders.supervision.guard"]
DATABASES = {}  # PostgreSQL is accessed explicitly via psycopg, never Django migrations.
USE_TZ = True
TIME_ZONE = "UTC"
DATA_UPLOAD_MAX_MEMORY_SIZE = 16384
DEFAULT_CHARSET = "utf-8"
