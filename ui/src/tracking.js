// Clics et panier envoyés au collecteur (web.events) ; un échec n'empêche jamais la navigation.
const KEY = 'aquasave-session-id'

export function sessionId() {
  let id = sessionStorage.getItem(KEY)
  if (!id) {
    id = crypto.randomUUID()
    sessionStorage.setItem(KEY, id)
  }
  return id
}

export function track(eventType, fields, token) {
  fetch('/v1/events/web', {
    method: 'POST',
    keepalive: true,
    headers: { 'Content-Type': 'application/json', ...(token ? { Authorization: `Bearer ${token}` } : {}) },
    body: JSON.stringify({ event_type: eventType, session_id: sessionId(), ...fields }),
  }).catch(() => {})
}
