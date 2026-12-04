"""Relit Kafka et compare aux tables raw, staging et quarantaine d'un run de preuve.

Lancé par validate.py dans l'image market-data. Arguments : chemins raw, staging et quarantaine,
puis les offsets de début du run et de fin, en JSON ({topic: {partition: offset}}), puis le checkpoint du job des KPI.
"""
import hashlib
import json
import sys
from collections import Counter

from confluent_kafka import OFFSET_BEGINNING, Consumer, TopicPartition
from pyspark.sql import functions as F

from events import event_errors
from spark import spark_session


def digest(data):
    return None if data is None else hashlib.sha256(data).hexdigest()


def kafka_messages(start, end):
    consumer = Consumer({"bootstrap.servers": "kafka:9092", "group.id": "preuve-raw-staging", "enable.auto.commit": False})
    lows = {(t, int(p)): consumer.get_watermark_offsets(TopicPartition(t, int(p)), timeout=10)[0]
            for t, parts in end.items() for p in parts}
    todo = sum(end[t][str(p)] - low for (t, p), low in lows.items())
    consumer.assign([TopicPartition(t, p, OFFSET_BEGINNING) for t, p in lows])
    messages = {}
    while len(messages) < todo:
        msg = consumer.poll(10)
        if msg is None:
            break
        if msg.error() or msg.offset() >= end[msg.topic()][str(msg.partition())]:
            continue
        value = msg.value()
        errors = event_errors(value)
        event_id = None if errors else json.loads(value)["event_id"]
        in_run = msg.offset() >= start.get(msg.topic(), {}).get(str(msg.partition()), 0)
        messages[(msg.topic(), msg.partition(), msg.offset())] = (digest(msg.key()), digest(value), errors, event_id, in_run)
    consumer.close()
    return messages, todo


def batch_ends(spark, checkpoint):
    # Offsets de fin de chaque lot validé (présent dans commits/), lus dans le checkpoint du job des KPI.
    sc = spark.sparkContext
    done = {int(path.rsplit("/", 1)[1]) for path, _ in sc.wholeTextFiles(f"{checkpoint}/commits").collect()}
    ends = {}
    for path, text in sc.wholeTextFiles(f"{checkpoint}/offsets").collect():
        batch = int(path.rsplit("/", 1)[1])
        if batch in done:
            ends[batch] = json.loads(text.strip().splitlines()[-1])["orders.events"]
    return ends


def rejects_per_batch(ends, invalid):
    # Rejets attendus d'un lot : messages invalides de orders.events entre la fin du lot précédent et la sienne.
    found, previous = {}, {}
    for batch in sorted(ends):
        end = ends[batch]
        found[str(batch)] = sum(1 for topic, part, offset in invalid if topic == "orders.events"
                                and previous.get(str(part), 0) <= offset < end[str(part)])
        previous = end
    return found


def compare(expected, found):
    counts = Counter(found)
    return {"absents": len(set(expected) - set(counts)), "en_trop": len(set(counts) - set(expected)),
            "doublons": sum(c - 1 for c in counts.values())}


def main():
    raw_path, events_path, quarantine_path = sys.argv[1:4]
    start, end = json.loads(sys.argv[4]), json.loads(sys.argv[5])
    kpi_checkpoint = sys.argv[6]
    messages, todo = kafka_messages(start, end)

    spark = spark_session("preuve-raw-staging")
    spark.sparkContext.setLogLevel("ERROR")
    raw = spark.read.format("delta").load(raw_path).select(
        "topic", "partition", "offset", F.sha2("key", 256).alias("k"), F.sha2("value", 256).alias("v")).collect()
    staged = [r.event_id for r in spark.read.format("delta").load(events_path).select("event_id").collect()]
    quarantine = spark.read.format("delta").load(quarantine_path).select("topic", "partition", "offset", "errors").collect()

    raw_pos = [(r.topic, r.partition, r.offset) for r in raw]
    raw_hash = {(r.topic, r.partition, r.offset): (r.k, r.v) for r in raw}
    different = sum(1 for pos, m in messages.items() if pos in raw_hash and raw_hash[pos] != m[:2])
    not_utf8 = [pos for pos, m in messages.items() if m[2] == ["message non UTF-8"]]

    valid_ids = [m[3] for m in messages.values() if not m[2]]
    invalid = {pos: m[2] for pos, m in messages.items() if m[2]}
    expected_motifs = Counter(e for errors in invalid.values() for e in errors)
    found_motifs = Counter(e for r in quarantine for e in r.errors)
    run = [m for m in messages.values() if m[4]]

    print(json.dumps({
        "kafka": {"messages_attendus": todo, "messages_lus": len(messages), "valides": len(valid_ids),
                  "event_id_distincts": len(set(valid_ids)), "invalides": len(invalid),
                  "invalides_orders": sum(1 for pos in invalid if pos[0] == "orders.events"), "non_utf8": len(not_utf8)},
        "run": {"messages": len(run), "invalides": sum(1 for m in run if m[2]),
                "motifs": dict(Counter(e for m in run for e in m[2]))},
        "raw": {"lignes": len(raw), **compare(messages, raw_pos), "contenu_different": different,
                "non_utf8_gardes": sum(1 for pos in not_utf8 if raw_hash.get(pos) == messages[pos][:2])},
        "staging": {"lignes": len(staged), **compare(set(valid_ids), staged)},
        "kpi": {"rejets_par_lot": rejects_per_batch(batch_ends(spark, kpi_checkpoint), invalid)},
        "quarantaine": {"lignes": len(quarantine), **compare(invalid, [(r.topic, r.partition, r.offset) for r in quarantine]),
                        "orders": sum(1 for r in quarantine if r.topic == "orders.events"),
                        "motifs_identiques": expected_motifs == found_motifs, "motifs": dict(found_motifs)},
    }))


if __name__ == "__main__":
    main()
