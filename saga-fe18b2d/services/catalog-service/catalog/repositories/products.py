from pymongo import ReturnDocument


def find(products, filters):
    return list(products.find(filters).sort("product_id"))


def get(products, product_id):
    return products.find_one({"product_id": product_id})


def insert(products, document):
    products.insert_one(document)


def update(products, product_id, fields):
    return products.find_one_and_update({"product_id": product_id}, {"$set": fields},
                                        return_document=ReturnDocument.AFTER)


def delete_unordered(products, product_id):
    # Condition dans la suppression même : une commande lue entre-temps empêche de supprimer.
    return products.delete_one({"product_id": product_id, "ordered": {"$ne": True}}).deleted_count == 1


def mark_ordered(products, product_ids):
    return products.update_many({"product_id": {"$in": sorted(product_ids)}, "ordered": {"$ne": True}},
                                {"$set": {"ordered": True}}).modified_count
