import { useCallback, useEffect, useState, type FormEvent } from 'react'
import {
  askRagChat,
  listContracts,
  listKbChunks,
  retryContractKbSync,
  type ContractRecord,
  type KBChunkItem,
  type RagChatResult,
} from '../lib/api'

interface RagModulePanelProps {
  projectId: string
  userRole?: string
}

export function RagModulePanel({ projectId, userRole }: RagModulePanelProps) {
  const canRetryContractSync = userRole === 'admin' || userRole === 'rights_officer'
  const [query, setQuery] = useState('')
  const [sourceFilter, setSourceFilter] = useState('')
  const [confidential, setConfidential] = useState(false)
  const [chatResult, setChatResult] = useState<RagChatResult | null>(null)
  const [chunks, setChunks] = useState<KBChunkItem[]>([])
  const [contracts, setContracts] = useState<ContractRecord[]>([])
  const [loading, setLoading] = useState(false)
  const [chunksLoading, setChunksLoading] = useState(false)
  const [error, setError] = useState<string | null>(null)
  const [chunksError, setChunksError] = useState<string | null>(null)
  const [syncMessage, setSyncMessage] = useState<string | null>(null)
  const [retryingContractId, setRetryingContractId] = useState<string | null>(null)

  const refreshChunks = useCallback(async () => {
    setChunksLoading(true)
    setChunksError(null)
    try {
      const [rows, contractRows] = await Promise.all([
        listKbChunks(projectId),
        listContracts(projectId),
      ])
      setChunks(rows)
      setContracts(contractRows)
    } catch (err) {
      setChunksError(err instanceof Error ? err.message : 'Failed to load Knowledge Base inventory')
    } finally {
      setChunksLoading(false)
    }
  }, [projectId])

  useEffect(() => {
    void Promise.resolve().then(refreshChunks)
  }, [refreshChunks])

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

  async function handleRetrySync(contractId: string) {
    setRetryingContractId(contractId)
    setChunksError(null)
    setSyncMessage(null)
    try {
      const contract = await retryContractKbSync(contractId)
      setSyncMessage(
        contract.kb_sync_status === 'synced'
          ? `Knowledge Base synchronization completed for "${contract.title}".`
          : `Synchronization status for "${contract.title}": ${contract.kb_sync_status}.`,
      )
      await refreshChunks()
    } catch (err) {
      setChunksError(err instanceof Error ? err.message : 'Knowledge Base synchronization retry failed')
    } finally {
      setRetryingContractId(null)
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
                      {src.source_type === 'contract_clause' && (
                        <>
                          {String(src.metadata_json.contract_title ?? 'Contract')} · p.
                          {String(src.metadata_json.page_number ?? '?')} · review:{' '}
                          {String(src.metadata_json.review_status ?? 'unknown')} —{' '}
                        </>
                      )}
                      {src.confidential && <span className="badge badge-warn">Confidential</span>}{' '}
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
          <button
            type="button"
            className="secondary-button"
            disabled={chunksLoading}
            onClick={() => void refreshChunks()}
          >
            {chunksLoading ? 'Refreshing...' : 'Refresh index'}
          </button>
        </div>
        {chunksError && <p className="alert-error">{chunksError}</p>}
        {syncMessage && <p className="alert-success">{syncMessage}</p>}

        <h4>Contract evidence</h4>
        {chunksLoading && contracts.length === 0 ? (
          <p className="muted-copy">Loading contract inventory...</p>
        ) : contracts.length === 0 ? (
          <p className="empty-state">No contracts are available for this project.</p>
        ) : (
          <div className="table-wrap">
            <table>
              <thead>
                <tr>
                  <th>Contract</th>
                  <th>Review status</th>
                  <th>Knowledge Base status</th>
                  <th>Action</th>
                </tr>
              </thead>
              <tbody>
                {contracts.map((contract) => (
                  <tr key={contract.id}>
                    <td>
                      <strong>{contract.title}</strong>
                      <div className="muted-copy">{contract.filename}</div>
                    </td>
                    <td>
                      {contract.status} ·{' '}
                      {contract.clauses.filter((clause) =>
                        ['confirmed', 'corrected'].includes(clause.review_status),
                      ).length}{' '}
                      approved clause(s)
                    </td>
                    <td>
                      <span
                        className={`badge ${
                          contract.kb_sync_status === 'synced' ? 'badge-sage' : 'badge-warn'
                        }`}
                      >
                        {contract.kb_sync_status}
                      </span>
                      {contract.kb_sync_error && (
                        <div className="alert-error">{contract.kb_sync_error}</div>
                      )}
                    </td>
                    <td>
                      {contract.kb_sync_status === 'failed' && canRetryContractSync && (
                        <button
                          type="button"
                          className="secondary-button"
                          disabled={retryingContractId !== null}
                          onClick={() => void handleRetrySync(contract.id)}
                        >
                          {retryingContractId === contract.id ? 'Retrying...' : 'Retry sync'}
                        </button>
                      )}
                      {contract.kb_sync_status === 'failed' && !canRetryContractSync && (
                        <span className="muted-copy">Retry requires a rights officer or admin.</span>
                      )}
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        )}
        {chunksLoading && chunks.length === 0 ? (
          <p className="muted-copy">Loading indexed evidence...</p>
        ) : chunks.length === 0 ? (
          <p className="empty-state">
            No searchable chunks are currently indexed. Unreviewed contract clauses are not indexed as authoritative evidence.
          </p>
        ) : (
          <>
            <h4>Indexed project evidence ({chunks.length})</h4>
            <div className="table-wrap">
              <table>
                <thead>
                  <tr>
                    <th>Source &amp; reference</th>
                    <th>Embedding</th>
                    <th>Chunk text</th>
                  </tr>
                </thead>
                <tbody>
                  {chunks.slice(0, 15).map((ch) => (
                    <tr key={ch.id}>
                      <td>
                        <span className="badge">{ch.source_type}</span>
                        {ch.source_title && <div>{ch.source_title}</div>}
                        {ch.source_filename && <div className="muted-copy">{ch.source_filename}</div>}
                        {ch.page_number !== null && <div>Page {ch.page_number}</div>}
                        {ch.clause_id && (
                          <div className="muted-copy">Clause {ch.clause_id.slice(0, 8)}</div>
                        )}
                        {ch.review_status && <div>Review: {ch.review_status}</div>}
                        {ch.confidential && <span className="badge badge-warn">Confidential</span>}
                      </td>
                      <td>
                        {ch.embedding_model}
                        <div className="muted-copy">{ch.embedding_host}</div>
                      </td>
                      <td className="span-cell">{ch.text}</td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          </>
        )}
      </div>
    </div>
  )
}
