import React, { useEffect, useRef, useState } from 'react'
import { archiveProduct, deleteProduct, listCategories, listProducts, saveProduct } from './catalog-api.js'
import { productInput } from './product-input.js'
import { Recommendations } from './recommendations.jsx'
import { ShoppingAssistant } from './shopping-assistant.jsx'

const euros = new Intl.NumberFormat('fr-FR', { style: 'currency', currency: 'EUR' })
const price = cents => euros.format(cents / 100)

function Status({ active }) {
  return <span className={active ? 'status active' : 'status'}>{active ? 'Actif' : 'Inactif'}</span>
}

function useCatalog(search, category, status, revision) {
  const [results, setResults] = useState({ items: [], loading: true, error: '' })
  const [categories, setCategories] = useState([])

  useEffect(() => {
    const controller = new AbortController()
    setResults(previous => ({ ...previous, loading: true, error: '' }))
    const timer = setTimeout(async () => {
      try {
        const items = await listProducts({
          search: search.trim() || null,
          category: category || null,
          active: status === '' ? null : status === 'active',
        }, controller.signal)
        if (!controller.signal.aborted) setResults({ items, loading: false, error: '' })
      } catch (error) {
        if (!controller.signal.aborted) setResults({ items: [], loading: false, error: error.message })
      }
    }, 250)
    return () => {
      clearTimeout(timer)
      controller.abort()
    }
  }, [search, category, status, revision])

  useEffect(() => {
    const controller = new AbortController()
    listCategories(controller.signal).then(items => {
      if (!controller.signal.aborted) setCategories(items)
    }).catch(() => {
      if (!controller.signal.aborted) setCategories([])
    })
    return () => controller.abort()
  }, [revision])

  return { ...results, categories }
}

// Stock disponible par produit, tous entrepôts, lu dans le service Stock.
function useStock(token, revision) {
  const [stock, setStock] = useState(null)
  useEffect(() => {
    if (!token) return
    const controller = new AbortController()
    fetch('/v1/inventory', { headers: { Authorization: `Bearer ${token}` }, signal: controller.signal })
      .then(response => response.ok ? response.json() : Promise.reject())
      .then(rows => {
        const totals = {}
        for (const row of rows) totals[row.product_id] = (totals[row.product_id] ?? 0) + row.available_quantity
        if (!controller.signal.aborted) setStock(totals)
      }).catch(() => {
        if (!controller.signal.aborted) setStock(null)
      })
    return () => controller.abort()
  }, [token, revision])
  return stock
}

