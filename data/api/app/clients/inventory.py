import logging
import time
from concurrent.futures import ThreadPoolExecutor

import httpx

from app.core import config
from app.security.auth import service_token

log = logging.getLogger("dashboard.inventory")

# Le délai de httpx ne couvre pas la résolution DNS : quand Inventory est arrêté, son nom disparaît du DNS de Docker
# et met environ 4 s à échouer (mesuré). La borne de 2 s porte donc sur l'appel entier.
_calls = ThreadPoolExecutor(max_workers=4)
_retry_at = 0.0


class Paused(Exception):
    pass


def _get():
    response = httpx.get(f"{config.INVENTORY_URL}/v1/inventory", timeout=2,
                         headers={"Authorization": f"Bearer {service_token()}"})
    if response.status_code in (401, 403):
        # Clé ou rôle mal réglés : sans cette ligne, le résumé dirait seulement « indisponible ».
        log.warning("stock refusé statut=%s", response.status_code)
    response.raise_for_status()
    return response.json()


def stock_lines():
    global _retry_at
    # Inventory arrêté coûte la borne de 2 s à chaque appel (mesuré : 2,02 s par résumé). Après un échec,
    # il n'est pas rappelé pendant la pause : un seul résumé paie l'attente, les suivants répondent sans le taux.
    if time.monotonic() < _retry_at:
        raise Paused
    call = _calls.submit(_get)
    try:
        return call.result(timeout=2)
    except (httpx.HTTPError, TimeoutError):
        call.cancel()
        _retry_at = time.monotonic() + config.INVENTORY_PAUSE_SECONDS
        raise
