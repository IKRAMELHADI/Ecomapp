import { Basket } from './checkout.jsx'
import React, { useEffect, useRef, useState } from 'react'
import { listProducts } from './catalog-api.js'
import { Recommendations } from './recommendations.jsx'
import { ShoppingAssistant } from './shopping-assistant.jsx'
import { HomeHero } from './home-hero.jsx'
import { ProductImage } from './product-image.jsx'
import { WaterStory } from './water-story.jsx'
import { track } from './tracking.js'

const normalizeSearch = value => value.toLocaleLowerCase('fr').normalize('NFD').replace(/\p{Diacritic}/gu, '')
const categoryLabels = { recuperation_eau: 'Récupération d’eau', suivi_fuites: 'Suivi des fuites' }
const labelCategory = value => categoryLabels[value] ?? value.charAt(0).toUpperCase() + value.slice(1)
const euro = new Intl.NumberFormat('fr-FR', { style: 'currency', currency: 'EUR' })
export function Brand() {
  return <a className="brand" href="#accueil">Aqua<span>Save</span></a>
}

function ProductCard({ product, onSelect, eager, add }) {
  return <article className="shop-card">
    <button className="product-image-button" type="button" onClick={() => onSelect(product)} aria-label={`Voir ${product.name}`}>
      <ProductImage product={product} eager={eager} />
    </button>
    <div className="shop-card-body">
      <p className="eyebrow">{labelCategory(product.category)}</p>
      <h3><button className="product-name" type="button" onClick={() => onSelect(product)}>{product.name}</button></h3>
      <p className="card-price">{euro.format(product.price_cents / 100)}</p>
      {add && Number(product.product_id)<=2147483647 && <button className="primary add-item" onClick={()=>add(product)}>Ajouter au panier</button>}
    </div>
  </article>
}

function ProductDetails({ product, onClose, add, session, onLogin, onSelect }) {
  const [stock,setStock]=useState(null)
  useEffect(()=>{
    const controller=new AbortController()
    async function read(){
      try {
        const response=await fetch('/v1/availability/'+product.product_id,{cache:'no-store',signal:controller.signal})
        if(!response.ok) throw new Error()
        setStock(await response.json())
      } catch { if(!controller.signal.aborted) setStock({availability:'unknown'}) }
    }
    read()
    const poll=setInterval(read,4000)
    return ()=>{clearInterval(poll);controller.abort()}
  },[product.product_id])
  const dialog = useRef(null)
  const orderable = Number(product.product_id) <= 2147483647
  useEffect(() => {
    dialog.current.showModal()
    if (orderable) track('product_clicked', { product_id: Number(product.product_id) }, session?.token)
  }, [])
  return <dialog ref={dialog} className="shop-detail" onClose={onClose} aria-labelledby="product-heading">
    <div className="dialog-heading"><p className="eyebrow">{labelCategory(product.category)}</p>
      <button className="close" type="button" aria-label="Fermer" onClick={() => dialog.current.close()}>×</button></div>
    <div className="dialog-body product-detail-layout">
      <figure><ProductImage product={product} eager /><figcaption>Illustration du produit</figcaption></figure>
      <div className="product-detail-copy">
      <h2 id="product-heading">{product.name}</h2>
      <p className="detail-price">{euro.format(product.price_cents / 100)}</p>
      <p className="availability" role="status">{!stock?'Vérification de la disponibilité…':
        stock.availability==='in_stock'?'En stock':stock.availability==='low_stock'?
        'Plus que '+stock.remaining_units+' disponible'+(stock.remaining_units>1?'s':''):
        stock.availability==='out_of_stock'?'Rupture de stock':'Disponibilité momentanément inconnue'}</p>
      {product.description && <p>{product.description}</p>}
      <dl className="details">{Object.entries(product.attributes ?? {}).map(([key, value]) => <div key={key}>
        <dt>{key}</dt><dd>{typeof value === 'object' ? JSON.stringify(value) : String(value)}</dd>
      </div>)}</dl>
      {orderable && add && <button className="primary" disabled={stock?.availability==="out_of_stock"} onClick={()=>{add(product);onClose()}}>Ajouter au panier</button>}
      {session?.role==='admin' && <a className="primary" href="#orders">Ouvrir les commandes ↗</a>}
      {!session && <button className="secondary" type="button" onClick={() => { onClose(); onLogin() }}>Se connecter</button>}
      </div>
    </div>
    {orderable && <Recommendations productId={product.product_id} token={session?.token}
      onSelect={onSelect} onBrowse={() => { onClose(); window.location.hash = 'boutique' }} />}
  </dialog>
}

