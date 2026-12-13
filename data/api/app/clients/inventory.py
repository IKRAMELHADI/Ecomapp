from concurrent.futures import ThreadPoolExecutor

import httpx

from app.core import config

# Le délai de httpx ne couvre pas la résolution DNS : quand Inventory est arrêté, son nom disparaît du DNS de Docker
# et met environ 4 s à échouer (mesuré). La borne de 2 s porte donc sur l'appel entier.
_calls = ThreadPoolExecutor(max_workers=4)


def _get():
    response = httpx.get(f"{config.INVENTORY_URL}/v1/inventory", timeout=2)
    response.raise_for_status()
    return response.json()


def stock_lines():
    call = _calls.submit(_get)
    try:
        return call.result(timeout=2)
    except TimeoutError:
        call.cancel()
        raise
