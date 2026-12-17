import assert from 'node:assert/strict'
import { readFile } from 'node:fs/promises'
import test from 'node:test'
import { productImage } from '../src/product-images.js'

test('chaque produit du catalogue canonique possède un WebP et une alternative propres', async () => {
  const catalog = JSON.parse(await readFile(new URL('../../data/seed/aquasave_catalog.json', import.meta.url)))
  const images = new Set()
  for (const product of catalog.products) {
    const image = productImage(String(product.product_id))
    assert.ok(image?.alt, `Alternative manquante pour ${product.product_id}`)
    assert.ok(!images.has(image.src))
    images.add(image.src)
    const file = await readFile(new URL(`../public${image.src}`, import.meta.url))
    assert.equal(file.subarray(8, 12).toString(), 'WEBP')
  }
  assert.equal(productImage('999999999999999999'), null)
})
