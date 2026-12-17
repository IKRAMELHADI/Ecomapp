import httpx2 as httpx

query = """
query GetProduct($product_id: ID!) {
    product(product_id: $product_id) {
        product_id
        name
        category
        price_cents
        active
        attributes
        description
    }
}
"""

body = {'query': query, 'variables': {'product_id': '101'}}
response = httpx.post('http://127.0.0.1:18080/graphql', json=body, timeout=5)
print(f'Status: {response.status_code}')
print(f'Response: {response.json()}')