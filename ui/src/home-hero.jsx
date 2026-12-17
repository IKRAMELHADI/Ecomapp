import React, { useState } from 'react'
import { ProductImage } from './product-image.jsx'

const eur = new Intl.NumberFormat('fr-FR', { style: 'currency', currency: 'EUR' })
const uses = [
  { id: '1022', category: 'suivi_fuites', label: 'Détecter une fuite' },
  { id: '1003', category: 'douche', label: 'Équiper la douche' },
  { id: '1019', category: 'recuperation_eau', label: 'Arroser le jardin' },
]
const leakQuestion = 'Quel détecteur choisir pour une fuite sous l’évier ?'

export function HomeHero({ products, error, onAsk, onSelect }) {
  const [selectedId, setSelectedId] = useState(null)
  const featured = uses.flatMap(use => {
    const product = products?.find(item => String(item.product_id) === use.id) ??
      products?.find(item => item.category === use.category)
    return product ? [{ product, label: use.label }] : []
  })
  const current = featured.find(item => item.product.product_id === selectedId) ??
    featured[0] ?? (products?.[0] && { product: products[0], label: 'Dans le catalogue' })
  const product = current?.product

  return <section className="hybrid-hero" aria-labelledby="home-heading">
    <div className="hybrid-intro">
      <p className="eyebrow">Équipements pour la maison et le jardin</p>
      <h1 id="home-heading">L’eau,<br />bien équipée.</h1>
      <p>Détectez les fuites, adaptez votre débit ou choisissez un arrosage adapté à votre jardin.</p>
      <div className="hybrid-actions">
        <a className="primary" href="#boutique">Explorer la boutique <span aria-hidden="true">↗</span></a>
        <a href="#engagement">Notre rapport à l’eau <span aria-hidden="true">↓</span></a>
      </div>
    </div>

    <div className="hybrid-feature" aria-live="polite">
      {product ? <div className="feature-product" key={product.product_id}>
        <p className="eyebrow">{current.label}</p>
        <div className="feature-picture"><ProductImage product={product} eager /></div>
        <div className="feature-caption">
          <div><h2>{product.name}</h2><p>{eur.format(product.price_cents / 100)}</p></div>
          <button type="button" className="feature-open" aria-label={`Voir ${product.name}`} onClick={() => onSelect(product)}>↗</button>
        </div>
      </div> : <p className="empty" role="status">{error || (products ? 'Aucun produit actif pour le moment.' : 'Chargement des équipements…')}</p>}
    </div>

    {featured.length > 1 && <div className="hybrid-picker" role="group" aria-label="Choisir le produit en vedette">
      {featured.map(item => <button key={item.product.product_id} type="button"
        aria-pressed={product?.product_id === item.product.product_id} onClick={() => setSelectedId(item.product.product_id)}>
        <ProductImage product={item.product} eager /><span>{item.label}</span>
      </button>)}
    </div>}

    <aside className="hybrid-qwen" aria-labelledby="hybrid-qwen-title">
      <div><h2 id="hybrid-qwen-title">Qwen · Assistant d’achat</h2><p>Un équipement à choisir, un budget à respecter ?</p></div>
      <button type="button" className="secondary starter-question" onClick={() => onAsk(leakQuestion)}>Quel détecteur pour une fuite sous l’évier ?</button>
      <button type="button" className="primary" onClick={() => onAsk()}>Poser ma question <span aria-hidden="true">↗</span></button>
    </aside>
  </section>
}
