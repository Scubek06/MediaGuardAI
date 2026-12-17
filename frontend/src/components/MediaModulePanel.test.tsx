import '@testing-library/jest-dom/vitest'
import { cleanup, fireEvent, render, screen } from '@testing-library/react'
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import { MemoryRouter, Route, Routes, useLocation } from 'react-router-dom'
import {
  getMediaAsset,
  getMediaSimilarity,
  listMedia,
  listReferenceAssets,
  type MediaAsset,
} from '../lib/api'
import { MediaModulePanel } from './MediaModulePanel'
import { NotificationProvider } from './NotificationProvider'

vi.mock('../lib/api', () => ({
  getMediaAsset: vi.fn(),
  getMediaSimilarity: vi.fn(),
  getTaskStatus: vi.fn(),
  listMedia: vi.fn(),
  listReferenceAssets: vi.fn(),
  processMedia: vi.fn(),
  uploadMedia: vi.fn(),
  uploadReferenceAsset: vi.fn(),
}))

const asset: MediaAsset = {
  id: 'media-1',
  project_id: 'project-1',
  filename: 'campaign.mp4',
  file_type: 'mp4',
  mime_type: 'video/mp4',
  file_path: 'projects/project-1/campaign.mp4',
  source_url: null,
  checksum_sha256: 'checksum',
  file_size_bytes: 10,
  confidential: false,
  status: 'completed',
  technical_metadata: {},
  content_profile: {},
  project_metadata: { title: 'Campaign video' },
  transcripts: [],
  scenes: [],
  similarity_matches: [],
  audit: { provider: 'local', model: 'test', host: 'localhost', degraded: false },
  task_id: null,
  created_at: '2026-01-01T00:00:00Z',
}

function NavigationTarget() {
  const location = useLocation()
  const state = location.state as { focusAssetId?: string } | null
  return <p>Rights asset: {state?.focusAssetId ?? 'missing'}</p>
}

describe('MediaModulePanel workflow navigation', () => {
  beforeEach(() => {
    vi.clearAllMocks()
    vi.mocked(listMedia).mockResolvedValue([asset])
    vi.mocked(listReferenceAssets).mockResolvedValue([])
    vi.mocked(getMediaAsset).mockResolvedValue(asset)
    vi.mocked(getMediaSimilarity).mockResolvedValue({
      asset_id: asset.id,
      disclaimer: 'Indicator only.',
      matches: [],
    })
  })

  afterEach(() => cleanup())

  it('opens rights verification with the selected media asset in project context', async () => {
    render(
      <MemoryRouter initialEntries={['/projects/project-1/media']}>
        <NotificationProvider>
          <Routes>
            <Route path="/projects/:projectId/media" element={<MediaModulePanel projectId="project-1" />} />
            <Route path="/projects/:projectId/rights" element={<NavigationTarget />} />
          </Routes>
        </NotificationProvider>
      </MemoryRouter>,
    )

    fireEvent.click(await screen.findByRole('link', { name: 'Verify rights' }))

    expect(await screen.findByText('Rights asset: media-1')).toBeInTheDocument()
  })
})
