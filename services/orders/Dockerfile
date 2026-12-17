FROM python:3.14-slim
WORKDIR /app
COPY orders/requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt
COPY aquasave_runtime.py api_contract.py ./
COPY orders/orders/ ./orders/
COPY orders/manage.py .
USER 10001
EXPOSE 8083
CMD ["python","manage.py","runserver","0.0.0.0:8083","--noreload"]
