import os
from datetime import datetime, timedelta, timezone
from types import SimpleNamespace

import pytest
from delta.tables import DeltaTable
from prometheus_client import REGISTRY

from alerts import (CART_APP_ID, CART_GAP_MINUTES, STOCK_APP_ID, WAREHOUSE_APP_ID, cart_sessions, create_cart_table,
                    create_stock_table, create_table, create_warehouse_table, low_stock, merge_alerts, order_peaks,
                    parse_cart, parse_stock, parse_warehouse, warehouse_fill)
from events import make_event, to_bytes
from produce_stock import stock_events, warehouse_events
from produce_web import web_events
from spark import ProgressLog, spark_session
from stream_orders import append_batch, orders_per_minute, parse_orders


@pytest.fixture(scope="module")
def spark():
    session = spark_session("tests-alerts")
    session.sparkContext.setLogLevel("ERROR")
    yield session
    session.stop()


def order(order_id, minute, second=0):
    moment = datetime(2026, 11, 30, 12, minute, second, tzinfo=timezone.utc)
    return make_event("order_created", order_id, {"order_id": order_id, "total_cents": 1000, "currency": "EUR"},
                      event_time=moment)


def windows(spark, rows):
    return spark.createDataFrame(
        [(datetime(2026, 11, 30, 12, m), datetime(2026, 11, 30, 12, m + 1), n, n * 1000) for m, n in rows],
        "window_start timestamp, window_end timestamp, orders long, revenue_cents long",
    )


def alerts(spark, path):
    return [r.asDict() for r in spark.read.format("delta").load(path).orderBy("window_start").collect()]


def test_only_minutes_above_the_threshold_raise_an_alert(spark):
    rows = order_peaks(windows(spark, [(0, 3), (1, 2), (2, 1)]), 2).collect()

    assert [(r.alert_id, r.type, r.value, r.threshold, r.message) for r in rows] == [
        ("pic_commandes:2026-11-30T12:00Z", "pic_commandes", 3, 2, "3 commandes en une minute, seuil 2")
    ]


def test_one_alert_per_minute_updated_as_the_minute_fills(spark, tmp_path):
    source, path = tmp_path / "source", str(tmp_path / "alerts")
    source.mkdir()
    first = order(1, 0, 5)
    batches = [[first, first, order(2, 0, 10), order(3, 0, 20)], [order(4, 0, 40), order(5, 1, 5)]]
    for n, events in enumerate(batches):
        f = source / f"{n}.json"
        f.write_bytes(b"\n".join(to_bytes(e) for e in events))
        os.utime(f, (1_800_000_000 + n, 1_800_000_000 + n))
    create_table(spark, path)

    seen = []
    def write(df, batch_id):
        merge_alerts(spark, path, df, batch_id)
        # Spark ajoute un lot sans données pour faire avancer le watermark.
        if not df.isEmpty():
            seen.append(alerts(spark, path))

    query = (
        order_peaks(orders_per_minute(parse_orders(spark.readStream.option("maxFilesPerTrigger", 1).text(str(source)),
                                                     "order_created")), 2)
        .writeStream.outputMode("update")
        .foreachBatch(write)
        .option("checkpointLocation", str(tmp_path / "checkpoint"))
        .trigger(availableNow=True)
        .start()
    )
    query.awaitTermination()

    assert [[(a["alert_id"], a["value"]) for a in rows] for rows in seen] == [
        [("pic_commandes:2026-11-30T12:00Z", 3)],
        [("pic_commandes:2026-11-30T12:00Z", 4)],
    ]
    first_seen, last_seen = seen[0][0], seen[1][0]
    assert last_seen["detected_at"] == first_seen["detected_at"]
    assert last_seen["updated_at"] > first_seen["updated_at"]


def test_replayed_batch_is_ignored(spark, tmp_path):
    path = str(tmp_path / "alerts")
    create_table(spark, path)

    merge_alerts(spark, path, order_peaks(windows(spark, [(0, 5)]), 2), 0)
    merge_alerts(spark, path, order_peaks(windows(spark, [(0, 99)]), 2), 0)

    assert [a["value"] for a in alerts(spark, path)] == [5]
    assert DeltaTable.forPath(spark, path).history().where("operation = 'MERGE'").count() == 1


