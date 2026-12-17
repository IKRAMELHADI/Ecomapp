import React, { useEffect, useRef, useState } from 'react'
import fountain from './assets/fountain.webp'
import glass from './assets/glass.webp'
import kitchen from './assets/kitchen.webp'
import tap from './assets/tap.webp'
import garden from './assets/garden.webp'

const sources = {
  france: 'https://www.eaufrance.fr/chiffres-cles/volume-deau-potable-consomme-par-habitant-par-jour-en-2024',
  who: 'https://www.who.int/news/item/26-08-2025-1-in-4-people-globally-still-lack-access-to-safe-drinking-water---who--unicef',
  unesco: 'https://www.unesco.org/reports/wwdr/en/2024/s?hub=66714',
}
const visualScenes = [
  { image: fountain, note: 'À la maison', title: 'Une journée au fil de l’eau' },
  { image: kitchen, note: 'Consommation · France · 2024', title: '143 L', detail: 'par habitant et par jour' },
  { image: glass, note: 'Accès à l’eau potable sûre · Monde · 2024', title: '2,1 milliards', detail: 'de personnes sans service géré en toute sécurité' },
  { image: garden, note: 'Prélèvements mondiaux d’eau douce', title: '≈ 70 %', detail: 'pour l’agriculture' },
  { image: tap, note: 'Cuisine · Salle de bains · Jardin', title: 'L’eau chez soi' },
]
const labels = ['Au quotidien', '143 litres', 'Accès à l’eau', 'Prélèvements', 'Chez soi']

function WaterSurface() {
  const [ripples, setRipples] = useState([])
  const count = useRef(0)
  function ripple(event) {
    const bounds = event.currentTarget.getBoundingClientRect()
    const x = event.detail ? (event.clientX - bounds.left) / bounds.width * 100 : 50
    const y = event.detail ? (event.clientY - bounds.top) / bounds.height * 100 : 50
    const id = ++count.current
    setRipples(current => [...current.slice(-4), { id, x, y }])
  }
  return <button type="button" className="water-surface" style={{ backgroundImage: `url(${fountain})` }} onClick={ripple}>
    <span>Effleurez la surface</span>
    {ripples.map(({ id, x, y }) => <i key={id} style={{ left: x + '%', top: y + '%' }} aria-hidden="true"
      onAnimationEnd={() => setRipples(current => current.filter(item => item.id !== id))} />)}
  </button>
}

function Volume() {
  const [litres, setLitres] = useState(143)
  return <div className="volume-figure">
    <label htmlFor="water-volume">Explorer le volume</label>
    <input id="water-volume" type="range" min="0" max="143" value={litres}
      onChange={event => setLitres(Number(event.target.value))} />
    <output htmlFor="water-volume">{litres} L <small>sur 143 L</small></output>
    <div className="volume-vessel" aria-hidden="true" style={{ '--fill': `${litres / 143 * 100}%` }}><i /></div>
  </div>
}

function Withdrawals() {
  const [focus, setFocus] = useState('agriculture')
  return <div className="withdrawals">
    <div className="withdrawals-bar" aria-hidden="true" data-focus={focus}><i /><i /></div>
    <div className="withdrawals-options" role="group" aria-label="Explorer les prélèvements">
      <button className="secondary" aria-pressed={focus === 'agriculture'} onClick={() => setFocus('agriculture')}>Agriculture</button>
      <button className="secondary" aria-pressed={focus === 'other'} onClick={() => setFocus('other')}>Autres usages</button>
    </div>
    <p aria-live="polite">{focus === 'agriculture' ? 'Environ 70 % pour l’agriculture.' : 'Environ 30 % pour l’ensemble des autres usages.'}</p>
  </div>
}

