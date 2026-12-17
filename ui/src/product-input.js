export function productInput(form, existingId) {
  const product_id = existingId ?? form.get('product_id').trim()
  if (!/^[1-9][0-9]{0,18}$/.test(product_id) || BigInt(product_id) > 9223372036854775807n) {
    throw new Error('Saisissez un identifiant entier positif sur 64 bits.')
  }

  const name = form.get('name').trim()
  const category = form.get('category').trim()
  const rawPrice = form.get('price_cents').trim()
  const price_cents = Number(rawPrice)
  if (!name || !category) throw new Error('Le nom et la catégorie sont obligatoires.')
  if (!/^\d+$/.test(rawPrice) || price_cents > 2147483647) {
    throw new Error('Saisissez un prix entier en centimes compris entre 0 et 2 147 483 647.')
  }

  const rawAttributes = form.get('attributes').trim()
  let attributes = null
  if (rawAttributes) {
    try {
      attributes = JSON.parse(rawAttributes)
    } catch {
      throw new Error('Les attributs doivent contenir du JSON valide.')
    }
    if (attributes === null || typeof attributes !== 'object' || Array.isArray(attributes)) {
      throw new Error('Les attributs doivent être un objet JSON. Laissez le champ vide si nécessaire.')
    }
  }

  return {
    product_id,
    name,
    category,
    price_cents,
    active: form.has('active'),
    description: form.get('description').trim() || null,
    attributes,
  }
}
