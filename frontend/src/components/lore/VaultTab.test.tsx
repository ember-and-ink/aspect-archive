import { http, HttpResponse } from 'msw'
import { describe, expect, it, vi } from 'vitest'
import userEvent from '@testing-library/user-event'
import { screen, waitFor, within } from '@testing-library/react'
import { server } from '@/test/msw-server'
import { renderApp } from '@/test/render'
import { describeMatches } from '@/lib/lore-vault'
import { VaultTab } from './VaultTab'

// Shaped on what the server answered for Matt's real Hogwarts and Creaforial
// worlds (2026-12-29): a card lorebook with the uploads that grew from it, and
// an edited world stored as its original then the edit.
const hogwarts = {
  id: 'lb-7c0789aa11bb',
  name: 'Hogwarts',
  created_at: '2026-12-29T12:00:00Z',
  fork_of: null,
  enabled: true,
  cards: 3,
  members: [
    {
      member: 'jai:36b5d9c1-2f3c-44ec-b7e7-ee210c9192ab',
      kind: 'card',
      title: 'Hogwarts Lorebook',
      entry_count: 46,
      entries_min: 46,
      preview: ['ravenclaw common room', 'Gryffindor common room'],
      cards: 3,
      enabled: true,
      same_as: [],
    },
    {
      member: 'v:a1b2c3d4e5f6',
      kind: 'version',
      title: 'Hogwarts Lorebook',
      entry_count: 109,
      entries_min: 109,
      preview: ['Setting: Present-Day Hogwarts'],
      file: '0123456789abcdef',
      filename: 'Hogwarts Lorebook.json',
      origin: 'current',
      added_at: '2026-12-29T12:01:00Z',
      fingerprint: 'f'.repeat(16),
      source_ref: 'jai:36b5d9c1-2f3c-44ec-b7e7-ee210c9192ab',
      source_title: 'Hogwarts Lorebook',
      same_as: [],
      cards: 0,
      enabled: true,
    },
  ],
}
const fork = {
  id: 'lb-1994',
  name: 'Hogwarts 1994',
  created_at: '2026-12-29T12:02:00Z',
  fork_of: 'lb-7c0789aa11bb',
  enabled: true,
  cards: 0,
  members: [],
}

const creaforialPreview = {
  file: 'fedcba9876543210',
  filename: 'Creaforial World.json',
  name: 'Creaforial World',
  format: 'st_world',
  edited: true,
  entry_count: 10,
  duplicate: false,
  slots: [
    {
      source_ref: '',
      source_title: '',
      parts: [
        {
          origin: 'original',
          entry_count: 11,
          fingerprint: 'a'.repeat(16),
          preview: [],
          same_as: [],
          in_vault: null,
        },
        {
          origin: 'current',
          entry_count: 10,
          fingerprint: 'b'.repeat(16),
          preview: [],
          same_as: [
            {
              key: '',
              title: 'Feu',
              cards: 1,
              example: 'Feu_142c70ef.png',
            },
          ],
          in_vault: null,
        },
      ],
      suggestion: {
        target: 'new',
        name: 'Creaforial World',
        reason: 'nothing in the vault matches',
      },
    },
  ],
}

describe('describeMatches', () => {
  it('says when nothing on a card matches, and names the first match', () => {
    expect(describeMatches([])).toBe('not on any card')
    expect(
      describeMatches([
        { key: 'jai:x', title: 'Etria Races', cards: 40, example: 'a.png' },
        { key: '', title: 'Becca', cards: 1, example: 'b.png' },
      ]),
    ).toBe('same as Etria Races on 40 cards (+1 more)')
  })
})