def movement(product, warehouse, available, minute, second=0, kind="stock_reserved"):
    moment = datetime(2026, 11, 30, 12, minute, second, tzinfo=timezone.utc)
    return make_event(kind, f"{product}-{warehouse}", {"product_id": product, "warehouse_id": warehouse, "quantity": 1,
                                                       "available_quantity": available}, event_time=moment)


def run_stock(spark, tmp_path, batches, threshold=5):
    source, path = tmp_path / "stock", str(tmp_path / "alerts_stock")
    source.mkdir()
    for n, events in enumerate(batches):
        f = source / f"{n}.json"
        f.write_bytes(b"\n".join(e if isinstance(e, bytes) else to_bytes(e) for e in events))
        os.utime(f, (1_800_000_000 + n, 1_800_000_000 + n))
    create_stock_table(spark, path)

    query = (
        low_stock(parse_stock(spark.readStream.option("maxFilesPerTrigger", 1).text(str(source))), threshold)
        .writeStream.outputMode("update")
        .foreachBatch(lambda df, batch_id: append_batch(path, df, batch_id, STOCK_APP_ID))
        .option("checkpointLocation", str(tmp_path / "checkpoint-stock"))
        .trigger(availableNow=True)
        .start()
    )
    query.awaitTermination()

    rows = [r.asDict() for r in spark.read.format("delta").load(path).collect()]
    quality = [p.get("observedMetrics", {}).get("qualite", {}) for p in query.recentProgress]
    counts = {key: sum(q.get(key, 0) for q in quality) for key in ("lus", "rejetes")}
    return rows, counts


def current(rows):
    # Une alerte ne fait que baisser (minimum de sa minute) : sa valeur courante est la plus basse enregistrée.
    low = {}
    for r in rows:
        if r["alert_id"] not in low or r["value"] < low[r["alert_id"]]["value"]:
            low[r["alert_id"]] = r
    return low


def test_low_stock_raises_attention_then_critical(spark, tmp_path):
    batch = [
        movement(1001, 1, 7, 0, 5), movement(1001, 1, 4, 0, 30),
        movement(1002, 1, 3, 0, 10), movement(1002, 1, 0, 0, 20),
        movement(1003, 2, 8, 0, 10), movement(1003, 2, 6, 0, 50),
        movement(1001, 1, 5, 1, 5, "stock_adjusted"),
    ]

    rows, counts = run_stock(spark, tmp_path, [batch])

    assert sorted((a["alert_id"], a["type"], a["severity"], a["product_id"], a["warehouse_id"], a["value"],
                   a["threshold"]) for a in current(rows).values()) == [
        ("rupture_proche:1001:1:2026-11-30T12:00Z", "rupture_proche", "attention", 1001, 1, 4, 5),
        ("rupture_proche:1001:1:2026-11-30T12:01Z", "rupture_proche", "attention", 1001, 1, 5, 5),
        ("rupture_proche:1002:1:2026-11-30T12:00Z", "rupture_proche", "critique", 1002, 1, 0, 5),
    ]
    alert = current(rows)["rupture_proche:1002:1:2026-11-30T12:00Z"]
    assert (alert["window_start"], alert["window_end"]) == (datetime(2026, 11, 30, 12, 0), datetime(2026, 11, 30, 12, 1))
    assert alert["message"] == "Produit 1002, entrepôt 1 : 0 disponibles, seuil 5"
    assert all(a["updated_at"] is not None for a in rows)
    assert counts == {"lus": 7, "rejetes": 0}


@pytest.mark.parametrize("order", [(0, 1, 2), (2, 1, 0)])
def test_minimum_does_not_depend_on_arrival_order(spark, tmp_path, order):
    events = [movement(1001, 1, 4, 0, 10), movement(1001, 1, 2, 0, 30), movement(1001, 1, 3, 0, 50)]

    rows, _ = run_stock(spark, tmp_path, [[events[i]] for i in order])

    assert {k: a["value"] for k, a in current(rows).items()} == {"rupture_proche:1001:1:2026-11-30T12:00Z": 2}


