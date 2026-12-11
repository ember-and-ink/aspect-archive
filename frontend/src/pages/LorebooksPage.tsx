import { Toggle } from '@/components/settings/controls'
import {
  type Lorebook,
  useLorebooks,
  useSetLorebookEnabled,
} from '@/hooks/use-lorebooks'
import { toast } from '@/lib/toast'
import { cn } from '@/lib/utils'

const SOURCE_LABEL: Record<Lorebook['source'], string> = {
  jai: 'JanitorAI',
  saucepan: 'saucepan',
}

/**
 * Lorebooks (`/lore`) -- every lorebook the archive's cards were built from,
 * each with a switch. A lorebook switched off is cut out of every card when it
 * is downloaded; the cards in the archive keep it.
 *
 * Deliberately a flat list: one row per lorebook id, no merging of copies that
 * went by other ids, no entry browsing, no link to the cards that carry it.
 * The route is `/lore` because the server owns `/lorebooks`.
 */
export function LorebooksPage() {
  const list = useLorebooks()
  const setEnabled = useSetLorebookEnabled()

  const rows = list.data?.lorebooks ?? []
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
          <span className="text-[12.5px] text-faint">
            switched off = left out of downloaded cards · the cards themselves
            are never changed
          </span>
          <div className="flex-1" />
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
              onToggle={(enabled) => onToggle(lorebook, enabled)}
            />
          ))}
        </ul>
      </div>
    </>
  )
}

function LorebookRow({
  lorebook,
  onToggle,
}: {
  lorebook: Lorebook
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
    </li>
  )
}
