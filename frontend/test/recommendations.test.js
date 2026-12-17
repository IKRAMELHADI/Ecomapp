import assert from 'node:assert/strict'
import { test } from 'node:test'
import { loadRecommendations, recommendationIds } from '../src/recommendations-api.js'

test('conserve le classement, déduplique et préserve les identifiants BIGINT', () => {
  assert.deepEqual(recommendationIds({ product_ids: ['7', '7', '9223372036854775807', '2', '3', '4', '5', '6'] }),
    ['7', '9223372036854775807', '2', '3', '4', '5'])
  assert.throws(() => recommendationIds({ product_ids: [7] }), /Identifiant/)
  assert.throws(() => recommendationIds({ product_ids: ['9223372036854775808'] }), /Identifiant/)
  assert.throws(() => recommendationIds({ wrong: [] }), /invalide/)
})

test('rend seulement les produits actifs vérifiés dans Catalog, dans l’ordre du classement', async t => {
  const fetch = t.mock.method(globalThis, 'fetch', async (url, options) => {
    if (url === '/recommendations-api/v1/recommendations') {
      return Response.json({ product_ids: ['7', '9', '2', '1', '9223372036854775807'] })
    }
    assert.equal(url, '/graphql')
    const { query, variables } = JSON.parse(options.body)
    assert.match(query, /product\(product_id: \$id0\)/)
    assert.deepEqual(variables, { id0: '7', id1: '9', id2: '2', id3: '1', id4: '9223372036854775807' })
    return Response.json({ data: {
      p0: { product_id: '7', active: true },
      p1: { product_id: '9', active: false },
      p2: null,
      p3: { product_id: '100', active: true },
      p4: { product_id: '9223372036854775807', active: true },
    } })
  })
  const results = await loadRecommendations('/recommendations-api/v1/recommendations')
  assert.deepEqual(results.map(item => item.product_id), ['7', '9223372036854775807'])
  assert.equal(fetch.mock.callCount(), 2)
})

test('une réponse vide évite un appel Catalog et les erreurs remontent au composant', async t => {
  const fetch = t.mock.method(globalThis, 'fetch', async () => Response.json({ product_ids: [] }))
  assert.deepEqual(await loadRecommendations('/v1/recommendations'), [])
  assert.equal(fetch.mock.callCount(), 1)
  fetch.mock.mockImplementation(async () => new Response('', { status: 503 }))
  await assert.rejects(loadRecommendations('/v1/recommendations'), /503/)
  await assert.rejects(loadRecommendations('//example.com/recommendations'), /origine/)
})

test('lit le contrat Dashboard et garde son ordre de classement', () => {
  assert.deepEqual(recommendationIds({
    recommendations: [{ product_id: 1022, rank: 1 }, { product_id: 1001, rank: 2 }],
  }), ['1022', '1001'])
  assert.deepEqual(recommendationIds({ recommendations: [] }), [])
})
