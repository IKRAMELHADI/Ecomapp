import React, { useEffect, useRef, useState } from 'react'
import { listProducts } from './catalog-api.js'
import { track } from './tracking.js'

const errorText = error => error.message
// Rechargement de la vue d'ensemble et de la logistique, comme l'onglet Observabilité.
const REFRESH_MS = 5000
import { AdminSaga, OrderLines, Delivery } from './order-followup.jsx'
import { OrderDetail } from './checkout.jsx'
const ORDER_STATUS = {
  cancellation_in_progress:'Annulation en cours', out_for_delivery:'En livraison',
  awaiting_payment:'Paiement en attente', cancellation_requested:'Annulation en cours',
  pending: 'En attente', paid: 'Payée', preparing: 'En préparation', shipped: 'Expédiée',
  delivered: 'Livrée', payment_failed: 'Paiement en échec', cancelled: 'Annulée',
}
// Suite d'une commande payée, avancée par admin : statut suivant et libellé du bouton.
const NEXT_STATUS = {
  paid: ['preparing', 'Préparer'], preparing: ['shipped', 'Expédier'], shipped: ['out_for_delivery','Mettre en livraison'], out_for_delivery: ['delivered','Livrer'],
}
const formatMoney = (cents, currency) => new Intl.NumberFormat('fr-FR', {
  style: 'currency', currency,
}).format(cents / 100)

async function api(path, token, signal, options = {}) {
  const { headers, ...other } = options
  const response = await fetch(path, {
    ...other, signal, headers: { Authorization: `Bearer ${token}`, ...headers },
  })
  const data = await response.json().catch(() => null)
  if (!response.ok) {
    throw new Error(typeof data?.detail === 'string' ? data.detail : `Service indisponible (HTTP ${response.status}).`)
  }
  return data
}

function useData(load, dependencies, keepPrevious=false) {
  const [state, setState] = useState({ value: null, error: '', loading: false })
  useEffect(() => {
    const controller = new AbortController()
    setState(previous => ({ ...previous, error: '', loading: true }))
    load(controller.signal).then(value => {
      if (!controller.signal.aborted) setState({ value, error: '', loading: false })
    }).catch(error => {
      if (!controller.signal.aborted) setState(previous=>({value:keepPrevious?previous.value:null,error:errorText(error),loading:false}))
    })
    return () => controller.abort()
  }, dependencies)
  return state
}

function Result({ state, children }) {
  if (state.error) return <p role="alert" className="empty">{state.error}</p>
  if (state.loading && state.value === null) return <p role="status" className="empty">Chargement…</p>
  return state.value !== null ? children(state.value) : null
}

function Page({ title, children }) {
  return <>
    <header className="page-title"><h1>{title}</h1></header>
    {children}
  </>
}

function useTicker() {
  const [tick, setTick] = useState(0)
  useEffect(() => {
    const timer = setInterval(() => setTick(value => value + 1), REFRESH_MS)
    return () => clearInterval(timer)
  }, [])
  return tick
}

function HourlyOrders({ hours }) {
  const maxOrders = Math.max(1, ...hours.map(hour => hour.orders))
  return <figure className="hourly-orders" aria-hidden="true">
    <figcaption>Commandes par heure (UTC)</figcaption>
    <div>{hours.map(hour => <span key={hour.hour}
      style={{ height: `${100 * hour.orders / maxOrders}%` }}
      title={`${hour.hour} · ${hour.orders} commande(s)`} />)}</div>
  </figure>
}

