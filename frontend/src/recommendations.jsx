import React, { useEffect, useState } from 'react'
import { loadRecommendations } from './recommendations-api.js'

const endpoint = import.meta.env.VITE_RECOMMENDATIONS_PATH?.trim()
const euros = new Intl.NumberFormat('fr-FR', { style: 'currency', currency: 'EUR' })

export function Recommendations({ onSelect, onBrowse, revision }) {
  const [attempt, setAttempt] = useState(0)
  const [result, setResult] = useState({ status: endpoint ? 'loading' : 'unconfigured', products: [] })

  useEffect(() => {
    if (!endpoint) return
    const controller = new AbortController()
    setResult({ status: 'loading', products: [] })
    loadRecommendations(endpoint, controller.signal).then(products => {
      if (!controller.signal.aborted) setResult({ status: products.length ? 'ready' : 'empty', products })
    }).catch(() => {
      if (!controller.signal.aborted) setResult({ status: 'error', products: [] })
    })
    return () => controller.abort()
  }, [attempt, revision])

  return (
    <section className="panel recommendations" aria-labelledby="recommendations-title">
      <h2 id="recommendations-title">Recommandations</h2>
      {result.status === 'ready' ? (
        <ul className="recommendation-list">
          {result.products.map(product => (
            <li key={product.product_id}>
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
              : 'Les recommandations sont indisponibles.'}
          </p>
          <div className="recommendation-actions">
            <button type="button" className="plain" onClick={onBrowse}>Parcourir les produits actifs</button>
            {result.status === 'error' && (
              <button type="button" className="plain" onClick={() => setAttempt(value => value + 1)}>Réessayer</button>
            )}
          </div>
        </>
      )}
    </section>
  )
}
