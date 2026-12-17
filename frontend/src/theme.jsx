import React, { useEffect, useState } from 'react'

const key = 'aquasave-theme'
const query = '(prefers-color-scheme: dark)'

function storedTheme() {
  try {
    const value = localStorage.getItem(key)
    return value === 'light' || value === 'dark' ? value : null
  } catch {
    return null
  }
}

export function useTheme() {
  const [choice, setChoice] = useState(storedTheme)
  const [systemDark, setSystemDark] = useState(() => matchMedia(query).matches)
  const theme = choice ?? (systemDark ? 'dark' : 'light')

  useEffect(() => {
    const preference = matchMedia(query)
    const update = event => setSystemDark(event.matches)
    preference.addEventListener('change', update)
    return () => preference.removeEventListener('change', update)
  }, [])

  useEffect(() => {
    document.documentElement.dataset.theme = theme
    document.querySelector('meta[name="theme-color"]').content =
      getComputedStyle(document.documentElement).getPropertyValue('--paper').trim()
  }, [theme])

  function toggle() {
    const next = theme === 'dark' ? 'light' : 'dark'
    setChoice(next)
    try { localStorage.setItem(key, next) } catch { /* the choice remains active for this session */ }
  }

  return { theme, toggle }
}

export function ThemeSwitch({ theme, toggle }) {
  const dark = theme === 'dark'
  return <button className="theme-switch" type="button" aria-label="Mode sombre"
    aria-pressed={dark} onClick={toggle}>
    <span aria-hidden="true">{dark ? '☾' : '☀'}</span><span>{dark ? 'Sombre' : 'Clair'}</span>
  </button>
}