export function Storefront({ home, initialCategory, session, onLogin, basket }) {
  const add = !session || session.role === 'customer' ? item => basket.change(item, 1) : null
  const [catalog, setCatalog] = useState(null)
  const [error, setError] = useState('')
  const [attempt, setAttempt] = useState(0)
  const [category, setCategory] = useState(initialCategory ?? '')
  const [search, setSearch] = useState('')
  const [product, setProduct] = useState(null)
  const [assistant, setAssistant] = useState(false)
  const assistantDialog = useRef(null)
  const [assistantMounted, mountAssistant] = useState(false)
  const [assistantPrompt, setAssistantPrompt] = useState(null)
  function openAssistant(prompt) {
    setAssistantPrompt(typeof prompt === 'string' ? { text: prompt } : null)
    mountAssistant(true)
    setAssistant(true)
  }
  useEffect(() => {
    const controller = new AbortController()
    listProducts({ active: true }, controller.signal).then(items => {
      if (!controller.signal.aborted) setCatalog(items.filter(item => item.active))
    }).catch(failure => {
      if (!controller.signal.aborted) setError(failure.message)
    })
    return () => controller.abort()
  }, [attempt])
  useEffect(() => {
    if (assistant) assistantDialog.current.showModal()
  }, [assistant])
  const categories = [...new Set(catalog?.map(item => item.category))].sort((a, b) => a.localeCompare(b, 'fr'))
  const query = normalizeSearch(search.trim())
  const visible = catalog?.filter(item => (!category || item.category === category) &&
    normalizeSearch(`${item.name} ${item.description ?? ''}`).includes(query))
  return <>
    {home && <>
      <HomeHero products={catalog} error={error} onAsk={openAssistant} onSelect={setProduct} />
      <WaterStory />
    </>}
    <section className="editorial storefront-products">
      <header className="section-title shop-heading">
        <div>{home ? <h2>À découvrir dans la boutique</h2> : <h1>Équiper la maison et le jardin</h1>}</div>
        <button className="guide-link" type="button" onClick={openAssistant}>Demander conseil à Qwen <span aria-hidden="true">↗</span></button>
      </header>
      <div className={add?'basket-layout':''}><div>
      {!home && <form className="shop-filters" role="search" onSubmit={event => event.preventDefault()}>
        <label>Rechercher un produit<input type="search" value={search} onChange={event => setSearch(event.target.value)} placeholder="Nom ou description" /></label>
        <label>Catégorie<select value={category} onChange={event => setCategory(event.target.value)}>
          <option value="">Toutes les catégories</option>
          {category && !categories.includes(category) && <option>{category}</option>}
          {categories.map(value => <option key={value} value={value}>{labelCategory(value)}</option>)}
        </select></label>
      </form>}
      {home && !!categories.length && <ul className="shop-categories">{categories.map(value =>
        <li key={value}><a href={`#boutique/${encodeURIComponent(value)}`} className="secondary">{labelCategory(value)} ↗</a></li>)}</ul>}
      {visible && !home && <p className="shop-count" role="status">{visible.length} {visible.length === 1 ? 'produit' : 'produits'}</p>}
      {error ? <div className="empty panel" role="alert">{error}<br /><button className="secondary" onClick={() => {
        setError('')
        setAttempt(value => value + 1)
      }}>Réessayer</button></div> : !visible ? <p className="empty panel" role="status">Chargement du catalogue…</p> :
        visible.length ? <div className="shop-grid">{(home ? visible.slice(0, 3) : visible).map((item, index) =>
          <ProductCard add={add} key={item.product_id} product={item} eager={index < 4} onSelect={setProduct} />)}</div> :
          <p className="empty panel" role="status">Aucun produit actif ne correspond à ces critères.</p>}
      </div>{add && <Basket session={session} basket={basket} onLogin={onLogin}/>}</div>
      <Recommendations token={session?.token} onSelect={setProduct} onBrowse={() => {
        setSearch('')
        setCategory('')
        window.location.hash = 'boutique'
        document.getElementById('aquasave-main').scrollIntoView()
      }} />
    </section>
    <footer className="shop-footer"><Brand /><a href="#boutique">Catalogue</a><a href="#engagement">Notre engagement</a></footer>
    <button className="assistant-fab" type="button" onClick={openAssistant}>Assistant d’achat</button>
    {assistantMounted && <dialog ref={assistantDialog} className="assistant-widget" aria-labelledby="shopping-title" onClose={() => setAssistant(false)}>
      <button className="close" aria-label="Fermer l’assistant" onClick={() => assistantDialog.current.close()}>×</button>
      <ShoppingAssistant suggestedPrompt={assistantPrompt} categories={categories} onSelect={item => { assistantDialog.current.close(); setProduct(item) }} />
    </dialog>}
    {product && <ProductDetails add={add} key={product.product_id} product={product} onSelect={setProduct} session={session} onClose={() => setProduct(null)} onLogin={onLogin} />}
  </>
}
