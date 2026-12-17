FROM python:3.14-slim
WORKDIR /app
COPY services/catalog/requirements.txt /tmp/catalog-requirements.txt
RUN pip install --no-cache-dir -r /tmp/catalog-requirements.txt
COPY services/catalog services/catalog
COPY services/security.py services/telemetry.py services/
ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1
USER 10001
EXPOSE 8000
CMD ["uvicorn", "services.catalog.app:app", "--host", "0.0.0.0", "--port", "8000"]
