from datetime import date, datetime

import pytest

from curate_olist import curated_orders, curated_products, curated_sales, sales_daily
from spark import spark_session

STAGED = datetime(2026, 12, 1, 16, 0, 0)
LINEAGE = "ingestion_ts timestamp, source_file string, staged_at timestamp"


@pytest.fixture(scope="module")
def spark():
    session = spark_session("tests-curated")
    session.sparkContext.setLogLevel("ERROR")
    yield session
    session.stop()


def staged(spark, schema, rows):
    return spark.createDataFrame([(*r, None, "f.csv", STAGED) for r in rows], f"{schema}, {LINEAGE}")


@pytest.fixture
def tables(spark):
    products = staged(spark, "product_id string, product_category_name string, product_weight_g int, anomalies array<string>", [
        ("p1", "beleza_saude", 225, []),
        ("p2", "pc_gamer", 900, ["product_category_name inconnu dans categories"]),
        ("p3", None, None, ["catégorie absente"]),
    ])
    categories = staged(spark, "product_category_name string, product_category_name_english string, anomalies array<string>", [
        ("beleza_saude", "health_beauty", []),
    ])
    customers = staged(spark, "customer_id string, customer_key string, customer_zip_code_prefix string, "
                              "customer_city string, customer_state string, anomalies array<string>", [
        ("c1", "k1", "14409", "franca", "SP", []),
    ])
    orders = staged(spark, "order_id string, customer_id string, order_status string, order_purchase_ts timestamp, "
                           "anomalies array<string>", [
        ("o1", "c1", "delivered", datetime(2017, 10, 3, 1, 56, 33), []),
        ("o2", "c1", "canceled", datetime(2017, 10, 3, 10, 0, 0), []),
        ("o3", "c1", "unavailable", datetime(2017, 10, 3, 11, 0, 0), []),
        ("o4", "c1", "shipped", datetime(2017, 10, 4, 9, 0, 0), []),
    ])
    items = staged(spark, "order_id string, order_item_id int, product_id string, seller_id string, price_cents long, "
                          "freight_cents long, currency string, anomalies array<string>", [
        ("o1", 1, "p1", "s1", 1000, 200, "BRL", []),
        ("o1", 2, "p2", "s1", 500, 0, "BRL", []),
        ("o2", 1, "p1", "s1", 700, 100, "BRL", []),
        ("o4", 1, "p1", "s1", 300, 50, "BRL", []),
        ("o4", 2, "p3", "s1", 400, 50, "BRL", []),
    ])
    payments = staged(spark, "order_id string, payment_sequential int, payment_cents long, anomalies array<string>", [
        ("o1", 1, 1700, []),
        ("o2", 1, 800, []),
        ("o4", 1, 900, []),
    ])
    products_cur = curated_products(products, categories)
    orders_cur = curated_orders(orders, customers, items, payments)
    sales = curated_sales(items, orders_cur, products_cur)
    return products_cur, orders_cur, sales


def test_category_falls_back_on_portuguese_then_unknown(tables):
    products, _, _ = tables

    result = {r.product_id: r for r in products.collect()}

    assert {p: r.category for p, r in result.items()} == {"p1": "health_beauty", "p2": "pc_gamer", "p3": "unknown"}
    assert result["p3"].anomalies == ["catégorie absente"]
    assert "staged_at" not in products.columns


def test_orders_get_totals_amount_check_and_sale_flag(tables):
    _, orders, _ = tables

    result = {r.order_id: r for r in orders.collect()}

    assert (result["o1"].items_count, result["o1"].items_cents, result["o1"].freight_cents, result["o1"].paid_cents) == (2, 1500, 200, 1700)
    assert result["o1"].amount_check == "montants égaux"
    assert result["o4"].amount_check == "paiement supérieur aux articles"
    assert (result["o3"].items_count, result["o3"].amount_check) == (0, "ni articles ni paiement")
    assert {o: r.is_sale for o, r in result.items()} == {"o1": True, "o2": False, "o3": False, "o4": True}
    assert (result["o1"].customer_key, result["o1"].customer_state, result["o1"].currency) == ("k1", "SP", "BRL")


def test_sales_carry_order_and_category(tables):
    _, _, sales = tables

    result = {(r.order_id, r.order_item_id): r for r in sales.collect()}

    assert len(result) == 5
    first = result[("o1", 1)]
    assert (first.category, first.order_status, first.is_sale, first.purchase_date) == (
        "health_beauty", "delivered", True, date(2017, 10, 3))
    assert result[("o2", 1)].is_sale is False


def test_daily_kpi_counts_sales_only(tables):
    _, _, sales = tables

    result = {(r.purchase_date, r.category): r for r in sales_daily(sales).collect()}

    assert set(result) == {
        (date(2017, 10, 3), "health_beauty"),
        (date(2017, 10, 3), "pc_gamer"),
        (date(2017, 10, 4), "health_beauty"),
        (date(2017, 10, 4), "unknown"),
    }
    beauty = result[(date(2017, 10, 3), "health_beauty")]
    assert (beauty.orders, beauty.items, beauty.revenue_cents, beauty.freight_cents) == (1, 1, 1000, 200)
    assert result[(date(2017, 10, 3), "pc_gamer")].orders == 1
    assert sum(r.revenue_cents for r in result.values()) == 1000 + 500 + 300 + 400
