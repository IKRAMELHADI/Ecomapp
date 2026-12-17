const fields = 'product_id name description category price_cents active attributes ordered'

const messages = {
  BAD_USER_INPUT: 'Certaines valeurs sont invalides. Vérifiez le formulaire ou les filtres.',
  CONFLICT: 'Cet identifiant produit est déjà utilisé.',
  NOT_FOUND: 'Ce produit est introuvable.',
  STORAGE_ERROR: 'Le stockage du catalogue est indisponible.',
}

async function graphql(query, variables, signal, token) {
  const headers = { 'Content-Type': 'application/json' }
  if (token) headers.Authorization = `Bearer ${token}`
  let response
  try {
    response = await fetch('/graphql', {
      method: 'POST',
      headers,
      body: JSON.stringify({ query, variables }),
      signal,
    })
  } catch (error) {
    if (signal?.aborted) throw error
    throw new Error('Impossible de joindre le catalogue.')
  }
  if (!response.ok) {
    const details = {
      401: 'Reconnectez-vous pour effectuer cette action.',
      403: 'Votre rôle ne permet pas cette action.',
      429: 'Quota atteint. Réessayez dans quelques instants.',
    }
    const error = new Error(details[response.status] ?? `Catalogue indisponible (HTTP ${response.status}).`)
    error.status = response.status
    throw error
  }
  const result = await response.json().catch(() => null)
  if (result?.errors?.length) {
    throw new Error(messages[result.errors[0].extensions?.code] ?? 'La requête GraphQL a échoué.')
  }
  if (!result?.data) throw new Error('Le catalogue a renvoyé une réponse illisible.')
  return result.data
}

export async function listProducts(filters, signal) {
  const data = await graphql(
    `query Catalog($category: String, $active: Boolean, $search: String) {
      products(category: $category, active: $active, search: $search) { ${fields} }
    }`,
    filters,
    signal,
  )
  return data.products
}

export async function listCategories(signal) {
  const data = await graphql('query Categories { products { category } }', {}, signal)
  return [...new Set(data.products.map(product => product.category))].sort((a, b) => a.localeCompare(b, 'fr'))
}

export async function saveProduct(input, editing, token) {
  if (editing) {
    const data = await graphql(
      `mutation Edit($id: ID!, $input: ProductInput!) {
        updateProduct(product_id: $id, input: $input) { ${fields} }
      }`,
      { id: input.product_id, input }, undefined, token,
    )
    return data.updateProduct
  }
  const data = await graphql(
    `mutation Add($input: ProductInput!) { createProduct(input: $input) { ${fields} } }`,
    { input }, undefined, token,
  )
  return data.createProduct
}

export async function archiveProduct(id, token) {
  const data = await graphql(
    `mutation Archive($id: ID!) { archiveProduct(product_id: $id) { ${fields} } }`,
    { id }, undefined, token,
  )
  return data.archiveProduct
}

// Un produit déjà commandé est archivé au lieu d'être supprimé : outcome vaut alors 'archived'.
export async function deleteProduct(id, token) {
  const data = await graphql(
    `mutation Delete($id: ID!) { deleteProduct(product_id: $id) { product_id outcome } }`,
    { id }, undefined, token,
  )
  return data.deleteProduct
}

export async function productsByIds(ids, signal) {
  if (!ids.length) return []
  const definitions = ids.map((_, index) => `$id${index}: ID!`).join(', ')
  const lookups = ids.map((_, index) => `p${index}: product(product_id: $id${index}) { ${fields} }`).join('\n')
  const variables = Object.fromEntries(ids.map((id, index) => [`id${index}`, id]))
  const data = await graphql(`query RecommendedProducts(${definitions}) { ${lookups} }`, variables, signal)
  return ids.map((_, index) => data[`p${index}`])
}
