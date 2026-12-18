import React, { useEffect, useRef, useState } from 'react'
import { track } from './tracking.js'
import { ProductImage } from './product-image.jsx'
import { OrderLines, Delivery } from './order-followup.jsx'
import './checkout.css'

const money = cents => (cents / 100).toLocaleString('fr-FR', {style:'currency', currency:'EUR'})
const wait = ms => new Promise(resolve => setTimeout(resolve, ms))
const count = lines => lines.reduce((n, l) => n + l.quantity, 0)
const total = lines => lines.reduce((n, l) => n + l.quantity*l.product.price_cents, 0)

async function orders(session, path, body, key, headers = {}) {
  const response = await fetch('/v1/orders'+path, {
    method: body ? 'POST' : 'GET',
    headers: {Authorization:'Bearer '+session.token, ...(body && {'Content-Type':'application/json','Idempotency-Key':key}), ...headers},
    body: body && JSON.stringify(body)
  })
  const data = await response.json().catch(() => null)
  if (!response.ok || !data?.order_id) {
    const error = new Error((response.status===503?'503 · ':'')+(data?.detail || 'Réponse indisponible. Réessayez sans modifier votre demande.'))
    error.status = response.status
    throw error
  }
  return data
}

export function useBasket(session) {
  const [lines, setLines] = useState([])
  const [message, notify] = useState('')
  const [open, toggle] = useState(false)
  const [busy, setBusy] = useState(false)
  const lock = useRef(false)
  const owner = useRef(null)
  const basketKey = useRef(null)
  useEffect(() => {
    const next = session?.profile?.customer_id
    if (owner.current != null && owner.current !== next) {
      basketKey.current=null
      setLines([])
      notify('')
      toggle(false)
    }
    owner.current = next
  }, [session])
  function change(product, delta) {
    if (lock.current || lines.some(l=>l.pending)) { toggle(true); return }
    basketKey.current=null
    const others = lines.filter(l => l.product.product_id !== product.product_id)
    const previous = lines.find(l => l.product.product_id === product.product_id)
    if (previous?.pending) { toggle(true); return }
    const quantity = (previous?.quantity || 0) + delta
    const updated = quantity > 0 ? [{product, quantity, key:crypto.randomUUID()}, ...others] : others
    setLines(updated)
    toggle(true)
    notify(product.name + (quantity ? ' · × '+quantity+(delta>0 ? ' ajouté au panier' : '') : ' retiré du panier'))
    track('cart_updated', {items_count:count(updated), cart_total_cents:total(updated)}, session?.token)
  }
  async function submit() {
    if (lock.current || !lines.length || session?.role !== 'customer') return
    lock.current = true
    setBusy(true)
    track('checkout_started',{items_count:count(lines), cart_total_cents:total(lines)},session.token)
    try {
      basketKey.current ??= crypto.randomUUID()
      const items=lines.map(({product,quantity})=>({product_id:Number(product.product_id),
        quantity,unit_price_cents:product.price_cents}))
      try {
        await orders(session,'',{items,currency:'EUR'},basketKey.current,{'X-Checkout-Mode':'deferred'})
        setLines([])
        basketKey.current=null
      } catch(error) {
        const pending = !error.status || error.status >= 500
        if (!pending) basketKey.current=null
        setLines(current=>current.map(line=>({...line,pending})))
        notify(error.message)
        return
      }
      notify('')
      toggle(false)
      window.location.hash = 'orders'
    } finally {
      lock.current = false
      setBusy(false)
    }
  }
  return {lines, change, open, toggle, busy, message, submit}
}

export function Basket({basket, session, onLogin}) {
  const {lines, change, open, toggle, busy, message, submit} = basket
  const list = useRef(null)
  useEffect(() => { if (list.current) list.current.scrollTop = 0 }, [message])
  return <>
    <button className="basket-bar primary" onClick={()=>toggle(!open)} aria-expanded={open}>
      Mon panier ({count(lines)}) · {money(total(lines))}</button>
    <aside className={'basket'+(open?' opened':'')} aria-label="Mon panier">
      <header><h2>Mon panier</h2><span>{count(lines)}</span>
        <button className="plain fold" onClick={()=>toggle(false)}>Réduire</button></header>
      <p role="status">{message || 'Retrouvez ici les articles ajoutés.'}</p>
      <div className="basket-items" ref={list}>{lines.map(({product,quantity,pending}) =>
        <div className="basket-item" key={product.product_id}>
          <ProductImage product={product} />
          <div><strong>{product.name}</strong>
            <small>{money(product.price_cents)} l’unité</small>
            <div className="units">
              <button disabled={busy||pending} aria-label={'Retirer une unité de '+product.name} onClick={()=>change(product,-1)}>−</button>
              <span>× {quantity}</span>
              <button disabled={busy||pending} aria-label={'Ajouter une unité de '+product.name} onClick={()=>change(product,1)}>+</button>
            </div>
          </div><b>{money(quantity*product.price_cents)}</b>
        </div>)}</div>
      <div className="basket-total">Total <strong>{money(total(lines))}</strong></div>
      {lines.length>1 && <small>Un seul paiement pour tout votre panier.</small>}
      <button className="primary" disabled={!lines.length||busy} onClick={session ? submit : onLogin}>
        {busy?'Réservation…':!session?'Se connecter pour commander':'Passer la commande'}</button>
    </aside>
  </>
}

