import { useCallback, useEffect, useState, type FormEvent } from 'react'
import {
  downloadReportFile,
  generateReport,
  getAdminProviders,
  getProjectHistory,
  listAdminUsers,
  listReports,
  overrideAdminProvider,
  probeAdminProviders,
  updateAdminUser,
  type CapabilityHealth,
  type ProjectHistory,
  type ReportItem,
  type SystemHealth,
  type UserProfile,
  type UserRole,
} from '../lib/api'

interface ReportsSystemPanelProps {
  projectId: string
  user: UserProfile | null
  health: SystemHealth | null
  onRefreshHealth: () => void
}

export function ReportsSystemPanel({
  projectId,
  user,
  health,
  onRefreshHealth,
}: ReportsSystemPanelProps) {
  const [reports, setReports] = useState<ReportItem[]>([])
  const [history, setHistory] = useState<ProjectHistory | null>(null)
  const [reportType, setReportType] = useState<'rights' | 'audience' | 'combined'>('combined')
  const [format, setFormat] = useState<'pdf' | 'docx'>('pdf')
  const [title, setTitle] = useState('')
  const [loading, setLoading] = useState(false)
  const [error, setError] = useState<string | null>(null)
  const [success, setSuccess] = useState<string | null>(null)

  const [adminCaps, setAdminCaps] = useState<CapabilityHealth[]>([])
  const [adminUsers, setAdminUsers] = useState<UserProfile[]>([])
  const [probeResults, setProbeResults] = useState<
    Array<{ capability: string; provider: string; model: string; healthy: boolean; detail: string }>
  >([])
  const userRole = user?.role

  const refresh = useCallback(async () => {
    setError(null)
    try {
      const [repList, hist] = await Promise.all([
        listReports(projectId),
        getProjectHistory(projectId),
      ])
      setReports(repList)
      setHistory(hist)
      if (userRole === 'admin') {
        const [prov, usersRes] = await Promise.all([getAdminProviders(), listAdminUsers()])
        setAdminCaps(prov.capabilities)
        setAdminUsers(usersRes.items)
      }
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Failed to load reports')
    }
  }, [projectId, userRole])

  useEffect(() => {
    void Promise.resolve().then(refresh)
  }, [refresh])

  async function handleGenerate(e: FormEvent) {
    e.preventDefault()
    setLoading(true)
    setError(null)
    setSuccess(null)
    try {
      const rep = await generateReport({
        project_id: projectId,
        report_type: reportType,
        format,
        title: title.trim() || undefined,
      })
      setSuccess(`Generated ${rep.format.toUpperCase()} report "${rep.title}".`)
      setTitle('')
      await refresh()
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Report generation failed')
    } finally {
      setLoading(false)
    }
  }

  async function handleProbe() {
    setLoading(true)
    setError(null)
    try {
      const res = await probeAdminProviders()
      setProbeResults(res.results)
      onRefreshHealth()
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Provider probe failed')
    } finally {
      setLoading(false)
    }
  }

  async function handleToggleProvider(cap: string, providerName: string, currentlyEnabled: boolean) {
    setLoading(true)
    try {
      await overrideAdminProvider(cap, {
        disable_providers: currentlyEnabled ? [providerName] : [],
        enable_providers: currentlyEnabled ? [] : [providerName],
      })
      await refresh()
      onRefreshHealth()
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Provider override failed')
    } finally {
      setLoading(false)
    }
  }

  async function handleRoleChange(userId: string, role: UserRole) {
    try {
      await updateAdminUser(userId, { role })
      await refresh()
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Role update failed')
    }
  }

  return (
    <div className="module-stack">
      <div className="two-col">
        <form className="panel-card" onSubmit={handleGenerate}>
          <p className="eyebrow">MODULE 6 · PDF &amp; DOCX REPORT EXPORT</p>
          <h3>Generate review-ready report</h3>
          <p className="muted-copy">
            Includes decision-support non-legal-advice disclaimer, cited evidence, and provider/model
            audit appendix.
          </p>
          <div className="form-grid">
            <label className="field">
              <span>Report title (optional)</span>
              <input
                type="text"
                value={title}
                onChange={(e) => setTitle(e.target.value)}
                placeholder="Pre-Publication Clearance & Audience Summary"
              />
            </label>
            <div className="inline-fields">
              <label className="field">
                <span>Report scope</span>
                <select
                  value={reportType}
                  onChange={(e) =>
                    setReportType(e.target.value as 'rights' | 'audience' | 'combined')
                  }
                >
                  <option value="combined">Combined (Rights + Audience)</option>
                  <option value="rights">Rights Clearance Report</option>
                  <option value="audience">Audience Insights Report</option>
                </select>
              </label>
              <label className="field">
                <span>Export format</span>
                <select value={format} onChange={(e) => setFormat(e.target.value as 'pdf' | 'docx')}>
                  <option value="pdf">PDF (ReportLab)</option>
                  <option value="docx">Word DOCX</option>
                </select>
              </label>
            </div>
          </div>
          <div className="button-row">
            <button className="primary-button" type="submit" disabled={loading}>
              {loading ? 'Generating...' : 'Generate & store report'}
            </button>
          </div>
        </form>

        <div className="panel-card">
          <p className="eyebrow">STORED REPORTS &amp; AUDIT TRAIL</p>
          <h3>Available downloads ({reports.length})</h3>
          {reports.length === 0 ? (
            <p className="empty-state">No reports generated for this project yet.</p>
          ) : (
            <ul className="compact-list">
              {reports.map((rep) => (
                <li key={rep.id} className="report-row">
                  <div>
                    <strong>{rep.title}</strong>
                    <div className="muted-copy">
                      {rep.format.toUpperCase()} · {rep.audit.provider}/{rep.audit.model}
                      {rep.audit.degraded ? ' (degraded)' : ''}
                    </div>
                  </div>
                  <button
                    type="button"
                    className="secondary-button"
                    onClick={() =>
                      void downloadReportFile(
                        rep.id,
                        `${rep.title.replace(/\s+/g, '_')}.${rep.format}`,
                      )
                    }
                  >
                    Download
                  </button>
                </li>
              ))}
            </ul>
          )}
        </div>
      </div>

      {error && <p className="alert-error">{error}</p>}
      {success && <p className="alert-success">{success}</p>}

      {history && (
        <div className="panel-card">
          <p className="eyebrow">PROJECT ANALYSIS HISTORY (FR-M6-10)</p>
          <h3>Recent tasks &amp; executions ({history.tasks.length})</h3>
          {history.tasks.length === 0 ? (
            <p className="empty-state">No analysis tasks recorded yet.</p>
          ) : (
            <div className="table-wrap">
              <table>
                <thead>
                  <tr>
                    <th>Task Type</th>
                    <th>Status</th>
                    <th>Progress</th>
                    <th>Summary</th>
                  </tr>
                </thead>
                <tbody>
                  {history.tasks.slice(0, 10).map((t) => (
                    <tr key={t.id}>
                      <td>{t.task_type}</td>
                      <td>
                        <span className="badge">{t.status}</span>
                      </td>
                      <td>{t.progress}%</td>
                      <td>{t.status_message ?? '—'}</td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          )}
        </div>
      )}

      <div className="panel-card">
        <div className="panel-header">
          <div>
            <p className="eyebrow">SYSTEM HEALTH &amp; PROVIDER ROUTER</p>
            <h3>Subsystems &amp; failover readiness</h3>
          </div>
          <button type="button" className="secondary-button" onClick={onRefreshHealth}>
            Refresh health
          </button>
        </div>

        <div className="kv-grid">
          {(health?.subsystems ?? []).map((sub) => (
            <div key={sub.name}>
              <span>{sub.name}</span>
              <strong>
                {sub.status} · {sub.detail}
              </strong>
            </div>
          ))}
        </div>

        {(health?.capabilities ?? []).length > 0 && (
          <div className="table-wrap">
            <table>
              <thead>
                <tr>
                  <th>Capability</th>
                  <th>Active Provider</th>
                  <th>Mode</th>
                  <th>Chain</th>
                </tr>
              </thead>
              <tbody>
                {(health?.capabilities ?? []).map((cap) => (
                  <tr key={cap.capability}>
                    <td>{cap.capability}</td>
                    <td>{cap.active_provider ?? 'None configured'}</td>
                    <td>
                      <span className={`badge ${cap.degraded ? 'badge-warn' : 'badge-sage'}`}>
                        {cap.degraded ? 'Degraded / Local' : 'Normal'}
                      </span>
                    </td>
                    <td>{cap.providers.map((p) => p.name).join(' → ')}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        )}
      </div>

      {user?.role === 'admin' && (
        <div className="panel-card">
          <div className="panel-header">
            <div>
              <p className="eyebrow">ADMINISTRATION (FR-G-11, IT-01)</p>
              <h3>Provider overrides &amp; user RBAC</h3>
            </div>
            <button type="button" className="primary-button" onClick={() => void handleProbe()}>
              Probe all providers (IT-01)
            </button>
          </div>

          {probeResults.length > 0 && (
            <div className="table-wrap">
              <table>
                <thead>
                  <tr>
                    <th>Capability</th>
                    <th>Provider</th>
                    <th>Status</th>
                    <th>Detail</th>
                  </tr>
                </thead>
                <tbody>
                  {probeResults.map((pr) => (
                    <tr key={`${pr.capability}-${pr.provider}`}>
                      <td>{pr.capability}</td>
                      <td>{pr.provider}</td>
                      <td>
                        <span className={`badge ${pr.healthy ? 'badge-sage' : 'badge-warn'}`}>
                          {pr.healthy ? 'OK' : 'Unavailable'}
                        </span>
                      </td>
                      <td>{pr.detail}</td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          )}

          {adminCaps.map((cap) => (
            <div key={cap.capability} className="admin-cap-block">
              <h5>{cap.capability}</h5>
              <div className="chip-row">
                {cap.providers.map((p) => (
                  <button
                    type="button"
                    key={p.name}
                    className={`chip-toggle ${p.enabled ? 'on' : 'off'}`}
                    onClick={() => void handleToggleProvider(cap.capability, p.name, p.enabled)}
                  >
                    {p.name} ({p.enabled ? 'enabled' : 'disabled'} · reqs={p.requests_today})
                  </button>
                ))}
              </div>
            </div>
          ))}

          <h5>Platform Users ({adminUsers.length})</h5>
          <div className="table-wrap">
            <table>
              <thead>
                <tr>
                  <th>Name</th>
                  <th>Email</th>
                  <th>Role</th>
                  <th>Active</th>
                </tr>
              </thead>
              <tbody>
                {adminUsers.map((u) => (
                  <tr key={u.id}>
                    <td>{u.full_name}</td>
                    <td>{u.email}</td>
                    <td>
                      <select
                        value={u.role}
                        onChange={(e) => void handleRoleChange(u.id, e.target.value as UserRole)}
                      >
                        <option value="producer">producer</option>
                        <option value="rights_officer">rights_officer</option>
                        <option value="audience_analyst">audience_analyst</option>
                        <option value="admin">admin</option>
                      </select>
                    </td>
                    <td>{u.is_active ? 'Active' : 'Disabled'}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        </div>
      )}
    </div>
  )
}
