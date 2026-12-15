"""Sonde de la preuve de réplication Kafka. Lancée par validate.py dans l'image market-data.

send  <bootstrap> <topic> <partitions> <débit/s> <durée s> <abandon s> [acks] : messages numérotés, une ligne JSON
      par issue.
read  <bootstrap> <topic> : relit le topic en entier et compte chaque numéro.
watch <bootstrap> <topic,topic> <intervalle s> : chef et réplicas synchronisés de chaque partition, une ligne par mesure.
ends  <bootstrap> <topic> <intervalle s> : nombre de messages dans le topic, une ligne par mesure.
"""
import json
import sys
import time

from confluent_kafka import OFFSET_BEGINNING, Consumer, KafkaException, Producer, TopicPartition
from confluent_kafka.admin import AdminClient


def send(bootstrap, topic, partitions, rate, seconds, give_up, acks="all"):
    # Réglages de produce_orders.send, plus un délai d'abandon : une écriture qui n'aboutit pas doit finir en erreur.
    # L'idempotence exige acks=all : elle est coupée pour la contre-épreuve en acks=1.
    producer = Producer({"bootstrap.servers": bootstrap, "enable.idempotence": acks == "all", "acks": acks,
                         "message.timeout.ms": int(give_up * 1000)})
    sent = {}

    def on_delivery(err, msg):
        seq = int(msg.value())
        print(json.dumps({"seq": seq, "partition": seq % partitions, "sent": sent.pop(seq), "done": time.time(),
                          "error": err.name() if err else None}), flush=True)

    count = int(rate * seconds)
    start = time.monotonic()
    for seq in range(count):
        delay = start + seq / rate - time.monotonic()
        if delay > 0:
            time.sleep(delay)
        sent[seq] = time.time()
        # Partition imposée : la part des messages touchée par la panne ne dépend pas d'un hachage.
        producer.produce(topic, value=str(seq), partition=seq % partitions, on_delivery=on_delivery)
        producer.poll(0)
    producer.flush(give_up + 10)
    print(json.dumps({"envoyes": count, "sans_issue": len(sent)}), flush=True)


def read(bootstrap, topic):
    consumer = Consumer({"bootstrap.servers": bootstrap, "group.id": "preuve-replication", "enable.auto.commit": False})
    parts = sorted(consumer.list_topics(topic, timeout=10).topics[topic].partitions)
    ends = {p: consumer.get_watermark_offsets(TopicPartition(topic, p), timeout=10)[1] for p in parts}
    consumer.assign([TopicPartition(topic, p, OFFSET_BEGINNING) for p in parts])
    seen, left = {}, sum(ends.values())
    while left:
        msg = consumer.poll(10)
        if msg is None:
            break
        if msg.error() or msg.offset() >= ends[msg.partition()]:
            continue
        left -= 1
        seq = int(msg.value())
        seen[seq] = seen.get(seq, 0) + 1
    consumer.close()
    print(json.dumps({"attendus": sum(ends.values()), "lus": sum(seen.values()), "numeros": seen}))


def watch(bootstrap, topics, every):
    admin = AdminClient({"bootstrap.servers": bootstrap})
    while True:
        t = time.time()
        try:
            found = admin.list_topics(timeout=2).topics
            state = {name: {str(p.id): {"leader": p.leader, "isr": sorted(p.isrs)}
                            for p in found[name].partitions.values()} for name in topics if name in found}
            print(json.dumps({"t": t, "topics": state}), flush=True)
        except KafkaException as exc:
            # Le broker interrogé vient de tomber : la mesure suivante passe par un autre.
            print(json.dumps({"t": t, "error": str(exc)}), flush=True)
        time.sleep(max(0.0, every - (time.time() - t)))


def ends(bootstrap, topic, every):
    consumer = Consumer({"bootstrap.servers": bootstrap, "group.id": "preuve-replication-fins", "enable.auto.commit": False})
    parts = sorted(consumer.list_topics(topic, timeout=10).topics[topic].partitions)
    while True:
        t = time.time()
        try:
            highs = [consumer.get_watermark_offsets(TopicPartition(topic, p), timeout=1) for p in parts]
            # Pendant la bascule, une partition sans chef ne répond pas : la mesure est sautée.
            if all(highs):
                print(json.dumps({"t": t, "end": sum(high for _, high in highs)}), flush=True)
        except KafkaException:
            pass
        time.sleep(max(0.0, every - (time.time() - t)))


if __name__ == "__main__":
    mode, bootstrap, *args = sys.argv[1:]
    if mode == "send":
        send(bootstrap, args[0], int(args[1]), float(args[2]), float(args[3]), float(args[4]), *args[5:])
    elif mode == "read":
        read(bootstrap, args[0])
    elif mode == "ends":
        ends(bootstrap, args[0], float(args[1]))
    else:
        watch(bootstrap, args[0].split(","), float(args[1]))
