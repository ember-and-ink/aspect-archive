import { Link, useSearchParams } from 'react-router'
import { PillGroup } from '@/components/PillGroup'
import { LineagePicker } from '@/components/lore/LineagePicker'
import { VaultTab } from '@/components/lore/VaultTab'
import { Toggle } from '@/components/settings/controls'
import {
  type Lorebook,
  useLorebooks,
  useSetLorebookEnabled,
  useSetNsfwFilter,
} from '@/hooks/use-lorebooks'
import { useLorebookVault } from '@/hooks/use-lorebook-vault'
import { toast } from '@/lib/toast'
import { cn } from '@/lib/utils'

const SOURCE_LABEL: Record<Lorebook['source'], string> = {
  jai: 'JanitorAI',
  saucepan: 'saucepan',
}

/**
 * The orderings. "Most used" is the server's own order. Name and Entries are
 * there to put copies of the same book side by side -- clones go by another id
 * but usually keep the title, or at least the size -- since this page does no
 * de-duplication of its own.
 */
const SORTS = [
  { key: 'used', label: 'Most used' },
  { key: 'name', label: 'Name' },
  { key: 'entries', label: 'Entries' },
] as const
type SortKey = (typeof SORTS)[number]['key']

/** On cards: every lorebook the cards were built from, with its switch. Vault:
 *  uploaded lorebooks, grouped into Lorebooks with the card ones they match. */
const TABS = [
  { key: 'cards', label: 'On cards' },
  { key: 'vault', label: 'Vault' },
] as const
type TabKey = (typeof TABS)[number]['key']

const byName = (a: Lorebook, b: Lorebook) => {
  // Untitled books last, not first: they have nothing to group by.
  if (!a.title !== !b.title) return a.title ? -1 : 1
  return a.title.localeCompare(b.title, undefined, { sensitivity: 'base' })
}

function sorted(rows: Lorebook[], sort: SortKey): Lorebook[] {
  if (sort === 'name')
    return [...rows].sort(
      (a, b) => byName(a, b) || b.entries_max - a.entries_max,
    )
  if (sort === 'entries')
    return [...rows].sort(
      (a, b) => b.entries_max - a.entries_max || byName(a, b),
    )
  return rows
}

/**
 * Lorebooks (`/lore`) -- every lorebook the archive's cards were built from,
 * each with a switch. A lorebook switched off is cut out of every card when it
 * is downloaded; the cards in the archive keep it.
 *
 * One row per lorebook id, no entry browsing, no link to the cards that carry
 * it. Copies under other ids are not merged here: each row can instead join a
 * vault Lorebook (the picker on the right), whose switch then turns every copy
 * on or off together.
 * The route is `/lore` because the server owns `/lorebooks`.
 *
 * Above the list sits the one switch that is not per lorebook: the NSFW
 * filter, which leaves out every entry whose trigger words are sex content
 * (`aspect/cards/nsfw_entries.py`) after the switched-off lorebooks are cut.
 *
 * The Vault tab (`?tab=vault`, `components/lore/VaultTab.tsx`) is the other
 * view: lorebooks uploaded as SillyTavern files, grouped into Lorebooks with
 * versions, beside the card lorebooks above that are the same book.
 */
export function LorebooksPage() {
  const [params, setParams] = useSearchParams()
  const tab: TabKey = params.get('tab') === 'vault' ? 'vault' : 'cards'
  const tabs = (
    <PillGroup
      label="Lorebook views"
      options={TABS}
      value={tab}
      onChange={(key) =>
        setParams(key === 'cards' ? {} : { tab: key }, { replace: true })
      }
    />
  )
  if (tab === 'vault')
    return (
      <>
        <div className="sticky top-0 z-20 border-b border-line-soft bg-ground">
          <div className="mx-auto flex max-w-[1320px] flex-wrap items-center gap-3 px-5 py-3">
            <h1 className="text-[19px] font-semibold tracking-[-0.015em] whitespace-nowrap">
              Lorebooks
            </h1>
            {tabs}
          </div>
        </div>
        <VaultTab />
      </>
    )
  return <CardLorebooks tabs={tabs} />
}