def test_resent_movement_does_not_rewrite_the_alert(spark, tmp_path):
    first = movement(1001, 1, 3, 0, 10)

    rows, _ = run_stock(spark, tmp_path, [[first], [first]])

    assert [(a["alert_id"], a["value"]) for a in rows] == [("rupture_proche:1001:1:2026-11-30T12:00Z", 3)]


def test_late_and_invalid_movements_raise_no_alert(spark, tmp_path):
    negative = movement(1004, 1, 0, 9, 10)
    negative["payload"]["available_quantity"] = -1
    order = make_event("order_created", 7, {"order_id": 7, "total_cents": 1000, "currency": "EUR"})
    # Deux opérateurs à état : le watermark du lot 0 (12:08) n'écarte les retardataires qu'au lot 2.
    # La minute 12:01 est alors close, la minute 12:09 encore ouverte.
    batches = [
        [movement(1001, 1, 9, 10)],
        [movement(1001, 1, 8, 10, 20)],
        [movement(1002, 1, 0, 1, 30), movement(1003, 1, 2, 9, 30), negative, b"pas du json", order],
    ]

    rows, counts = run_stock(spark, tmp_path, batches)

    assert sorted(current(rows)) == ["rupture_proche:1003:1:2026-11-30T12:09Z"]
    assert counts == {"lus": 7, "rejetes": 2}


def test_replayed_stock_batch_is_ignored(spark, tmp_path):
    path = str(tmp_path / "alerts_stock")
    create_stock_table(spark, path)
    alert = lambda value: spark.createDataFrame(
        [("rupture_proche:1001:1:2026-11-30T12:00Z", "rupture_proche", "attention", 1001, 1,
          datetime(2026, 11, 30, 12, 0), datetime(2026, 11, 30, 12, 1), value, 5, "message")],
        "alert_id string, type string, severity string, product_id long, warehouse_id long, "
        "window_start timestamp, window_end timestamp, value long, threshold long, message string",
    )

    append_batch(path, alert(3), 0, STOCK_APP_ID)
    append_batch(path, alert(0), 0, STOCK_APP_ID)

    assert [r.value for r in spark.read.format("delta").load(path).collect()] == [3]


def test_stream_gives_exactly_the_producer_alerts(spark, tmp_path):
    events, stats = stock_events(400, rate=5, seed=7, threshold=5, duplicates=0.05,
                                 now=datetime(2026, 11, 30, 12, 0, tzinfo=timezone.utc))
    batches = [events[i:i + 150] for i in range(0, len(events), 150)]

    rows, counts = run_stock(spark, tmp_path, batches)

    alerts = current(rows)
    assert {k: a["value"] for k, a in alerts.items()} == {f"rupture_proche:{k}": v for k, v in stats["alerts"].items()}
    assert all((a["severity"] == "critique") == (a["value"] == 0) for a in alerts.values())
    assert len(alerts) >= 10 and any(a["value"] == 0 for a in alerts.values())
    assert counts == {"lus": len(events), "rejetes": 0}


def test_each_named_query_has_its_own_metrics():
    progress = lambda name: SimpleNamespace(
        name=name, batchId=1, numInputRows=4, inputRowsPerSecond=1.0, processedRowsPerSecond=2.0,
        durationMs={"triggerExecution": 100}, stateOperators=[],
        sources=[SimpleNamespace(endOffset=None, latestOffset=None)], observedMetrics={},
    )
    listener = ProgressLog("test_app")

    listener.onQueryProgress(SimpleNamespace(progress=progress("test_alerts_stock")))
    listener.onQueryProgress(SimpleNamespace(progress=progress(None)))

    value = lambda stream: REGISTRY.get_sample_value("aquasave_stream_input_rows_total", {"stream": stream})
    assert (value("test_alerts_stock"), value("test_app")) == (4, 4)


def level(warehouse, stock, minute, second=0, capacity=1000):
    moment = datetime(2026, 11, 30, 12, minute, second, tzinfo=timezone.utc)
    return make_event("warehouse_stock_updated", warehouse,
                      {"warehouse_id": warehouse, "stock_quantity": stock, "capacity_units": capacity},
                      event_time=moment)