export function WaterStory() {
  const [active, setActive] = useState(0)
  const [flow, setFlow] = useState(false)
  const story = useRef(null)
  useEffect(() => {
    const scenes = [...story.current.querySelectorAll('[data-scene]')]
    let frame = 0
    function update() {
      frame = 0
      const readingLine = window.innerHeight * .58
      const scene = scenes.find(element => element.getBoundingClientRect().bottom >= readingLine) ?? scenes.at(-1)
      setActive(Number(scene.dataset.scene))
    }
    function schedule() {
      if (!frame) frame = requestAnimationFrame(update)
    }
    update()
    window.addEventListener('scroll', schedule, { passive: true })
    window.addEventListener('resize', schedule)
    return () => {
      window.removeEventListener('scroll', schedule)
      window.removeEventListener('resize', schedule)
      cancelAnimationFrame(frame)
    }
  }, [])
  return <section id="engagement" className="water-story" ref={story} aria-labelledby="water-story-heading">
    <header className="water-story-heading">
      <h2 id="water-story-heading">Une journée au fil de l’eau.</h2>
      <p>Des gestes ordinaires aux grands usages de l’eau douce.</p>
    </header>
    <div className="story-side">
      <div className="story-stage" aria-hidden="true">
        {visualScenes.map(({ image, note, title, detail }, index) => <div key={title}
          className="stage-frame" data-stage={index} data-current={active === index}>
          {image && <img src={image} alt="" loading="lazy" />}
          <div className="stage-copy"><p>{note}</p><strong>{title}</strong>{detail && <span>{detail}</span>}</div>
        </div>)}
      </div>
    <nav className="story-index" aria-label="Accès aux scènes du récit">
      {labels.map((label, index) => <button key={label} type="button" aria-current={active === index ? 'step' : undefined}
        onClick={() => story.current.querySelector(`[data-scene="${index}"]`).scrollIntoView({
          behavior: matchMedia('(prefers-reduced-motion: reduce)').matches ? 'instant' : 'smooth',
        })}>{label}</button>)}
    </nav>
    </div>
    <div className="water-scenes">
      <article data-scene="0">
        <h2>De la cuisine au jardin</h2>
        <p>Un verre au réveil, la douche, les herbes qu’on rince, les plantes qu’on arrose. L’eau accompagne toute la journée.</p>
        <WaterSurface />
      </article>
      <article data-scene="1" className="story-data">
        <div><h2>143 litres par jour</h2>
          <p>Consommation moyenne d’eau potable par habitant en France métropolitaine et dans les DROM, en 2024.</p>
          <a href={sources.france}>Eaufrance · Observatoire Sispea</a>
        </div><Volume />
      </article>
      <article data-scene="2" className="story-access">
        <h2><strong>2,1 milliards</strong> de personnes</h2>
        <p>Dans le monde, en 2024, environ une personne sur quatre n’avait pas accès à un service d’eau potable géré en toute sécurité.</p>
        <div className="access-chart" aria-hidden="true"><i /><i /><i /><i /></div>
        <a href={sources.who}>OMS et UNICEF · Rapport publié en 2025</a>
      </article>
      <article data-scene="3" className="story-data">
        <div><h2>Où va l’eau prélevée ?</h2>
          <p>L’agriculture représente environ 70 % des prélèvements mondiaux d’eau douce. Un prélèvement mesure l’eau retirée de la ressource.</p>
          <a href={sources.unesco}>UNESCO · Rapport mondial 2024</a>
        </div><Withdrawals />
      </article>
      <article data-scene="4" className="story-home">
        <div>
          <h2>Les gestes qu’on peut changer</h2>
          <p>Fermer le robinet pendant le brossage des dents, repérer une fuite ou ajuster l’arrosage. Commencez par un geste qui vous concerne.</p>
          <div className="story-actions">
            <button type="button" className="secondary" aria-pressed={flow} onClick={() => setFlow(value => !value)}>
              Robinet <span aria-hidden="true">{flow ? '· ouvert' : '· fermé'}</span>
            </button>
            <a className="primary" href="#boutique">Explorer le catalogue ↗</a>
          </div>
        </div>
        <figure className="tap-figure"><img src={tap} width="1536" height="333" loading="lazy"
          alt="Robinet de cuisine au-dessus de l’évier" />
          {flow && <i className="tap-flow" aria-hidden="true" />}
        </figure>
        <figure className="story-garden"><img src={garden} width="1536" height="337" loading="lazy"
          alt="Des plantes en pots sont arrosées dans une cour" /></figure>
      </article>
    </div>
  </section>
}
