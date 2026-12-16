"""Only GET /v1/inventory for the unmodified Data client, on the recipe network."""
import os
import time
import httpx
from fastapi import FastAPI, Response

app = FastAPI(docs_url=None, redoc_url=None, openapi_url=None)
client = httpx.Client(timeout=1, trust_env=False)
token = None
until = 0


@app.get("/v1/inventory")
def stock():
    global token, until
    if time.monotonic() >= until:
        result = client.post("http://gateway:8000/auth/token", json={
            "username":"dashboard", "password":os.environ["READER_PASSWORD"]})
        result.raise_for_status()
        token = result.json()["access_token"]
        until = time.monotonic() + result.json()["expires_in"] - 30
    response = client.get("http://inventory:8081/v1/inventory",
                          headers={"Authorization":"Bearer "+token})
    if response.status_code == 401:
        until = 0
    return Response(content=response.content, status_code=response.status_code, media_type="application/json")