function CardLorebooks({ tabs }: { tabs: React.ReactNode }) {
  const list = useLorebooks()
  const vault = useLorebookVault()
  const lineages = (vault.data?.lineages ?? []).map(({ id, name }) => ({
    id,
    name,
  }))
  const setEnabled = useSetLorebookEnabled()
  const setNsfwFilter = useSetNsfwFilter()
  const [params, setParams] = useSearchParams()
  const sort: SortKey =
    SORTS.find((option) => option.key === params.get('sort'))?.key ?? 'used'

  const rows = sorted(list.data?.lorebooks ?? [], sort)
  const off = rows.filter((row) => !row.enabled).length

  const onToggle = (lorebook: Lorebook, enabled: boolean) =>
    setEnabled.mutate(
      { lorebook, enabled },
      { onError: (error) => toast(error.message, 'bad') },
    )

  return (
    <>
      <div className="sticky top-0 z-20 border-b border-line-soft bg-ground">
        <div className="mx-auto flex max-w-[1320px] flex-wrap items-center gap-3 px-5 py-3">
          <h1 className="text-[19px] font-semibold tracking-[-0.015em] whitespace-nowrap">
            Lorebooks
          </h1>
          {tabs}
          <span className="text-[12.5px] text-faint">
            switched off = left out of downloaded cards · the cards themselves
            are never changed
          </span>
          <div className="flex-1" />
          <PillGroup
            label="Sort lorebooks"
            options={SORTS}
            value={sort}
            onChange={(key) =>
              setParams(key === 'used' ? {} : { sort: key }, { replace: true })
            }
          />
          {list.data && (
            <span className="text-[12.5px] whitespace-nowrap text-faint">
              {rows.length.toLocaleString()} lorebook
              {rows.length === 1 ? '' : 's'} · {off} off
            </span>
          )}
        </div>
      </div>

      <div className="mx-auto max-w-[1320px] px-5 pb-24">
        {list.isPending && (
          <p className="py-16 text-center text-faint">Reading lorebooks…</p>
        )}
        {list.error && (
          <p className="py-16 text-center text-bad">{list.error.message}</p>
        )}
        {list.data && (
          <NsfwFilterRow
            on={list.data.nsfw_filter}
            entries={list.data.nsfw_entries}
            cards={list.data.nsfw_cards}
            onToggle={(enabled) =>
              setNsfwFilter.mutate(enabled, {
                onError: (error) => toast(error.message, 'bad'),
              })
            }
          />
        )}
        {list.data && rows.length === 0 && (
          <p className="py-16 text-center text-faint">
            No card records which lorebooks it was built from.
          </p>
        )}
        <ul className="divide-y divide-line-soft">
          {rows.map((lorebook) => (
            <LorebookRow
              key={lorebook.key}
              lorebook={lorebook}
              lineages={lineages}
              onToggle={(enabled) => onToggle(lorebook, enabled)}
            />
          ))}
        </ul>
      </div>
    </>
  )
}

function NsfwFilterRow({
  on,
  entries,
  cards,
  onToggle,
}: {
  on: boolean
  entries: number
  cards: number
  onToggle: (enabled: boolean) => void
}) {
  const reach = `${entries.toLocaleString()} entr${entries === 1 ? 'y' : 'ies'} on ${cards.toLocaleString()} card${cards === 1 ? '' : 's'}`
  return (
    <div className="mt-4 mb-2 flex items-start gap-4 rounded-lg border border-line bg-raised px-4 py-3.5">
      <div className="pt-0.5">
        <Toggle
          on={on}
          onChange={onToggle}
          label={`NSFW entry filter: ${on ? 'on' : 'off'}`}
        />
      </div>
      <div className="min-w-0 flex-1 space-y-1">
        <div className="flex flex-wrap items-baseline gap-x-2">
          <span className="text-[14px] font-semibold">NSFW entry filter</span>
          {on && (
            <span className="text-[11.5px] font-medium text-warn">
              on for every download
            </span>
          )}
        </div>
        <p className="text-[12.5px]">
          Leaves out any entry whose trigger words are sex content, from every
          card — including cards with no lorebook listed here.
        </p>
        <p className="text-[12px] text-faint">
          {on ? 'Leaving out' : 'Would leave out'} {reach} beyond the
          switched-off lorebooks
        </p>
      </div>
    </div>
  )
}

function LorebookRow({
  lorebook,
  lineages,
  onToggle,
}: {
  lorebook: Lorebook
  lineages: { id: string; name: string }[]
  onToggle: (enabled: boolean) => void
}) {
  const title = lorebook.title || 'Untitled lorebook'
  const entries =
    lorebook.entries_min === lorebook.entries_max
      ? `${lorebook.entries_max} entries`
      : `${lorebook.entries_min}–${lorebook.entries_max} entries`

  return (
    <li className="flex items-start gap-4 py-3.5">
      <div className="pt-0.5">
        <Toggle
          on={lorebook.enabled}
          onChange={onToggle}
          label={`${title}: ${lorebook.enabled ? 'on' : 'off'}`}
        />
      </div>
      <div
        className={cn(
          'min-w-0 flex-1 space-y-1',
          !lorebook.enabled && 'opacity-55',
        )}
      >
        <div className="flex flex-wrap items-baseline gap-x-2 gap-y-0.5">
          <span
            className={cn(
              'text-[14px] font-semibold',
              !lorebook.title && 'text-faint italic',
            )}
          >
            {title}
          </span>
          {lorebook.author && (
            <span className="text-[12px] text-faint">by {lorebook.author}</span>
          )}
          <span className="rounded-full border border-line px-2 py-px text-[11px] text-faint">
            {SOURCE_LABEL[lorebook.source]}
          </span>
          {lorebook.lineage_name && (
            <Link
              to="/lore?tab=vault"
              title="Its switch is this Lorebook's: every copy goes on and off together"
              className="rounded-full border border-sage/60 px-2 py-px text-[11px] text-sage hover:bg-sage/10"
            >
              in {lorebook.lineage_name}
            </Link>
          )}
          {!lorebook.enabled && (
            <span className="text-[11.5px] font-medium text-warn">
              left out of downloads
            </span>
          )}
        </div>
        <p className="text-[12px] text-faint">
          {entries} · on {lorebook.cards} card{lorebook.cards === 1 ? '' : 's'}
        </p>
        {lorebook.description && (
          <p className="line-clamp-2 text-[12.5px]">{lorebook.description}</p>
        )}
        {lorebook.preview.length > 0 && (
          <p className="line-clamp-1 text-[12px] text-faint">
            Starts with: {lorebook.preview.join(' · ')}
          </p>
        )}
      </div>
      <div className="flex-none pt-0.5">
        <LineagePicker
          lorebookKey={lorebook.key}
          title={lorebook.title}
          lineageId={lorebook.lineage_id}
          lineages={lineages}
        />
      </div>
    </li>
  )
}
