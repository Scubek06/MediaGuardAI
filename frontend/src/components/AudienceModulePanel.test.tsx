import '@testing-library/jest-dom/vitest'
import { cleanup, fireEvent, render, screen } from '@testing-library/react'
import { MemoryRouter } from 'react-router-dom'
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import { analyzeAudienceFile, analyzeAudienceJson, listAudienceInsights, type AudienceInsight } from '../lib/api'
import { AudienceModulePanel } from './AudienceModulePanel'

vi.mock('../lib/api', () => ({
  analyzeAudienceFile: vi.fn(),
  analyzeAudienceJson: vi.fn(),
  listAudienceInsights: vi.fn(),
}))

const insight: AudienceInsight = {
  content_id: 'content-1',
  insight_id: 'insight-1',
  project_id: 'project-1',
  platform: 'csv',
  external_content_id: 'upload-1',
  title: 'Launch comments',
  source: 'csv',
  period: 'uploaded-batch',
  dataset_size: 12,
  sentiment_distribution: { positive: 50, neutral: 25, negative: 25 },
  topics: ['music', 'trailer'],
  aspects: [{ aspect: 'music', sentiment: 'positive', mention_count: 5 }],
  trend: [{ date: '2026-01-01', positive: 6, neutral: 3, negative: 3 }],
  complaints: ['Audio was too quiet'],
  suggestions: ['Add subtitles'],
  sample_comment_ids: ['comment-1'],
  language_mix: { en: 70, hi: 20, te: 10 },
  summary: 'The response is mostly positive.',
  limitations: 'English, Telugu, and Hindi samples are limited.',
  comments_preview: [{
    id: 'comment-1',
    text: 'Great trailer',
    language: 'en',
    sentiment: 'positive',
    sentiment_score: 0.9,
    likes: 4,
    is_spam: false,
    is_duplicate: false,
    source: 'csv',
  }],
  audit: { provider: 'local', model: 'xlm-r-local', host: 'localhost', degraded: false },
  created_at: '2026-01-01T00:00:00Z',
}

beforeEach(() => {
  vi.clearAllMocks()
  vi.mocked(analyzeAudienceFile).mockResolvedValue(insight)
  vi.mocked(analyzeAudienceJson).mockResolvedValue(insight)
})
afterEach(() => cleanup())

describe('AudienceModulePanel', () => {
  it('shows loading, then empty state when no analyses exist', async () => {
    vi.mocked(listAudienceInsights).mockResolvedValue([])
    render(<MemoryRouter><AudienceModulePanel projectId="project-1" /></MemoryRouter>)

    expect(screen.getByRole('status')).toHaveTextContent('Loading audience analyses')
    expect(await screen.findByText('Import a CSV/JSON file or YouTube video to view insights.')).toBeInTheDocument()
  })

  it('renders only sentiment and audience fields returned by the backend', async () => {
    vi.mocked(listAudienceInsights).mockResolvedValue([insight])
    render(<MemoryRouter><AudienceModulePanel projectId="project-1" /></MemoryRouter>)

    expect((await screen.findAllByText('Launch comments')).length).toBeGreaterThan(0)
    expect(screen.getAllByText('Common Aspects').length).toBeGreaterThan(0)
    expect(screen.getAllByText('Reported Complaints').length).toBeGreaterThan(0)
    expect(screen.getByText('Audio was too quiet')).toBeInTheDocument()
    expect(screen.getByText('Audience Suggestions')).toBeInTheDocument()
    expect(screen.getByText('Add subtitles')).toBeInTheDocument()
    expect(screen.getByText(/Engagement totals are not provided/)).toBeInTheDocument()
  })

  it('offers retry after an audience history load failure', async () => {
    vi.mocked(listAudienceInsights)
      .mockRejectedValueOnce(new Error('Audience service unavailable'))
      .mockResolvedValueOnce([])
    render(<MemoryRouter><AudienceModulePanel projectId="project-1" /></MemoryRouter>)

    expect(await screen.findByRole('alert')).toHaveTextContent('Audience service unavailable')
    fireEvent.click(screen.getByRole('button', { name: 'Retry loading analyses' }))

    expect(await screen.findByText('Import a CSV/JSON file or YouTube video to view insights.')).toBeInTheDocument()
  })
})