def run_warehouse(spark, tmp_path, batches, threshold=90):
    source, path = tmp_path / "logistics", str(tmp_path / "warehouse_fill")
    source.mkdir(parents=True)
    for n, events in enumerate(batches):
        f = source / f"{n}.json"
        f.write_bytes(b"\n".join(e if isinstance(e, bytes) else to_bytes(e) for e in events))
        os.utime(f, (1_800_000_000 + n, 1_800_000_000 + n))
    create_warehouse_table(spark, path)

    query = (
        warehouse_fill(parse_warehouse(spark.readStream.option("maxFilesPerTrigger", 1).text(str(source))), threshold)
        .writeStream.outputMode("update")
        .foreachBatch(lambda df, batch_id: append_batch(path, df, batch_id, WAREHOUSE_APP_ID))
        .option("checkpointLocation", str(tmp_path / "checkpoint-warehouse"))
        .trigger(availableNow=True)
        .start()
    )
    query.awaitTermination()

    rows = [r.asDict() for r in spark.read.format("delta").load(path).collect()]
    quality = [p.get("observedMetrics", {}).get("qualite", {}) for p in query.recentProgress]
    counts = {key: sum(q.get(key, 0) for q in quality) for key in ("lus", "rejetes")}
    return rows, counts


def latest(rows):
    # Une ligne par lot et par minute d'entrepôt : la plus récente porte l'état complet de la minute.
    last = {}
    for r in rows:
        key = (r["warehouse_id"], r["window_start"])
        if key not in last or r["updated_at"] > last[key]["updated_at"]:
            last[key] = r
    return last


def test_fill_above_the_threshold_raises_attention_then_critical(spark, tmp_path):
    batch = [
        level(1, 850, 0, 5), level(1, 900, 0, 30),
        level(2, 901, 0, 10),
        level(3, 700, 0, 10, capacity=800), level(3, 800, 0, 20, capacity=800),
        level(1, 950, 1, 5),
    ]

    rows, counts = run_warehouse(spark, tmp_path, [batch])

    minutes = latest(rows)
    assert sorted((r["warehouse_id"], r["window_start"].minute, r["peak_fill_pct"], r["alert_id"], r["severity"])
                  for r in minutes.values()) == [
        (1, 0, 90, None, None),
        (1, 1, 95, "saturation_proche:1:2026-11-30T12:01Z", "attention"),
        (2, 0, 91, "saturation_proche:2:2026-11-30T12:00Z", "attention"),
        (3, 0, 100, "saturation_proche:3:2026-11-30T12:00Z", "critique"),
    ]
    two = minutes[(2, datetime(2026, 11, 30, 12, 0))]
    assert (two["stock_quantity"], two["capacity_units"], two["threshold"]) == (901, 1000, 90)
    assert two["message"] == "Entrepôt 2 : rempli à 91 %, seuil 90 %"
    assert (two["window_end"], two["last_event_at"]) == (datetime(2026, 11, 30, 12, 1), datetime(2026, 11, 30, 12, 0, 10))
    assert all(r["updated_at"] is not None for r in rows)
    assert counts == {"lus": 6, "rejetes": 0}


@pytest.mark.parametrize("order", [(0, 1, 2), (2, 1, 0)])
def test_peak_ignores_arrival_order_and_state_follows_event_time(spark, tmp_path, order):
    events = [level(1, 920, 0, 10), level(1, 980, 0, 30), level(1, 940, 0, 50)]

    rows, _ = run_warehouse(spark, tmp_path, [[events[i]] for i in order])

    [minute] = latest(rows).values()
    assert (minute["peak_fill_pct"], minute["stock_quantity"], minute["last_event_at"]) == (
        98, 940, datetime(2026, 11, 30, 12, 0, 50))


def test_state_ties_are_broken_the_same_way_whatever_the_order(spark, tmp_path):
    first, second = level(1, 500, 0, 10), level(1, 600, 0, 10)
    expected = max((first, second), key=lambda e: e["event_id"])["payload"]["stock_quantity"]

    one, _ = run_warehouse(spark, tmp_path / "a", [[first], [second]])
    other, _ = run_warehouse(spark, tmp_path / "b", [[second], [first]])

    assert [r["stock_quantity"] for r in latest(one).values()] == [expected]
    assert [r["stock_quantity"] for r in latest(other).values()] == [expected]


