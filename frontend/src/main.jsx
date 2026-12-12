import React, { useEffect, useState } from 'react'
import { createRoot } from 'react-dom/client'
import { Catalog } from './catalog.jsx'
import { Session } from './session.jsx'
import { Observability } from './observability.jsx'
import './styles.css'

const tabs = [
  { id: 'overview', name: 'Overview', icon: '◫', description: 'Les indicateurs dépendent de l’API de synthèse de la plateforme.' },
  { id: 'orders', name: 'Orders', icon: '≡', description: 'Les commandes apparaîtront lorsque l’API Orders sera disponible.' },
  { id: 'catalog', name: 'Catalog', icon: '◇' },
  { id: 'logistics', name: 'Logistics', icon: '⇄', description: 'Les stocks et entrepôts dépendent de l’API Inventory.' },
  { id: 'observability', name: 'Platform Observability', icon: '∿' },
]

function currentTab() {
  const hash = window.location.hash.slice(1)
  return tabs.find(tab => tab.id === hash) ?? tabs[2]
}

function App() {
  const [tab, setTab] = useState(currentTab)
  const [session, setSession] = useState(null)
  const [notice, setNotice] = useState('')
  useEffect(() => {
    const updateTab = () => setTab(currentTab())
    window.addEventListener('hashchange', updateTab)
    return () => window.removeEventListener('hashchange', updateTab)
  }, [])

  return (
    <div className="shell">
      <aside className="sidebar">
        <a className="brand" href="#catalog" aria-label="AquaSave, catalogue">
          <span className="brand-mark" aria-hidden="true"><i /></span>
          AquaSave<span className="brand-dot">.</span>
        </a>
        <nav aria-label="Navigation principale">
          {tabs.map(item => (
            <a key={item.id} href={`#${item.id}`} aria-current={tab.id === item.id ? 'page' : undefined}>
              <span className="nav-icon" aria-hidden="true">{item.icon}</span>
              {item.name}
            </a>
          ))}
        </nav>
      </aside>
      <main>
        <Session session={session} notice={notice} onSession={setSession} />
        {tab.id === 'catalog' ? (
          <Catalog session={session} onUnauthorized={() => {
            setSession(null)
            setNotice('Reconnectez-vous pour modifier le catalogue.')
          }} />
        ) : tab.id === 'observability' ? <Observability /> : (
          <>
            <header className="page-title"><h1>{tab.name}</h1></header>
            <section className="panel placeholder"><p>{tab.description}</p></section>
          </>
        )}
      </main>
    </div>
  )
}

createRoot(document.getElementById('root')).render(<App />)