function OverviewData({ token }) {
  const [revision, refresh] = useState(0)
  const tick = useTicker()
  const [date, setDate] = useState('')
  const summaryPath = '/v1/dashboard/summary' + (date ? `?date=${encodeURIComponent(date)}` : '')
  const state = useData(signal => api(summaryPath, token, signal), [token, summaryPath, revision, tick])
  const alerts = useData(signal => api('/v1/dashboard/alerts', token, signal), [token, revision, tick])
  const products = useData(signal => listProducts({}, signal), [])
  const productName = id => products.value?.find(item => item.product_id === String(id))?.name ?? `Produit ${id}`
  return <section className="panel">
    <div className="list-heading"><h2>Indicateurs</h2>
      <label>Date (UTC) <input type="date" value={date} onChange={event => setDate(event.target.value)} /></label>
      <button className="secondary" onClick={() => refresh(value => value + 1)}>Actualiser</button>
    </div>
    <Result state={state}>{summary => <>
      <dl className="integration-kpis">
        <div><dt>Commandes confirmées</dt><dd>{summary.orders}</dd></div>
        <div><dt>Chiffre d’affaires</dt><dd>{formatMoney(summary.revenue_cents, summary.currency)}</dd></div>
        <div><dt>Panier moyen</dt><dd>{summary.average_basket_cents === null ? '—' :
          formatMoney(summary.average_basket_cents, summary.currency)}</dd></div>
        <div><dt>Taux de rupture</dt><dd>{summary.stockout_rate_pct === null ? 'Indisponible' : `${summary.stockout_rate_pct} %`}</dd></div>
        <div><dt>Paniers abandonnés</dt><dd>{summary.abandoned_carts ?? '—'}
          {summary.cart_abandonment_rate_pct != null && ` (${summary.cart_abandonment_rate_pct} %)`}</dd></div>
      </dl>
      <p className="integration-note">{summary.date} (UTC) · Source commandes : {summary.sources.orders.status}</p>
      {summary.orders_by_hour.length > 0 && <>
        <HourlyOrders hours={summary.orders_by_hour} />
        <div className="table-scroll"><table>
        <thead><tr><th>Heure</th><th>Commandes</th><th>Chiffre d’affaires</th></tr></thead>
        <tbody>{summary.orders_by_hour.map(hour => <tr key={hour.hour}>
          <td>{new Date(hour.hour).toLocaleTimeString('fr-FR', { timeZone: 'UTC', hour: '2-digit', minute: '2-digit' })}</td>
          <td>{hour.orders}</td><td>{formatMoney(hour.revenue_cents, summary.currency)}</td>
        </tr>)}</tbody>
      </table></div></>}
      <h3>Produits bientôt en rupture</h3>
      {summary.low_stock?.length ? <div className="table-scroll"><table>
        <thead><tr><th>Produit</th><th>Entrepôt</th><th>Disponible</th></tr></thead>
        <tbody>{summary.low_stock.map(row => <tr key={`${row.product_id}-${row.warehouse_id}`}>
          <td>{productName(row.product_id)}</td><td>{row.warehouse_id}</td><td>{row.available_quantity}</td>
        </tr>)}</tbody>
      </table></div> : <p className="empty">Aucun produit sous le seuil.</p>}
    </>}</Result>
    <div className="integration-note">
      <h3>Alertes</h3>
      <Result state={alerts}>{result => <>
        {result.alerts.length
          ? <ul>{result.alerts.map(alert => <li key={alert.alert_id}>{alert.message}</li>)}</ul>
          : <p>Aucune alerte enregistrée.</p>}
        {Object.values(result.sources ?? {}).some(source => source?.status === 'indisponible') &&
          <p>Les alertes de certaines sources sont indisponibles.</p>}
      </>}</Result>
    </div>
  </section>
}

export function OverviewPage({ session }) {
  return <Page title="Overview">
    <OverviewData token={session?.token} />
  </Page>
}

function useStock(token, revision = 0, canReadStock = true) {
  const [productId, selectProduct] = useState('')
  const products = useData(signal => listProducts({ active: true }, signal), [])
  const warehouses = useData(signal => canReadStock ? api('/v1/warehouses', token, signal) : Promise.resolve([]), [token, canReadStock])
  const stock = useData(signal => canReadStock && productId
    ? api(`/v1/inventory?product_id=${encodeURIComponent(productId)}`, token, signal)
    : Promise.resolve([]), [token, productId, revision, canReadStock])
  return { productId, selectProduct, products, warehouses, stock }
}

function ProductSelect({ data, onChange, value, orderable = false }) {
  return <Result state={data}>{products => (
    <label>Produit<select aria-label="Produit" required name="product_id" value={value} onChange={event => onChange(event.target.value)}>
      <option value="">Choisir un produit</option>
      {products.filter(product => Number(product.product_id) <= 2147483647 && (!orderable || product.price_cents > 0)).map(product => (
        <option value={product.product_id} key={product.product_id}>{product.name}</option>
      ))}
    </select></label>
  )}</Result>
}

