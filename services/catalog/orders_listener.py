import json
import logging
import os

from confluent_kafka import Consumer, KafkaException

from .storage import connect, products_collection

logger = logging.getLogger("catalog.orders")


def ordered_ids(raw):
    try:
        event = json.loads(raw)
        if event.get("event_type") != "order_created":
            return set()
        return {int(item["product_id"]) for item in event["payload"]["items"]}
    except (ValueError, TypeError, KeyError, AttributeError):
        logger.warning("order_event_ignored reason=illisible")
        return set()


def mark(products, messages):
    ids = set().union(*(ordered_ids(message.value()) for message in messages))
    if not ids:
        return 0
    result = products.update_many({"product_id": {"$in": sorted(ids)}, "ordered": {"$ne": True}},
                                  {"$set": {"ordered": True}})
    return result.modified_count


def main():
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")
    consumer = Consumer({
        "bootstrap.servers": os.getenv("KAFKA_BOOTSTRAP", "kafka:9092"),
        "group.id": "catalog-ordered-products",
        # Au premier démarrage, relit tout l'historique gardé par Kafka (7 jours) pour les commandes déjà passées.
        "auto.offset.reset": "earliest",
        "enable.auto.commit": False,
    })
    consumer.subscribe(["orders.events"])
    with connect() as client:
        products = products_collection(client)
        try:
            while True:
                messages = consumer.consume(100, timeout=1.0)
                if not messages:
                    continue
                for message in messages:
                    if message.error():
                        raise KafkaException(message.error())
                marked = mark(products, messages)
                # Position validée après l'écriture : au pire une commande est relue, la marque est idempotente.
                consumer.commit(asynchronous=False)
                if marked:
                    logger.info("products_marked_ordered count=%s", marked)
        finally:
            consumer.close()


if __name__ == "__main__":
    main()
