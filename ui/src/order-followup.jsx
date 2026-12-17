import React, { useEffect, useState } from 'react'
import { ProductImage } from './product-image.jsx'

const money = cents => (cents/100).toLocaleString('fr-FR',{style:'currency',currency:'EUR'})
const timestamp = value => new Date(value).toLocaleString('fr-FR')
const day = value => new Date(value+'T12:00:00').toLocaleDateString('fr-FR',{day:'numeric',month:'long'})
const states = {pending:'En attente',reserved:'Réservé',confirmed:'Confirmé',released:'Libéré',restored:'Restauré',unavailable:'Indisponible'}
const payments = {pending:'En attente',succeeded:'Accepté',refunded:'Remboursé',failed:'Refusé',not_started:'Non engagé'}
const events = {
  order_created:'Commande créée',order_confirmed:'Commande payée',order_failed:'Commande non confirmée',
  order_cancellation_requested:'Annulation demandée',order_cancelled:'Commande annulée',
  stock_reserved:'Stock réservé',stock_confirmed:'Stock confirmé',stock_released:'Réservation libérée',
  stock_adjusted:'Stock restauré',warehouse_stock_updated:'Stock du site mis à jour',
  payment_succeeded:'Paiement accepté',payment_failed:'Paiement refusé',payment_refunded:'Paiement remboursé',
  order_status_changed:'Livraison mise à jour'
}

export function OrderLines({order}) {
  const [all, expand]=useState(false)
  const quantity=order.items.reduce((n,line)=>n+line.quantity,0)
  return <div className="order-lines">
    <h2>Commande nº {order.order_id} — {quantity} article{quantity>1?'s':''}</h2>
    <small>Commandée le {timestamp(order.created_at)}</small>
    {(all?order.items:order.items.slice(0,4)).map(line=><div key={line.product_id} className="order-line">
      <ProductImage product={line}/>
      <div><strong>{line.product_name}</strong>
        <small>{money(line.unit_price_cents)} × {line.quantity} · {states[line.reservation_status]}</small></div>
      <b>{money(line.line_total_cents)}</b>
    </div>)}
    {order.items.length>4 && <button className="secondary" onClick={()=>expand(!all)}>{all?'Réduire':'Voir tous les articles'}</button>}
    <dl className="bill">
      <div><dt>Sous-total</dt><dd>{money(order.subtotal_cents)}</dd></div>
      <div><dt>Livraison</dt><dd>{money(order.shipping_cents)}</dd></div>
      <div><dt>{order.payment_status==='succeeded'?'Total payé':order.payment_status==='refunded'?'Total remboursé':'Total'}</dt>
        <dd>{money(order.total_cents)}</dd></div>
    </dl>
    <p>{order.payment_method || 'Paiement'} · {payments[order.payment_status]}</p>
  </div>
}

export function Delivery({delivery}) {
  if (!delivery) return null
  return <section className="delivery">
    <strong>{delivery.method}</strong><p>{delivery.status}</p>
    {delivery.earliest && <p>Livraison estimée entre le {day(delivery.earliest)} et le {day(delivery.latest)}</p>}
    <small>Estimation AquaSave — suivi transporteur non connecté</small>
    <small>Dernière mise à jour le {timestamp(delivery.updated_at)}</small>
  </section>
}

export function AdminSaga({token,id}) {
  const [data,set]=useState(null)
  const [warning,warn]=useState('')
  const [resuming,resume]=useState(false)
  const [problem,report]=useState('')
  async function retry(){
    resume(true)
    report('')
    try {
      const r=await fetch('/v1/orders/'+id+'/cancel',{method:'POST',
        headers:{Authorization:'Bearer '+token,'Content-Type':'application/json','Idempotency-Key':'cancel-'+data.correlation_id},body:'{}'})
      if(!r.ok) report('HTTP '+r.status+' · Reprise incomplète. Vérifiez le service concerné.')
    } catch { report('Connexion interrompue. Vérifiez la chronologie avant de reprendre.') }
    finally {resume(false)}
  }
  useEffect(()=>{
    let timer
    const controller=new AbortController()
    async function read() {
      try {
        const response=await fetch('/v1/orders/'+id+'/timeline',{signal:controller.signal,cache:'no-store',
          headers:{Authorization:'Bearer '+token}})
        if(!response.ok) throw new Error('HTTP '+response.status)
        const value=await response.json()
        if (!controller.signal.aborted) {set(value);warn('')}
      } catch(error) {
        if (!controller.signal.aborted) warn(error.message+' · Actualisation interrompue, nouvel essai automatique.')
      } finally {
        if (!controller.signal.aborted) timer=setTimeout(read,1800)
      }
    }
    read()
    return ()=>{clearTimeout(timer);controller.abort()}
  },[token,id])
  if(!data) return <p role="status">{warning||'Lecture des événements…'}</p>
  const names=new Map(data.items.map(line=>[String(line.product_id),line.product_name]))
  const interrupted=names.get(String(data.interrupted_product_id))
  return <section className="saga-admin panel">
    <div className="saga-heading"><h2>Suivi de la commande nº {id}</h2><span>Actualisation · 1,8 s</span></div>
    <p>{money(data.total_cents)} · Paiement {payments[data.payment_status].toLowerCase()} · {data.stage}</p>
    <small>Corrélation · {data.correlation_id}</small>
    {warning && <p role="alert">{warning}</p>}
    {interrupted && <p role="alert">503 · Opération à reprendre pour {interrupted}. La commande reste ouverte.</p>}
    {problem && <p role="alert">{problem}</p>}
    {['cancellation_in_progress','cancellation_requested'].includes(data.status) &&
      <button className="secondary" disabled={resuming} onClick={retry}>Reprendre l’annulation</button>}
    <div className="admin-items">{data.items.map(line=><article key={line.product_id}>
      <strong>#{line.product_id} · {line.product_name}</strong>
      <p>{line.quantity} × {money(line.unit_price_cents)} = {money(line.line_total_cents)}</p>
      <b>{states[line.reservation_status]} {line.allocation_strategy && '· '+line.allocation_strategy}</b>
      <small>Réservation · {line.reservation_id||'En attente'}</small>
      <small>Confirmation {['confirmed','restored'].includes(line.reservation_status)?'✓':'—'} · Restauration {line.reservation_status==='restored'?'✓':'—'}</small>
    </article>)}</div>
    <h3>Chronologie et historique Outbox</h3>
    <ol className="event-log">{data.events.map(event=><li key={event.event_id}>
      <time>{timestamp(event.event_time)}</time>
      <div><strong>{events[event.event_type]||event.event_type}</strong>
        {event.product_id && ' · '+(names.get(event.product_id)||event.product_id)}
        {event.event_type==='order_status_changed' && ' · '+event.status}
        <small>{event.service} · {event.event_type} · {event.event_id}</small></div>
      <span className={event.published?'sent':''}>{event.published?'Publié':'En attente'}</span>
    </li>)}</ol>
  </section>
}
