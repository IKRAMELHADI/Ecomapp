import json
import logging
import os
import threading

from confluent_kafka import Consumer, KafkaException, TopicPartition
from prometheus_client import REGISTRY, start_http_server
from prometheus_client.core import CounterMetricFamily, GaugeMetricFamily

from events import TOPICS
from load_olist_raw import minio_client

BUCKET = "checkpoints"
KAFKA_TIMEOUT = 1
# Flux -> dossier de son checkpoint. Le lag se lit ici et non dans le job, pour rester visible quand le job est arrêté.
CHECKPOINTS = {
    "stream_orders": "orders_per_minute",
    "alerts": "alerts",
    "alerts_stock": "alerts_stock",
    "warehouse_fill": "warehouse_fill",
    "cart_sessions": "cart_sessions",
    "payment_peaks": "payment_peaks",
    "ingest_raw": "raw_kafka_events",
    "stage_events": "staging_events",
}
# Flux hors Spark -> (groupe Kafka qui garde ses offsets, topic). Même métrique de lag, sans checkpoint à dater.
GROUPS = {"payment_failures": (os.environ.get("PAYMENT_FAILURES_GROUP", "payment-failures"), "payments.events")}

log = logging.getLogger("exporter")


def last_batch(names):
    numbers = [int(n.rsplit("/", 1)[-1]) for n in names if n.rsplit("/", 1)[-1].isdigit()]
    return max(numbers, default=None)


def processed_offsets(text):
    # offsets/N : « v1 », les métadonnées du lot, puis une ligne par source. Une source Delta n'a pas d'offsets Kafka.
    done = {}
    for line in text.splitlines()[2:]:
        try:
            source = json.loads(line)
        except ValueError:
            continue
        if not isinstance(source, dict):
            continue
        for topic, parts in source.items():
            if isinstance(parts, dict):
                done[topic] = {int(p): o for p, o in parts.items()}
    return done


def lag(ends, done):
    # Partition absente du checkpoint : le flux la lira depuis le début.
    return {
        topic: sum(max(high - done[topic].get(p, low), 0) for p, (low, high) in ends[topic].items())
        for topic in done
        if topic in ends
    }


class DataCollector:
    def __init__(self, consumer, lake, groups):
        self.consumer = consumer
        self.lake = lake
        self.groups = groups

    def kafka_ends(self):
        # Kafka arrêté : répondre aquasave_kafka_up 0 en 1 s, sous le délai de collecte de 2 s, sinon c'est
        # l'exporteur qui paraît arrêté au lieu de Kafka.
        topics = self.consumer.list_topics(timeout=KAFKA_TIMEOUT).topics
        ends = {}
        for topic in sorted(set(TOPICS.values()) & set(topics)):
            ends[topic] = {
                p: self.consumer.get_watermark_offsets(TopicPartition(topic, p), timeout=KAFKA_TIMEOUT)
                for p in topics[topic].partitions
            }
        return ends

    def checkpoint(self, folder):
        commits = list(self.lake.list_objects(BUCKET, prefix=f"{folder}/commits/"))
        batch = last_batch(o.object_name for o in commits)
        if batch is None:
            return None
        committed = next(o.last_modified for o in commits if o.object_name.endswith(f"/{batch}"))
        response = self.lake.get_object(BUCKET, f"{folder}/offsets/{batch}")
        try:
            return processed_offsets(response.read().decode("utf-8")), committed.timestamp()
        finally:
            response.close()
            response.release_conn()

    def collect(self):
        up = GaugeMetricFamily("aquasave_kafka_up", "1 si Kafka répond à l'exporteur")
        messages = CounterMetricFamily("aquasave_kafka_messages", "Messages écrits dans chaque partition",
                                       labels=["topic", "partition"])
        lags = GaugeMetricFamily("aquasave_kafka_lag_messages", "Messages pas encore traités par le flux",
                                 labels=["stream", "topic"])
        committed = GaugeMetricFamily("aquasave_stream_checkpoint_timestamp_seconds",
                                      "Heure du dernier lot validé dans le checkpoint", labels=["stream"])
        try:
            ends = self.kafka_ends()
            up.add_metric([], 1)
        except KafkaException as e:
            log.warning("kafka injoignable : %s", e)
            ends = None
            up.add_metric([], 0)
        for topic, parts in (ends or {}).items():
            for p, (_, high) in parts.items():
                messages.add_metric([topic, str(p)], high)

        for stream, folder in CHECKPOINTS.items():
            try:
                state = self.checkpoint(folder)
            except Exception as e:
                log.warning("checkpoint %s illisible : %s", folder, e)
                continue
            if state is None:
                continue
            done, when = state
            committed.add_metric([stream], when)
            if ends:
                for topic, value in lag(ends, done).items():
                    lags.add_metric([stream, topic], value)

        for stream, (_, topic) in GROUPS.items():
            if not ends or topic not in ends:
                continue
            try:
                offsets = self.groups[stream].committed([TopicPartition(topic, p) for p in ends[topic]],
                                                        timeout=KAFKA_TIMEOUT)
            except KafkaException as e:
                log.warning("offsets du groupe de %s illisibles : %s", stream, e)
                continue
            # Sans offset validé, le consommateur lira la partition depuis le début, comme un flux sans checkpoint.
            done = {topic: {p.partition: p.offset for p in offsets if p.offset >= 0}}
            lags.add_metric([stream, topic], lag(ends, done)[topic])
        return [up, messages, lags, committed]


def main():
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s %(message)s")
    bootstrap = os.environ.get("KAFKA_BOOTSTRAP", "kafka:9092")
    consumer = Consumer({"bootstrap.servers": bootstrap, "group.id": "market-exporter", "enable.auto.commit": False})
    # Un client par groupe suivi, qui ne s'abonne à rien : il ne fait que lire les offsets validés.
    groups = {stream: Consumer({"bootstrap.servers": bootstrap, "group.id": group, "enable.auto.commit": False})
              for stream, (group, _) in GROUPS.items()}
    REGISTRY.register(DataCollector(consumer, minio_client(), groups))
    port = int(os.environ.get("METRICS_PORT", "9108"))
    start_http_server(port)
    log.info("métriques sur le port %s", port)
    threading.Event().wait()


if __name__ == "__main__":
    main()