def test_resent_warehouse_event_does_not_rewrite_the_minute(spark, tmp_path):
    first = level(1, 950, 0, 10)

    rows, _ = run_warehouse(spark, tmp_path, [[first], [first]])

    assert [(r["alert_id"], r["peak_fill_pct"]) for r in rows] == [("saturation_proche:1:2026-11-30T12:00Z", 95)]


def test_late_invalid_and_incomplete_warehouse_events_raise_no_alert(spark, tmp_path):
    empty = level(4, 10, 9, 10)
    empty["payload"]["capacity_units"] = 0
    # Format actuel d'Inventory : une ligne produit, sans total ni capacité. Valide, donc pas en quarantaine, mais pas compté.
    per_line = make_event("warehouse_stock_updated", "1001-1",
                          {"product_id": 1001, "warehouse_id": 1, "available_quantity": 0, "reserved_quantity": 0})
    # Deux opérateurs à état : le watermark du lot 0 (12:08) n'écarte les retardataires qu'au lot 2.
    batches = [
        [level(1, 500, 10)],
        [level(1, 510, 10, 20)],
        [level(2, 990, 1, 30), level(3, 950, 9, 30), empty, b"pas du json", per_line],
    ]

    rows, counts = run_warehouse(spark, tmp_path, batches)

    assert sorted(r["alert_id"] for r in rows if r["alert_id"]) == ["saturation_proche:3:2026-11-30T12:09Z"]
    assert {r["warehouse_id"] for r in rows} == {1, 3}
    assert counts == {"lus": 7, "rejetes": 2}


def test_replayed_warehouse_batch_is_ignored(spark, tmp_path):
    path = str(tmp_path / "warehouse_fill")
    create_warehouse_table(spark, path)
    minute = lambda peak: spark.createDataFrame(
        [(1, datetime(2026, 11, 30, 12, 0), datetime(2026, 11, 30, 12, 1), peak, 950, 1000,
          datetime(2026, 11, 30, 12, 0, 10), 90, "saturation_proche:1:2026-11-30T12:00Z", "attention", "message")],
        "warehouse_id long, window_start timestamp, window_end timestamp, peak_fill_pct long, stock_quantity long, "
        "capacity_units long, last_event_at timestamp, threshold long, alert_id string, severity string, message string",
    )

    append_batch(path, minute(95), 0, WAREHOUSE_APP_ID)
    append_batch(path, minute(99), 0, WAREHOUSE_APP_ID)

    assert [r.peak_fill_pct for r in spark.read.format("delta").load(path).collect()] == [95]


def test_stream_gives_exactly_the_producer_fill(spark, tmp_path):
    events, stats = warehouse_events(600, rate=3, seed=6, duplicates=0.05,
                                     now=datetime(2026, 11, 30, 12, 0, tzinfo=timezone.utc))
    batches = [events[i:i + 150] for i in range(0, len(events), 150)]

    rows, counts = run_warehouse(spark, tmp_path, batches)

    minutes = latest(rows).values()
    alerts = {r["alert_id"]: r for r in minutes if r["alert_id"]}
    assert {k: a["peak_fill_pct"] for k, a in alerts.items()} == {
        f"saturation_proche:{k}": v for k, v in stats["alerts"].items()}
    assert all((a["severity"] == "critique") == (a["peak_fill_pct"] == 100) for a in alerts.values())
    assert len(alerts) >= 5 and any(a["severity"] == "critique" for a in alerts.values())
    final = {}
    for r in minutes:
        if str(r["warehouse_id"]) not in final or r["last_event_at"] > final[str(r["warehouse_id"])]["at"]:
            final[str(r["warehouse_id"])] = {"stock_quantity": r["stock_quantity"],
                                             "capacity_units": r["capacity_units"], "at": r["last_event_at"]}
    as_text = lambda moment: moment.isoformat(timespec="milliseconds") + "Z"
    assert {w: {**s, "at": as_text(s["at"])} for w, s in final.items()} == stats["fills"]
    assert counts == {"lus": len(events), "rejetes": 0}


