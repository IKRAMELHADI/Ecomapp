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

COPY . .
