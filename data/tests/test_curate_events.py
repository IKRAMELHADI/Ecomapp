import json
import uuid
from datetime import date, datetime, timedelta, timezone
from decimal import ROUND_HALF_UP, Decimal

import pytest

from curate_events import (CATALOG_SCHEMA, UNKNOWN, catalog_gaps, category_checks, checks, curate, products,
                           sales_daily, sales_daily_category)
from events import TOPICS, make_event
from produce_orders import order_events, payment_event
from load_catalog import SOURCE_FILE
from spark import spark_session
from stage_catalog import read_products, split
from stage_events import EVENTS_SCHEMA

NOW = datetime(2026, 12, 13, 10, 0, tzinfo=timezone.utc)
STAGED = datetime(2026, 12, 13, 10, 5)


@pytest.fixture(scope="module")
def spark():
    session = spark_session("tests-curated-events")
    session.sparkContext.setLogLevel("ERROR")
    yield session
    session.stop()


def staged(spark, events):
    # Comme la table de staging : un event_id n'y figure qu'une fois.
    unique = list({e["event_id"]: e for e in events}.values())
    rows = [(e["event_id"], e["event_type"], 1,
             datetime.fromisoformat(e["event_time"].replace("Z", "+00:00")).replace(tzinfo=None),
             e["aggregate_id"], e["correlation_id"], json.dumps(e["payload"]), TOPICS[e["event_type"]], 0, n, STAGED,
             STAGED) for n, e in enumerate(unique)]
    return spark.createDataFrame(rows, EVENTS_SCHEMA)


def order(order_id, items=((1001, 2, 4990),), at=NOW, total=None):
    lines = [{"product_id": p, "quantity": q, "unit_price_cents": c} for p, q, c in items]
    total = sum(q * c for _, q, c in items) if total is None else total
    payload = {"order_id": order_id, "customer_id": 7, "currency": "EUR", "items": lines, "total_cents": total}
    return make_event("order_created", order_id, payload, event_time=at)


def outcome(created, kind="order_confirmed", status="paid", total=None, at=None):
    p = created["payload"]
    payload = {"order_id": p["order_id"], "status": status, "currency": "EUR",
               "total_cents": p["total_cents"] if total is None else total}
    at = at or datetime.fromisoformat(created["event_time"].replace("Z", "+00:00"))
    return make_event(kind, p["order_id"], payload, correlation_id=created["correlation_id"], event_time=at)


def run(spark, events):
    return {name: df.collect() for name, df in curate(staged(spark, events)).items()}


def by(rows, key):
    return {r[key]: r for r in rows}


def motifs(rows):
    return sorted((r.event_type, r.motif) for r in rows)


def test_confirmed_order_keeps_its_lines_and_payment(spark):
    created = order(1, items=((1001, 2, 4990), (1008, 1, 990)))
    events = [created, payment_event(1, 10970, True, created["correlation_id"], NOW), outcome(created)]

    result = run(spark, events)

    row = result["orders"][0]
    assert (row.order_id, row.status, row.total_cents, row.items_count, row.source_events) == ("1", "confirmee", 10970, 2, 2)
    assert (row.payment_id, row.payment_status, row.outcome_at) == ("11", "succeeded", NOW.replace(tzinfo=None))
    assert sorted((r.line_no, r.product_id, r.line_cents) for r in result["order_items"]) == [(1, "1001", 9980), (2, "1008", 990)]
    assert [(p.payment_id, p.order_id, p.amount_cents, p.source_events) for p in result["payments"]] == [("11", "1", 10970, 1)]
    assert result["quarantine"] == []


def test_status_follows_the_outcome(spark):
    refused, cancelled, waiting = order(1), order(2), order(3)
    events = [refused, outcome(refused, "order_failed", "payment_failed"), cancelled,
              outcome(cancelled, "order_failed", "cancelled"), waiting]

    statuses = {r.order_id: r.status for r in run(spark, events)["orders"]}

    assert statuses == {"1": "paiement_refuse", "2": "echouee", "3": "en_attente"}


def refund(payment):
    return make_event("payment_refunded", payment["aggregate_id"], {**payment["payload"], "status": "refunded"},
                      correlation_id=payment["correlation_id"], event_time=NOW + timedelta(minutes=5))