NOON = datetime(2026, 11, 30, 12, 0, tzinfo=timezone.utc)


def cart(session, minute, items=1, total=990, kind="cart_updated", customer=None):
    return make_event(kind, session, {"session_id": session, "customer_id": customer, "items_count": items,
                                      "cart_total_cents": total}, event_time=NOON + timedelta(minutes=minute))


def click(session, minute):
    return make_event("product_clicked", session, {"session_id": session, "product_id": 1001},
                      event_time=NOON + timedelta(minutes=minute))


def run_carts(spark, tmp_path, batches, gap=CART_GAP_MINUTES):
    source, path = tmp_path / "web", str(tmp_path / "cart_sessions")
    source.mkdir(parents=True)
    # Deux lots de clics à la fin : sans panier, ils ne bougent pas le watermark, mais donnent à Spark les deux lots
    # dont il a besoin pour écarter les retards et clore les sessions.
    for n, events in enumerate(batches + [[click("fin", 0)], [click("fin", 1)]]):
        f = source / f"{n}.json"
        f.write_bytes(b"\n".join(e if isinstance(e, bytes) else to_bytes(e) for e in events))
        os.utime(f, (1_800_000_000 + n, 1_800_000_000 + n))
    create_cart_table(spark, path)

    query = (
        cart_sessions(parse_cart(spark.readStream.option("maxFilesPerTrigger", 1).text(str(source))), gap)
        .writeStream.outputMode("append")
        .foreachBatch(lambda df, batch_id: append_batch(path, df, batch_id, CART_APP_ID))
        .option("checkpointLocation", str(tmp_path / "checkpoint-carts"))
        .trigger(availableNow=True)
        .start()
    )
    query.awaitTermination()

    rows = [r.asDict() for r in spark.read.format("delta").load(path).orderBy("window_start", "session_id").collect()]
    quality = [p.get("observedMetrics", {}).get("qualite", {}) for p in query.recentProgress]
    counts = {key: sum(q.get(key, 0) for q in quality) for key in ("lus", "rejetes")}
    counts["retards"] = sum(op.get("numRowsDroppedByWatermark", 0) for p in query.recentProgress
                            for op in p.get("stateOperators", []))
    return rows, counts


def as_text(moment):
    return moment.isoformat(timespec="milliseconds") + "Z"


def test_a_pause_over_30_minutes_opens_a_new_session(spark, tmp_path):
    batches = [[cart("a", 0), cart("a", 29, 2, 1980), cart("a", 60, 3, 2970)], [cart("z", 200)]]

    rows, _ = run_carts(spark, tmp_path, batches)

    assert [(r["session_id"], as_text(r["window_start"]), as_text(r["window_end"]), r["updates"]) for r in rows] == [
        ("a", "2026-11-30T12:00:00.000Z", "2026-11-30T12:59:00.000Z", 2),
        ("a", "2026-11-30T13:00:00.000Z", "2026-11-30T13:30:00.000Z", 1),
    ]
    assert [r["alert_id"] for r in rows] == ["panier_abandonne:a:2026-11-30T12:00Z", "panier_abandonne:a:2026-11-30T13:00Z"]


def test_checkout_closes_the_session_without_alert(spark, tmp_path):
    batches = [[cart("p", 0, customer=42), cart("p", 3, 1, 990, "checkout_started", 42), cart("q", 1, 2, 1980)],
               [cart("z", 200)]]

    rows, _ = run_carts(spark, tmp_path, batches)

    assert [(r["session_id"], r["checked_out"], r["alert_id"], r["severity"], r["customer_id"]) for r in rows] == [
        ("p", True, None, None, 42),
        ("q", False, "panier_abandonne:q:2026-11-30T12:01Z", "attention", None),
    ]
    assert rows[1]["message"] == "Panier abandonné, session q : 2 articles, 1980 centimes"


