import pymongo

client = pymongo.MongoClient('mongodb://aquasave:aquasave@127.0.0.1:27018', serverSelectionTimeoutMS=5000)
try:
    client.admin.command('ping')
    print('MongoDB connection successful on 27018')
    db = client['catalog']
    products = db['products']
    products.create_index('product_id', unique=True)
    products.update_one(
        {'product_id': 101},
        {'$setOnInsert': {
            'product_id': 101,
            'name': 'Produit Test',
            'category': 'Test',
            'description': 'Produit pour tests',
            'price_cents': 750,
            'active': True,
            'attributes': {'test': True}
        }},
        upsert=True
    )
    print('Product seeded')
except Exception as e:
    print(f'MongoDB connection failed: {e}')