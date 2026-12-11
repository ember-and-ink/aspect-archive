import { http, HttpResponse } from 'msw'
import { describe, expect, it } from 'vitest'
import userEvent from '@testing-library/user-event'
import { screen, waitFor } from '@testing-library/react'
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

describe('LorebooksPage', () => {
  it('lists each lorebook with its counts, and an untitled one by its entries', async () => {
    server.use(
      http.get('*/api/v1/lorebooks', () =>
        HttpResponse.json({ lorebooks: rows, disabled: 1 }),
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
        HttpResponse.json({ lorebooks: list, disabled: 0 }),
      ),
    )
    renderApp(<LorebooksPage />, { route: '/lore' })
    const titles = () =>
      screen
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
})