export function Catalog({ session, onUnauthorized }) {
  const canWrite = ['admin', 'catalog_manager'].includes(session?.role)
  const [search, setSearch] = useState('')
  const [category, setCategory] = useState('')
  const [status, setStatus] = useState('')
  const [revision, setRevision] = useState(0)
  const [dialog, setDialog] = useState(null)
  const [notice, setNotice] = useState('')
  const [showAssistant, setShowAssistant] = useState(false)
  const { items, loading, error, categories } = useCatalog(search, category, status, revision)
  const stock = useStock(session?.token, revision)
  const filtered = Boolean(search.trim() || category || status)
  const refresh = () => setRevision(previous => previous + 1)

  function clearFilters() {
    setSearch('')
    setCategory('')
    setStatus('')
  }

  function complete(message) {
    setDialog(null)
    setNotice(message)
    refresh()
  }

  return (
    <>
      <header className="page-title">
        <div>
          <h1>Catalogue</h1>
          <p>Gérez les produits et leur disponibilité dans AquaSave.</p>
        </div>
        <div className="catalog-tools">
          <button type="button" className="secondary" aria-expanded={showAssistant}
            aria-controls={showAssistant ? 'shopping-assistant' : undefined}
            onClick={() => setShowAssistant(visible => !visible)}>Assistant d’achat</button>
          {canWrite && <button className="primary" onClick={() => setDialog({ mode: 'create' })}>
            <span aria-hidden="true">＋</span> Ajouter un produit
          </button>}
        </div>
      </header>
      {showAssistant && <ShoppingAssistant categories={categories} revision={revision}
        onSelect={product => setDialog({ mode: 'details', product })} />}
      <section className="panel" aria-label="Produits">
        <div className="list-heading">
          <h2>Produits</h2>
          <span className="count" aria-live="polite">
            {loading ? 'Chargement…' : error ? '' : `${items.length} résultat${items.length === 1 ? '' : 's'}`}
          </span>
        </div>
        <form className="filters" role="search" onSubmit={event => event.preventDefault()}>
          <label className="search-field">
            <span>Recherche</span>
            <input id="catalog-search" type="search" placeholder="Nom ou description" maxLength={200}
              value={search} onChange={event => setSearch(event.target.value)} />
          </label>
          <label>
            <span id="category-filter-label">Catégorie</span>
            <select aria-labelledby="category-filter-label" value={category} onChange={event => setCategory(event.target.value)}>
              <option value="">Toutes les catégories</option>
              {category && !categories.includes(category) && <option>{category}</option>}
              {categories.map(value => <option key={value}>{value}</option>)}
            </select>
          </label>
          <label>
            <span id="status-filter-label">Statut</span>
            <select aria-labelledby="status-filter-label" value={status} onChange={event => setStatus(event.target.value)}>
              <option value="">Tous les statuts</option>
              <option value="active">Actif</option>
              <option value="inactive">Inactif</option>
            </select>
          </label>
          {filtered && <button className="plain reset" type="button" onClick={clearFilters}>Réinitialiser</button>}
        </form>
        {notice && <p className="notice" role="status">{notice}</p>}
        {error && <div className="empty" role="alert">
          <p>{error}</p><button className="secondary" onClick={refresh}>Réessayer</button>
        </div>}
        {!error && loading && !items.length && <p className="empty">Chargement des produits…</p>}
        {!error && !loading && !items.length && <p className="empty">
          {filtered ? 'Aucun produit ne correspond aux filtres.' : 'Le catalogue est vide.'}
        </p>}
        {!error && items.length > 0 && (
          <div className="table-scroll" aria-busy={loading}>
            <table>
              <thead><tr><th>Produit</th><th>Catégorie</th><th>Prix</th><th>Stock</th><th>Statut</th>{canWrite && <th>Actions</th>}</tr></thead>
              <tbody>
                {items.map(product => (
                  <tr key={product.product_id}>
                    <td>
                      <button className="product-name" onClick={() => setDialog({ mode: 'details', product })}>
                        {product.name}
                      </button>
                      <span className="product-id">ID {product.product_id}</span>
                    </td>
                    <td><span className="category">{product.category}</span></td>
                    <td className="money">{price(product.price_cents)}</td>
                    <td>{stock?.[product.product_id] ?? '—'}</td>
                    <td><Status active={product.active} /></td>
                    {canWrite && <td>
                      <div className="actions">
                        <button className="plain" aria-label={`Modifier ${product.name}`}
                          onClick={() => setDialog({ mode: 'edit', product })}>Modifier</button>
                        {product.active && <button className="plain archive" aria-label={`Archiver ${product.name}`}
                          onClick={() => setDialog({ mode: 'archive', product })}>Archiver</button>}
                        <button className="plain archive" aria-label={`Supprimer ${product.name}`}
                          onClick={() => setDialog({ mode: 'delete', product })}>Supprimer</button>
                      </div>
                    </td>}
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        )}
      </section>
      <Recommendations
        revision={revision} token={canWrite ? session?.token : undefined}
        onSelect={product => setDialog({ mode: 'details', product })}
        onBrowse={() => {
          clearFilters()
          setStatus('active')
          document.getElementById('catalog-search')?.focus()
        }}
      />
      {dialog && (dialog.mode === 'details' || canWrite) && <ProductDialog key={dialog.mode} {...dialog} categories={categories}
        onClose={() => setDialog(null)} onComplete={complete} canWrite={canWrite}
        token={session?.token} onUnauthorized={onUnauthorized}
        onEdit={product => setDialog({ mode: 'edit', product })} />}
    </>
  )
}

function ProductDialog({
  mode, product, categories, onClose, onComplete, onEdit, canWrite, token, onUnauthorized,
}) {
  const dialog = useRef(null)
  const operation = useRef(false)
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState('')
  const title = {
    create: 'Ajouter un produit',
    edit: 'Modifier le produit',
    archive: 'Archiver le produit',
    delete: 'Supprimer le produit',
    details: product?.name,
  }[mode]

  useEffect(() => {
    const element = dialog.current
    element.showModal()
    return () => element.close()
  }, [])

  async function submit(event) {
    event.preventDefault()
    if (operation.current) return
    const form = new FormData(event.currentTarget)
    operation.current = true
    setBusy(true)
    setError('')
    try {
      if (mode === 'archive') {
        await archiveProduct(product.product_id, token)
        onComplete('Produit archivé.')
      } else if (mode === 'delete') {
        const { outcome } = await deleteProduct(product.product_id, token)
        onComplete(outcome === 'deleted' ? 'Produit supprimé.' : 'Produit déjà commandé : archivé au lieu d’être supprimé.')
      } else {
        const input = productInput(form, product?.product_id)
        await saveProduct(input, mode === 'edit', token)
        onComplete(mode === 'edit' ? 'Produit modifié.' : 'Produit ajouté.')
      }
    } catch (failure) {
      if (failure.status === 401) {
        onClose()
        onUnauthorized()
      } else {
        setError(failure.message)
      }
    } finally {
      operation.current = false
      setBusy(false)
    }
  }

  return (
    <dialog ref={dialog} aria-labelledby="dialog-title" onCancel={event => {
      event.preventDefault()
      if (!operation.current) onClose()
    }}>
      <div className="dialog-heading">
        <h2 id="dialog-title">{title}</h2>
        <button type="button" className="close" aria-label="Fermer" disabled={busy} onClick={onClose}>×</button>
      </div>
      {mode === 'details' ? (
        <div className="dialog-body">
          <dl className="details">
            <div><dt>Identifiant</dt><dd>{product.product_id}</dd></div>
            <div><dt>Catégorie</dt><dd>{product.category}</dd></div>
            <div><dt>Prix</dt><dd>{price(product.price_cents)}</dd></div>
            <div><dt>Statut</dt><dd><Status active={product.active} /></dd></div>
          </dl>
          {product.description && <p className="description">{product.description}</p>}
          {product.attributes && <>
            <h3>Attributs</h3>
            <pre>{JSON.stringify(product.attributes, null, 2)}</pre>
          </>}
          {canWrite && <div className="dialog-actions">
            <button type="button" className="primary" onClick={() => onEdit(product)}>Modifier</button>
          </div>}
        </div>
      ) : (
        <form className="dialog-body" onSubmit={submit}>
          {mode === 'archive' ? (
            <p><strong>{product.name}</strong> passera au statut inactif. Sa fiche restera consultable.</p>
          ) : mode === 'delete' ? (
            <p>{product.ordered
              ? <><strong>{product.name}</strong> figure dans des commandes : il sera archivé, pas supprimé.</>
              : <><strong>{product.name}</strong> n’a jamais été commandé : sa fiche sera supprimée.</>}</p>
          ) : (
            <div className="form-grid">
              <label>Identifiant produit
                <input name="product_id" inputMode="numeric" pattern="[1-9][0-9]{0,18}"
                  required maxLength={19} readOnly={mode === 'edit'} defaultValue={product?.product_id} />
              </label>
              <label>Prix en centimes
                <input name="price_cents" inputMode="numeric" pattern="[0-9]+" required
                  maxLength={10} defaultValue={product?.price_cents} />
              </label>
              <label className="wide">Nom
                <input name="name" required maxLength={160} defaultValue={product?.name} />
              </label>
              <label>Catégorie
                <input name="category" list="catalog-categories" required maxLength={100} defaultValue={product?.category} />
                <datalist id="catalog-categories">{categories.map(value => <option key={value} value={value} />)}</datalist>
              </label>
              <label className="checkbox"><input type="checkbox" name="active" defaultChecked={product?.active ?? true} /> Produit actif</label>
              <label className="wide">Description
                <textarea name="description" rows={3} maxLength={4000} defaultValue={product?.description ?? ''} />
              </label>
              <label className="wide">Attributs (objet JSON)
                <textarea name="attributes" rows={3} spellCheck={false} placeholder='{"debit_l_min": 4.5}'
                  defaultValue={product?.attributes ? JSON.stringify(product.attributes, null, 2) : ''} />
              </label>
            </div>
          )}
          {error && <p className="form-error" role="alert">{error}</p>}
          <div className="dialog-actions">
            <button type="button" className="secondary" disabled={busy} onClick={onClose}>Annuler</button>
            <button type="submit" className={mode === 'archive' || mode === 'delete' ? 'danger' : 'primary'} disabled={busy}>
              {busy ? 'En cours…' : mode === 'archive' ? 'Confirmer l’archivage'
                : mode === 'delete' ? 'Confirmer la suppression' : 'Enregistrer'}
            </button>
          </div>
        </form>
      )}
    </dialog>
  )
}
