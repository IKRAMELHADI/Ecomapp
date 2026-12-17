import json
import os
import signal
import threading
import time
from datetime import datetime, timedelta, timezone

import pyarrow as pa
import pyarrow.compute as pc
from confluent_kafka import Consumer, KafkaError, KafkaException, TopicPartition
from deltalake import DeltaTable, write_deltalake

from events import event_errors
# Mêmes métriques que les flux Spark, définies une seule fois : Prometheus refuse deux métriques du même nom.
from spark import AUTO_COMPACT, BATCH_SECONDS, INPUT_ROWS, LAST_BATCH, LATE, REJECTED, serve_metrics

# Énoncé, rôle service_account : « événements un par un ou très petits lots », pour un p99 < 2 s. Un micro-lot Spark
# coûte environ 1,3 s d'écriture même pour 5 lignes (data/validation/payment-alerts, 14/12) ; ici, un ajout Delta
# prend environ 30 ms.
TOPIC = "payments.events"
STREAM = "payment_failures"
TABLE = os.environ.get("PAYMENT_FAILURES_TABLE", "s3://consumption/payment_failures")
GROUP = os.environ.get("PAYMENT_FAILURES_GROUP", "payment-failures")
# Utilisé seulement tant que le groupe n'a validé aucun offset ; même format que PAYMENTS_STARTING_OFFSETS.
STARTING_OFFSETS = os.environ.get("PAYMENT_FAILURES_STARTING_OFFSETS", "earliest")
MAX_MESSAGES, POLL_SECONDS = 500, 0.1
# Un fichier par ajout : au-delà, la lecture de l'API ralentit (0,6 s pour 300 fichiers, mesuré le 14/12).
COMPACT_FILES = 20
# Même durée de vie de l'état que le watermark de stream_payments.py.
WATERMARK = timedelta(minutes=2)

TS = pa.timestamp("us", tz="UTC")
SCHEMA = pa.schema(
    [
        ("alert_id", pa.string()),
        ("type", pa.string()),
        ("severity", pa.string()),
        ("payment_id", pa.string()),
        ("order_id", pa.string()),
        ("window_start", TS),
        ("window_end", TS),
        ("value", pa.int64()),
        ("threshold", pa.int64()),
        ("reason", pa.string()),
        ("message", pa.string()),
        ("event_at", TS),
        ("updated_at", TS),
    ]
)


def storage_options(uri):
    if not uri.startswith("s3://"):
        return None
    return {
        "AWS_ENDPOINT_URL": os.environ.get("MINIO_ENDPOINT", "http://minio:9000"),
        "AWS_ACCESS_KEY_ID": os.environ.get("MINIO_ACCESS_KEY", ""),
        "AWS_SECRET_ACCESS_KEY": os.environ.get("MINIO_SECRET_KEY", ""),
        "AWS_REGION": "us-east-1",
        "AWS_ALLOW_HTTP": "true",
    }


def text(value):
    # Comme la lecture Spark d'un identifiant en texte : 11 et "11" désignent le même paiement.
    return value if isinstance(value, str) else json.dumps(value)


