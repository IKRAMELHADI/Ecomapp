FROM python:3.12-slim-bookworm

ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1

WORKDIR /app
COPY collector/requirements.txt .
RUN pip install --no-cache-dir --root-user-action=ignore --disable-pip-version-check -r requirements.txt

# Même format d'événement que les producteurs de test et les relais : data/events.py, contrôlé avant l'envoi.
COPY events.py .
COPY collector/app.py collector/pytest.ini ./
COPY collector/tests tests
EXPOSE 8000
CMD ["uvicorn", "app:app", "--host", "0.0.0.0", "--port", "8000"]