def test_cancelled_order_leaves_revenue_and_its_payment_is_refunded(spark):
    kept, cancelled = order(1), order(2, items=((1008, 1, 990),))
    payment = payment_event(2, 990, True, cancelled["correlation_id"], NOW)
    events = [kept, outcome(kept), cancelled, payment, outcome(cancelled),
              outcome(cancelled, "order_cancelled", "cancelled", at=NOW + timedelta(minutes=5)), refund(payment)]

    result = run(spark, events)

    orders = by(result["orders"], "order_id")
    assert (orders["2"].status, orders["2"].payment_status, orders["2"].source_events) == ("annulee", "refunded", 3)
    assert orders["2"].cancelled_at == (NOW + timedelta(minutes=5)).replace(tzinfo=None)
    assert orders["1"].status == "confirmee" and orders["1"].cancelled_at is None
    assert [(p.status, p.amount_cents, p.source_events) for p in result["payments"]] == [("refunded", 990, 2)]
    assert result["quarantine"] == []
    daily = sales_daily(curate(staged(spark, events))["orders"]).collect()
    assert [(d.orders, d.revenue_cents, d.failed_orders) for d in daily] == [(1, 9980, 0)]


def test_cancellation_or_refund_without_a_sale_goes_to_quarantine(spark):
    pending, refused = order(1), order(2)
    declined = payment_event(2, 9980, False, refused["correlation_id"], NOW)
    lost = payment_event(9, 500, True, None, NOW)
    events = [pending, outcome(pending, "order_cancelled", "cancelled"),
              refused, declined, outcome(refused, "order_failed", "payment_failed"), refund(declined), refund(lost)]

    result = run(spark, events)

    assert [r.order_id for r in result["orders"]] == ["2"]
    assert motifs(result["quarantine"]) == [("order_cancelled", "annulation d'une commande non payée"),
                                            ("order_created", "annulation d'une commande non payée"),
                                            ("payment_failed", "remboursement d'un paiement non accepté"),
                                            ("payment_refunded", "remboursement d'un paiement non accepté"),
                                            ("payment_refunded", "remboursement sans paiement")]


def test_republished_confirmation_counts_once(spark):
    created = order(1)
    first = outcome(created)
    events = [created, first, outcome(created), outcome(created, at=NOW + timedelta(seconds=5))]

    result = run(spark, events)

    assert [(r.order_id, r.status, r.source_events) for r in result["orders"]] == [("1", "confirmee", 4)]
    daily = sales_daily(curate(staged(spark, events))["orders"]).collect()
    assert [(d.orders, d.revenue_cents) for d in daily] == [(1, 9980)]


def test_outcome_without_creation_goes_to_quarantine(spark):
    created = order(1)
    events = [outcome(created)]

    result = run(spark, events)

    assert result["orders"] == []
    assert motifs(result["quarantine"]) == [("order_confirmed", "issue sans création")]


def test_contradictory_outcomes_put_the_whole_order_in_quarantine(spark):
    created = order(1)
    events = [created, payment_event(1, 9980, True, created["correlation_id"], NOW), outcome(created),
              outcome(created, "order_failed", "payment_failed")]

    result = run(spark, events)

    assert result["orders"] == [] and result["payments"] == []
    assert motifs(result["quarantine"]) == [("order_confirmed", "issues contradictoires"),
                                            ("order_created", "issues contradictoires"),
                                            ("order_failed", "issues contradictoires"),
                                            ("payment_succeeded", "commande en quarantaine")]


def test_lines_must_add_up_to_the_total(spark):
    created = order(1, total=10080)
    events = [created, outcome(created)]

    result = run(spark, events)

    assert result["orders"] == [] and result["order_items"] == []
    assert motifs(result["quarantine"]) == [("order_confirmed", "somme des lignes différente du total"),
                                            ("order_created", "somme des lignes différente du total")]


def test_outcome_amount_must_match_the_creation(spark):
    created = order(1)
    events = [created, outcome(created, total=10080)]

    result = run(spark, events)

    assert result["orders"] == []
    assert motifs(result["quarantine"]) == [("order_confirmed", "montant de l'issue différent de la création"),
                                            ("order_created", "montant de l'issue différent de la création")]


