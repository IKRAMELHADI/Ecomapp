import React, { useEffect, useRef, useState } from 'react'
import { ProductImage } from './product-image.jsx'

const euros = new Intl.NumberFormat('fr-FR', { style: 'currency', currency: 'EUR' })
const price = cents => euros.format(cents / 100)

function budgetCents(value) {
  const cleaned = value.trim()
  if (!cleaned) return null
  if (!/^\d{1,8}([.,]\d{1,2})?$/.test(cleaned)) throw new Error('Saisissez un budget en euros, par exemple 30 ou 29,90.')
  const [whole, fraction = ''] = cleaned.replace(',', '.').split('.')
  const cents = Number(whole) * 100 + Number(fraction.padEnd(2, '0'))
  if (cents > 2147483647) throw new Error('Le budget dépasse le montant pris en charge.')
  return cents
}

function reason(item, filters) {
  const details = []
  if (item.matched_terms.length) details.push(`Termes présents dans la fiche : ${item.matched_terms.join(', ')}.`)
  if (filters.category) details.push(`Catégorie : ${item.product.category}.`)
  if (filters.min_price_cents !== null || filters.max_price_cents !== null) {
    details.push('Respecte le filtre de prix.')
  }
  return details.join(' ') || 'Produit actif renvoyé par la recherche du catalogue.'
}

function Attributes({ values }) {
  const entries = Object.entries(values ?? {}).slice(0, 6)
  if (!entries.length) return '—'
  return <dl className="assistant-attributes">
    {entries.map(([key, value]) => (
      <div key={key}>
        <dt>{key}</dt>
        <dd>{typeof value === 'string' ? value : JSON.stringify(value)}</dd>
      </div>
    ))}
  </dl>
}

function Comparison({ items, filters, onSelect }) {
  const data = [
    ['Prix', item => price(item.product.price_cents)],
    ['Catégorie', item => item.product.category],
    ['Description', item => item.product.description || '—'],
    ['Attributs', item => <Attributes values={item.product.attributes} />],
    ['Correspondance', item => reason(item, filters)],
  ]
  return (
    <div className="table-scroll assistant-comparison">
      <table>
        <caption>Comparaison des fiches du catalogue</caption>
        <thead><tr>
          <th scope="col">Critère</th>
          {items.map(({ product }) => <th scope="col" key={product.product_id}>
            <ProductImage product={product} />
            <button type="button" className="product-name" onClick={() => onSelect(product)}>{product.name}</button>
          </th>)}
        </tr></thead>
        <tbody>
          {data.map(([label, render]) => <tr key={label}>
            <th scope="row">{label}</th>
            {items.map(item => <td key={item.product.product_id}>{render(item)}</td>)}
          </tr>)}
        </tbody>
      </table>
    </div>
  )
}

