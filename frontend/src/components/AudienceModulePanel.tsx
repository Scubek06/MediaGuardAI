import { useCallback, useEffect, useState, type FormEvent } from 'react'
import { ArrowRight } from 'lucide-react'
import { Link, useLocation } from 'react-router-dom'
import {
  analyzeAudienceFile,
  analyzeAudienceJson,
  listAudienceInsights,
  type AudienceInsight,
} from '../lib/api'
import { WorkflowStatus } from './WorkflowStatus'

interface AudienceModulePanelProps {
  projectId: string
  onChanged?: () => void
}

export function AudienceModulePanel({ projectId, onChanged }: AudienceModulePanelProps) {
  const location = useLocation()
  const focusContentId = (location.state as { focusContentId?: string } | null)?.focusContentId
  const [insights, setInsights] = useState<AudienceInsight[]>([])
  const [selected, setSelected] = useState<AudienceInsight | null>(null)
  const [title, setTitle] = useState('')
  const [youtubeUrl, setYoutubeUrl] = useState('')
  const [datasetFile, setDatasetFile] = useState<File | null>(null)
  const [loading, setLoading] = useState(false)
  const [insightsLoading, setInsightsLoading] = useState(true)
  const [error, setError] = useState<string | null>(null)
  const [success, setSuccess] = useState<string | null>(null)
  const [sourceFilter, setSourceFilter] = useState('')
  const [dateFilter, setDateFilter] = useState('')

  const refresh = useCallback(async () => {
    setInsightsLoading(true)
    setError(null)
    try {
      const list = await listAudienceInsights(projectId)
      setInsights(list)
      if (list.length > 0) {
        setSelected((prev) =>
          list.find((insight) => insight.content_id === focusContentId) ??
          list.find((insight) => insight.content_id === prev?.content_id) ??
          list[0],
        )
      } else {
        setSelected(null)
      }
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Failed to load audience insights')
    } finally {
      setInsightsLoading(false)
    }
  }, [focusContentId, projectId])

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

  const visibleInsights = insights.filter((insight) => {
    const sourceMatches = !sourceFilter || insight.platform === sourceFilter || insight.source === sourceFilter
    const dateMatches = !dateFilter || insight.created_at.slice(0, 10) >= dateFilter
    return sourceMatches && dateMatches
  })
  const sourceOptions = Array.from(new Set(insights.map((insight) => insight.platform))).sort()
  const selectedVisible = selected && visibleInsights.some((insight) => insight.content_id === selected.content_id)
    ? selected
    : visibleInsights[0] ?? null
  const sourceCounts = visibleInsights.reduce<Record<string, number>>((counts, insight) => {
    counts[insight.platform] = (counts[insight.platform] ?? 0) + 1
    return counts
  }, {})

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

      {error && (
        <div className="alert-error" role="alert">
          <span>{error}</span>
          <button type="button" className="text-action" onClick={() => void refresh()}>
            Retry loading analyses
          </button>
        </div>
      )}
      {success && <p className="alert-success">{success}</p>}

      <div className="panel-card">
        <div className="panel-header">
          <div>
            <p className="eyebrow">AUDIENCE DASHBOARD &amp; SENTIMENT CHARTS</p>
            <h3>Analyzed datasets ({visibleInsights.length})</h3>
          </div>
        </div>

        <div className="inline-fields audience-filters">
          <label className="field">
            <span>Source / platform</span>
            <select value={sourceFilter} onChange={(event) => setSourceFilter(event.target.value)}>
              <option value="">All sources</option>
              {sourceOptions.map((source) => <option value={source} key={source}>{source}</option>)}
            </select>
          </label>
          <label className="field">
            <span>Created on or after</span>
            <input type="date" value={dateFilter} onChange={(event) => setDateFilter(event.target.value)} />
          </label>
        </div>

        {!insightsLoading && visibleInsights.length > 0 && (
          <>
            <div className="metric-grid audience-metrics">
              <article className="metric-card"><span className="metric-icon">+</span><p>Positive summaries</p><strong>{selectedVisible ? selectedVisible.sentiment_distribution.positive ?? 0 : 0}%</strong><small>Backend-reported distribution</small></article>
              <article className="metric-card"><span className="metric-icon">~</span><p>Neutral summaries</p><strong>{selectedVisible ? selectedVisible.sentiment_distribution.neutral ?? 0 : 0}%</strong><small>Backend-reported distribution</small></article>
              <article className="metric-card"><span className="metric-icon">−</span><p>Negative summaries</p><strong>{selectedVisible ? selectedVisible.sentiment_distribution.negative ?? 0 : 0}%</strong><small>Backend-reported distribution</small></article>
            </div>
            <p className="notice-inline">
              Engagement totals are not provided by the audience analytics response. Likes shown
              below apply only to the returned sample comments.
            </p>
            <div className="source-breakdown" aria-label="Source breakdown">
              {Object.entries(sourceCounts).map(([source, count]) => (
                <span className="badge" key={source}>{source}: {count} dataset{count === 1 ? '' : 's'}</span>
              ))}
            </div>
          </>
        )}

        {insightsLoading ? (
          <p className="loading-state" role="status">Loading audience analyses...</p>
        ) : visibleInsights.length === 0 ? (
          <p className="empty-state">
            {error
              ? 'Audience analyses are unavailable. Retry loading before starting a new analysis.'
              : insights.length === 0
                ? 'Import a CSV/JSON file or YouTube video to view insights.'
                : 'No datasets match the selected source or date.'}
          </p>
        ) : (
          <div className="split-list">
            <div className="item-list">
              {visibleInsights.map((ins) => (
                <button
                  type="button"
                  key={ins.content_id}
                  className={`list-item ${selectedVisible?.content_id === ins.content_id ? 'selected' : ''}`}
                  onClick={() => setSelected(ins)}
                >
                  <strong>{ins.title ?? ins.external_content_id}</strong>
                  <span>{ins.platform.toUpperCase()} · {ins.dataset_size} valid comments</span>
                </button>
              ))}
            </div>

            {selectedVisible && (
              <div className="detail-pane">
                <div className="panel-header">
                  <div>
                    <h4>{selectedVisible.title ?? selectedVisible.external_content_id}</h4>
                    <p className="muted-copy">
                      Valid dataset: <strong>{selectedVisible.dataset_size}</strong> comments · Provider:{' '}
                      <strong>{selectedVisible.audit.provider}</strong> ({selectedVisible.audit.model})
                      {selectedVisible.audit.degraded && <WorkflowStatus status="degraded" />}
                    </p>
                  </div>
                  <Link
                    className="text-action"
                    to={`/projects/${projectId}/reports`}
                    state={{ reportType: 'audience' }}
                  >
                    Generate audience report <ArrowRight size={15} />
                  </Link>
                </div>

                {selectedVisible.summary && <p className="summary-box">{selectedVisible.summary}</p>}

                <div className="charts-grid">
                  <div className="chart-box">
                    <h5>Sentiment Distribution (%)</h5>
                    {(['positive', 'neutral', 'negative'] as const).map((key) => {
                      const pct = selectedVisible.sentiment_distribution[key] ?? 0
                      return (
                        <div className="bar-row" key={key}>
                          <span>{key}</span>
                          <div className="bar-track"><div className={`bar-fill bar-${key}`} style={{ width: `${pct}%` }} /></div>
                          <strong>{pct}%</strong>
                        </div>
                      )
                    })}
                  </div>
                  <div className="chart-box">
                    <h5>Language Mix (EN / TE / HI / Mixed)</h5>
                    {Object.entries(selectedVisible.language_mix).map(([lang, pct]) => (
                      <div className="bar-row" key={lang}>
                        <span>{lang.toUpperCase()}</span>
                        <div className="bar-track"><div className="bar-fill bar-sage" style={{ width: `${pct}%` }} /></div>
                        <strong>{pct}%</strong>
                      </div>
                    ))}
                  </div>
                </div>

                {selectedVisible.trend.length > 0 && (
                  <div className="chart-box">
                    <h5>Sentiment Trend Over Time</h5>
                    <div className="trend-strip">
                      {selectedVisible.trend.map((point) => (
                        <div className="trend-col" key={point.date}>
                          <div className="trend-counts"><span className="pos">+{point.positive}</span><span className="neu">={point.neutral}</span><span className="neg">-{point.negative}</span></div>
                          <small>{point.date}</small>
                        </div>
                      ))}
                    </div>
                  </div>
                )}

                <div className="kv-grid">
                  <div><span>Topics</span><strong>{selectedVisible.topics.join(', ') || 'None reported'}</strong></div>
                  <div><span>Evidence comment IDs</span><strong>{selectedVisible.sample_comment_ids.join(', ') || 'None'}</strong></div>
                </div>

                {selectedVisible.aspects.length > 0 && (
                  <div className="chart-box">
                    <h5>Common Aspects</h5>
                    <div className="table-wrap"><table><thead><tr><th>Aspect</th><th>Sentiment</th><th>Mentions</th></tr></thead><tbody>
                      {selectedVisible.aspects.map((aspect, index) => (
                        <tr key={`${aspect.aspect ?? 'aspect'}-${index}`}><td>{aspect.aspect ?? 'Not specified'}</td><td><span className={`badge ${aspect.sentiment === 'positive' ? 'badge-sage' : aspect.sentiment === 'negative' ? 'badge-warn' : ''}`}>{aspect.sentiment ?? 'unknown'}</span></td><td>{aspect.mention_count ?? 0}</td></tr>
                      ))}
                    </tbody></table></div>
                  </div>
                )}

                {(selectedVisible.complaints.length > 0 || selectedVisible.suggestions.length > 0) && (
                  <div className="charts-grid">
                    {selectedVisible.complaints.length > 0 && <div className="chart-box"><h5>Reported Complaints</h5><ul className="compact-list">{selectedVisible.complaints.map((item, index) => <li key={`${item}-${index}`}>{item}</li>)}</ul></div>}
                    {selectedVisible.suggestions.length > 0 && <div className="chart-box"><h5>Audience Suggestions</h5><ul className="compact-list">{selectedVisible.suggestions.map((item, index) => <li key={`${item}-${index}`}>{item}</li>)}</ul></div>}
                  </div>
                )}

                {selectedVisible.limitations && <p className="muted-copy"><strong>Limitations:</strong> {selectedVisible.limitations}</p>}

                {selectedVisible.comments_preview.length > 0 && (
                  <>
                    <h5>Sample Normalized Comments</h5>
                    <div className="table-wrap"><table><thead><tr><th>ID</th><th>Lang</th><th>Sentiment</th><th>Likes</th><th>Text</th></tr></thead><tbody>
                      {selectedVisible.comments_preview.slice(0, 12).map((comment) => <tr key={comment.id}><td><code>{comment.id}</code></td><td>{comment.language}</td><td><span className="badge">{comment.sentiment}</span></td><td>{comment.likes}</td><td>{comment.text}</td></tr>)}
                    </tbody></table></div>
                  </>
                )}
              </div>
            )}
          </div>
        )}

      </div>
    </div>
  )
}
