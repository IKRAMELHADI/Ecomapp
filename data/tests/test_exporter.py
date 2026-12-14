from datetime import datetime, timezone
from types import SimpleNamespace

from confluent_kafka import OFFSET_INVALID, KafkaException, TopicPartition

import alerts
import ingest_raw
import payment_failures
import stage_events
import stream_orders
import stream_payments
from exporter import CHECKPOINTS, GROUPS, DataCollector, last_batch, lag, processed_offsets

KAFKA_BATCH = """v1
{"batchWatermarkMs":0,"batchTimestampMs":1796205920003,"conf":{}}
{"orders.events":{"2":40,"1":35,"0":30}}"""
DELTA_BATCH = """v1
{"batchWatermarkMs":0,"batchTimestampMs":1796205920003,"conf":{}}
{"sourceVersion":1,"reservoirId":"abc","reservoirVersion":12,"index":-1,"isStartingVersion":false}"""
WHEN = datetime(2026, 12, 3, 10, 0, tzinfo=timezone.utc)


def test_last_batch_is_the_highest_number_not_the_last_name():
    assert last_batch(["c/commits/99", "c/commits/100", "c/commits/.100.crc", "c/commits/7"]) == 100
    assert last_batch([]) is None


def test_processed_offsets_reads_kafka_sources_only():
    assert processed_offsets(KAFKA_BATCH) == {"orders.events": {0: 30, 1: 35, 2: 40}}
    assert processed_offsets(DELTA_BATCH) == {}


def test_lag_per_topic_with_a_partition_missing_from_the_checkpoint():
    ends = {"orders.events": {0: (0, 50), 1: (0, 35), 2: (10, 45)}, "payments.events": {0: (0, 9)}}

    assert lag(ends, {"orders.events": {0: 30, 1: 35}}) == {"orders.events": 20 + 0 + 35}


class FakeKafka:
    def __init__(self, ends, down=False):
        self.ends, self.down, self.timeouts = ends, down, []

    def list_topics(self, timeout):
        self.timeouts.append(timeout)
        if self.down:
            raise KafkaException("injoignable")
        return SimpleNamespace(topics={t: SimpleNamespace(partitions=dict.fromkeys(p)) for t, p in self.ends.items()})

    def get_watermark_offsets(self, tp, timeout):
        self.timeouts.append(timeout)
        return self.ends[tp.topic][tp.partition]


class FakeGroup:
    def __init__(self, offsets=None, down=False):
        self.offsets, self.down, self.timeouts = offsets or {}, down, []

    def committed(self, partitions, timeout):
        self.timeouts.append(timeout)
        if self.down:
            raise KafkaException("injoignable")
        return [TopicPartition(p.topic, p.partition, self.offsets.get(p.partition, OFFSET_INVALID)) for p in partitions]


def collector(kafka, files, group=None):
    return DataCollector(kafka, FakeLake(files), {"payment_failures": group or FakeGroup()})


class FakeLake:
    def __init__(self, files):
        self.files = files

    def list_objects(self, bucket, prefix):
        return [SimpleNamespace(object_name=n, last_modified=WHEN) for n in self.files if n.startswith(prefix)]

    def get_object(self, bucket, name):
        text = self.files[name]
        return SimpleNamespace(read=lambda: text.encode(), close=lambda: None, release_conn=lambda: None)


def samples(collector):
    return {(s.name, tuple(sorted(s.labels.items()))): s.value for m in collector.collect() for s in m.samples}


def lake_files():
    return {
        "orders_per_minute/commits/8": "v1",
        "orders_per_minute/commits/9": "v1",
        "orders_per_minute/offsets/9": KAFKA_BATCH,
        "orders_per_minute/offsets/10": KAFKA_BATCH.replace("40", "45"),
        "staging_events/commits/3": "v1",
        "staging_events/offsets/3": DELTA_BATCH,
    }


