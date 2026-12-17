import React, { useEffect, useRef, useState } from 'react'

// Renouvellement une minute avant l'expiration du jeton d'accès de 15 minutes.
const REFRESH_MARGIN_MS = 60000
const post = (path, body) => fetch(path, {
  method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify(body),
})

function sessionFrom(data, profile) {
  return {
    token: data.access_token, refreshToken: data.refresh_token, role: profile.role, profile,
    expiresAt: Date.now() + data.expires_in * 1000,
  }
}

export function Session({ session, onSession, notice, loginRef }) {
  const dialog = useRef(null)
  const pending = useRef(false)
  const [busy, setBusy] = useState(false)
  const [view, setView] = useState('login')
  const [error, setError] = useState('')

  useEffect(() => {
    if (!session) return
    const timeout = setTimeout(async () => {
      try {
        const response = await post('/v1/auth/refresh', { refresh_token: session.refreshToken })
        if (!response.ok) throw new Error()
        onSession(sessionFrom(await response.json(), session.profile))
      } catch {
        onSession(null)
      }
    }, Math.max(0, session.expiresAt - Date.now() - REFRESH_MARGIN_MS))
    return () => clearTimeout(timeout)
  }, [session, onSession])

  function signOut() {
    dialog.current.close()
    post('/v1/auth/logout', { refresh_token: session.refreshToken }).catch(() => {})
    onSession(null)
  }

  async function signIn(event) {
    event.preventDefault()
    if (pending.current) return
    const fields = new FormData(event.currentTarget)
    pending.current = true
    setBusy(true)
    setError('')
    try {
      const credentials = { username: fields.get('username'), password: fields.get('password') }
      if (view === 'register') {
        if (credentials.password !== fields.get('confirmation')) throw new Error('Les mots de passe diffèrent.')
        const registration = await post('/v1/customers', { ...credentials, email: fields.get('email') })
        if (registration.status === 409) throw new Error('Un compte utilise déjà ces coordonnées.')
        if (registration.status === 422) throw new Error('Vérifiez votre identifiant, votre email et votre mot de passe.')
        if (registration.status === 429) throw new Error('Quota atteint. Réessayez dans quelques instants.')
        if (!registration.ok) throw new Error('La création de compte est momentanément indisponible.')
        setView('login')
      }
      const response = await post('/v1/auth/login', credentials)
      if (response.status === 401) throw new Error('Identifiants incorrects.')
      if (response.status === 429) throw new Error('Quota atteint. Réessayez dans quelques instants.')
      if (!response.ok) throw new Error('La connexion est momentanément indisponible.')
      const data = await response.json()
      const profileResponse = await fetch('/v1/auth/me', { headers: { Authorization: `Bearer ${data.access_token}` } })
      if (!profileResponse.ok) throw new Error('Impossible de charger le compte.')
      const profile = await profileResponse.json()
      dialog.current.close()
      onSession(sessionFrom(data, profile))
    } catch (failure) {
      setError(failure instanceof TypeError ? 'Impossible de joindre la Gateway.' : failure.message)
    } finally {
      pending.current = false
      setBusy(false)
    }
  }

  return (
    <div className="session-bar">
      {notice && <span role="status">{notice}</span>}
      {session ? (
        <button className="secondary" onClick={() => { setView('account'); dialog.current.showModal() }}>Mon compte</button>
      ) : (
        <button ref={loginRef} className="secondary" onClick={() => { setError(''); setView('login'); dialog.current.showModal() }}>
          Se connecter
        </button>
      )}
      <dialog ref={dialog} aria-labelledby="login-title" onCancel={event => {
        if (pending.current) event.preventDefault()
      }}>
        <div className="dialog-heading"><h2 id="login-title">
          {view === 'account' ? 'Mon compte' : view === 'register' ? 'Créer un compte' : 'Connexion AquaSave'}
        </h2><button className="close" type="button" aria-label="Fermer" disabled={busy}
          onClick={() => dialog.current.close()}>×</button></div>
        {view === 'account' ? <div className="dialog-body account-view">
          <p>Identifiant : {session?.profile?.username}</p>
          {session?.role === 'customer' && <a className="secondary dashboard-link" href="#orders" onClick={() => dialog.current.close()}>Mes commandes</a>}
          <button className="secondary" onClick={signOut}>Se déconnecter</button>
        </div> :
        <form className="dialog-body login-form" onSubmit={signIn} onReset={() => setError('')}>
          <label>Identifiant<input name="username" autoComplete="username" required maxLength={view === 'register' ? 64 : 100}
            pattern={view === 'register' ? '[a-z0-9][a-z0-9_.\\-]{2,63}' : undefined} /></label>
          {view === 'register' && <label>Email<input name="email" type="email" autoComplete="email" required maxLength={254} /></label>}
          <label>Mot de passe<input key={view} name="password" type="password"
            autoComplete={view === 'register' ? 'new-password' : 'current-password'}
            minLength={view === 'register' ? 12 : undefined} required maxLength={256} /></label>
          {view === 'register' && <label>Confirmation<input name="confirmation" type="password" autoComplete="new-password" required maxLength={256} /></label>}
          {error && <p className="form-error" role="alert">{error}</p>}
          <div className="dialog-actions">
            <button type="button" className="secondary" disabled={busy} onClick={() => dialog.current.close()}>Annuler</button>
            <button className="secondary" type="button" disabled={busy} onClick={() => { setError(''); setView(view === 'register' ? 'login' : 'register') }}>{view === 'register' ? 'Retour à la connexion' : 'Créer un compte'}</button>
            <button type="submit" className="primary" disabled={busy}>{busy ? 'En cours…' : view === 'register' ? 'Créer mon compte' : 'Connexion'}</button>
          </div>
        </form>}
      </dialog>
    </div>
  )
}
