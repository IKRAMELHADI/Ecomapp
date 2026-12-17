import React, { useEffect, useId, useState } from 'react'
import { ProductImage } from './product-image.jsx'
import { loadRecommendations } from './recommendations-api.js'

const configuredEndpoint = import.meta.env.VITE_RECOMMENDATIONS_PATH?.trim()
const euros = new Intl.NumberFormat('fr-FR', { style: 'currency', currency: 'EUR' })

export function Recommendations({ onSelect, onBrowse, revision, token, productId }) {
  const headingId = useId()
  const endpoint = configuredEndpoint || '/v1/recommendations'
  const [attempt, setAttempt] = useState(0)
  const [result, setResult] = useState({ status: endpoint ? 'loading' : 'unconfigured', products: [] })

  useEffect(() => {
    if (!endpoint) {
      setResult({ status: 'unconfigured', products: [] })
      return
    }
    const controller = new AbortController()
    setResult({ status: 'loading', products: [] })
    loadRecommendations(endpoint, controller.signal, token, productId).then(products => {
      if (!controller.signal.aborted) setResult({ status: products.length ? 'ready' : 'empty', products })
    }).catch(failure => {
      // 503 : la table n'existe pas encore, le premier passage du batch n'est pas terminé.
      if (!controller.signal.aborted) setResult({ status: failure.status === 503 ? 'pending' : 'error', products: [] })
    })
    return () => controller.abort()
  }, [attempt, revision, endpoint, token, productId])

  return (
    <section className="panel recommendations" aria-labelledby={headingId}>
      <h2 id={headingId}>{productId == null ? 'Recommandations' : 'Produits associés'}</h2>
      {result.status === 'ready' ? (
        <ul className="recommendation-list">
          {result.products.map(product => (
            <li key={product.product_id}>
              <ProductImage product={product} />
              <button className="product-name" onClick={() => onSelect(product)}>{product.name}</button>
              <span>{euros.format(product.price_cents / 100)}</span>
            </li>
          ))}
        </ul>
      ) : result.status === 'loading' ? (
        <p role="status">Chargement des recommandations…</p>
      ) : (
        <>
          <p role={result.status === 'error' ? 'alert' : 'status'}>
            {result.status === 'empty' ? 'Aucune recommandation active pour le moment.'
              : result.status === 'pending' ? 'Les recommandations sont en cours de calcul.'
              : 'Les recommandations sont indisponibles.'}
          </p>
          <div className="recommendation-actions">
            <button type="button" className="plain" onClick={onBrowse}>Parcourir les produits actifs</button>
            {['error', 'pending'].includes(result.status) && (
              <button type="button" className="plain" onClick={() => setAttempt(value => value + 1)}>Réessayer</button>
            )}
          </div>
        </>
      )}
    </section>
  )
}
