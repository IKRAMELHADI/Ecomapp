import React, { useEffect, useState } from 'react'

const grafana = import.meta.env.VITE_GRAFANA_URL || 'http://127.0.0.1:3000'
const count = new Intl.NumberFormat('fr-FR', { maximumFractionDigits: 0 })
const percent = new Intl.NumberFormat('fr-FR', { style: 'percent', maximumFractionDigits: 1 })
const states = { ok: 'OK', degraded: 'Dégradé', down: 'Indisponible', unknown: 'Inconnu' }

function useSummary(token, revision) {
  const [snapshot, setSnapshot] = useState(null)
  const [error, setError] = useState('')
  useEffect(() => {
    const controller = new AbortController()
    let timer
    async function refresh() {
      try {
        const response = await fetch('/v1/dashboard/services', {
          headers: { Authorization: `Bearer ${token}` }, signal: controller.signal,
        })
        if (!response.ok) throw new Error()
        const data = await response.json()
        if (!controller.signal.aborted) {
          setSnapshot(data)
          setError('')
        }
      } catch {
        if (!controller.signal.aborted) setError('Les données de supervision sont momentanément indisponibles.')
      } finally {
        if (!controller.signal.aborted) timer = setTimeout(refresh, 5000)
      }
    }
    refresh()
    return () => {
      controller.abort()
      clearTimeout(timer)
    }
  }, [token, revision])
  return { snapshot, error }
}

function valueOrDash(value, format) {
  return Number.isFinite(value) ? format(value) : '—'
}

function ServiceCard({ service }) {
  return (
    <article className="panel service-card">
      <header>
        <h2>{service.name}</h2>
        <span className={`status service-${service.status}`}>{states[service.status] ?? states.unknown}</span>
      </header>
      {service.alert_firing && <p className="service-alert" role="status">Alerte de disponibilité active</p>}
      <dl>
        <div><dt>Requêtes · 5 min</dt><dd>{valueOrDash(service.requests_5m, value => count.format(value))}</dd></div>
        <div><dt>Erreurs HTTP 5xx</dt><dd>{valueOrDash(service.error_ratio_5m, value => percent.format(value))}</dd></div>
        <div><dt>Latence p95</dt><dd>{valueOrDash(service.p95_seconds_5m, value => `${count.format(value * 1000)} ms`)}</dd></div>
      </dl>
    </article>
  )
}

export function Observability({ token }) {
  const [revision, setRevision] = useState(0)
  const { snapshot, error } = useSummary(token, revision)
  return (
    <>
      <header className="page-title">
        <div><h1>Platform Observability</h1><p>Disponibilité et performances mesurées par Prometheus.</p></div>
        <a className="secondary dashboard-link" href={`${grafana.replace(/\/$/, '')}/d/aquasave-platform`}>Ouvrir Grafana ↗</a>
      </header>
      {error && <div className="panel empty" role="alert">
        <p>{error} {snapshot && 'Les dernières valeurs reçues sont affichées.'}</p>
        <button className="secondary" onClick={() => setRevision(value => value + 1)}>Réessayer</button>
      </div>}
      {!snapshot && !error && <div className="panel empty" role="status">Chargement des métriques…</div>}
      {snapshot && <>
        <p className="observation-time">
          Dernière lecture à <time dateTime={snapshot.observed_at}>
            {new Date(snapshot.observed_at).toLocaleTimeString('fr-FR')}
          </time>
        </p>
        <section className="services-grid" aria-label="État des services">
          {snapshot.services.map(service => <ServiceCard key={service.id} service={service} />)}
        </section>
      </>}
    </>
  )
}
