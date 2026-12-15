import { useEffect, useState } from 'react'
import './App.css'
import { getSystemHealth, type SystemHealth } from './lib/api'

const modules = [
  ['01', 'Content input', 'Projects, intended use, and media metadata'],
  ['02', 'Media processing', 'Transcripts, scenes, OCR, and similarity indicators'],
  ['03', 'Rights intelligence', 'Evidence-backed clauses and review flags'],
  ['04', 'Audience insights', 'Multilingual sentiment, topics, and trends'],
  ['05', 'Knowledge base', 'Grounded retrieval with source references'],
  ['06', 'Reports', 'Review-ready exports and audit history'],
] as const

function App() {
  const [health, setHealth] = useState<SystemHealth | null>(null)
  const [healthError, setHealthError] = useState<string | null>(null)

  useEffect(() => {
    const controller = new AbortController()
    getSystemHealth(controller.signal)
      .then(setHealth)
      .catch((error: unknown) => {
        if (error instanceof DOMException && error.name === 'AbortError') return
        setHealthError('Backend health is currently unavailable.')
      })
    return () => controller.abort()
  }, [])

  return (
    <main className="app-shell">
      <header className="topbar">
        <a className="brand" href="/" aria-label="MediaGuard AI home"><span className="brand-mark">M</span><span>MediaGuard <strong>AI</strong></span></a>
        <nav aria-label="Primary navigation"><a className="active" href="#overview">Overview</a><a href="#projects">Projects</a><a href="#audience">Audience</a><a href="#reports">Reports</a></nav>
        <button className="profile" type="button" aria-label="Open profile menu">DR</button>
      </header>

      <section className="hero" id="overview">
        <div><p className="eyebrow">MEDIA INTELLIGENCE PLATFORM</p><h1>Make every release<br /><em>more defensible.</em></h1><p className="hero-copy">A single workspace for rights evidence, audience signals, and the decisions between them.</p><div className="hero-actions"><button className="primary-button" type="button">Create a project <span>→</span></button><a className="text-link" href="#modules">Explore the platform <span>↓</span></a></div></div>
        <div className="hero-card" aria-label="Platform status"><div className="card-topline"><span>WORKSPACE STATUS</span><span className="live-dot">● LIVE</span></div><div className="status-orbit"><span className="orbit-core">MG</span><span className="orbit-ring ring-one" /><span className="orbit-ring ring-two" /></div><p className="status-title">Your intelligence layer<br /><strong>is ready.</strong></p><div className="status-meta"><span className={`status-pill ${health?.status ?? 'pending'}`}><i /> {health ? health.status : 'checking'}</span><span>{health?.environment ?? 'development'} environment</span></div>{healthError && <p className="health-error">{healthError}</p>}</div>
      </section>

      <section className="section" id="modules"><div className="section-heading"><p className="eyebrow">ONE CONNECTED SYSTEM</p><h2>From signal to <em>confidence.</em></h2></div><div className="module-grid">{modules.map(([number, title, description]) => <article className="module-card" key={number}><span>{number}</span><h3>{title}</h3><p>{description}</p><a href="#overview" aria-label={`Open ${title}`}>↗</a></article>)}</div></section>
      <section className="notice" id="projects"><span className="notice-icon">◎</span><p><strong>Decision support, by design.</strong> MediaGuard AI surfaces evidence for human review. It does not issue legal advice or automatic publishing decisions.</p></section>
      <footer><span>© 2026 MediaGuard AI</span><span>Rights intelligence · Audience insight · Human oversight</span></footer>
    </main>
  )
}

export default App