def test_resent_cart_event_is_counted_once(spark, tmp_path):
    first = cart("a", 0)

    rows, _ = run_carts(spark, tmp_path, [[first, cart("a", 2, 2, 1980)], [first, cart("z", 200)]])

    assert [(r["session_id"], r["updates"]) for r in rows] == [("a", 2)]


@pytest.mark.parametrize("order", [(0, 1), (1, 0)])
def test_last_cart_follows_event_time_not_arrival(spark, tmp_path, order):
    updates = [cart("a", 1, 1, 990), cart("a", 5, 3, 2970)]

    rows, _ = run_carts(spark, tmp_path, [[updates[i]] for i in order] + [[cart("z", 200)]])

    assert [(r["items_count"], r["cart_total_cents"], as_text(r["last_event_at"])) for r in rows] == [
        (3, 2970, "2026-11-30T12:05:00.000Z")]


def test_late_invalid_and_incomplete_cart_events_are_not_counted(spark, tmp_path):
    negative = cart("n", 2)
    negative["payload"]["items_count"] = -1
    anonymous = cart("x", 3)
    del anonymous["payload"]["session_id"]
    # Gardés, ces deux-là feraient des sessions closes. Le watermark du lot 0 (12:40) n'écarte le retard de 12:08
    # qu'au lot 2.
    batches = [
        [cart("a", 0), cart("a", 5, 2, 1980), cart("b", 50), negative, anonymous],
        [cart("b", 52)],
        [cart("a", 8, 3, 2970), b"pas du json", click("c", 53)],
    ]

    rows, counts = run_carts(spark, tmp_path, batches)

    assert [(r["session_id"], r["updates"], r["cart_total_cents"], as_text(r["window_end"])) for r in rows] == [
        ("a", 2, 1980, "2026-11-30T12:35:00.000Z")]
    assert counts == {"lus": 11, "rejetes": 2, "retards": 1}


def test_replayed_cart_batch_is_ignored(spark, tmp_path):
    path = str(tmp_path / "cart_sessions")
    create_cart_table(spark, path)
    session = lambda updates: spark.createDataFrame(
        [("a", datetime(2026, 11, 30, 12, 0), datetime(2026, 11, 30, 12, 30), updates, False, 1, 990, None,
          datetime(2026, 11, 30, 12, 0), "panier_abandonne:a:2026-11-30T12:00Z", "attention", "message")],
        "session_id string, window_start timestamp, window_end timestamp, updates long, checked_out boolean, "
        "items_count long, cart_total_cents long, customer_id long, last_event_at timestamp, alert_id string, "
        "severity string, message string",
    )

    append_batch(path, session(1), 0, CART_APP_ID)
    append_batch(path, session(2), 0, CART_APP_ID)

    assert [r.updates for r in spark.read.format("delta").load(path).collect()] == [1]


def test_stream_gives_exactly_the_producer_sessions(spark, tmp_path):
    events, _, closed, stats = web_events(150, rate=2, seed=11, abandon=0.3, duplicates=0.05, late=5, now=NOON)
    closing = next(n for n, e in enumerate(events) if e["event_id"] == stats["closing_event"])
    # Le retard part deux lots après celui qui porte le watermark au plus haut des sessions, comme dans Kafka.
    batches = [events[i:min(i + 150, closing)] for i in range(0, closing, 150)] + [events[closing:-5], events[-5:]]

    rows, counts = run_carts(spark, tmp_path, batches)

    found = {(r["session_id"], as_text(r["window_start"])): (as_text(r["window_end"]), r["updates"], r["checked_out"],
                                                             r["items_count"], r["cart_total_cents"], r["customer_id"],
                                                             r["alert_id"]) for r in rows}
    expected = {(s["session_id"], s["start"]): (s["end"], s["updates"], s["checked_out"], s["items_count"],
                                                s["cart_total_cents"], s["customer_id"],
                                                s["alert_id"] if s["abandoned"] else None) for s in closed}
    assert len(rows) == len(found) == len(closed)
    assert found == expected
    assert {r["alert_id"]: r["cart_total_cents"] for r in rows if r["alert_id"]} == stats["alerts"]
    assert stats["abandoned"] >= 20 and stats["resumed"] > 0
    assert counts == {"lus": len(events) + 2, "rejetes": 0, "retards": 5}
