# Dockerfile pour Payments - FastAPI, Python 3.14
FROM python:3.14-alpine AS builder

WORKDIR /app

# Installer les dépendances de build
RUN apk add --no-cache gcc musl-dev postgresql-dev

# Copier les requirements
COPY requirements.txt .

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
COPY payments/ ./payments/

# Changer propriétaire
RUN chown -R appuser:appgroup /app

USER appuser

# Exposer le port
EXPOSE 8082

# Variables d'environnement par défaut
ENV PAYMENTS_DB_HOST=postgres \
    PAYMENTS_DB_PORT=5432 \
    PAYMENTS_DB_NAME=aquasave \
    PAYMENTS_DB_USER=payments_service

# Point d'entrée
CMD ["python", "-m", "uvicorn", "payments.main:create_app", "--factory", "--host", "0.0.0.0", "--port", "8082", "--app-dir", "/app"]