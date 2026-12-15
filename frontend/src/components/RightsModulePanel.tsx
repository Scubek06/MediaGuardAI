import { useEffect, useState, type FormEvent } from 'react'
import {
  analyzeContract,
  confirmContract,
  listContracts,
  listMedia,
  listVerifications,
  submitFlagDecision,
  uploadContract,
  verifyRights,
  type ContractRecord,
  type MediaAsset,
  type VerificationResult,
} from '../lib/api'

interface RightsModulePanelProps {
  projectId: string
  onChanged?: () => void
}

export function RightsModulePanel({ projectId, onChanged }: RightsModulePanelProps) {
  const [contracts, setContracts] = useState<ContractRecord[]>([])
  const [mediaAssets, setMediaAssets] = useState<MediaAsset[]>([])
  const [verifications, setVerifications] = useState<VerificationResult[]>([])
  const [selectedContract, setSelectedContract] = useState<ContractRecord | null>(null)
  const [selectedAssetId, setSelectedAssetId] = useState('')
  const [title, setTitle] = useState('')
  const [confidential, setConfidential] = useState(true)
  const [contractFile, setContractFile] = useState<File | null>(null)
  const [loading, setLoading] = useState(false)
  const [error, setError] = useState<string | null>(null)
  const [success, setSuccess] = useState<string | null>(null)
  const [decisionNotes, setDecisionNotes] = useState<Record<string, string>>({})

  async function refresh() {
    setLoading(true)
    setError(null)
    try {
      const [cList, mList, vList] = await Promise.all([
        listContracts(projectId),
        listMedia(projectId),
        listVerifications(projectId),
      ])
      setContracts(cList)
      setMediaAssets(mList)
      setVerifications(vList)
      if (cList.length > 0) {
        setSelectedContract((prev) => cList.find((c) => c.id === prev?.id) ?? cList[0])
      } else {
        setSelectedContract(null)
      }
      if (mList.length > 0 && !selectedAssetId) {
        setSelectedAssetId(mList[0].id)
      }
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Failed to load rights records')
    } finally {
      setLoading(false)
    }
  }

  useEffect(() => {
    void refresh()
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [projectId])

  async function handleUploadContract(e: FormEvent) {
    e.preventDefault()
    if (!contractFile) return
    setLoading(true)
    setError(null)
    setSuccess(null)
    try {
      const fd = new FormData()
      fd.append('project_id', projectId)
      fd.append('title', title || contractFile.name)
      fd.append('confidential', String(confidential))
      fd.append('file', contractFile)
      const created = await uploadContract(fd)
      const analyzed = await analyzeContract(created.id)
      setSuccess(`Uploaded and extracted ${analyzed.clauses.length} clause(s) from "${analyzed.title}".`)
      setTitle('')
      setContractFile(null)
      await refresh()
      setSelectedContract(analyzed)
      onChanged?.()
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Contract upload/analysis failed')
    } finally {
      setLoading(false)
    }
  }

  async function handleConfirmAll(contractId: string) {
    setLoading(true)
    setError(null)
    try {
      const confirmed = await confirmContract(contractId, {
        clauses: [],
        confirm_all_remaining: true,
      })
      setSelectedContract(confirmed)
      setSuccess('Extracted clauses confirmed for rights verification.')
      await refresh()
      onChanged?.()
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Clause confirmation failed')
    } finally {
      setLoading(false)
    }
  }

  async function handleRunVerification() {
    if (!selectedAssetId) {
      setError('Select a media asset from Module 1/2 before running verification.')
      return
    }
    const targetAsset = mediaAssets.find((a) => a.id === selectedAssetId)
    setLoading(true)
    setError(null)
    setSuccess(null)
    try {
      await verifyRights({
        project_id: projectId,
        asset_id: selectedAssetId,
        territories: targetAsset?.project_metadata.territories ?? [],
        platforms: targetAsset?.project_metadata.platforms ?? [],
        publication_date: targetAsset?.project_metadata.release_date ?? null,
        commercial: Boolean(targetAsset?.project_metadata.intended_use?.commercial ?? false),
        modification_planned: Boolean(
          targetAsset?.project_metadata.intended_use?.modification_planned ?? false,
        ),
        distribution_channels:
          targetAsset?.project_metadata.intended_use?.distribution_channels ?? [],
      })
      setSuccess('Rights verification completed. Review evidence-backed flags below.')
      await refresh()
      onChanged?.()
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Verification failed')
    } finally {
      setLoading(false)
    }
  }

  async function handleFlagDecision(
    requestId: string,
    conflictId: string,
    decision: 'confirmed' | 'dismissed',
  ) {
    setLoading(true)
    setError(null)
    try {
      await submitFlagDecision(requestId, {
        conflict_id: conflictId,
        decision,
        note: decisionNotes[conflictId] ?? '',
      })
      await refresh()
      onChanged?.()
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Decision submission failed')
    } finally {
      setLoading(false)
    }
  }

  return (
    <div className="module-stack">
      <div className="two-col">
        <form className="panel-card" onSubmit={handleUploadContract}>
          <p className="eyebrow">MODULE 3A · RIGHTS DOCUMENT EXTRACTION</p>
          <h3>Upload contract, licence, or release</h3>
          <div className="form-grid">
            <label className="field">
              <span>Document title</span>
              <input
                type="text"
                value={title}
                onChange={(e) => setTitle(e.target.value)}
                placeholder="Sync Music Licence Agreement"
              />
            </label>
            <label className="field">
              <span>Rights document (PDF, DOCX, JPG, PNG, WEBP)</span>
              <input
                type="file"
                required
                accept=".pdf,.docx,.jpg,.jpeg,.png,.webp"
                onChange={(e) => setContractFile(e.target.files?.[0] ?? null)}
              />
            </label>
            <label className="check-item">
              <input
                type="checkbox"
                checked={confidential}
                onChange={(e) => setConfidential(e.target.checked)}
              />
              <span>Confidential document (blocks training-enabled cloud providers)</span>
            </label>
          </div>
          <div className="button-row">
            <button className="primary-button" type="submit" disabled={loading}>
              {loading ? 'Extracting clauses...' : 'Upload & extract clauses'}
            </button>
          </div>
        </form>

        <div className="panel-card">
          <p className="eyebrow">MODULE 3B · RIGHTS VERIFICATION</p>
          <h3>Verify media inventory against confirmed clauses</h3>
          <p className="muted-copy">
            Only human-confirmed clauses are evaluated. Findings raise flags with source page/span
            evidence for human review — never legal advice.
          </p>
          <div className="form-grid">
            <label className="field">
              <span>Target media asset</span>
              <select
                value={selectedAssetId}
                onChange={(e) => setSelectedAssetId(e.target.value)}
              >
                <option value="">Select processed media asset...</option>
                {mediaAssets.map((m) => (
                  <option key={m.id} value={m.id}>
                    {m.project_metadata.title ?? m.filename} ({m.file_type})
                  </option>
                ))}
              </select>
            </label>
          </div>
          <div className="button-row">
            <button
              className="primary-button"
              type="button"
              disabled={loading || !selectedAssetId}
              onClick={() => void handleRunVerification()}
            >
              Run rights verification
            </button>
          </div>
        </div>
      </div>

      {error && <p className="alert-error">{error}</p>}
      {success && <p className="alert-success">{success}</p>}

      <div className="panel-card">
        <div className="panel-header">
          <div>
            <p className="eyebrow">EXTRACTED CLAUSES &amp; HUMAN CONFIRMATION</p>
            <h3>Contracts ({contracts.length})</h3>
          </div>
          {selectedContract && selectedContract.status !== 'confirmed' && (
            <button
              type="button"
              className="primary-button"
              disabled={loading}
              onClick={() => void handleConfirmAll(selectedContract.id)}
            >
              Confirm all extracted clauses
            </button>
          )}
        </div>

        {contracts.length === 0 ? (
          <p className="empty-state">No contracts uploaded yet.</p>
        ) : (
          <div className="split-list">
            <div className="item-list">
              {contracts.map((c) => (
                <button
                  type="button"
                  key={c.id}
                  className={`list-item ${selectedContract?.id === c.id ? 'selected' : ''}`}
                  onClick={() => setSelectedContract(c)}
                >
                  <strong>{c.title}</strong>
                  <span>
                    {c.document_type} · {c.status} · {c.clauses.length} clause(s)
                  </span>
                </button>
              ))}
            </div>

            {selectedContract && (
              <div className="detail-pane">
                <p className="muted-copy">
                  Extraction: <strong>{selectedContract.extraction_method ?? 'local'}</strong> ·
                  Provider: <strong>{selectedContract.audit.provider}</strong> (
                  {selectedContract.audit.model})
                  {selectedContract.audit.degraded && (
                    <span className="badge badge-warn">Degraded mode</span>
                  )}
                </p>
                <div className="table-wrap">
                  <table>
                    <thead>
                      <tr>
                        <th>Page</th>
                        <th>Type</th>
                        <th>Territory</th>
                        <th>Dates</th>
                        <th>Commercial / Mod</th>
                        <th>Source Span</th>
                        <th>Review</th>
                      </tr>
                    </thead>
                    <tbody>
                      {selectedContract.clauses.map((cl) => (
                        <tr key={cl.clause_id}>
                          <td>p.{cl.source_page}</td>
                          <td>{cl.clause_type}</td>
                          <td>{cl.territory ?? '—'}</td>
                          <td>
                            {cl.start_date ?? '?'} → {cl.end_date ?? '?'}
                          </td>
                          <td>
                            {cl.commercial_rights === null
                              ? '?'
                              : cl.commercial_rights
                                ? 'Comm: Yes'
                                : 'Comm: No'}{' '}
                            /{' '}
                            {cl.modification_rights === null
                              ? '?'
                              : cl.modification_rights
                                ? 'Mod: Yes'
                                : 'Mod: No'}
                          </td>
                          <td className="span-cell">{cl.text_span}</td>
                          <td>
                            <span
                              className={`badge ${
                                cl.review_status === 'confirmed' ? 'badge-sage' : 'badge-warn'
                              }`}
                            >
                              {cl.review_status}
                            </span>
                          </td>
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

      <div className="panel-card">
        <p className="eyebrow">HUMAN REVIEW WORKFLOW (&le; 3 ACTIONS PER FLAG)</p>
        <h3>Verification results &amp; flags ({verifications.length})</h3>
        {verifications.length === 0 ? (
          <p className="empty-state">Run rights verification above to inspect clearance flags.</p>
        ) : (
          verifications.map((ver) => (
            <div key={ver.request_id} className="verification-block">
              <div className="panel-header">
                <div>
                  <h4>Overall status: {ver.overall_status}</h4>
                  <p className="muted-copy">{ver.explanation}</p>
                </div>
                <span className="badge">
                  {ver.audit.provider} / {ver.audit.model}
                  {ver.audit.degraded ? ' (degraded)' : ''}
                </span>
              </div>
              <p className="notice-inline">{ver.decision_support_notice}</p>

              <div className="flags-grid">
                {ver.flags.map((flg) => (
                  <article key={flg.flag_id} className="flag-card">
                    <div className="flag-top">
                      <span className="badge badge-warn">
                        {flg.severity.toUpperCase()} · {flg.flag_type}
                      </span>
                      <span
                        className={`badge ${
                          flg.status === 'confirmed'
                            ? 'badge-sage'
                            : flg.status === 'dismissed'
                              ? ''
                              : 'badge-warn'
                        }`}
                      >
                        {flg.status}
                      </span>
                    </div>
                    <p>{flg.explanation}</p>
                    <p className="evidence-quote">
                      <strong>Evidence:</strong>{' '}
                      {flg.evidence.page ? `Page ${flg.evidence.page} · ` : ''}
                      {flg.evidence.media_timestamp ? `Media ${flg.evidence.media_timestamp} · ` : ''}
                      {flg.evidence.span ?? 'No span'}
                    </p>
                    {flg.reviewer && (
                      <p className="muted-copy">
                        Reviewed by <strong>{flg.reviewer}</strong>
                        {flg.decision_note ? ` — "${flg.decision_note}"` : ''}
                      </p>
                    )}
                    <div className="flag-actions">
                      <input
                        type="text"
                        placeholder="Optional reviewer note"
                        value={decisionNotes[flg.flag_id] ?? ''}
                        onChange={(e) =>
                          setDecisionNotes((prev) => ({ ...prev, [flg.flag_id]: e.target.value }))
                        }
                      />
                      <button
                        type="button"
                        className="primary-button"
                        disabled={loading}
                        onClick={() =>
                          void handleFlagDecision(ver.request_id, flg.flag_id, 'confirmed')
                        }
                      >
                        Confirm flag
                      </button>
                      <button
                        type="button"
                        className="secondary-button"
                        disabled={loading}
                        onClick={() =>
                          void handleFlagDecision(ver.request_id, flg.flag_id, 'dismissed')
                        }
                      >
                        Dismiss
                      </button>
                    </div>
                  </article>
                ))}
              </div>
            </div>
          ))
        )}
      </div>
    </div>
  )
}