def test_payment_must_match_a_known_order_and_its_amount(spark):
    created = order(1)
    events = [created, outcome(created), payment_event(1, 9981, True, created["correlation_id"], NOW),
              payment_event(9, 500, True, None, NOW)]

    result = run(spark, events)

    assert [r.status for r in result["orders"]] == ["confirmee"]
    assert result["orders"][0].payment_id is None
    assert result["payments"] == []
    assert motifs(result["quarantine"]) == [("payment_succeeded", "montant du paiement différent de la commande"),
                                            ("payment_succeeded", "paiement sans commande")]


def test_republished_payment_is_merged_and_last_attempt_wins(spark):
    created = order(1)
    refused = make_event("payment_failed", 11, {"payment_id": 11, "order_id": 1, "amount_cents": 9980, "currency": "EUR",
                                                "status": "failed", "reason": "card_declined"}, event_time=NOW)
    retry = make_event("payment_succeeded", 12, {"payment_id": 12, "order_id": 1, "amount_cents": 9980, "currency": "EUR",
                                                 "status": "succeeded", "reason": None},
                       event_time=NOW + timedelta(seconds=30))
    replay = dict(retry, event_id=str(uuid.uuid4()))
    events = [created, refused, retry, replay, outcome(created, at=NOW + timedelta(seconds=31))]

    result = run(spark, events)

    assert sorted((p.payment_id, p.source_events) for p in result["payments"]) == [("11", 1), ("12", 2)]
    assert (result["orders"][0].payment_id, result["orders"][0].payment_status) == ("12", "succeeded")


def test_missing_field_quarantines_only_that_event(spark):
    created = order(1)
    broken = outcome(created)
    del broken["payload"]["currency"]
    stock = make_event("stock_reserved", "1001-1", {"product_id": 1001, "quantity": 2, "available_quantity": 8},
                       event_time=NOW)
    events = [created, outcome(created), broken, stock]

    result = run(spark, events)

    assert [(r.order_id, r.status, r.source_events) for r in result["orders"]] == [("1", "confirmee", 2)]
    assert motifs(result["quarantine"]) == [("order_confirmed", "champ obligatoire absent : currency"),
                                            ("stock_reserved", "champ obligatoire absent : warehouse_id")]


def test_stock_movements_are_kept_one_per_event(spark):
    reserved = make_event("stock_reserved", "1001-1", {"product_id": 1001, "warehouse_id": 1, "reservation_id": "r1",
                                                       "order_id": 5, "quantity": 2, "available_quantity": 8},
                          event_time=NOW)
    adjusted = make_event("stock_adjusted", "1001-1", {"product_id": 1001, "warehouse_id": 1, "quantity": 30,
                                                       "available_quantity": 28}, event_time=NOW)

    rows = by(run(spark, [reserved, adjusted])["stock_movements"], "event_type")

    assert (rows["stock_reserved"].order_id, rows["stock_reserved"].quantity, rows["stock_reserved"].available_quantity) == ("5", 2, 8)
    assert (rows["stock_adjusted"].reservation_id, rows["stock_adjusted"].available_quantity) == (None, 28)


def test_warehouse_fill_rounds_up_and_stock_cannot_exceed_capacity(spark):
    states = [make_event("warehouse_stock_updated", w, {"warehouse_id": w, "stock_quantity": s, "capacity_units": 1000},
                         event_time=NOW) for w, s in ((1, 900), (2, 901), (3, 1000), (4, 1001))]

    result = run(spark, states)

    assert {r.warehouse_id: r.fill_pct for r in result["warehouse_states"]} == {"1": 90, "2": 91, "3": 100}
    assert motifs(result["quarantine"]) == [("warehouse_stock_updated", "stock au-delà de la capacité")]


