"""Lag du job des KPI toutes les 0,5 s, calculé comme data-exporter : fin du topic moins offsets du dernier lot validé.

Lancé par validate.py dans l'image market-data, avec le compte de l'exporteur. Arguments : topic, dossier du checkpoint,
intervalle en secondes. Une ligne par mesure : heure, messages dans le topic, messages traités, lag.
"""
import sys
import time

from confluent_kafka import Consumer, TopicPartition

from exporter import BUCKET, last_batch, processed_offsets
from load_olist_raw import minio_client


def committed(lake, folder, topic):
    batch = last_batch(o.object_name for o in lake.list_objects(BUCKET, prefix=f"{folder}/commits/"))
    if batch is None:
        return 0
    response = lake.get_object(BUCKET, f"{folder}/offsets/{batch}")
    try:
        return sum(processed_offsets(response.read().decode("utf-8")).get(topic, {}).values())
    finally:
        response.close()


def main():
    topic, folder, every = sys.argv[1], sys.argv[2], float(sys.argv[3])
    consumer = Consumer({"bootstrap.servers": "kafka:9092", "group.id": "preuve-lag", "enable.auto.commit": False})
    parts = list(consumer.list_topics(topic, timeout=10).topics[topic].partitions)
    lake = minio_client()
    while True:
        t = time.time()
        end = sum(consumer.get_watermark_offsets(TopicPartition(topic, p), timeout=5)[1] for p in parts)
        done = committed(lake, folder, topic)
        print(f"{t:.3f} {end} {done} {max(end - done, 0)}", flush=True)
        time.sleep(max(0.0, every - (time.time() - t)))


if __name__ == "__main__":
    main()
