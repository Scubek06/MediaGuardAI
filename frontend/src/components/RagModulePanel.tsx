import { useEffect, useState, type FormEvent } from 'react'
import {
  askRagChat,
  listKbChunks,
  type KBChunkItem,
  type RagChatResult,
} from '../lib/api'

interface RagModulePanelProps {
  projectId: string
}

export function RagModulePanel({ projectId }: RagModulePanelProps) {
  const [query, setQuery] = useState('')
  const [sourceFilter, setSourceFilter] = useState('')
  const [confidential, setConfidential] = useState(false)
  const [chatResult, setChatResult] = useState<RagChatResult | null>(null)
  const [chunks, setChunks] = useState<KBChunkItem[]>([])
  const [loading, setLoading] = useState(false)
  const [error, setError] = useState<string | null>(null)

  async function refreshChunks() {
    try {
      const rows = await listKbChunks(projectId)
      setChunks(rows)
    } catch {
      // ignore initial load error
    }
  }

  useEffect(() => {
    void refreshChunks()
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [projectId])

  async function handleAsk(e: FormEvent) {
    e.preventDefault()
    if (!query.trim()) return
    setLoading(true)
    setError(null)
    try {
      const res = await askRagChat({
        project_id: projectId,
        query: query.trim(),
        top_k: 5,
        source_type: sourceFilter || undefined,
        confidential,
      })
      setChatResult(res)
    } catch (err) {
      setError(err instanceof Error ? err.message : 'RAG query failed')
    } finally {
      setLoading(false)
    }
  }

  return (
    <div className="module-stack">
      <div className="panel-card">
        <p className="eyebrow">MODULE 5 · KNOWLEDGE BASE &amp; GROUNDED RAG</p>
        <h3>Ask questions with verified evidence citations</h3>
        <p className="muted-copy">
          Uses pinned <code>BAAI/bge-m3</code> (1024-dim) hybrid SQL + pgvector retrieval. When no
          supporting evidence exists, the agent explicitly refuses to invent answers.
        </p>

        <form className="form-grid" onSubmit={handleAsk}>
          <div className="inline-fields">
            <label className="field">
              <span>Question about contracts, media, or audience insights</span>
              <input
                type="text"
                required
                value={query}
                onChange={(e) => setQuery(e.target.value)}
                placeholder="Does our licence allow commercial YouTube distribution in India?"
              />
            </label>
            <label className="field">
              <span>Source filter</span>
              <select value={sourceFilter} onChange={(e) => setSourceFilter(e.target.value)}>
                <option value="">All project evidence</option>
                <option value="contract_clause">Contract clauses</option>
                <option value="media_transcript">Media transcripts &amp; OCR</option>
                <option value="audience_insight">Audience insights</option>
              </select>
            </label>
          </div>
          <label className="check-item">
            <input
              type="checkbox"
              checked={confidential}
              onChange={(e) => setConfidential(e.target.checked)}
            />
            <span>Confidential query (local/opt-out providers only)</span>
          </label>
          <div className="button-row">
            <button className="primary-button" type="submit" disabled={loading}>
              {loading ? 'Searching KB...' : 'Ask grounded AI'}
            </button>
          </div>
        </form>

        {error && <p className="alert-error">{error}</p>}

        {chatResult && (
          <div className="rag-answer-card">
            <div className="panel-header">
              <span className={`badge ${chatResult.insufficient_evidence ? 'badge-warn' : 'badge-sage'}`}>
                {chatResult.insufficient_evidence ? 'Insufficient evidence' : 'Evidence grounded'}
              </span>
              <span className="muted-copy">
                Embed: {chatResult.retrieval_audit.embedding_model} ({chatResult.retrieval_audit.embedding_host}) ·
                Gen: {chatResult.generation_audit.provider}/{chatResult.generation_audit.model}
                {chatResult.generation_audit.degraded ? ' (degraded)' : ''}
              </span>
            </div>
            <p className="summary-box">{chatResult.answer}</p>

            {chatResult.cited_sources.length > 0 && (
              <>
                <h5>Verified DB Citations ({chatResult.cited_sources.length})</h5>
                <ul className="compact-list">
                  {chatResult.cited_sources.map((src) => (
                    <li key={src.chunk_id}>
                      <span className="badge">{src.source_type}</span>{' '}
                      <code>{src.chunk_id.slice(0, 8)}</code> · score {src.score.toFixed(2)} —{' '}
                      {src.text}
                    </li>
                  ))}
                </ul>
              </>
            )}
          </div>
        )}
      </div>

      <div className="panel-card">
        <div className="panel-header">
          <div>
            <p className="eyebrow">VECTOR INDEX INVENTORY</p>
            <h3>Indexed KB chunks ({chunks.length})</h3>
          </div>
          <button type="button" className="secondary-button" onClick={() => void refreshChunks()}>
            Refresh index
          </button>
        </div>
        {chunks.length === 0 ? (
          <p className="empty-state">
            No knowledge chunks indexed yet. Analyze media, contracts, or audience data to index automatically.
          </p>
        ) : (
          <div className="table-wrap">
            <table>
              <thead>
                <tr>
                  <th>Source Type</th>
                  <th>Model</th>
                  <th>Host</th>
                  <th>Chunk Text</th>
                </tr>
              </thead>
              <tbody>
                {chunks.slice(0, 15).map((ch) => (
                  <tr key={ch.id}>
                    <td>
                      <span className="badge">{ch.source_type}</span>
                    </td>
                    <td>{ch.embedding_model}</td>
                    <td>{ch.embedding_host}</td>
                    <td className="span-cell">{ch.text}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        )}
      </div>
    </div>
  )
}