const compensation = ['Annulation demandée','Remboursement en cours','Paiement remboursé',
  'Restauration du stock en cours','Stock restauré','Commande annulée']
function Timeline({order, busy, error}) {
  const {stage, status} = order
  const cancelling = ['cancellation_requested','cancellation_in_progress'].includes(status)||stage==='cancelled'||busy==='cancel'
  const refunded = stage==='stock_restoration_processing'
  const expired = stage==='expired'
  const refused = stage==='released'||stage==='payment_failed'||expired
  const paid = stage==='confirmed'
  const accepted = paid || stage==='payment_succeeded'
  const rows = cancelling ? compensation : stage==='stock_rejected' ? ['Commande créée','Stock indisponible'] :
    ['Commande créée','Stock réservé', ...(refused ? [expired?'Délai de paiement dépassé':'Paiement refusé','Stock libéré','Commande non confirmée'] :
    [accepted?'Paiement accepté':busy==='pay'?'Paiement en cours':'Paiement en attente',
      paid?'Stock confirmé':'Confirmation en attente', ...(paid?['Commande payée']:[])])]
  const done = cancelling ? stage==='cancelled'?6:refunded?3:stage==='refund_processing'?1:0 :
    stage==='created'||stage==='stock_rejected'?1:paid||stage==='released'||expired?5:accepted?3:2
  return <ol className="timeline">{rows.map((label,i)=>{
    const state = (refused && i===2)||stage==='stock_rejected'&&i===1 ? 'failed' : i<done?'done':
      i===done && error?'failed':i===done && busy?'active':'waiting'
    return <li key={i} className={state}><span aria-hidden="true">{{done:'✓',active:'◌',waiting:'·',failed:'!'}[state]}</span>
      {cancelling && i<done && i===1?'Remboursement traité':
        cancelling && i<done && i===3?'Restauration effectuée':
        cancelling && i===5 && i>=done?'Finalisation de l’annulation':label}<small>{{done:'Validé',active:'En cours',waiting:'En attente',failed:'Échec'}[state]}</small></li>
  })}</ol>
}

function DemoCard({pay, amount}) {
  const [decline, choose] = useState(false)
  const [error,setError] = useState('')
  const number = decline?'4000 0000 0000 0002':'4242 4242 4242 4242'
  function validate(e) {
    e.preventDefault()
    const inputs=e.currentTarget.querySelectorAll('input')
    const [month,year]=inputs[2].value.split('/').map(Number)
    if (inputs[0].value.trim()!=='DEMO' || inputs[1].value.replaceAll(' ','')!==number.replaceAll(' ','') ||
        !(month>=1 && month<=12 && new Date(2000+year,month,1)>new Date()) || !/^[0-9]{3}$/.test(inputs[3].value)) {
      setError('Utilisez DEMO, la carte de test indiquée, une date future et trois chiffres fictifs.')
      return
    }
    inputs.forEach(input=>{input.value=''})
    pay(decline?'demo_card_declined':'demo_card_accepted')
  }
  return <form className="demo-card" autoComplete="off" onSubmit={validate}>
    <strong>Carte bancaire fictive</strong>
    <small>Paiement simulé — aucune transaction bancaire réelle</small>
    <label>Scénario<select value={decline?'declined':'accepted'} onChange={e=>choose(e.target.value==='declined')}>
      <option value="accepted">Carte de test · acceptation</option><option value="declined">Carte de test · refus</option></select></label>
    <label>Titulaire fictif<input required autoComplete="off" defaultValue="DEMO" maxLength="4"/></label>
    <label>Numéro de test<input key={number} required inputMode="numeric" autoComplete="off" defaultValue={number} maxLength="19"/></label>
    <div><label>Expiration<input required placeholder="MM/AA" defaultValue="12/35" pattern="[0-9]{2}/[0-9]{2}" /></label>
      <label>CVV fictif<input required placeholder="3 chiffres" type="password" autoComplete="new-password" inputMode="numeric" maxLength="3"/></label></div>
    {error && <small role="alert">{error}</small>}
    <b>Montant à payer · {money(amount)}</b>
    <button className="primary">Payer maintenant</button>
  </form>
}

