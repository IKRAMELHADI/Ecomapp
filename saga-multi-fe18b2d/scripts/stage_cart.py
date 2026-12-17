"""Receive the actual broker sample on stdin, replay through the project's Spark staging code."""
from datetime import datetime, timezone
import sys
import json
from stage_events import spark_session, create_tables, write_batch

messages=json.load(sys.stdin)
spark=spark_session("checkout-staging")
try:
    valid="/tmp/cart-events"
    quarantine="/tmp/cart-quarantine"
    create_tables(spark,valid,quarantine)
    raw=spark.createDataFrame(
        [(topic,partition,offset,datetime.fromtimestamp(ts/1000,timezone.utc),key.encode(),value.encode())
         for topic,partition,offset,ts,key,value in messages],
        "topic string, partition int, offset long, kafka_ts timestamp, key binary, value binary")
    write_batch(spark,raw,0,valid,quarantine)
    frame=spark.read.format("delta").load(valid)
    staged={r.event_id for r in frame.select("event_id").collect()}
    bad=spark.read.format("delta").load(quarantine).count()
    assert staged=={json.loads(m[-1])["event_id"] for m in messages} and bad==0
    print(json.dumps(dict(broker=len(messages),staged=len(staged),quarantined=bad)))
finally:
    spark.stop()
