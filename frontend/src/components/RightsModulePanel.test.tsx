import '@testing-library/jest-dom/vitest'
import { cleanup, fireEvent, render, screen, waitFor } from '@testing-library/react'
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import {
  analyzeContract,
  confirmContract,
  listContracts,
  listMedia,
  listVerifications,
  retryContractKbSync,
  submitFlagDecision,
  uploadContract,
  verifyRights,
  type ContractRecord,
} from '../lib/api'
import { RightsModulePanel } from './RightsModulePanel'

vi.mock('../lib/api', () => ({
  analyzeContract: vi.fn(),
  confirmContract: vi.fn(),
  listContracts: vi.fn(),
  listMedia: vi.fn(),
  listVerifications: vi.fn(),
  retryContractKbSync: vi.fn(),
  submitFlagDecision: vi.fn(),
  uploadContract: vi.fn(),
  verifyRights: vi.fn(),
}))

const contract = {
  id: 'contract-1',
  project_id: 'project-1',
  title: 'Sample licence',
  filename: 'licence.pdf',
  document_type: 'licence',
  extraction_method: 'local',
  page_count: 1,
  confidential: true,
  status: 'extracted_pending_review',
  parties: [],
  kb_sync_status: 'pending_review',
  kb_sync_error: null,
  kb_synced_at: null,
  extracted_text_preview: '',
  clauses: [
    {
      clause_id: 'clause-1',
      document_id: 'contract-1',
      clause_type: 'territory',
      clause_text: 'Worldwide use',
      parties: ['Studio'],
      owner: 'Studio',
      licence_type: 'sync',
      territory: 'Worldwide',
      duration: null,
      start_date: null,
      end_date: null,
      exclusivity: null,
      permitted_media: ['video'],
      commercial_rights: true,
      modification_rights: null,
      attribution: null,
      restrictions: null,
      renewal_termination: null,
      source_page: 1,
      text_span: 'Worldwide use',
      extraction_confidence: 0.9,
      review_status: 'extracted',
      provider: 'local',
      model: 'test',
      degraded: false,
    },
  ],
  audit: { provider: 'local', model: 'test', host: 'localhost', degraded: false },
  created_at: '2026-01-01T00:00:00Z',
} satisfies ContractRecord

beforeEach(() => {
  vi.clearAllMocks()
  vi.mocked(listMedia).mockResolvedValue([])
  vi.mocked(listVerifications).mockResolvedValue([])
})
afterEach(() => cleanup())

describe('RightsModulePanel contract review', () => {
  it('hides contract review actions from producer-role users', async () => {
    vi.mocked(listContracts).mockResolvedValue([contract])
    render(<RightsModulePanel projectId="project-1" userRole="producer" />)

    await screen.findByText('Sample licence')
    expect(screen.queryByText('Review or correct')).not.toBeInTheDocument()
    expect(screen.queryByRole('button', { name: 'Confirm all extracted clauses' })).not.toBeInTheDocument()
    expect(screen.queryByRole('button', { name: 'Confirm clause' })).not.toBeInTheDocument()
  })

  it('submits reviewer corrections and displays Knowledge Base sync status', async () => {
    const updated = {
      ...contract,
      status: 'confirmed',
      kb_sync_status: 'synced',
      clauses: [
        {
          ...contract.clauses[0],
          territory: 'Canada',
          review_status: 'corrected',
        },
      ],
    } satisfies ContractRecord
    vi.mocked(listContracts).mockResolvedValueOnce([contract]).mockResolvedValueOnce([updated])
    vi.mocked(confirmContract).mockResolvedValue(updated)

    render(<RightsModulePanel projectId="project-1" userRole="rights_officer" />)
    await screen.findByText('Sample licence')
    fireEvent.click(screen.getByText('Review or correct'))
    fireEvent.change(screen.getByLabelText('Territory'), { target: { value: 'Canada' } })
    fireEvent.click(screen.getByRole('button', { name: 'Save corrections & approve clause' }))

    await waitFor(() => {
      expect(confirmContract).toHaveBeenCalledWith('contract-1', {
        clauses: [
          expect.objectContaining({
            clause_id: 'clause-1',
            review_status: 'corrected',
            territory: 'Canada',
            parties: ['Studio'],
            text_span: 'Worldwide use',
          }),
        ],
        confirm_all_remaining: false,
      })
    })
    expect(await screen.findByText(/Approved clauses are synchronized/)).toBeInTheDocument()
    expect(analyzeContract).not.toHaveBeenCalled()
    expect(uploadContract).not.toHaveBeenCalled()
    expect(retryContractKbSync).not.toHaveBeenCalled()
    expect(submitFlagDecision).not.toHaveBeenCalled()
    expect(verifyRights).not.toHaveBeenCalled()
  })
})