function LogisticsData({ token }) {
  const { productId, selectProduct, products, warehouses, stock } = useStock(token)
  const tick = useTicker()
  const fill = useData(signal => api('/v1/dashboard/warehouses', token, signal), [token, tick])
  return <>
    <section className="panel">
      <div className="list-heading"><h2>Entrepôts</h2></div>
      <Result state={fill}>{result => result.warehouses.length ? <>
        <div className="table-scroll"><table>
          <thead><tr><th>Entrepôt</th><th>Stock</th><th>Capacité</th><th>Remplissage</th><th>Statut</th></tr></thead>
          <tbody>{result.warehouses.map(item => <tr key={item.warehouse_id}>
            <td>{warehouses.value?.find(warehouse => warehouse.id === item.warehouse_id)?.name ?? item.warehouse_id}</td>
            <td>{item.stock_quantity}</td><td>{item.capacity_units}</td>
            <td>{item.fill_rate_pct === null ? '—' : `${item.fill_rate_pct} %`}</td>
            <td><span className={item.status === 'normal' ? 'status active' : 'status'}>
              {item.status === 'normal' ? 'Normal' : 'Saturation proche'}</span></td>
          </tr>)}</tbody>
        </table></div>
        <p className="integration-note">Seuil de saturation : {result.threshold_pct} % · Source : {result.source?.status}</p>
      </> : <p className="empty">Aucun entrepôt.</p>}</Result>
    </section>
    <section className="panel integration-panel">
      <div className="list-heading"><h2>Stock par produit</h2></div>
      <div className="integration-note"><ProductSelect data={products} onChange={selectProduct} value={productId} /></div>
      {productId && <Result state={stock}>{items => items.length ? <div className="table-scroll"><table>
        <thead><tr><th>Entrepôt</th><th>Quantité</th><th>Réservé</th><th>Disponible</th></tr></thead>
        <tbody>{items.map(item => <tr key={item.warehouse_id}>
          <td>{warehouses.value?.find(warehouse => warehouse.id === item.warehouse_id)?.name ?? item.warehouse_id}</td>
          <td>{item.quantity}</td><td>{item.reserved_quantity}</td><td>{item.available_quantity}</td>
        </tr>)}</tbody>
      </table></div> : <p className="empty">Ce produit n’a pas de ligne de stock.</p>}</Result>}
    </section>
  </>
}

export function LogisticsPage({ session }) {
  return <Page title="Logistics">
    <LogisticsData token={session?.token} />
  </Page>
}

