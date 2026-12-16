import { useCallback, useEffect, useState, type FormEvent } from 'react'
import {
  analyzeAudienceFile,
  analyzeAudienceJson,
  listAudienceInsights,
  type AudienceInsight,
} from '../lib/api'

interface AudienceModulePanelProps {
  projectId: string
  onChanged?: () => void
}

export function AudienceModulePanel({ projectId, onChanged }: AudienceModulePanelProps) {
  const [insights, setInsights] = useState<AudienceInsight[]>([])
  const [selected, setSelected] = useState<AudienceInsight | null>(null)
  const [title, setTitle] = useState('')
  const [youtubeUrl, setYoutubeUrl] = useState('')
  const [datasetFile, setDatasetFile] = useState<File | null>(null)
  const [loading, setLoading] = useState(false)
  const [error, setError] = useState<string | null>(null)
  const [success, setSuccess] = useState<string | null>(null)

  const refresh = useCallback(async () => {
    setLoading(true)
    setError(null)
    try {
      const list = await listAudienceInsights(projectId)
      setInsights(list)
      if (list.length > 0) {
        setSelected((prev) => list.find((i) => i.content_id === prev?.content_id) ?? list[0])
      } else {
        setSelected(null)
      }
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Failed to load audience insights')
    } finally {
      setLoading(false)
    }
  }, [projectId])

  useEffect(() => {
    void Promise.resolve().then(refresh)
  }, [refresh])

  async function handleFileSubmit(e: FormEvent) {
    e.preventDefault()
    if (!datasetFile) return
    setLoading(true)
    setError(null)
    setSuccess(null)
    try {
      const fd = new FormData()
      fd.append('project_id', projectId)
      fd.append('title', title || datasetFile.name)
      fd.append('period', 'uploaded-batch')
      fd.append('file', datasetFile)
      const res = await analyzeAudienceFile(fd)
      setSuccess(`Analyzed ${res.dataset_size} valid comment(s) across EN/TE/HI.`)
      setTitle('')
      setDatasetFile(null)
      await refresh()
      setSelected(res)
      onChanged?.()
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Audience file analysis failed')
    } finally {
      setLoading(false)
    }
  }

  async function handleYouTubeSubmit(e: FormEvent) {
    e.preventDefault()
    if (!youtubeUrl.trim()) return
    setLoading(true)
    setError(null)
    setSuccess(null)
    try {
      const res = await analyzeAudienceJson({
        project_id: projectId,
        title: title || undefined,
        source: 'youtube',
        youtube_url_or_id: youtubeUrl.trim(),
      })
      setSuccess(`Fetched and analyzed ${res.dataset_size} YouTube comment(s).`)
      setYoutubeUrl('')
      await refresh()
      setSelected(res)
      onChanged?.()
    } catch (err) {
      setError(err instanceof Error ? err.message : 'YouTube import failed')
    } finally {
      setLoading(false)
    }
  }

  return (
    <div className="module-stack">
      <div className="two-col">
        <form className="panel-card" onSubmit={handleFileSubmit}>
          <p className="eyebrow">MODULE 4 · CSV / JSON COMMENT IMPORT</p>
          <h3>Upload audience comment export</h3>
          <p className="muted-copy">
            Supports English, Telugu, Hindi, and mixed-language text with automatic spam removal,
            deduplication, and local multilingual sentiment scoring.
          </p>
          <div className="form-grid">
            <label className="field">
              <span>Dataset title</span>
              <input
                type="text"
                value={title}
                onChange={(e) => setTitle(e.target.value)}
                placeholder="Trailer Launch Comments"
              />
            </label>
            <label className="field">
              <span>CSV or JSON file</span>
              <input
                type="file"
                required
                accept=".csv,.json"
                onChange={(e) => setDatasetFile(e.target.files?.[0] ?? null)}
              />
            </label>
          </div>
          <div className="button-row">
            <button className="primary-button" type="submit" disabled={loading}>
              {loading ? 'Analyzing...' : 'Upload & analyze comments'}
            </button>
          </div>
        </form>

        <form className="panel-card" onSubmit={handleYouTubeSubmit}>
          <p className="eyebrow">MODULE 4 · YOUTUBE DATA API V3</p>
          <h3>Import live YouTube video comments</h3>
          <p className="muted-copy">
            Requires <code>YOUTUBE_API_KEY</code> on backend. Private videos, disabled comments,
            and quota limits surface clear guidance.
          </p>
          <div className="form-grid">
            <label className="field">
              <span>YouTube video URL or 11-char ID</span>
              <input
                type="text"
                required
                value={youtubeUrl}
                onChange={(e) => setYoutubeUrl(e.target.value)}
                placeholder="https://www.youtube.com/watch?v=dQw4w9WgXcQ"
              />
            </label>
          </div>
          <div className="button-row">
            <button className="secondary-button" type="submit" disabled={loading}>
              Fetch YouTube comments
            </button>
          </div>
        </form>
      </div>

      {error && <p className="alert-error">{error}</p>}
      {success && <p className="alert-success">{success}</p>}

      <div className="panel-card">
        <div className="panel-header">
          <div>
            <p className="eyebrow">AUDIENCE DASHBOARD &amp; SENTIMENT CHARTS</p>
            <h3>Analyzed datasets ({insights.length})</h3>
          </div>
        </div>

        {insights.length === 0 ? (
          <p className="empty-state">Import a CSV/JSON file or YouTube video to view insights.</p>
        ) : (
          <div className="split-list">
            <div className="item-list">
              {insights.map((ins) => (
                <button
                  type="button"
                  key={ins.content_id}
                  className={`list-item ${selected?.content_id === ins.content_id ? 'selected' : ''}`}
                  onClick={() => setSelected(ins)}
                >
                  <strong>{ins.title ?? ins.external_content_id}</strong>
                  <span>
                    {ins.platform.toUpperCase()} · {ins.dataset_size} valid comments
                  </span>
                </button>
              ))}
            </div>

            {selected && (
              <div className="detail-pane">
                <div className="panel-header">
                  <div>
                    <h4>{selected.title ?? selected.external_content_id}</h4>
                    <p className="muted-copy">
                      Valid dataset: <strong>{selected.dataset_size}</strong> comments · Provider:{' '}
                      <strong>{selected.audit.provider}</strong> ({selected.audit.model})
                      {selected.audit.degraded && (
                        <span className="badge badge-warn">Degraded mode</span>
                      )}
                    </p>
                  </div>
                </div>

                {selected.summary && <p className="summary-box">{selected.summary}</p>}

                <div className="charts-grid">
                  <div className="chart-box">
                    <h5>Sentiment Distribution (%)</h5>
                    {(['positive', 'neutral', 'negative'] as const).map((key) => {
                      const pct = selected.sentiment_distribution[key] ?? 0
                      return (
                        <div className="bar-row" key={key}>
                          <span>{key}</span>
                          <div className="bar-track">
                            <div className={`bar-fill bar-${key}`} style={{ width: `${pct}%` }} />
                          </div>
                          <strong>{pct}%</strong>
                        </div>
                      )
                    })}
                  </div>

                  <div className="chart-box">
                    <h5>Language Mix (EN / TE / HI / Mixed)</h5>
                    {Object.entries(selected.language_mix).map(([lang, pct]) => (
                      <div className="bar-row" key={lang}>
                        <span>{lang.toUpperCase()}</span>
                        <div className="bar-track">
                          <div className="bar-fill bar-sage" style={{ width: `${pct}%` }} />
                        </div>
                        <strong>{pct}%</strong>
                      </div>
                    ))}
                  </div>
                </div>

                {selected.trend.length > 0 && (
                  <div className="chart-box">
                    <h5>Trend Over Time (Daily Comment Counts)</h5>
                    <div className="trend-strip">
                      {selected.trend.map((pt) => (
                        <div className="trend-col" key={pt.date}>
                          <div className="trend-counts">
                            <span className="pos">+{pt.positive}</span>
                            <span className="neu">={pt.neutral}</span>
                            <span className="neg">-{pt.negative}</span>
                          </div>
                          <small>{pt.date}</small>
                        </div>
                      ))}
                    </div>
                  </div>
                )}

                <div className="kv-grid">
                  <div>
                    <span>Topics</span>
                    <strong>{selected.topics.join(', ') || 'None'}</strong>
                  </div>
                  <div>
                    <span>Evidence comment IDs</span>
                    <strong>{selected.sample_comment_ids.join(', ') || 'None'}</strong>
                  </div>
                </div>

                {selected.limitations && (
                  <p className="muted-copy">
                    <strong>Limitations:</strong> {selected.limitations}
                  </p>
                )}

                <h5>Sample Normalized Comments</h5>
                <div className="table-wrap">
                  <table>
                    <thead>
                      <tr>
                        <th>ID</th>
                        <th>Lang</th>
                        <th>Sentiment</th>
                        <th>Likes</th>
                        <th>Text</th>
                      </tr>
                    </thead>
                    <tbody>
                      {selected.comments_preview.slice(0, 12).map((c) => (
                        <tr key={c.id}>
                          <td>
                            <code>{c.id}</code>
                          </td>
                          <td>{c.language}</td>
                          <td>
                            <span className="badge">{c.sentiment}</span>
                          </td>
                          <td>{c.likes}</td>
                          <td>{c.text}</td>
                        </tr>
                      ))}
                    </tbody>
                  </table>
                </div>
              </div>
            )}
          </div>
        )}
      </div>
    </div>
  )
}
