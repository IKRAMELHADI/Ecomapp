import hashlib

from load_olist_raw import describe, to_load


def test_describe_counts_records_not_lines(tmp_path):
    path = tmp_path / "olist_order_reviews_dataset.csv"
    content = (
        '"review_id","order_id","review_comment_message"\r\n'
        '"r1","o1","Recebi bem antes\r\ndo prazo"\r\n'
        '"r2","o2",""\r\n'
    ).encode("utf-8")
    path.write_bytes(content)

    d = describe(path)

    assert d["enregistrements"] == 2
    assert d["colonnes"] == ["review_id", "order_id", "review_comment_message"]
    assert d["sha256"] == hashlib.sha256(content).hexdigest()
    assert d["taille_octets"] == len(content)


def test_describe_ignores_the_bom(tmp_path):
    path = tmp_path / "product_category_name_translation.csv"
    path.write_bytes("﻿product_category_name,product_category_name_english\nbeleza_saude,health_beauty\n".encode())

    d = describe(path)

    assert d["colonnes"] == ["product_category_name", "product_category_name_english"]
    assert d["enregistrements"] == 1


def test_only_unknown_files_are_loaded():
    orders = {"fichier": "olist_orders_dataset.csv", "sha256": "a" * 64}
    items = {"fichier": "olist_order_items_dataset.csv", "sha256": "b" * 64}

    assert to_load([orders, items], {"a" * 64}) == [items]
    assert to_load([orders, items], set()) == [orders, items]
    assert to_load([orders, items], {"a" * 64, "b" * 64}) == []