function OrdersData({ token, customerId, canCreate, canAdvance, session }) {
  const [detail, selectDetail] = useState(null)
  const [cursors, setCursors] = useState([])
  const cursor = cursors.at(-1)
  const [revision, refresh] = useState(0)
  const { productId, selectProduct, products, warehouses, stock } = useStock(token, 0, Boolean(canCreate && customerId == null))
  const [result, setResult] = useState(null)
  const [error, setError] = useState('')
  const [busy, setBusy] = useState(false)
  const pending = useRef(false)
  const checkout = useRef(null)
  const orders = useData(signal => api(
    `/v1/orders?limit=25${cursor === undefined ? '' : `&cursor=${encodeURIComponent(cursor)}`}`, token, signal,
  ), [token, cursor, revision], true)
  useEffect(()=>{
    if (!canAdvance && !session) return
    const handle=setInterval(()=>refresh(x=>x+1),canAdvance?1900:6000)
    return ()=>clearInterval(handle)
  },[canAdvance,session])
  const product = products.value?.find(item => item.product_id === productId)
  // Le formulaire de commande d'un client tient lieu de panier : sans envoi, la session finit en panier abandonné.
  const cart = (eventType, quantity) => customerId != null && product && quantity > 0 && track(eventType, {
    items_count: quantity, cart_total_cents: quantity * product.price_cents,
  }, token)

  async function advance(order) {
    const [status] = NEXT_STATUS[order.status]
    setError('')
    try {
      const updated = await api(`/v1/orders/${order.order_id}/status`, token, undefined, {
        method: 'POST', body: JSON.stringify({ status }), headers: { 'Content-Type': 'application/json' },
      })
      setResult(updated)
    } catch (failure) {
      setError(errorText(failure))
    }
    refresh(value => value + 1)
  }

  async function submit(event) {
    event.preventDefault()
    if (pending.current || !product) return
    const form = new FormData(event.currentTarget)
    const body = JSON.stringify({
      customer_id: customerId ?? Number(form.get('customer_id')), product_id: Number(productId),
      warehouse_id: customerId == null ? Number(form.get('warehouse_id')) : null, quantity: Number(form.get('quantity')),
      unit_price_cents: product.price_cents, currency: 'EUR',
    })
    if (checkout.current?.body !== body) checkout.current = { body, key: crypto.randomUUID() }
    cart('checkout_started', Number(form.get('quantity')))
    pending.current = true
    setBusy(true)
    setError('')
    try {
      const order = await api('/v1/orders', token, undefined, {
        method: 'POST', body,
        headers: { 'Content-Type': 'application/json', 'Idempotency-Key': checkout.current.key },
      })
      setResult(order)
      setCursors([])
      refresh(value => value + 1)
    } catch (failure) {
      setError(errorText(failure))
      refresh(value => value + 1)
    } finally {
      pending.current = false
      setBusy(false)
    }
  }

  return <>
    {canAdvance && detail!=null && <button className="secondary" onClick={()=>{selectDetail(null);setCursors([])}}>Suivre la dernière commande</button>}
    {canAdvance && orders.value?.items.length>0 && <AdminSaga token={token}
      key={detail ?? orders.value.items.at(0).order_id} id={detail ?? orders.value.items.at(0).order_id}/>}
    {session && orders.error && <p role="alert">{orders.error} · Nouvel essai automatique</p>}
    {session && <Result state={{...orders,error:null}}>{page=>page.items.length ? page.items.map((row,index)=>
      (detail===row.order_id || (detail==null && index===0)) ?
        <OrderDetail key={row.order_id} session={session} id={row.order_id} statusLabel={ORDER_STATUS[row.status]}
          version={row.delivery?.updated_at} refresh={()=>refresh(n=>n+1)}/> :
        <section key={row.order_id} className="receipt"><OrderLines order={row}/>
          <div><strong>{ORDER_STATUS[row.status]}</strong><Delivery delivery={row.delivery}/>
          <button className="primary" onClick={()=>selectDetail(row.order_id)}>Ouvrir la commande nº {row.order_id}</button></div>
        </section>) : <p>Aucune commande.</p>}</Result>}
    {canCreate && <details className="panel"><summary>Créer une commande interne</summary>

      <div className="list-heading"><h2>Nouvelle commande</h2></div>
      <form className="filters" onSubmit={submit}>
        {customerId == null && <label>Identifiant client<input type="number" name="customer_id" min="1" max="2147483647" required /></label>}
        <ProductSelect data={products} onChange={selectProduct} value={productId} orderable />
        {customerId == null && <label>Entrepôt<select aria-label="Entrepôt" required name="warehouse_id">
          <option value="">Choisir un entrepôt</option>
          {stock.value?.map(row => <option value={row.warehouse_id} key={row.warehouse_id}>
            {warehouses.value?.find(item => item.id === row.warehouse_id)?.name ?? row.warehouse_id} · {row.available_quantity} disponibles
          </option>)}
        </select></label>}
        <label>Quantité<input type="number" name="quantity" min="1" max="2147483647" required
          onChange={event => cart('cart_updated', Number(event.target.value))} /></label>
        <button className="primary" type="submit" disabled={busy || !product}>{busy ? 'En cours…' : 'Envoyer la commande'}</button>
        <button className="secondary" type="reset" disabled={busy} onClick={() => {
          checkout.current = null
          selectProduct('')
          setResult(null)
          setError('')
        }}>Nouvelle demande</button>
      </form>
      {error && <p className="integration-note" role="alert">{error}</p>}
      {result && <p className="integration-note" role="status">Commande {result.order_id} · {ORDER_STATUS[result.status] ?? result.status}</p>}
    </details>}
    {!session && <section className="panel integration-panel">
      <div className="list-heading"><h2>Commandes</h2></div>
      <Result state={orders}>{page => page.items.length ? <>
        <div className="table-scroll"><table>
          <thead><tr><th>Commande</th>{customerId == null && <th>Client</th>}<th>Statut</th><th>Date</th><th>Total</th>{canAdvance && <th>Suivi</th>}</tr></thead>
          <tbody>{page.items.map(order => <tr key={order.order_id}>
            <td>{canAdvance?<button className="secondary" onClick={()=>{selectDetail(order.order_id);window.scrollTo(0,0)}}>Voir nº {order.order_id}</button>:order.order_id}</td>{customerId == null && <td>{order.customer_id}</td>}
            <td>{ORDER_STATUS[order.status] ?? order.status}</td>
            <td>{new Date(order.created_at).toLocaleString('fr-FR')}</td>
            <td>{formatMoney(order.total_cents, order.currency)}</td>
            {canAdvance && <td>{NEXT_STATUS[order.status] && <button className="plain" onClick={() => advance(order)}>
              {NEXT_STATUS[order.status][1]}</button>}</td>}
          </tr>)}</tbody>
        </table></div>
        <div className="integration-note">
          {cursors.length > 0 && <button className="secondary" onClick={() => setCursors(stack => stack.slice(0, -1))}>Précédent</button>}
          {page.has_more && page.next_cursor != null && <button className="secondary"
            onClick={() => setCursors(stack => [...stack, page.next_cursor])}>Suivant</button>}
        </div>
      </> : <p className="empty">Aucune commande.</p>}</Result>
    </section>}
    {session && <div>
      {cursors.length>0 && <button className="secondary" onClick={()=>{selectDetail(null);setCursors(c=>c.slice(0,-1))}}>Précédent</button>}
      {orders.value?.has_more && <button className="secondary" onClick={()=>{selectDetail(null);setCursors(c=>[...c,orders.value.next_cursor])}}>Suivant</button>}
    </div>}
  </>
}

export function OrdersPage({ session }) {
  if (session?.role === 'customer') return <>
    <header className="page-title"><h1>Mes commandes</h1><a href="#boutique">Retour au catalogue</a></header>
    <OrdersData key={session.profile.customer_id} token={session.token} customerId={session.profile.customer_id} session={session} />
  </>
  // analyst et logistics lisent les commandes ; seul admin en crée depuis l'espace interne.
  return <Page title="Orders">
    <OrdersData token={session.token} canCreate={session.role === 'admin'} canAdvance={session.role === 'admin'} />
  </Page>
}
