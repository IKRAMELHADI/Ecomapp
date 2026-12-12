# Dockerfile pour Orders - Django, Python 3.14
FROM python:3.14-alpine AS builder

WORKDIR /app

# Installer les dépendances de build
RUN apk add --no-cache gcc musl-dev postgresql-dev

# Copier les requirements
COPY requirements.txt .
COPY requirements-dev.txt .

# Installer les dépendances Python dans un répertoire isolé
RUN pip install --no-cache-dir --prefix=/install -r requirements.txt

# ============================================================
# Runtime stage
# ============================================================
FROM python:3.14-alpine

WORKDIR /app

# Installer les dépendances runtime
RUN apk add --no-cache libpq wget

# Copier les dépendances installées
COPY --from=builder /install /usr/local

# Créer un utilisateur non-root
RUN addgroup -g 1000 -S appgroup && \
    adduser -u 1000 -S appuser -G appgroup

# Copier le code source
COPY orders/ ./orders/
COPY manage.py .

# Changer propriétaire
RUN chown -R appuser:appgroup /app

USER appuser

# Exposer le port
EXPOSE 8083

# Variables d'environnement par défaut
ENV ORDERS_DB_HOST=postgres \
    ORDERS_DB_PORT=5432 \
    ORDERS_DB_NAME=aquasave \
    ORDERS_DB_USER=orders_service \
    INVENTORY_URL=http://inventory:8081 \
    PAYMENTS_URL=http://payments:8082

# Point d'entrée
CMD ["python", "manage.py", "runserver", "0.0.0.0:8083", "--noreload"]