export function ShoppingAssistant({ categories, revision, onSelect, suggestedPrompt }) {
  const pending = useRef(null)
  const questionInput = useRef(null)
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState('')
  const [exchanges, setExchanges] = useState([])
  const [activeQuestion, setActiveQuestion] = useState('')
  const conversation = useRef(null)

  useEffect(() => {
    return () => pending.current?.abort()
  }, [])

  useEffect(() => {
    pending.current?.abort()
    pending.current = null
    setBusy(false)
    setExchanges([])
    setActiveQuestion('')
    setError('')
  }, [revision])

  useEffect(() => {
    const pane = conversation.current
    if (pane) pane.scrollTop = pane.scrollHeight
  }, [exchanges, activeQuestion, error])

  useEffect(() => {
    if (suggestedPrompt && questionInput.current) {
      questionInput.current.value = suggestedPrompt.text
    }
  }, [suggestedPrompt])

  async function submit(event) {
    event.preventDefault()
    if (pending.current) return
    const form = new FormData(event.currentTarget)
    const question = form.get('question').trim()
    if (!question) {
      setError('Saisissez votre question.')
      return
    }
    const controller = new AbortController()
    pending.current = controller
    setBusy(true)
    setActiveQuestion(question)
    setError('')
    try {
      const response = await fetch('/assistant/shopping', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        signal: controller.signal,
        body: JSON.stringify({
          question,
          category: form.get('category') || null,
          max_price_cents: budgetCents(form.get('budget')),
          intent: form.has('compare') ? 'compare' : 'auto',
        }),
      })
      if (response.status === 429) throw new Error('Quota atteint. Réessayez dans quelques instants.')
      if (!response.ok) throw new Error('Le catalogue est momentanément indisponible.')
      const result = await response.json()
      if (!controller.signal.aborted) {
        setExchanges(items => [...items.slice(-7), { question, answer: result }])
        questionInput.current.value = ''
      }
    } catch (failure) {
      if (!controller.signal.aborted) {
        setError(failure instanceof TypeError ? 'Impossible de joindre AquaSave.' : failure.message)
      }
    } finally {
      if (pending.current === controller) pending.current = null
      if (!controller.signal.aborted) {
        setActiveQuestion('')
        setBusy(false)
      }
    }
  }

  return (
    <section id="shopping-assistant" className="panel shopping-assistant" aria-labelledby="shopping-title">
      <header className="conversation-heading">
        <h2 id="shopping-title">Assistant d’achat</h2>
        <p>Qwen · Aide au choix dans le catalogue AquaSave</p>
      </header>
      <div className="assistant-suggestions" aria-label="Suggestions de questions">
        {['Détecter une fuite sous mon évier', 'Trouver un produit à moins de 30 €', 'Comparer les solutions pour la douche'].map(question =>
          <button type="button" className="secondary" key={question} onClick={() => {
            questionInput.current.value = question
            questionInput.current.focus()
          }}>{question}</button>)}
      </div>
      <div className="conversation-log" role="log" aria-label="Conversation" ref={conversation}>
      {!exchanges.length && !activeQuestion && <p className="conversation-intro">Décrivez votre besoin, votre budget ou les produits que vous souhaitez comparer.</p>}
      {exchanges.map(({ question, answer }, index) => <div className="conversation-turn" key={index}>
        <p className="conversation-question">{question}</p>
        <div className="assistant-answer">
          <p role="status">
            <strong>{answer.mode === 'model' ? 'Question interprétée par un modèle IA' : 'Recherche classique'}</strong>
            {answer.fallback === 'model_unavailable' && ' · modèle indisponible'}
          </p>
          {!answer.items.length ? (
            <p>{answer.needs_detail ? 'Précisez le type de produit, le besoin ou le budget.'
              : 'Aucun produit actif ne correspond à ces critères.'}</p>
          ) : answer.intent === 'compare' ? (
            <>
              {answer.items.length === 1 && <p>Un seul produit correspond aux critères.</p>}
              <Comparison items={answer.items} filters={answer.filters} onSelect={onSelect} />
            </>
          ) : (
            <ul className="recommendation-list">
              {answer.items.map(item => (
                <li key={item.product.product_id}>
                  <ProductImage product={item.product} />
                  <button type="button" className="product-name" onClick={() => onSelect(item.product)}>{item.product.name}</button>
                  <span>{price(item.product.price_cents)} · {item.product.category}</span>
                  <p>{reason(item, answer.filters)}</p>
                </li>
              ))}
            </ul>
          )}
        </div>
      </div>)}
      {activeQuestion && <p className="conversation-question">{activeQuestion}</p>}
      {busy && <p role="status">Recherche dans le catalogue…</p>}
      {error && <p role="alert" className="form-error">{error}</p>}
      </div>
      <form className="assistant-form" onSubmit={submit}>
        <label className="wide">Votre question
          <textarea ref={questionInput} name="question" required maxLength={400} rows={2}
            onKeyDown={event => {
              if (event.key === 'Enter' && !event.shiftKey && !event.nativeEvent.isComposing) {
                event.preventDefault()
                event.currentTarget.form.requestSubmit()
              }
            }}
            placeholder="Quel produit pour détecter une fuite sous mon évier pour moins de 35 € ?" />
        </label>
        <details className="assistant-advanced wide">
          <summary>Affiner la recherche</summary>
          <div className="assistant-advanced-grid">
        <label>Budget maximum (€)
          <input name="budget" inputMode="decimal" maxLength={11} placeholder="Facultatif" />
        </label>
        <label>Catégorie
          <select name="category">
            <option value="">Toutes les catégories</option>
            {categories.map(category => <option key={category}>{category}</option>)}
          </select>
        </label>
        <label className="checkbox"><input type="checkbox" name="compare" /> Comparer les résultats</label>
          </div>
        </details>
        <button type="submit" className="primary" disabled={busy}>{busy ? 'Recherche…' : 'Envoyer'}</button>
      </form>
    </section>
  )
}