def test_sales_daily_equals_the_streaming_kpi_by_day(spark):
    day_one, one = order_events(150, rate=0, seed=21, replays=0.2, duplicates=0.1, payments=True, now=NOW)
    day_two, two = order_events(100, rate=0, seed=22, replays=0.2, payments=True, now=NOW + timedelta(days=1))

    curated = curate(staged(spark, day_one + day_two))
    daily = {d.sales_date: d for d in sales_daily(curated["orders"]).collect()}

    assert sorted(daily) == [date(2026, 12, 13), date(2026, 12, 14)]
    for day, stats in ((date(2026, 12, 13), one), (date(2026, 12, 14), two)):
        assert (daily[day].orders, daily[day].revenue_cents) == (stats["confirmed"], stats["revenue_cents"])
        assert daily[day].failed_orders == stats["failed"] > 0
        # Arrondi au plus proche, demi vers le haut, comme F.round de Spark.
        assert daily[day].average_basket_cents == (2 * stats["revenue_cents"] + stats["confirmed"]) // (2 * stats["confirmed"])
        pct = Decimal(repr(100 * stats["failed"] / stats["orders"])).quantize(Decimal("0.1"), ROUND_HALF_UP)
        assert daily[day].failed_pct == float(pct)


def test_generated_incoherences_land_in_quarantine_with_their_motif(spark):
    events, stats = order_events(300, rate=0, seed=23, payments=True, incoherent=0.3, now=NOW)
    bad = stats["incoherent"]

    result = run(spark, events)

    by_motif = {}
    for r in result["quarantine"]:
        if r.event_type == "order_created":
            by_motif.setdefault(r.motif, set()).add(int(r.aggregate_id))
    assert by_motif == {"somme des lignes différente du total": set(bad["lignes_total"]),
                        "issues contradictoires": set(bad["issues_contradictoires"]),
                        "montant de l'issue différent de la création": set(bad["montant_issue"])}
    orphans = [r for r in result["quarantine"] if r.motif == "issue sans création"]
    assert len(orphans) == len(bad["issue_sans_creation"])
    unknown = [r for r in result["quarantine"] if r.motif == "paiement sans commande"]
    assert len(unknown) == len(bad["paiement_sans_commande"])
    wrong = {json.loads(r.payload)["order_id"] for r in result["quarantine"]
             if r.motif == "montant du paiement différent de la commande"}
    assert wrong == set(bad["montant_paiement"])
    flagged = {i for kind in ("lignes_total", "issues_contradictoires", "montant_issue") for i in bad[kind]}
    assert {int(r.order_id) for r in result["orders"]} == {e["payload"]["order_id"] for e in events
                                                          if e["event_type"] == "order_created"} - flagged


def test_checks_balance_read_events_with_kept_and_quarantined(spark):
    events, _ = order_events(200, rate=0, seed=24, payments=True, incoherent=0.2, replays=0.1, now=NOW)
    events += [make_event("warehouse_stock_updated", 1, {"warehouse_id": 1, "stock_quantity": 1200, "capacity_units": 1000},
                          event_time=NOW),
               make_event("product_clicked", "s1", {"session_id": "s1", "product_id": 1001}, event_time=NOW)]
    staged_df = staged(spark, events)
    curated = {name: df.cache() for name, df in curate(staged_df).items()}

    results = checks(staged_df, curated, sales_daily(curated["orders"]))

    assert [label for label, value, expected in results if value != expected] == []
    assert len(curated["quarantine"].collect()) > 0


CATALOG = ((1001, "robinetterie", 790), (1003, "douche", 2490), (1008, "jardin", 1990))


def catalog(spark, rows=CATALOG):
    # (product_id, catégorie, prix), au format de la table de staging.
    staged_products = [(p, f"SKU-{p}", f"Produit {p}", category, price, "EUR", "active", None, None)
                       for p, category, price in rows]
    return products(spark.createDataFrame(staged_products, CATALOG_SCHEMA))


def by_category(spark, events, rows=CATALOG):
    curated = curate(staged(spark, events))
    table = sales_daily_category(curated["orders"], curated["order_items"], catalog(spark, rows))
    return curated, {(r.sales_date, r.category): (r.orders, r.quantity, r.revenue_cents) for r in table.collect()}


def test_an_order_on_two_categories_counts_in_each(spark):
    first = order(1, items=((1001, 2, 790), (1003, 1, 2490)))
    second = order(2, items=((1001, 1, 790),))

    _, table = by_category(spark, [first, outcome(first), second, outcome(second)])

    assert table == {(date(2026, 12, 13), "robinetterie"): (2, 3, 2370), (date(2026, 12, 13), "douche"): (1, 1, 2490)}


