import { http, HttpResponse } from 'msw'
import { describe, expect, it } from 'vitest'
import userEvent from '@testing-library/user-event'
import { screen, waitFor, within } from '@testing-library/react'
import { server } from '@/test/msw-server'
import { renderApp } from '@/test/render'
import { LorebooksPage } from './LorebooksPage'

// Rows shaped on the production archive's two most-shared books (2026-12-10).
const rows = [
  {
    key: 'jai:0797b27e-ecea-46b4-a162-c04e4ccc5d05',
    source: 'jai',
    id: '0797b27e-ecea-46b4-a162-c04e4ccc5d05',
    title: 'Intimacy: Positions, Kinks & Demi-Humans',
    description: 'Compact entries that only fire during intimate scenes.',
    author: 'l7a',
    preview: ['Scene Flow', 'Kissing', 'Foreplay'],
    entries_min: 130,
    entries_max: 132,
    cards: 78,
    enabled: true,
  },
  {
    key: 'saucepan:00766a3e-f7f5-4c79-91e7-a01d17dab84e',
    source: 'saucepan',
    id: '00766a3e-f7f5-4c79-91e7-a01d17dab84e',
    title: '',
    description: '',
    author: '',
    preview: ['Foreplay', 'Fingering', 'Kissing'],
    entries_min: 90,
    entries_max: 90,
    cards: 11,
    enabled: false,
  },
]

// Production's reach at the time of writing (2026-12-11): what the filter takes
// out beyond the switched-off lorebooks.
const nsfwOff = { nsfw_filter: false, nsfw_entries: 517, nsfw_cards: 130 }

describe('LorebooksPage', () => {
  it('lists each lorebook with its counts, and an untitled one by its entries', async () => {
    server.use(
      http.get('*/api/v1/lorebooks', () =>
        HttpResponse.json({ lorebooks: rows, disabled: 1, ...nsfwOff }),
      ),
    )
    renderApp(<LorebooksPage />, { route: '/lore' })

    expect(
      await screen.findByText('Intimacy: Positions, Kinks & Demi-Humans'),
    ).toBeInTheDocument()
    expect(
      screen.getByText('130–132 entries · on 78 cards'),
    ).toBeInTheDocument()
    expect(screen.getByText('Untitled lorebook')).toBeInTheDocument()
    expect(
      screen.getByText('Starts with: Foreplay · Fingering · Kissing'),
    ).toBeInTheDocument()
    expect(screen.getByText('2 lorebooks · 1 off')).toBeInTheDocument()
  })

  it('switching a lorebook off saves it and marks the row', async () => {
    // A server that remembers, so the refetch after the write agrees with it.
    const puts: { url: string; body: unknown }[] = []
    let current = rows.map((row) => ({ ...row }))
    server.use(
      http.get('*/api/v1/lorebooks', () =>
        HttpResponse.json({
          lorebooks: current,
          disabled: current.filter((row) => !row.enabled).length,
          ...nsfwOff,
        }),
      ),
      http.put(
        '*/api/v1/lorebooks/:source/:id',
        async ({ request, params }) => {
          const body = (await request.json()) as { enabled: boolean }
          puts.push({ url: request.url, body })
          const key = `${String(params.source)}:${String(params.id)}`
          current = current.map((row) =>
            row.key === key ? { ...row, enabled: body.enabled } : row,
          )
          return HttpResponse.json({ key, enabled: body.enabled })
        },
      ),
    )
    renderApp(<LorebooksPage />, { route: '/lore' })

    const toggle = await screen.findByRole('switch', {
      name: 'Intimacy: Positions, Kinks & Demi-Humans: on',
    })
    await userEvent.click(toggle)

    await waitFor(() => expect(puts).toHaveLength(1))
    expect(puts[0].url).toMatch(
      /\/api\/v1\/lorebooks\/jai\/0797b27e-ecea-46b4-a162-c04e4ccc5d05$/,
    )
    expect(puts[0].body).toEqual({ enabled: false })
    await waitFor(() =>
      expect(screen.getByText('2 lorebooks · 2 off')).toBeInTheDocument(),
    )
    expect(screen.getAllByText('left out of downloads')).toHaveLength(2)
  })

  it('sorts by name or entries so copies of a book sit together', async () => {
    const copy = (
      title: string,
      entries: number,
      cards: number,
      id: string,
    ) => ({
      ...rows[0],
      key: `jai:${id}`,
      id,
      title,
      entries_min: entries,
      entries_max: entries,
      cards,
      enabled: true,
    })
    // Server order: most used first.
    const list = [
      copy('Intimacy: Positions, Kinks & Demi-Humans', 130, 78, 'a'),
      copy('Brookside Academy', 18, 41, 'b'),
      copy('Intimacy: Positions, Kinks & Demi-Humans by @l7a', 132, 5, 'c'),
      { ...rows[1], enabled: true },
    ]
    server.use(
      http.get('*/api/v1/lorebooks', () =>
        HttpResponse.json({ lorebooks: list, disabled: 0, ...nsfwOff }),
      ),
    )
    renderApp(<LorebooksPage />, { route: '/lore' })
    const titles = () =>
      within(screen.getByRole('list'))
        .getAllByRole('switch')
        .map((el) => el.getAttribute('aria-label')?.replace(/: (on|off)$/, ''))

    await screen.findByText('Brookside Academy')
    expect(titles()).toEqual([
      'Intimacy: Positions, Kinks & Demi-Humans',
      'Brookside Academy',
      'Intimacy: Positions, Kinks & Demi-Humans by @l7a',
      'Untitled lorebook',
    ])

    await userEvent.click(screen.getByRole('button', { name: 'Name' }))
    expect(titles()).toEqual([
      'Brookside Academy',
      'Intimacy: Positions, Kinks & Demi-Humans',
      'Intimacy: Positions, Kinks & Demi-Humans by @l7a',
      'Untitled lorebook',
    ])

    await userEvent.click(screen.getByRole('button', { name: 'Entries' }))
    expect(titles()).toEqual([
      'Intimacy: Positions, Kinks & Demi-Humans by @l7a',
      'Intimacy: Positions, Kinks & Demi-Humans',
      'Untitled lorebook',
      'Brookside Academy',
    ])
  })

  it('the NSFW filter switch saves and says what it leaves out', async () => {
    const puts: unknown[] = []
    let filter = false
    server.use(
      http.get('*/api/v1/lorebooks', () =>
        HttpResponse.json({
          lorebooks: rows,
          disabled: 1,
          ...nsfwOff,
          nsfw_filter: filter,
        }),
      ),
      http.put('*/api/v1/lorebooks/nsfw-filter', async ({ request }) => {
        const body = (await request.json()) as { enabled: boolean }
        puts.push(body)
        filter = body.enabled
        return HttpResponse.json(body)
      }),
    )
    renderApp(<LorebooksPage />, { route: '/lore' })

    expect(
      await screen.findByText(
        'Would leave out 517 entries on 130 cards beyond the switched-off lorebooks',
      ),
    ).toBeInTheDocument()
    await userEvent.click(
      screen.getByRole('switch', { name: 'NSFW entry filter: off' }),
    )

    await waitFor(() => expect(puts).toEqual([{ enabled: true }]))
    expect(
      await screen.findByText(
        'Leaving out 517 entries on 130 cards beyond the switched-off lorebooks',
      ),
    ).toBeInTheDocument()
    expect(screen.getByText('on for every download')).toBeInTheDocument()
    // The lorebook switches are untouched by it.
    expect(screen.getByText('2 lorebooks · 1 off')).toBeInTheDocument()
  })
})

