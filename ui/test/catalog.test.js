import assert from 'node:assert/strict'
import { test } from 'node:test'
import { archiveProduct, listCategories, listProducts, saveProduct } from '../src/catalog-api.js'
import { productInput } from '../src/product-input.js'

function form(values = {}) {
  const data = new FormData()
  for (const [name, value] of Object.entries({
    product_id: '9223372036854775807',
    name: ' Détecteur ',
    category: ' Capteurs ',
    price_cents: '0',
    description: ' ',
    attributes: '{"radio":{"type":"Wi-Fi"}}',
    ...values,
  })) data.set(name, value)
  return data
}

test('préserve les identifiants 64 bits, les prix en centimes et les objets JSON', () => {
  assert.deepEqual(productInput(form()), {
    product_id: '9223372036854775807',
    name: 'Détecteur',
    category: 'Capteurs',
    price_cents: 0,
    active: false,
    description: null,
    attributes: { radio: { type: 'Wi-Fi' } },
  })
  assert.equal(productInput(form({ product_id: 'abc', active: 'on' }), '7').active, true)
})

test('refuse les identifiants, prix et attributs invalides', () => {
  for (const value of ['0', '01', '9223372036854775808']) {
    assert.throws(() => productInput(form({ product_id: value })), /identifiant/)
  }
  for (const value of ['', '-1', '1.2', '2147483648']) {
    assert.throws(() => productInput(form({ price_cents: value })), /centimes/)
  }
  for (const value of ['null', '[]', '{invalid}']) {
    assert.throws(() => productInput(form({ attributes: value })), /JSON/)
  }
})

test('transmet les filtres par variables et conserve active=false', async t => {
  const filters = { category: 'Capteurs', active: false, search: 'fuite' }
  t.mock.method(globalThis, 'fetch', async (url, options) => {
    assert.equal(url, '/graphql')
    const body = JSON.parse(options.body)
    assert.deepEqual(body.variables, filters)
    assert.match(body.query, /active: \$active/)
    return Response.json({ data: { products: [{ product_id: '1' }] } })
  })
  assert.deepEqual(await listProducts(filters), [{ product_id: '1' }])
})

test('déduplique les catégories disponibles', async t => {
  t.mock.method(globalThis, 'fetch', async () => Response.json({
    data: { products: [{ category: 'Vannes' }, { category: 'Capteurs' }, { category: 'Vannes' }] },
  }))
  assert.deepEqual(await listCategories(), ['Capteurs', 'Vannes'])
})

test('transmet le jeton des mutations et conserve les identifiants chaîne', async t => {
  const calls = []
  const input = productInput(form())
  t.mock.method(globalThis, 'fetch', async (_url, options) => {
    const body = JSON.parse(options.body)
    assert.equal(options.headers.Authorization, 'Bearer access-test')
    calls.push(body)
    const field = body.query.match(/(createProduct|updateProduct|archiveProduct)\(/)[1]
    return Response.json({ data: { [field]: input } })
  })
  assert.deepEqual(await saveProduct(input, false, 'access-test'), input)
  assert.deepEqual(await saveProduct(input, true, 'access-test'), input)
  assert.deepEqual(await archiveProduct(input.product_id, 'access-test'), input)
  assert.deepEqual(calls.map(call => call.variables), [
    { input }, { id: input.product_id, input }, { id: input.product_id },
  ])
})

test('présente les erreurs GraphQL, HTTP et réseau', async t => {
  const fetch = t.mock.method(globalThis, 'fetch', async () => Response.json({
    errors: [{ extensions: { code: 'CONFLICT' } }],
  }))
  await assert.rejects(saveProduct(productInput(form()), false), /déjà utilisé/)
  fetch.mock.mockImplementation(async () => new Response('', { status: 401 }))
  await assert.rejects(archiveProduct('1', 'expired-test'), { status: 401 })
  fetch.mock.mockImplementation(async () => new Response('', { status: 503 }))
  await assert.rejects(listProducts({}), /503/)
  fetch.mock.mockImplementation(async () => { throw new Error('Connection refused') })
  await assert.rejects(listProducts({}), /Impossible de joindre/)
})
