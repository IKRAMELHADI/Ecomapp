from datetime import date, datetime

import pytest
from pyspark.sql import functions as F

from features_olist import as_of_dates, checks, copurchase, product_features
from spark import spark_session

SALES = "order_id string, product_id string, category string, price_cents long, order_purchase_ts timestamp, is_sale boolean"
JUNE, JULY = date(2018, 6, 1), date(2018, 7, 1)


@pytest.fixture(scope="module")
def spark():
    session = spark_session("tests-features")
    session.sparkContext.setLogLevel("ERROR")
    yield session
    session.stop()


@pytest.fixture(scope="module")
def sales(spark):
    return spark.createDataFrame([
        ("o1", "p1", "garden", 1000, datetime(2018, 5, 31, 23, 59, 59), True),
        ("o2", "p1", "garden", 1000, datetime(2018, 6, 1, 0, 0, 0), True),
        ("o3", "p1", "garden", 1000, datetime(2018, 5, 2, 0, 0, 0), True),
        ("o4", "p1", "garden", 1000, datetime(2018, 5, 1, 23, 59, 59), True),
        ("o5", "p1", "garden", 1000, datetime(2017, 6, 1, 0, 0, 0), True),
        ("o6", "p1", "garden", 1000, datetime(2017, 5, 31, 23, 59, 59), True),
        ("o7", "p1", "garden", 9000, datetime(2018, 5, 20, 0, 0, 0), False),
        ("o8", "p2", "toys", 500, datetime(2018, 6, 15, 0, 0, 0), True),
        ("o9", "p3", "toys", 1000, datetime(2018, 5, 10, 0, 0, 0), True),
        ("o9", "p3", "toys", 1001, datetime(2018, 5, 10, 0, 0, 0), True),
    ], SALES)


@pytest.fixture(scope="module")
def features(sales):
    return {(r.as_of, r.product_id): r for r in product_features(sales, [JUNE, JULY]).collect()}


def test_as_of_dates_are_first_days_of_the_months_after_sales():
    assert as_of_dates(datetime(2016, 9, 4, 12), datetime(2016, 12, 1, 0, 0)) == [
        date(2016, 10, 1), date(2016, 11, 1), date(2016, 12, 1), date(2017, 1, 1)]
    assert as_of_dates(datetime(2017, 12, 31, 23, 59), datetime(2017, 12, 31, 23, 59)) == [date(2018, 1, 1)]


def test_snapshot_sees_only_sales_before_its_date(features):
    p1 = features[(JUNE, "p1")]

    assert p1.orders_total == 5
    assert p1.first_sale_ts == datetime(2017, 5, 31, 23, 59, 59)
    assert features[(JULY, "p1")].orders_total == 6


def test_windows_include_their_first_day_and_exclude_the_day_before(features):
    p1 = features[(JUNE, "p1")]

    assert (p1.orders_30d, p1.orders_90d, p1.orders_365d) == (2, 3, 4)


def test_product_is_absent_before_its_first_sale(features):
    assert (JUNE, "p2") not in features
    assert features[(JULY, "p2")].orders_total == 1


def test_orders_are_counted_once_and_price_is_rounded_half_up(features):
    p3 = features[(JUNE, "p3")]

    assert (p3.orders_total, p3.avg_price_cents, p3.category, p3.currency) == (1, 1001, "toys", "BRL")
    assert features[(JUNE, "p1")].avg_price_cents == 1000


def test_copurchase_pairs_both_ways_after_the_order(spark):
    orders = spark.createDataFrame([
        ("o1", "p1", "garden", 1000, datetime(2018, 5, 10), True),
        ("o1", "p2", "garden", 500, datetime(2018, 5, 10), True),
        ("o1", "p2", "garden", 500, datetime(2018, 5, 10), True),
        ("o2", "p1", "garden", 1000, datetime(2018, 6, 10), True),
        ("o2", "p2", "garden", 500, datetime(2018, 6, 10), True),
        ("o3", "p1", "garden", 1000, datetime(2018, 5, 11), False),
        ("o3", "p3", "toys", 700, datetime(2018, 5, 11), False),
    ], SALES)

    pairs = {(r.as_of, r.product_id, r.other_product_id): r.orders for r in copurchase(orders, [JUNE, JULY]).collect()}

    assert pairs == {
        (JUNE, "p1", "p2"): 1, (JUNE, "p2", "p1"): 1,
        (JULY, "p1", "p2"): 2, (JULY, "p2", "p1"): 2,
    }


def test_checks_pass_on_consistent_tables(sales):
    dates = as_of_dates(datetime(2017, 5, 31), datetime(2018, 6, 15))
    products = product_features(sales, dates)

    results = checks(sales, products, copurchase(sales, dates))

    assert [(label, value) for label, value, expected in results if value != expected] == []


def test_checks_flag_a_product_seen_before_its_first_sale(sales):
    leaked = product_features(sales, [JUNE, JULY]).withColumn("first_sale_ts", F.col("as_of").cast("timestamp"))

    results = {label: value for label, value, expected in checks(sales, leaked, copurchase(sales, [JUNE, JULY]))}

    assert results["produits présents avant leur première vente"] == 5
