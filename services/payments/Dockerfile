FROM python:3.14-slim
WORKDIR /app
COPY payments/requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt
COPY aquasave_runtime.py api_contract.py ./
COPY payments/payments/ ./payments/
USER 10001
EXPOSE 8082
CMD ["python","-m","uvicorn","payments.main:create_app","--factory","--host","0.0.0.0","--port","8082"]
