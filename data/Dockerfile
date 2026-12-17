FROM python:3.12-slim-bookworm

RUN apt-get update \
    && apt-get install -y --no-install-recommends openjdk-17-jre-headless procps \
    && rm -rf /var/lib/apt/lists/*

ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1

WORKDIR /app
COPY requirements.txt .
RUN pip install --no-cache-dir --root-user-action=ignore --disable-pip-version-check -r requirements.txt

# Télécharge les jars Kafka, Delta et S3A pendant la construction pour que les jobs démarrent sans réseau.
COPY spark.py .
RUN python -c "from spark import spark_session; spark_session('build').stop()"

# Modèle d'embedding des fiches produit, pour reco_aquasave.py. Installé après les jars pour ne pas les retélécharger,
# et pris pendant la construction comme eux : le job tourne sans réseau.
ENV EMBEDDING_MODEL=sentence-transformers/paraphrase-multilingual-MiniLM-L12-v2 EMBEDDING_MODEL_DIR=/opt/models
RUN pip install --no-cache-dir --root-user-action=ignore --disable-pip-version-check fastembed==0.10.0 \
    && python -c "import os; from fastembed import TextEmbedding; TextEmbedding(os.environ['EMBEDDING_MODEL'], cache_dir=os.environ['EMBEDDING_MODEL_DIR'])"
ENV HF_HUB_OFFLINE=1

# Validation du contrat des événements (contracts/test_data.py). Couche à part, après le modèle, pour ne pas
# retélécharger les jars et le modèle quand elle change.
RUN pip install --no-cache-dir --root-user-action=ignore --disable-pip-version-check jsonschema==4.26.0

COPY . .
