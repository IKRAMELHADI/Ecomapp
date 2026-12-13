import httpx

from app.core import config


def stock_lines():
    # Borné comme les lectures du lake : si Stock ne répond pas, le résumé reste servi et le taux vaut null.
    response = httpx.get(f"{config.INVENTORY_URL}/v1/inventory", timeout=2)
    response.raise_for_status()
    return response.json()
