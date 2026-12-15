import { useEffect, useState, type FormEvent } from 'react'
import {
  listMedia,
  listReferenceAssets,
  processMedia,
  uploadMedia,
  uploadReferenceAsset,
  type MediaAsset,
  type ReferenceAsset,
} from '../lib/api'

interface MediaModulePanelProps {
  projectId: string
  onChanged?: () => void
}

export function MediaModulePanel({ projectId, onChanged }: MediaModulePanelProps) {
  const [assets, setAssets] = useState<MediaAsset[]>([])
  const [references, setReferences] = useState<ReferenceAsset[]>([])
  const [selectedAsset, setSelectedAsset] = useState<MediaAsset | null>(null)
  const [loading, setLoading] = useState(false)
  const [submitting, setSubmitting] = useState(false)
  const [error, setError] = useState<string | null>(null)
  const [success, setSuccess] = useState<string | null>(null)

  const [title, setTitle] = useState('')
  const [producer, setProducer] = useState('')
  const [territories, setTerritories] = useState('IN, US')
  const [platforms, setPlatforms] = useState('YouTube, Web')
  const [releaseDate, setReleaseDate] = useState('')
  const [usePeriod, setUsePeriod] = useState('2026-2028')
  const [commercial, setCommercial] = useState(true)
  const [modificationPlanned, setModificationPlanned] = useState(false)
  const [confidential, setConfidential] = useState(false)
  const [sourceUrl, setSourceUrl] = useState('')
  const [mediaFile, setMediaFile] = useState<File | null>(null)

  const [refName, setRefName] = useState('')
  const [refFile, setRefFile] = useState<File | null>(null)

  async function refresh() {
    setLoading(true)
    setError(null)
    try {
      const [mList, rList] = await Promise.all([
        listMedia(projectId),
        listReferenceAssets(projectId),
      ])
      setAssets(mList)
      setReferences(rList)
      if (mList.length > 0) {
        setSelectedAsset((prev) => mList.find((a) => a.id === prev?.id) ?? mList[0])
      } else {
        setSelectedAsset(null)
      }
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Failed to load media assets')
    } finally {
      setLoading(false)
    }
  }

  useEffect(() => {
    void refresh()
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [projectId])

  async function handleMediaUpload(e: FormEvent) {
    e.preventDefault()
    setSubmitting(true)
    setError(null)
    setSuccess(null)
    try {
      const fd = new FormData()
      fd.append('project_id', projectId)
      fd.append('title', title)
      if (producer) fd.append('producer', producer)
      fd.append('territories', territories)
      fd.append('platforms', platforms)
      if (releaseDate) fd.append('release_date', releaseDate)
      if (usePeriod) fd.append('intended_use_period', usePeriod)
      fd.append('commercial', String(commercial))
      fd.append('modification_planned', String(modificationPlanned))
      fd.append('distribution_channels', platforms)
      fd.append('confidential', String(confidential))
      fd.append('auto_process', 'true')
      if (mediaFile) fd.append('file', mediaFile)
      if (sourceUrl.trim()) fd.append('source_url', sourceUrl.trim())

      const created = await uploadMedia(fd)
      setSuccess(`Ingested and processed "${created.project_metadata.title ?? created.filename}".`)
      setTitle('')
      setMediaFile(null)
      setSourceUrl('')
      await refresh()
      setSelectedAsset(created)
      onChanged?.()
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Media upload failed')
    } finally {
      setSubmitting(false)
    }
  }

  async function handleReferenceUpload(e: FormEvent) {
    e.preventDefault()
    if (!refFile) return
    setSubmitting(true)
    setError(null)
    setSuccess(null)
    try {
      const fd = new FormData()
      fd.append('project_id', projectId)
      fd.append('name', refName || refFile.name)
      fd.append('file', refFile)
      await uploadReferenceAsset(fd)
      setRefName('')
      setRefFile(null)
      setSuccess('Reference asset indexed for similarity indicator checks.')
      await refresh()
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Reference upload failed')
    } finally {
      setSubmitting(false)
    }
  }

  async function handleReprocess(assetId: string) {
    setSubmitting(true)
    setError(null)
    try {
      const updated = await processMedia(assetId)
      setSelectedAsset(updated)
      setSuccess('Media processing pipeline re-run completed.')
      await refresh()
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Processing failed')
    } finally {
      setSubmitting(false)
    }
  }

  return (
    <div className="module-stack">
      <div className="two-col">
        <form className="panel-card" onSubmit={handleMediaUpload}>
          <p className="eyebrow">MODULE 1 · CONTENT INPUT &amp; METADATA</p>
          <h3>Upload media or public video URL</h3>
          <div className="form-grid">
            <label className="field">
              <span>Content title *</span>
              <input
                type="text"
                required
                value={title}
                onChange={(e) => setTitle(e.target.value)}
                placeholder="Launch Teaser Cut v2"
              />
            </label>
            <label className="field">
              <span>Producer / Editor</span>
              <input
                type="text"
                value={producer}
                onChange={(e) => setProducer(e.target.value)}
                placeholder="Studio Media Team"
              />
            </label>
            <label className="field">
              <span>Intended territories (comma-separated)</span>
              <input
                type="text"
                value={territories}
                onChange={(e) => setTerritories(e.target.value)}
              />
            </label>
            <label className="field">
              <span>Distribution platforms</span>
              <input
                type="text"
                value={platforms}
                onChange={(e) => setPlatforms(e.target.value)}
              />
            </label>
            <div className="inline-fields">
              <label className="field">
                <span>Target release date</span>
                <input
                  type="date"
                  value={releaseDate}
                  onChange={(e) => setReleaseDate(e.target.value)}
                />
              </label>
              <label className="field">
                <span>Intended use period</span>
                <input
                  type="text"
                  value={usePeriod}
                  onChange={(e) => setUsePeriod(e.target.value)}
                />
              </label>
            </div>
            <label className="field">
              <span>Media file (MP4, MOV, MKV, WebM, AVI, JPG, PNG, WEBP, MP3, WAV)</span>
              <input
                type="file"
                accept=".mp4,.mov,.mkv,.webm,.avi,.jpg,.jpeg,.png,.webp,.mp3,.wav"
                onChange={(e) => setMediaFile(e.target.files?.[0] ?? null)}
              />
            </label>
            <label className="field">
              <span>Or public video URL</span>
              <input
                type="url"
                value={sourceUrl}
                onChange={(e) => setSourceUrl(e.target.value)}
                placeholder="https://www.youtube.com/watch?v=..."
              />
            </label>
            <div className="checkbox-row">
              <label className="check-item">
                <input
                  type="checkbox"
                  checked={commercial}
                  onChange={(e) => setCommercial(e.target.checked)}
                />
                <span>Commercial use</span>
              </label>
              <label className="check-item">
                <input
                  type="checkbox"
                  checked={modificationPlanned}
                  onChange={(e) => setModificationPlanned(e.target.checked)}
                />
                <span>Modification planned</span>
              </label>
              <label className="check-item">
                <input
                  type="checkbox"
                  checked={confidential}
                  onChange={(e) => setConfidential(e.target.checked)}
                />
                <span>Confidential (local/opt-out providers only)</span>
              </label>
            </div>
          </div>
          {error && <p className="alert-error">{error}</p>}
          {success && <p className="alert-success">{success}</p>}
          <div className="button-row">
            <button className="primary-button" type="submit" disabled={submitting}>
              {submitting ? 'Processing media...' : 'Ingest & analyze media'}
            </button>
          </div>
        </form>

        <form className="panel-card" onSubmit={handleReferenceUpload}>
          <p className="eyebrow">MODULE 2 · REFERENCE SIMILARITY</p>
          <h3>Reference assets (indicator only)</h3>
          <p className="muted-copy">
            Upload reference images or audio tracks for perceptual hashing and fingerprint checks.
            Matches are review indicators only, never proof of ownership or infringement.
          </p>
          <div className="form-grid">
            <label className="field">
              <span>Reference label</span>
              <input
                type="text"
                value={refName}
                onChange={(e) => setRefName(e.target.value)}
                placeholder="Brand watermark or stock track"
              />
            </label>
            <label className="field">
              <span>Reference image or audio</span>
              <input
                type="file"
                required
                accept=".jpg,.jpeg,.png,.webp,.mp3,.wav"
                onChange={(e) => setRefFile(e.target.files?.[0] ?? null)}
              />
            </label>
          </div>
          <div className="button-row">
            <button className="secondary-button" type="submit" disabled={submitting}>
              Add reference asset
            </button>
          </div>
          {references.length > 0 && (
            <ul className="compact-list">
              {references.map((r) => (
                <li key={r.id}>
                  <strong>{r.name}</strong> ({r.asset_type}) ·{' '}
                  <code>{r.perceptual_hash?.slice(0, 12) ?? r.audio_fingerprint?.slice(0, 14)}</code>
                </li>
              ))}
            </ul>
          )}
        </form>
      </div>

      <div className="panel-card">
        <div className="panel-header">
          <div>
            <p className="eyebrow">PROCESSED MEDIA INVENTORY</p>
            <h3>Project assets ({assets.length})</h3>
          </div>
          {loading && <span className="badge">Loading...</span>}
        </div>

        {assets.length === 0 ? (
          <p className="empty-state">No media assets uploaded for this project yet.</p>
        ) : (
          <div className="split-list">
            <div className="item-list">
              {assets.map((a) => (
                <button
                  type="button"
                  key={a.id}
                  className={`list-item ${selectedAsset?.id === a.id ? 'selected' : ''}`}
                  onClick={() => setSelectedAsset(a)}
                >
                  <strong>{a.project_metadata.title ?? a.filename}</strong>
                  <span>
                    {a.file_type.toUpperCase()} · {a.status} ·{' '}
                    {a.confidential ? 'Confidential' : 'Standard'}
                  </span>
                </button>
              ))}
            </div>

            {selectedAsset && (
              <div className="detail-pane">
                <div className="panel-header">
                  <div>
                    <h4>{selectedAsset.project_metadata.title ?? selectedAsset.filename}</h4>
                    <p className="muted-copy">
                      Provider: <strong>{selectedAsset.audit.provider}</strong> ({selectedAsset.audit.model})
                      {selectedAsset.audit.degraded && (
                        <span className="badge badge-warn">Degraded mode</span>
                      )}
                    </p>
                  </div>
                  <button
                    type="button"
                    className="secondary-button"
                    disabled={submitting}
                    onClick={() => void handleReprocess(selectedAsset.id)}
                  >
                    Re-run Module 2
                  </button>
                </div>

                <p className="summary-box">
                  {selectedAsset.content_profile.summary ?? 'Content profile generated.'}
                </p>

                <div className="kv-grid">
                  <div>
                    <span>Duration</span>
                    <strong>
                      {String(selectedAsset.technical_metadata.duration_seconds ?? 'N/A')} s
                    </strong>
                  </div>
                  <div>
                    <span>Resolution</span>
                    <strong>{String(selectedAsset.technical_metadata.resolution ?? 'N/A')}</strong>
                  </div>
                  <div>
                    <span>Codec</span>
                    <strong>{String(selectedAsset.technical_metadata.codec ?? 'N/A')}</strong>
                  </div>
                  <div>
                    <span>Territories</span>
                    <strong>
                      {(selectedAsset.project_metadata.territories ?? []).join(', ') || 'None'}
                    </strong>
                  </div>
                </div>

                <h5>Detected Elements Needing Review</h5>
                <div className="table-wrap">
                  <table>
                    <thead>
                      <tr>
                        <th>Type</th>
                        <th>Window</th>
                        <th>Source</th>
                        <th>Description</th>
                        <th>Confidence</th>
                      </tr>
                    </thead>
                    <tbody>
                      {(selectedAsset.content_profile.detected_elements ?? []).map((el) => (
                        <tr key={el.asset_id}>
                          <td>
                            <span className="badge">{el.asset_type}</span>
                          </td>
                          <td>{el.timestamp_range ?? '—'}</td>
                          <td>{el.source_module}</td>
                          <td>{el.description}</td>
                          <td>{Math.round(el.confidence * 100)}%</td>
                        </tr>
                      ))}
                    </tbody>
                  </table>
                </div>

                {selectedAsset.transcripts.length > 0 && (
                  <>
                    <h5>Timestamped Transcript</h5>
                    <ul className="compact-list">
                      {selectedAsset.transcripts.map((t) => (
                        <li key={t.id}>
                          <code>
                            [{t.start_seconds.toFixed(1)}s–{t.end_seconds.toFixed(1)}s]
                          </code>{' '}
                          {t.text}{' '}
                          <span className="badge">
                            {t.provider}
                            {t.degraded ? ' (degraded)' : ''}
                          </span>
                        </li>
                      ))}
                    </ul>
                  </>
                )}

                {selectedAsset.similarity_matches.length > 0 && (
                  <div className="notice-inline">
                    <strong>Similarity Indicators (Review Only):</strong>
                    <ul>
                      {selectedAsset.similarity_matches.map((m) => (
                        <li key={m.id}>
                          Ref <code>{m.reference_asset_id.slice(0, 8)}</code> · Score{' '}
                          <strong>{Math.round(m.score * 100)}%</strong> ({m.method}) — {m.disclaimer}
                        </li>
                      ))}
                    </ul>
                  </div>
                )}
              </div>
            )}
          </div>
        )}
      </div>
    </div>
  )
}
