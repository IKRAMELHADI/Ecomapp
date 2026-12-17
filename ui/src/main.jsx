import React, { useEffect, useRef, useState } from 'react'
import { createRoot } from 'react-dom/client'
import { Catalog } from './catalog.jsx'
import { Session } from './session.jsx'
import { Observability } from './observability.jsx'
import { LogisticsPage, OrdersPage, OverviewPage } from './business.jsx'
import { Brand, Storefront } from './storefront.jsx'
import { ThemeSwitch, useTheme } from './theme.jsx'
import './styles.css'
import './redesign.css'
import { useBasket } from './checkout.jsx'

// Matrice des droits de l'équipe : l'énoncé, plus le rôle customer qui ne voit que ses commandes.
const STAFF = ['admin', 'catalog_manager', 'analyst', 'logistics']
const tabs = [
  { id: 'overview', name: 'Overview', icon: '◫', roles: STAFF },
  { id: 'orders', name: 'Orders', icon: '≡', roles: ['admin', 'analyst', 'logistics', 'customer'] },
  { id: 'catalog', name: 'Catalog', icon: '◇', roles: STAFF },
  { id: 'logistics', name: 'Logistics', icon: '⇄', roles: ['admin', 'analyst', 'logistics'] },
  { id: 'observability', name: 'Platform Observability', icon: '∿', roles: ['admin'] },
]

function currentTab() {
  const hash = window.location.hash.slice(1)
  if (hash === 'boutique' || hash.startsWith('boutique/')) {
    let category = ''
    try { category = decodeURIComponent(hash.slice(9)) } catch { /* malformed URL */ }
    return { id: 'shop', category }
  }
  return tabs.find(tab => tab.id === hash) ?? { id: 'home' }
}

function App() {
  const appearance = useTheme()
  const [tab, setTab] = useState(currentTab)
  const [session, setSession] = useState(null)
  const [notice, setNotice] = useState('')
  const basket = useBasket(session)
  const login = useRef(null)
  useEffect(() => {
    const updateTab = () => {
      setTab(currentTab())
      if (window.location.hash === '#engagement') {
        requestAnimationFrame(() => document.getElementById('engagement')?.scrollIntoView())
      } else {
        window.scrollTo(0, 0)
      }
    }
    window.addEventListener('hashchange', updateTab)
    return () => window.removeEventListener('hashchange', updateTab)
  }, [])

  if (tab.id === 'home' || tab.id === 'shop') return (
    <div className="storefront">
      <a className="skip" href="#aquasave-main" onClick={event => {
        event.preventDefault()
        document.getElementById('aquasave-main').focus()
      }}>Aller au contenu</a>
      <header className="shop-top">
        <Brand />
        <nav aria-label="Boutique">
          <a href="#boutique" aria-current={tab.id === 'shop' ? 'page' : undefined}>Catalogue</a>
          <a href="#engagement">Notre engagement</a>
          {session?.role === 'customer' && <a href="#orders">Mes commandes</a>}
          {STAFF.includes(session?.role) && <a href={`#${tabs.find(item => item.roles.includes(session.role)).id}`}>Espace interne</a>}
        </nav>
        <div className="navigation-tools">
          <ThemeSwitch {...appearance} />
          <Session loginRef={login} session={session} notice={notice} onSession={setSession} />
        </div>
      </header>
      <main id="aquasave-main" tabIndex={-1}>
        <Storefront basket={basket} key={tab.id + (tab.category ?? '')} home={tab.id === 'home'} initialCategory={tab.category}
          session={session} onLogin={() => login.current?.click()} />
      </main>
    </div>
  )

  const allowed = tab.roles.includes(session?.role)
  return (
    <div className="shell">
      <aside className="sidebar">
        <div className="console-brand"><Brand /><ThemeSwitch {...appearance} /></div>
        <nav aria-label="Navigation principale">
          {tabs.filter(item => item.roles.includes(session?.role)).map(item => (
            <a key={item.id} href={`#${item.id}`} aria-current={tab.id === item.id ? 'page' : undefined}>
              <span className="nav-icon" aria-hidden="true">{item.icon}</span>
              {item.id === 'orders' && session.role === 'customer' ? 'Mes commandes' : item.name}
            </a>
          ))}
          <a className="back-to-shop" href="#boutique">↗ Boutique AquaSave</a>
        </nav>
      </aside>
      <main>
        <Session session={session} notice={notice} onSession={setSession} />
        {!allowed ? <section className="panel placeholder">
          <p>{session ? 'Votre rôle ne donne pas accès à cet espace.' : 'Connectez-vous pour accéder à cet espace.'}</p>
        </section> : tab.id === 'catalog' ? (
          <Catalog session={session} onUnauthorized={() => {
            setSession(null)
            setNotice('Reconnectez-vous pour modifier le catalogue.')
          }} />
        ) : tab.id === 'observability' ? <Observability token={session.token} />
          : tab.id === 'overview' ? <OverviewPage session={session} />
          : tab.id === 'orders' ? <OrdersPage session={session} />
          : <LogisticsPage session={session} />}
      </main>
    </div>
  )
}

createRoot(document.getElementById('root')).render(<App />)