export function OrderDetail({session, id, refresh, statusLabel, version}) {
  const [order, update] = useState(null)
  const [card, show] = useState(false)
  const [busy, start] = useState('')
  const [label, say] = useState('')
  const [error, fail] = useState('')
  const modal = useRef(null)
  const lock = useRef(false)
  const path = '/'+id
  useEffect(()=>{
    if(lock.current) return
    let live=true
    orders(session,path).then(data=>{if(live && !lock.current)update(data)}).catch(e=>{if(live)fail(e.message)})
    return ()=>{live=false}
  },[session,id,version])
  async function act(action, token) {
    if (lock.current) return
    lock.current=true
    fail('')
    start(action)
    show(false)
    const payment=action==='pay'
    const key=action+'-'+order.correlation_id
    const send=()=>orders(session,path+'/'+action,payment?{method:'demo_card',token}:{},key,
      payment?{}:{'X-Saga-Step':'next'})
    try {
      let result
      if (payment) {
        say('Vérification des informations…')
        await wait(550)
        say('Traitement du paiement…')
        const [response]=await Promise.all([send(),wait(700)])
        say('Confirmation de la commande…')
        await wait(550)
        result=response
      } else {
        say('Annulation demandée…')
        result=await send()
        for (const stage of ['refund_processing','stock_restoration_processing']) {
          if (result.stage!==stage) continue
          update(result)
          refresh()
          say(stage==='refund_processing'?'Remboursement en cours…':'Restauration du stock en cours…')
          await wait(850)
          result=await send()
        }
      }
      update(result)
    } catch (e) {
      fail(e.message)
      try { update(await orders(session,path)) } catch { /* conserve le dernier état confirmé */ }
    } finally {
      start('')
      lock.current=false
      refresh()
    }
  }
  if (!order) return <p role="status">{error||'Chargement de la commande…'}</p>
  return <section className="receipt">
    <div><p className="eyebrow">{statusLabel}</p>
      <OrderLines order={order}/>
      <Delivery delivery={order.delivery}/>
    </div>
    <div>
      <Timeline order={order} busy={busy} error={error}/>
      <small>Référence de suivi · {order.correlation_id}</small>
    <div className="receipt-action">
      {error && <p role="alert">{error}</p>}
      {busy ? <><p role="status" className="processing"><i/>{label}</p>
        {busy==='pay' && <button className="primary" disabled>Payer maintenant</button>}</> :
        ['reserved','payment_succeeded','payment_failed'].includes(order.stage) ?
          <button className="primary" onClick={()=>act('pay','resume')}>Reprendre le paiement</button> :
        order.stage==='awaiting_payment' ?
          card?<DemoCard pay={token=>act('pay',token)} amount={order.total_cents}/>:
          <button className="primary" onClick={()=>show(true)}>Choisir mon mode de paiement</button> :
        order.status==='paid'?<button className="secondary" onClick={()=>modal.current.showModal()}>Annuler la commande</button> :
        ['cancellation_requested','cancellation_in_progress'].includes(order.status)?<button className="primary" onClick={()=>act('cancel')}>Reprendre l’annulation</button>:
        order.stage==='cancelled'?<p role="status">Commande annulée · Paiement remboursé · Stock restauré</p>:
        order.stage==='released'?<p role="status">Paiement refusé · Réservation libérée</p>:
        order.stage==='expired'?<p role="status">Délai de paiement dépassé · Réservation libérée</p>:null}
    </div>
    </div>
    <dialog ref={modal} aria-label="Confirmation d’annulation"><h2>Annuler cette commande ?</h2>
      <p>Le paiement simulé sera remboursé et le stock restauré.</p>
      <button className="secondary" onClick={()=>modal.current.close()}>Conserver ma commande</button>
      <button className="primary" onClick={()=>{modal.current.close();act('cancel')}}>Confirmer l’annulation</button>
    </dialog>
  </section>
}