def test_every_streaming_checkpoint_is_followed():
    defaults = [alerts.CHECKPOINT, alerts.STOCK_CHECKPOINT, alerts.WAREHOUSE_CHECKPOINT, alerts.CART_CHECKPOINT,
                ingest_raw.CHECKPOINT, stage_events.CHECKPOINT, stream_orders.CHECKPOINT,
                stream_payments.PEAKS_CHECKPOINT]

    assert sorted(CHECKPOINTS.values()) == sorted(p.removeprefix("s3a://checkpoints/") for p in defaults)
    # Le libellé est le nom de la requête, comme dans les métriques des jobs.
    assert CHECKPOINTS["warehouse_fill"] == "warehouse_fill"
    assert CHECKPOINTS["cart_sessions"] == "cart_sessions"
    # Le consommateur des refus n'a pas de checkpoint : son lag se lit dans les offsets de son groupe.
    assert GROUPS == {"payment_failures": (payment_failures.GROUP, payment_failures.TOPIC)}


def test_lag_of_a_consumer_group_is_read_from_its_committed_offsets():
    kafka = FakeKafka({"orders.events": {0: (0, 50)}, "payments.events": {0: (0, 50), 1: (5, 35), 2: (0, 47)}})
    labels = (("stream", "payment_failures"), ("topic", "payments.events"))

    got = samples(collector(kafka, {}, FakeGroup({0: 30, 2: 47})))
    # Partition 1 jamais validée : comptée depuis son premier message.
    assert got[("aquasave_kafka_lag_messages", labels)] == 20 + 30 + 0
    assert not any(name == "aquasave_stream_checkpoint_timestamp_seconds" for name, _ in got)

    group = FakeGroup(down=True)
    got = samples(collector(kafka, {}, group))
    assert ("aquasave_kafka_lag_messages", labels) not in got and got[("aquasave_kafka_up", ())] == 1
    assert group.timeouts == [1]


def test_consumer_group_is_skipped_when_its_topic_is_missing():
    group = FakeGroup({0: 30})

    got = samples(collector(FakeKafka({"orders.events": {0: (0, 50)}}), {}, group))

    assert group.timeouts == [] and not any(("stream", "payment_failures") in labels for _, labels in got)


def test_collector_reads_lag_from_the_last_committed_batch():
    kafka = FakeKafka({"orders.events": {0: (0, 50), 1: (0, 35), 2: (0, 47)}})

    got = samples(collector(kafka, lake_files()))

    assert got[("aquasave_kafka_up", ())] == 1
    assert got[("aquasave_kafka_messages_total", (("partition", "2"), ("topic", "orders.events")))] == 47
    # Le lot 10 est planifié mais pas validé : on part des offsets du lot 9.
    assert got[("aquasave_kafka_lag_messages", (("stream", "stream_orders"), ("topic", "orders.events")))] == 20 + 0 + 7
    assert got[("aquasave_stream_checkpoint_timestamp_seconds", (("stream", "stream_orders"),))] == WHEN.timestamp()
    assert got[("aquasave_stream_checkpoint_timestamp_seconds", (("stream", "stage_events"),))] == WHEN.timestamp()
    assert not any(name == "aquasave_kafka_lag_messages" and ("stream", "stage_events") in labels for name, labels in got)
    assert not any(("stream", "alerts") in labels for _, labels in got)


def test_kafka_calls_give_up_before_the_scrape_timeout():
    # Délai de collecte de l'exporteur : 2 s dans data/prometheus/prometheus.yml.
    kafka = FakeKafka({"orders.events": {0: (0, 5), 1: (0, 7)}})

    collector(kafka, {}).collect()

    assert len(kafka.timeouts) == 3
    assert max(kafka.timeouts) <= 1


def test_kafka_down_keeps_checkpoints_and_drops_lag():
    kafka = FakeKafka({}, down=True)

    group = FakeGroup({0: 30})
    got = samples(collector(kafka, lake_files(), group))

    assert kafka.timeouts == [1] and group.timeouts == []
    assert got[("aquasave_kafka_up", ())] == 0
    assert not any(name in ("aquasave_kafka_lag_messages", "aquasave_kafka_messages_total") for name, _ in got)
    assert ("aquasave_stream_checkpoint_timestamp_seconds", (("stream", "stream_orders"),)) in got
