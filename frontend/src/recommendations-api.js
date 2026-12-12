import { productsByIds } from './catalog-api.js'

const MAX_PRODUCTS = 6

export function recommendationIds(payload) {
  if (!Array.isArray(payload?.product_ids)) throw new Error('Réponse de recommandations invalide.')
  const ids = new Set()
  for (const id of payload.product_ids) {
    if (typeof id !== 'string' || !/^[1-9][0-9]{0,18}$/.test(id) || BigInt(id) > 9223372036854775807n) {
      throw new Error('Identifiant de recommandation invalide.')
    }
    ids.add(id)
    if (ids.size === MAX_PRODUCTS) break
  }
  return [...ids]
}

export async function loadRecommendations(path, signal) {
  const url = new URL(path, 'https://aquasave.invalid')
  if (!path.startsWith('/') || url.origin !== 'https://aquasave.invalid') {
    throw new Error('Le chemin GraphQL/REST configuré doit rester sur la même origine.')
  }

  const timeout = AbortSignal.timeout(5000)
  const requestSignal = signal ? AbortSignal.any([signal, timeout]) : timeout
  const response = await fetch(url.pathname + url.search, {
    headers: { Accept: 'application/json' },
    signal: requestSignal,
  })
  if (!response.ok) throw new Error(`Recommandations indisponibles (HTTP ${response.status}).`)
  const ids = recommendationIds(await response.json())
  const products = await productsByIds(ids, requestSignal)
  return products.filter((product, index) => product?.active === true && product.product_id === ids[index])
}
