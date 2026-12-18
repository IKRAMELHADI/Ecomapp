import json
import uuid
from datetime import datetime, timedelta, timezone

# Format provisoire, à aligner sur contracts/.
SCHEMA_VERSION = 1

TOPICS = {
    "order_created": "orders.events",
    "order_confirmed": "orders.events",
    "order_failed": "orders.events",
    # Annulation d'une commande payée : seul order_cancelled change le statut en curated.
    "order_cancellation_requested": "orders.events",
    "order_cancelled": "orders.events",
    # Publié par Orders quand admin fait avancer une commande payée ; pas repris en curated (suivi, pas de vente).
    "order_status_changed": "orders.events",
    # Format du service Payments : payment_id, order_id, amount_cents, currency, status, reason ; clé payment_id.
    "payment_succeeded": "payments.events",
    "payment_refunded": "payments.events",
    "payment_failed": "payments.events",
    # available_quantity : disponible de la ligne produit/entrepôt après l'opération (physique moins réservé).
    "stock_reserved": "inventory.events",
    "stock_released": "inventory.events",
    "stock_confirmed": "inventory.events",
    "stock_adjusted": "inventory.events",
    # Calculé par Spark (alerte rupture proche), publié par aucun service.
    "stock_low": "inventory.events",
    # Un par entrepôt, clé warehouse_id : stock_quantity = stock physique total de l'entrepôt après l'opération, avec
    # capacity_units. Inventory a ce total sous verrou quand il contrôle la capacité ; Spark ne peut pas le refaire à
    # partir des stock_*, qui ne donnent que le disponible d'une ligne.
    "warehouse_stock_updated": "logistics.events",
    "delivery_updated": "logistics.events",
    "product_created": "catalog.events",
    "product_updated": "catalog.events",
    "product_archived": "catalog.events",
    "product_deleted": "catalog.events",
    # session_id partout, clé session_id ; customer_id (null pour un visiteur), items_count et cart_total_cents du
    # panier après l'opération pour cart_updated et checkout_started.
    "product_clicked": "web.events",
    "cart_updated": "web.events",
    "checkout_started": "web.events",
}

FIELDS = ("event_id", "event_type", "schema_version", "event_time", "aggregate_id", "correlation_id", "payload")


def iso_utc(moment):
    return moment.astimezone(timezone.utc).isoformat(timespec="milliseconds").replace("+00:00", "Z")


def make_event(event_type, aggregate_id, payload, correlation_id=None, event_time=None):
    return {
        "event_id": str(uuid.uuid4()),
        "event_type": event_type,
        "schema_version": SCHEMA_VERSION,
        "event_time": iso_utc(event_time or datetime.now(timezone.utc)),
        "aggregate_id": str(aggregate_id),
        "correlation_id": correlation_id or str(uuid.uuid4()),
        "payload": payload,
    }


def is_uuid(value):
    # Forme canonique : sinon deux écritures d'un même UUID échappent à la déduplication.
    try:
        return str(uuid.UUID(value)) == value
    except (TypeError, ValueError, AttributeError):
        return False


def is_utc(value):
    try:
        return datetime.fromisoformat(value).utcoffset() == timedelta(0)
    except (TypeError, ValueError):
        return False


def check_event(event):
    if not isinstance(event, dict):
        return ["l'événement n'est pas un objet JSON"]

    errors = [f"champ manquant : {field}" for field in FIELDS if field not in event]
    if errors:
        return errors

    if not is_uuid(event["event_id"]):
        errors.append("event_id n'est pas un UUID")
    if event["event_type"] not in TOPICS:
        errors.append(f"event_type inconnu : {event['event_type']}")
    if type(event["schema_version"]) is not int or event["schema_version"] != SCHEMA_VERSION:
        errors.append(f"schema_version différent de {SCHEMA_VERSION}")
    if not is_utc(event["event_time"]):
        errors.append("event_time n'est pas un horodatage UTC")
    if not isinstance(event["aggregate_id"], str) or not event["aggregate_id"]:
        errors.append("aggregate_id vide ou non textuel")
    if not is_uuid(event["correlation_id"]):
        errors.append("correlation_id n'est pas un UUID")

    payload = event["payload"]
    if not isinstance(payload, dict):
        errors.append("payload n'est pas un objet")
        return errors
    for key, value in payload.items():
        # type() plutôt qu'isinstance : True passerait pour un entier.
        if key.endswith("_cents") and (type(value) is not int or value < 0):
            errors.append(f"{key} doit être un entier positif en centimes")
        if (key in ("quantity", "items_count") or key.endswith("_quantity")) and (type(value) is not int or value < 0):
            errors.append(f"{key} doit être un entier positif ou nul")
        # Diviseur du taux de remplissage.
        if key == "capacity_units" and (type(value) is not int or value <= 0):
            errors.append("capacity_units doit être un entier strictement positif")

    return errors


def event_errors(raw):
    if raw is None:
        return ["message vide"]
    try:
        text = raw if isinstance(raw, str) else bytes(raw).decode("utf-8")
    except UnicodeDecodeError:
        return ["message non UTF-8"]
    try:
        event = json.loads(text)
    except ValueError:
        return ["JSON illisible"]
    return check_event(event)


def to_bytes(event):
    return json.dumps(event, ensure_ascii=False, separators=(",", ":")).encode("utf-8")


def from_bytes(raw):
    return json.loads(raw.decode("utf-8"))