describe('LorebooksPage, rows held by a vault Lorebook', () => {
  const lineage = { id: 'lb-intimacy', name: 'Intimacy (all copies)' }
  const vault = {
    lineages: [
      {
        ...lineage,
        created_at: '2026-12-29T12:00:00Z',
        fork_of: null,
        enabled: true,
        cards: 0,
        members: [],
      },
    ],
  }

  it('switches the whole Lorebook from a row it holds, and every copy follows', async () => {
    const lineagePuts: unknown[] = []
    let enabled = true
    const held = (row: (typeof rows)[number]) => ({
      ...row,
      lineage_id: lineage.id,
      lineage_name: lineage.name,
      enabled,
    })
    server.use(
      http.get('*/api/v1/lorebooks', () =>
        HttpResponse.json({
          lorebooks: rows.map(held),
          disabled: enabled ? 0 : 1,
          ...nsfwOff,
        }),
      ),
      http.get('*/api/v1/lorebook-vault', () => HttpResponse.json(vault)),
      http.put(
        '*/api/v1/lorebook-vault/lineages/:id/enabled',
        async ({ request, params }) => {
          const body = (await request.json()) as { enabled: boolean }
          lineagePuts.push({ id: params.id, ...body })
          enabled = body.enabled
          return HttpResponse.json({ ...vault.lineages[0], enabled })
        },
      ),
    )
    renderApp(<LorebooksPage />, { route: '/lore' })

    expect(
      await screen.findAllByRole('link', { name: 'in Intimacy (all copies)' }),
    ).toHaveLength(2)
    await userEvent.click(
      screen.getByRole('switch', {
        name: 'Intimacy: Positions, Kinks & Demi-Humans: on',
      }),
    )

    await waitFor(() =>
      expect(lineagePuts).toEqual([{ id: 'lb-intimacy', enabled: false }]),
    )
    // Both rows the Lorebook holds go off, not just the one clicked.
    await waitFor(() =>
      expect(screen.getAllByText('left out of downloads')).toHaveLength(2),
    )
  })

  it('starts a new Lorebook from a row, named after it', async () => {
    const created: unknown[] = []
    server.use(
      http.get('*/api/v1/lorebooks', () =>
        HttpResponse.json({ lorebooks: rows, disabled: 1, ...nsfwOff }),
      ),
      http.get('*/api/v1/lorebook-vault', () =>
        HttpResponse.json({ lineages: [] }),
      ),
      http.post('*/api/v1/lorebook-vault/lineages', async ({ request }) => {
        created.push(await request.json())
        return HttpResponse.json({
          ...vault.lineages[0],
          id: 'lb-new',
          name: rows[0].title,
        })
      }),
    )
    renderApp(<LorebooksPage />, { route: '/lore' })

    await screen.findByText('Intimacy: Positions, Kinks & Demi-Humans')
    const [picker] = screen.getAllByRole('combobox')
    await userEvent.selectOptions(picker, 'New Lorebook')

    await waitFor(() =>
      expect(created).toEqual([
        {
          name: 'Intimacy: Positions, Kinks & Demi-Humans',
          members: ['jai:0797b27e-ecea-46b4-a162-c04e4ccc5d05'],
        },
      ]),
    )
  })
})