describe('VaultTab', () => {
  it('lists each lorebook oldest first, the last as current, and forks', async () => {
    server.use(
      http.get('*/api/v1/lorebook-vault', () =>
        HttpResponse.json({ lineages: [hogwarts, fork] }),
      ),
    )
    renderApp(<VaultTab />, { route: '/lore?tab=vault' })

    const card = (await screen.findByText('Hogwarts')).closest('li')!
    const rows = within(card).getAllByRole('listitem')
    expect(within(rows[0]).getByText('On cards')).toBeInTheDocument()
    expect(within(rows[0]).getByText(/on 3 cards/)).toBeInTheDocument()
    expect(
      within(rows[1]).getByText('Hogwarts Lorebook.json'),
    ).toBeInTheDocument()
    expect(within(rows[1]).getByText('current')).toBeInTheDocument()
    expect(screen.getByText('fork of Hogwarts')).toBeInTheDocument()
    expect(screen.getByText('2 lorebooks')).toBeInTheDocument()
  })

  it('previews an upload, then imports it with the plan as reviewed', async () => {
    // Read off FormData itself: jsdom's Blob-to-fetch bridge cannot hand a
    // multipart body to an MSW handler (see the MediaUpload tests).
    const sent = vi.spyOn(FormData.prototype, 'set')
    let imports = 0
    server.use(
      http.get('*/api/v1/lorebook-vault', () =>
        HttpResponse.json({ lineages: imports ? [hogwarts] : [] }),
      ),
      http.post('*/api/v1/lorebook-vault/preview', () =>
        HttpResponse.json(creaforialPreview),
      ),
      http.post('*/api/v1/lorebook-vault/import', () => {
        imports += 1
        return HttpResponse.json({
          file: 'fedcba9876543210',
          duplicate: false,
          created: 2,
          unchanged: 0,
          lineages: ['lb-new'],
        })
      }),
    )
    const { container } = renderApp(<VaultTab />, { route: '/lore?tab=vault' })
    await screen.findByText(/Nothing in the vault yet/)

    const input = container.querySelector(
      'input[type="file"]',
    ) as HTMLInputElement
    await userEvent.upload(
      input,
      new File(['{}'], 'Creaforial World.json', { type: 'application/json' }),
    )

    const review = await screen.findByRole('region', {
      name: 'Review Creaforial World.json',
    })
    expect(
      within(review).getByText('edited since it was imported from a card'),
    ).toBeInTheDocument()
    expect(within(review).getByText(/not on any card/)).toBeInTheDocument()
    expect(
      within(review).getByText(/same as Feu on 1 card/),
    ).toBeInTheDocument()

    const name = within(review).getByRole('textbox', {
      name: 'New lorebook name',
    })
    await userEvent.clear(name)
    await userEvent.type(name, 'Creaforial')
    await userEvent.click(
      within(review).getByRole('button', { name: 'Import' }),
    )

    await waitFor(() => expect(imports).toBe(1))
    const plan = sent.mock.calls.find(([key]) => key === 'plan')?.[1]
    expect(JSON.parse(String(plan))).toEqual([
      { target: 'new', name: 'Creaforial', link: true, skip: false },
    ])
    sent.mockRestore()
    await waitFor(() =>
      expect(
        screen.queryByRole('region', { name: /Review/ }),
      ).not.toBeInTheDocument(),
    )
  })

  it('switches a Lorebook off, and says how many cards it reaches', async () => {
    const puts: unknown[] = []
    let enabled = true
    server.use(
      http.get('*/api/v1/lorebook-vault', () =>
        HttpResponse.json({ lineages: [{ ...hogwarts, enabled }] }),
      ),
      http.get('*/api/v1/lorebooks', () =>
        HttpResponse.json({
          lorebooks: [],
          disabled: 0,
          nsfw_filter: false,
          nsfw_entries: 0,
          nsfw_cards: 0,
        }),
      ),
      http.put(
        '*/api/v1/lorebook-vault/lineages/:id/enabled',
        async ({ request }) => {
          const body = (await request.json()) as { enabled: boolean }
          puts.push(body)
          enabled = body.enabled
          return HttpResponse.json({ ...hogwarts, enabled })
        },
      ),
    )
    renderApp(<VaultTab />, { route: '/lore?tab=vault' })

    await userEvent.click(
      await screen.findByRole('switch', { name: 'Hogwarts: on' }),
    )
    await waitFor(() => expect(puts).toEqual([{ enabled: false }]))
    expect(
      await screen.findByText('left out of downloads on 3 cards'),
    ).toBeInTheDocument()
  })
})
