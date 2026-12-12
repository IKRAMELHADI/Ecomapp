const fields = 'product_id name description category price_cents active attributes'

const messages = {
  BAD_USER_INPUT: 'Certaines valeurs sont invalides. Vérifiez le formulaire ou les filtres.',
  CONFLICT: 'Cet identifiant produit est déjà utilisé.',
  NOT_FOUND: 'Ce produit est introuvable.',
  STORAGE_ERROR: 'Le stockage du catalogue est indisponible.',
}

async function graphql(query, variables, signal) {
  const headers = { 'Content-Type': 'application/json' }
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
  if (!response.ok) throw new Error(`Catalogue indisponible (HTTP ${response.status}).`)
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

export async function saveProduct(input, editing) {
  if (editing) {
    const data = await graphql(
      `mutation Edit($id: ID!, $input: ProductInput!) {
        updateProduct(product_id: $id, input: $input) { ${fields} }
      }`,
      { id: input.product_id, input },
    )
    return data.updateProduct
  }
  const data = await graphql(
    `mutation Add($input: ProductInput!) { createProduct(input: $input) { ${fields} } }`,
    { input },
  )
  return data.createProduct
}

export async function archiveProduct(id) {
  const data = await graphql(
    `mutation Archive($id: ID!) { archiveProduct(product_id: $id) { ${fields} } }`,
    { id },
  )
  return data.archiveProduct
}
