import React, { useEffect, useRef, useState } from 'react'

export function Session({ session, onSession, notice }) {
  const dialog = useRef(null)
  const pending = useRef(false)
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState('')

  useEffect(() => {
    if (!session) return
    const timeout = setTimeout(() => onSession(null), Math.max(0, session.expiresAt - Date.now()))
    return () => clearTimeout(timeout)
  }, [session, onSession])

  async function signIn(event) {
    event.preventDefault()
    if (pending.current) return
    const fields = new FormData(event.currentTarget)
    pending.current = true
    setBusy(true)
    setError('')
    try {
      const response = await fetch('/auth/token', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ username: fields.get('username'), password: fields.get('password') }),
      })
      if (response.status === 401) throw new Error('Identifiants incorrects.')
      if (response.status === 429) throw new Error('Quota atteint. Réessayez dans quelques instants.')
      if (!response.ok) throw new Error('La connexion est momentanément indisponible.')
      const data = await response.json()
      dialog.current.close()
      onSession({
        token: data.access_token,
        role: data.role,
        expiresAt: Date.now() + data.expires_in * 1000,
      })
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
        <button className="secondary" onClick={() => onSession(null)}>Se déconnecter</button>
      ) : (
        <button className="secondary" onClick={() => { setError(''); dialog.current.showModal() }}>
          Se connecter
        </button>
      )}
      <dialog ref={dialog} aria-labelledby="login-title" onCancel={event => {
        if (pending.current) event.preventDefault()
      }}>
        <div className="dialog-heading"><h2 id="login-title">Connexion AquaSave</h2></div>
        <form className="dialog-body login-form" onSubmit={signIn} onReset={() => setError('')}>
          <label>Identifiant<input name="username" autoComplete="username" required maxLength={100} /></label>
          <label>Mot de passe<input name="password" type="password" autoComplete="current-password"
            required maxLength={256} /></label>
          {error && <p className="form-error" role="alert">{error}</p>}
          <div className="dialog-actions">
            <button type="button" className="secondary" disabled={busy} onClick={() => dialog.current.close()}>Annuler</button>
            <button type="submit" className="primary" disabled={busy}>{busy ? 'Connexion…' : 'Connexion'}</button>
          </div>
        </form>
      </dialog>
    </div>
  )
}
