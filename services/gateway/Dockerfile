FROM python:3.14-slim
WORKDIR /app
COPY services/catalog/requirements.txt /tmp/requirements/catalog/requirements.txt
COPY services/gateway/requirements.txt /tmp/requirements/gateway/requirements.txt
RUN pip install --no-cache-dir -r /tmp/requirements/gateway/requirements.txt
COPY services/gateway services/gateway
COPY services/security.py services/telemetry.py services/
ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1
USER 10001
EXPOSE 8080
CMD ["uvicorn", "services.gateway.app:app", "--host", "0.0.0.0", "--port", "8080"]