def failures(values, state, caught_up=True):
    counts = {"lus": len(values), "rejetes": 0, "retards": 0}
    watermark, latest, rows = state["watermark"], state["latest"], []
    for raw in values:
        # Même règle que la quarantaine du staging.
        if event_errors(raw):
            counts["rejetes"] += 1
            continue
        event = json.loads(raw)
        p = event["payload"]
        if event["event_type"] != "payment_failed" or p.get("payment_id") is None or p.get("amount_cents") is None:
            continue
        at = datetime.fromisoformat(event["event_time"]).astimezone(timezone.utc)
        latest = max(latest, at) if latest else at
        if watermark and at < watermark:
            counts["retards"] += 1
            continue
        # Par payment_id et non par event_id : un paiement republié avec un nouvel event_id ne compte qu'une fois.
        payment_id = text(p["payment_id"])
        if payment_id in state["seen"]:
            continue
        state["seen"][payment_id] = at
        order_id = None if p.get("order_id") is None else text(p["order_id"])
        reason = None if p.get("reason") is None else text(p["reason"])
        minute = at.replace(second=0, microsecond=0)
        rows.append({
            "alert_id": f"echec_paiement:{payment_id}",
            "type": "echec_paiement",
            "severity": "attention",
            "payment_id": payment_id,
            "order_id": order_id,
            "window_start": minute,
            "window_end": minute + timedelta(minutes=1),
            "value": p["amount_cents"],
            "threshold": None,
            "reason": reason,
            "message": f"Paiement {payment_id} refusé pour la commande {'inconnue' if order_id is None else order_id} : "
                       f"{p['amount_cents']} centimes ({'motif absent' if reason is None else reason})",
            "event_at": at,
        })
    state["latest"] = latest
    # Le watermark n'avance qu'en fin de paquet, comme entre deux lots Spark, et seulement une fois le retard
    # rattrapé : les partitions d'un retard se relisent par blocs, dans le désordre, et un watermark qui suivrait
    # écarterait de vrais paiements (7 916 sur 53 404 à l'essai du 14/12).
    if latest and caught_up:
        state["watermark"] = latest - WATERMARK
        # Un paiement est oublié quand le watermark dépasse son heure de 2 min, comme dropDuplicatesWithinWatermark.
        state["seen"] = {k: at for k, at in state["seen"].items() if at >= state["watermark"] - WATERMARK}
    return rows, counts


def open_table(uri):
    options = storage_options(uri)
    if not DeltaTable.is_deltatable(uri, storage_options=options):
        # Propriété lue par compact_lake.py : une table de flux est compactée par son flux, ici par ce consommateur.
        DeltaTable.create(uri, schema=SCHEMA, configuration={AUTO_COMPACT: "true"}, storage_options=options)
    return DeltaTable(uri, storage_options=options)


def read_state(dt):
    # Après un arrêt, l'état repart de la table : les paiements déjà écrits ne le sont pas une seconde fois.
    known = dt.to_pyarrow_dataset().to_table(columns=["payment_id", "event_at"])
    latest = pc.max(known["event_at"]).as_py()
    if latest is None:
        return {"seen": {}, "latest": None, "watermark": None}
    recent = known.filter(pc.field("event_at") >= pa.scalar(latest - 2 * WATERMARK, TS))
    return {"seen": dict(zip(recent["payment_id"].to_pylist(), recent["event_at"].to_pylist())), "latest": latest,
            "watermark": latest - WATERMARK}


def append(dt, rows):
    now = datetime.now(timezone.utc)
    write_deltalake(dt, pa.Table.from_pylist([{**r, "updated_at": now} for r in rows], schema=SCHEMA), mode="append")


def compact(dt):
    if len(dt.file_uris()) < COMPACT_FILES:
        return False
    dt.optimize.compact()
    return True


def process(consumer, dt, state, values):
    clock = [time.monotonic()]
    # Un paquet plein : il reste du retard à lire.
    rows, counts = failures(values, state, caught_up=len(values) < MAX_MESSAGES)
    clock.append(time.monotonic())
    if rows:
        append(dt, rows)
    clock.append(time.monotonic())
    if rows:
        compact(dt)
    clock.append(time.monotonic())
    # Offsets validés après l'écriture : un arrêt entre les deux fait relire le paquet, que la déduplication écarte.
    consumer.commit(asynchronous=False)
    clock.append(time.monotonic())
    steps = dict(zip(("traitement", "ecriture", "compaction", "offsets"),
                     (round((end - start) * 1000) for start, end in zip(clock, clock[1:]))))
    return rows, counts, steps


# Codes renvoyés tant que le coordinateur de groupe d'un broker tout neuf n'est pas prêt. Liste explicite :
# confluent-kafka ne les marque pas comme réessayables.
COORDINATOR_STARTING = {KafkaError.NOT_COORDINATOR, KafkaError.COORDINATOR_NOT_AVAILABLE,
                        KafkaError.COORDINATOR_LOAD_IN_PROGRESS}