def test_only_confirmed_orders_are_sold(spark):
    paid, refused, pending = order(1, items=((1001, 1, 790),)), order(2, items=((1003, 1, 2490),)), order(3)
    events = [paid, outcome(paid), refused, outcome(refused, "order_failed", "payment_failed"), pending]

    _, table = by_category(spark, events)

    assert table == {(date(2026, 12, 13), "robinetterie"): (1, 1, 790)}


def test_a_sale_is_dated_by_its_outcome_like_sales_daily(spark):
    late = order(1, items=((1008, 1, 1990),), at=NOW.replace(hour=23, minute=59))
    confirmed = outcome(late, at=NOW.replace(hour=23, minute=59) + timedelta(minutes=2))

    curated, table = by_category(spark, [late, confirmed])

    assert table == {(date(2026, 12, 14), "jardin"): (1, 1, 1990)}
    assert [d.sales_date for d in sales_daily(curated["orders"]).collect()] == [date(2026, 12, 14)]


def test_a_product_missing_from_the_catalog_is_kept_as_unknown(spark):
    created = order(1, items=((1001, 1, 790), (9999, 2, 500)))

    curated, table = by_category(spark, [created, outcome(created)])

    assert table == {(date(2026, 12, 13), "robinetterie"): (1, 1, 790), (date(2026, 12, 13), UNKNOWN): (1, 2, 1000)}
    assert catalog_gaps(curated["order_items"], catalog(spark)) == (1, 0)


def test_a_price_that_differs_from_the_catalog_is_counted_not_rejected(spark):
    created = order(1, items=((1001, 1, 4990),))

    curated, table = by_category(spark, [created, outcome(created)])

    assert table == {(date(2026, 12, 13), "robinetterie"): (1, 1, 4990)}
    assert catalog_gaps(curated["order_items"], catalog(spark)) == (0, 1)


def test_without_a_catalog_every_sale_is_unknown_and_nothing_is_lost(spark):
    created = order(1, items=((1001, 2, 790), (1003, 1, 2490)))

    curated, table = by_category(spark, [created, outcome(created)], rows=())

    assert table == {(date(2026, 12, 13), UNKNOWN): (1, 3, 4070)}
    assert sales_daily(curated["orders"]).first().revenue_cents == 4070


def test_categories_of_the_seed_catalog_add_up_to_sales_daily(spark):
    day_one, one = order_events(150, rate=0, seed=31, replays=0.2, duplicates=0.1, payments=True, now=NOW)
    day_two, two = order_events(100, rate=0, seed=32, payments=True, now=NOW + timedelta(days=1))
    seed_products = products(split(read_products(spark, str(SOURCE_FILE)))[0])

    curated = curate(staged(spark, day_one + day_two))
    daily = sales_daily(curated["orders"])
    table = sales_daily_category(curated["orders"], curated["order_items"], seed_products)

    revenue = {}
    for r in table.collect():
        revenue[r.sales_date] = revenue.get(r.sales_date, 0) + r.revenue_cents
    assert revenue == {date(2026, 12, 13): one["revenue_cents"], date(2026, 12, 14): two["revenue_cents"]}
    assert UNKNOWN not in {r.category for r in table.collect()}
    # Le producteur de test vend les produits du catalogue, à leur prix.
    assert catalog_gaps(curated["order_items"], seed_products) == (0, 0)
    assert all(value == expected for _, value, expected in category_checks(seed_products, daily, table))


def test_category_checks_catch_a_catalog_with_a_repeated_product(spark):
    created = order(1, items=((1001, 1, 790),))
    curated = curate(staged(spark, [created, outcome(created)]))
    twice = catalog(spark, CATALOG + ((1001, "douche", 790),))

    table = sales_daily_category(curated["orders"], curated["order_items"], twice)
    failed = [label for label, value, expected in category_checks(twice, sales_daily(curated["orders"]), table)
              if value != expected]

    assert failed == ["clé product_id unique dans products",
                      "jours dont le chiffre d'affaires par catégorie diffère de sales_daily"]