def committed_offsets(consumer, partitions, attempts=15, pause=2):
    # On attend le coordinateur au lieu de laisser le conteneur s'arrêter et redémarrer.
    for attempt in range(attempts):
        try:
            return consumer.committed(partitions, timeout=10)
        except KafkaException as error:
            if attempt == attempts - 1 or error.args[0].code() not in COORDINATOR_STARTING:
                raise
            time.sleep(pause)


def start_positions(consumer, starting_offsets):
    start = None if starting_offsets == "earliest" else {int(p): o for p, o in json.loads(starting_offsets)[TOPIC].items()}
    partitions = [TopicPartition(TOPIC, p) for p in sorted(consumer.list_topics(TOPIC, timeout=10).topics[TOPIC].partitions)]
    positions = committed_offsets(consumer, partitions)
    for p in positions:
        if p.offset < 0:
            p.offset = start[p.partition] if start else consumer.get_watermark_offsets(p, timeout=10)[0]
    return positions


def main():
    serve_metrics()
    dt = open_table(TABLE)
    state = read_state(dt)
    consumer = Consumer({"bootstrap.servers": os.environ.get("KAFKA_BOOTSTRAP", "kafka:9092"), "group.id": GROUP,
                         "enable.auto.commit": False})
    # Partitions prises d'office, sans rejoindre le groupe : il n'y a qu'un écrivain par table, donc un seul
    # consommateur. Avec subscribe, une relance après un arrêt brutal attend l'expiration de l'ancienne session
    # (45 s, vu à l'essai). Le groupe ne sert qu'à garder les offsets.
    assigned = start_positions(consumer, STARTING_OFFSETS)
    consumer.assign(assigned)
    # Départ validé tout de suite : l'exporteur lit le lag d'une partition même avant son premier message.
    consumer.commit(offsets=assigned, asynchronous=False)
    positions = {p.partition: p.offset for p in assigned}
    stop = threading.Event()
    signal.signal(signal.SIGTERM, lambda *_: stop.set())
    print(f"refus de paiement groupe={GROUP} table={TABLE} depart={STARTING_OFFSETS} "
          f"etat={len(state['seen'])} paiements version={dt.version()}", flush=True)
    batch = 0
    try:
        while not stop.is_set():
            messages = consumer.consume(MAX_MESSAGES, timeout=POLL_SECONDS)
            LAST_BATCH.labels(STREAM).set_to_current_time()
            if not messages:
                continue
            started = time.monotonic()
            values = []
            for m in messages:
                if m.error():
                    raise KafkaException(m.error())
                positions[m.partition()] = m.offset() + 1
                values.append(m.value())
            rows, counts, steps = process(consumer, dt, state, values)
            duration = time.monotonic() - started
            ends = {p: consumer.get_watermark_offsets(TopicPartition(TOPIC, p), cached=True) for p in positions}
            lag = sum(max(end[1] - positions[p], 0) for p, end in ends.items() if end)
            INPUT_ROWS.labels(STREAM).inc(counts["lus"])
            REJECTED.labels(STREAM).inc(counts["rejetes"])
            LATE.labels(STREAM).inc(counts["retards"])
            BATCH_SECONDS.labels(STREAM).observe(duration)
            print(
                f"batch={batch} input_rows={counts['lus']} processed_rate={counts['lus'] / max(duration, 0.001):.1f}/s "
                f"duration_ms={round(duration * 1000)} dropped_late={counts['retards']} "
                f"offsets={sum(positions.values())} lag={lag} lus={counts['lus']} rejetes={counts['rejetes']} "
                f"alertes={len(rows)} detail={','.join(f'{k}:{v}' for k, v in steps.items())} stream={STREAM}",
                flush=True,
            )
            batch += 1
    finally:
        consumer.close()


if __name__ == "__main__":
    main()
