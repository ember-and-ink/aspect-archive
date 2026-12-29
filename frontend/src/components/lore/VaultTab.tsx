import { useRef, useState } from 'react'
import { ArrowDown, ArrowUp, Download, Trash2, Upload } from 'lucide-react'
import { SelectField, Toggle } from '@/components/settings/controls'
import {
  AlertDialog,
  AlertDialogContent,
  AlertDialogDescription,
  AlertDialogTitle,
  DeleteDialogFooter,
} from '@/components/ui/alert-dialog'
import {
  type VaultLineage,
  type VaultMember,
  type VaultPreview,
  previewLorebookFile,
  useDeleteLineage,
  useImportLorebookFile,
  useLorebookVault,
  useMoveMember,
  usePatchLineage,
  useRemoveMember,
  useSetLineageEnabled,
  vaultFileUrl,
} from '@/hooks/use-lorebook-vault'
import {
  type VaultSlotPlan,
  describeMatches,
  plural,
  suggestedPlan,
} from '@/lib/lore-vault'
import { toast } from '@/lib/toast'
import { cn } from '@/lib/utils'

const BUTTON =
  'inline-flex items-center gap-1.5 rounded-[10px] border border-line px-3 py-1.5 text-[12.5px] hover:bg-raised disabled:opacity-50'
const PRIMARY =
  'inline-flex items-center gap-1.5 rounded-[10px] border border-sage bg-sage/15 px-3 py-1.5 text-[12.5px] font-semibold hover:bg-sage/25 disabled:opacity-50'
const ICON =
  'rounded-md p-1 text-faint hover:bg-raised hover:text-text disabled:opacity-30 disabled:hover:bg-transparent'

type Confirm = { title: string; body: string; run: () => void }

/**
 * The Vault tab of `/lore`: lorebooks uploaded as SillyTavern World Info files,
 * grouped into Lorebooks (lineages, server-side) beside the card lorebooks that
 * are the same book. Each Lorebook lists its members oldest first; the last is
 * current. A fork is its own Lorebook, marked with the one it was forked from.
 *
 * Uploading is preview, then import: each file is read first and shown with
 * what it holds and where each lorebook in it most likely belongs, and only
 * stored once confirmed. Several files queue; the rest can go in as suggested.
 */
export function VaultTab() {
  const vault = useLorebookVault()
  const importFile = useImportLorebookFile()
  const deleteLineage = useDeleteLineage()
  const fileRef = useRef<HTMLInputElement>(null)
  const [queue, setQueue] = useState<File[]>([])
  const [review, setReview] = useState<{
    file: File
    preview: VaultPreview
  } | null>(null)
  const [reading, setReading] = useState(false)
  const [confirm, setConfirm] = useState<Confirm | null>(null)
  const lineages = vault.data?.lineages ?? []

  const readNext = async (files: File[]) => {
    setReview(null)
    const [next, ...rest] = files
    setQueue(rest)
    if (!next) return
    setReading(true)
    try {
      setReview({ file: next, preview: await previewLorebookFile(next) })
    } catch (error) {
      toast((error as Error).message, 'bad')
      void readNext(rest)
    } finally {
      setReading(false)
    }
  }

  const onFiles = (event: React.ChangeEvent<HTMLInputElement>) => {
    const files = Array.from(event.target.files ?? [])
    event.target.value = ''
    if (files.length)
      void readNext([...(review ? [review.file] : []), ...queue, ...files])
  }

  const onImport = async (plan: VaultSlotPlan[]) => {
    if (!review) return
    try {
      const result = await importFile.mutateAsync({ file: review.file, plan })
      toast(
        result.duplicate
          ? `${review.file.name} is already in the vault`
          : `${review.file.name}: ${plural(result.created, 'version')} stored` +
              (result.unchanged ? `, ${result.unchanged} already held` : ''),
      )
      void readNext(queue)
    } catch (error) {
      toast((error as Error).message, 'bad')
    }
  }

  const onImportAll = async (plan: VaultSlotPlan[]) => {
    if (!review) return
    let created = 0
    let files = 0
    const pending = [review.file, ...queue]
    setReview(null)
    setQueue([])
    setReading(true)
    try {
      for (const [i, file] of pending.entries()) {
        const preview = i === 0 ? null : await previewLorebookFile(file)
        if (preview?.duplicate) continue
        const result = await importFile.mutateAsync({
          file,
          plan: preview ? suggestedPlan(preview) : plan,
        })
        created += result.created
        files += 1
      }
      toast(
        `${plural(files, 'file')} imported, ${plural(created, 'version')} stored`,
      )
    } catch (error) {
      toast((error as Error).message, 'bad')
    } finally {
      setReading(false)
    }
  }

  return (
    <div className="mx-auto max-w-[1320px] px-5 pb-24">
      <div className="mt-4 mb-3 flex flex-wrap items-center gap-3">
        <button
          type="button"
          className={PRIMARY}
          onClick={() => fileRef.current?.click()}
          disabled={reading || importFile.isPending}
        >
          <Upload className="size-4" />
          Upload lorebooks…
        </button>
        <span className="text-[12.5px] text-faint">
          SillyTavern World Info exports (.json). Kept byte for byte; nothing on
          a card changes.
        </span>
        <div className="flex-1" />
        {vault.data && (
          <span className="text-[12.5px] text-faint">
            {plural(lineages.length, 'lorebook')}
          </span>
        )}
        <input
          ref={fileRef}
          type="file"
          accept=".json,application/json"
          multiple
          hidden
          onChange={onFiles}
        />
      </div>

      {reading && !review && (
        <p className="py-6 text-center text-faint">Reading…</p>
      )}
      {review && (
        <UploadReview
          key={`${review.preview.file}-${review.file.name}`}
          preview={review.preview}
          lineages={lineages}
          queued={queue.length}
          pending={importFile.isPending}
          onImport={onImport}
          onImportAll={onImportAll}
          onSkip={() => void readNext(queue)}
        />
      )}

      {vault.isPending && (
        <p className="py-16 text-center text-faint">Reading the vault…</p>
      )}
      {vault.error && (
        <p className="py-16 text-center text-bad">{vault.error.message}</p>
      )}
      {vault.data && lineages.length === 0 && !review && (
        <p className="py-16 text-center text-faint">
          Nothing in the vault yet. Upload a lorebook exported from SillyTavern
          to start one.
        </p>
      )}
      <ul className="space-y-3">
        {lineages.map((lineage) => (
          <LineageCard
            key={lineage.id}
            lineage={lineage}
            lineages={lineages}
            onConfirm={setConfirm}
            onDelete={() =>
              setConfirm({
                title: `Delete “${lineage.name}”?`,
                body: 'Its uploaded versions go to the bin with it. Card lorebooks in it are only let go of: the cards are not touched.',
                run: () =>
                  deleteLineage.mutate(lineage.id, {
                    onError: (error) => toast(error.message, 'bad'),
                  }),
              })
            }
          />
        ))}
      </ul>

      <AlertDialog
        open={confirm !== null}
        onOpenChange={(open) => !open && setConfirm(null)}
      >
        <AlertDialogContent>
          <AlertDialogTitle>{confirm?.title}</AlertDialogTitle>
          <AlertDialogDescription>{confirm?.body}</AlertDialogDescription>
          <DeleteDialogFooter
            pending={false}
            onDelete={() => {
              confirm?.run()
              setConfirm(null)
            }}
          />
        </AlertDialogContent>
      </AlertDialog>
    </div>
  )
}

function UploadReview({
  preview,
  lineages,
  queued,
  pending,
  onImport,
  onImportAll,
  onSkip,
}: {
  preview: VaultPreview
  lineages: VaultLineage[]
  queued: number
  pending: boolean
  onImport: (plan: VaultSlotPlan[]) => void
  onImportAll: (plan: VaultSlotPlan[]) => void
  onSkip: () => void
}) {
  const [plan, setPlan] = useState<VaultSlotPlan[]>(() =>
    suggestedPlan(preview),
  )
  const set = (i: number, change: Partial<VaultSlotPlan>) =>
    setPlan((rows) =>
      rows.map((row, j) => (j === i ? { ...row, ...change } : row)),
    )
  const targets = [
    { value: 'new', label: 'New lorebook' },
    ...lineages.map((lineage) => ({ value: lineage.id, label: lineage.name })),
  ]

  return (
    <section
      aria-label={`Review ${preview.filename}`}
      className="mb-5 rounded-lg border border-sage/60 bg-raised px-4 py-3.5"
    >
      <div className="flex flex-wrap items-baseline gap-x-2 gap-y-1">
        <span className="text-[14px] font-semibold">{preview.filename}</span>
        {preview.name !== preview.filename.replace(/\.json$/i, '') && (
          <span className="text-[12px] text-faint">“{preview.name}”</span>
        )}
        <span className="text-[12px] text-faint">
          {plural(preview.entry_count, 'entry', 'entries')} ·{' '}
          {plural(preview.slots.length, 'lorebook')}
        </span>
        {preview.edited && (
          <span className="rounded-full border border-line px-2 py-px text-[11px] text-faint">
            edited since it was imported from a card
          </span>
        )}
        {queued > 0 && (
          <span className="text-[12px] text-faint">· {queued} more queued</span>
        )}
      </div>

      {preview.duplicate ? (
        <p className="mt-2 text-[12.5px]">
          This exact file is already in the vault.
        </p>
      ) : (
        <ol className="mt-3 space-y-3">
          {preview.slots.map((slot, i) => {
            const row = plan[i]!
            return (
              <li
                key={i}
                className={cn(
                  'rounded-md border border-line-soft bg-ground px-3 py-2.5',
                  row.skip && 'opacity-50',
                )}
              >
                <div className="flex flex-wrap items-baseline gap-x-2">
                  <span className="text-[13px] font-semibold">
                    {slot.source_title || preview.name}
                  </span>
                  {slot.source_ref && (
                    <span className="font-mono text-[11px] text-faint">
                      {slot.source_ref}
                    </span>
                  )}
                </div>
                <ul className="mt-1 space-y-0.5 text-[12px]">
                  {slot.parts.map((part) => (
                    <li key={part.origin}>
                      <span className="text-muted">
                        {part.origin === 'original'
                          ? 'As imported'
                          : preview.edited
                            ? 'As edited'
                            : 'As uploaded'}
                      </span>{' '}
                      · {plural(part.entry_count, 'entry', 'entries')} ·{' '}
                      <span className="text-faint">
                        {describeMatches(part.same_as)}
                      </span>
                    </li>
                  ))}
                </ul>
                <div className="mt-2 flex flex-wrap items-center gap-2">
                  <SelectField
                    value={row.target}
                    onChange={(target) => set(i, { target })}
                    options={targets}
                  />
                  {row.target === 'new' && (
                    <input
                      aria-label="New lorebook name"
                      value={row.name ?? ''}
                      onChange={(e) => set(i, { name: e.target.value })}
                      className="h-[31px] min-w-[220px] rounded-lg border border-line bg-raised px-2.5 text-[12.5px] outline-none focus:border-sage"
                    />
                  )}
                  <label className="flex items-center gap-1.5 text-[12px] text-faint">
                    <input
                      type="checkbox"
                      checked={row.skip ?? false}
                      onChange={(e) => set(i, { skip: e.target.checked })}
                    />
                    Leave out
                  </label>
                  <span className="text-[11.5px] text-faint">
                    {slot.suggestion.reason}
                  </span>
                </div>
              </li>
            )
          })}
        </ol>
      )}

      <div className="mt-3 flex flex-wrap gap-2">
        {!preview.duplicate && (
          <button
            type="button"
            className={PRIMARY}
            disabled={pending}
            onClick={() => onImport(plan)}
          >
            {pending ? 'Importing…' : 'Import'}
          </button>
        )}
        {!preview.duplicate && queued > 0 && (
          <button
            type="button"
            className={BUTTON}
            disabled={pending}
            onClick={() => onImportAll(plan)}
          >
            Import this and the {queued} queued as suggested
          </button>
        )}
        <button type="button" className={BUTTON} onClick={onSkip}>
          {preview.duplicate ? 'Next' : 'Skip this file'}
        </button>
      </div>
    </section>
  )
}

function LineageCard({
  lineage,
  lineages,
  onConfirm,
  onDelete,
}: {
  lineage: VaultLineage
  lineages: VaultLineage[]
  onConfirm: (confirm: Confirm) => void
  onDelete: () => void
}) {
  const patch = usePatchLineage()
  const setEnabled = useSetLineageEnabled()
  const move = useMoveMember()
  const remove = useRemoveMember()
  const [renaming, setRenaming] = useState<string | null>(null)
  const others = lineages.filter((other) => other.id !== lineage.id)
  const forkOf = lineages.find((other) => other.id === lineage.fork_of)
  const members = lineage.members
  const latest = members[members.length - 1]
  const onCards = lineage.cards
  const fail = { onError: (error: Error) => toast(error.message, 'bad') }

  const reorder = (from: number, to: number) => {
    const order = members.map((m) => m.member)
    const [moved] = order.splice(from, 1)
    order.splice(to, 0, moved!)
    patch.mutate({ id: lineage.id, patch: { members: order } }, fail)
  }

  const saveName = () => {
    const name = renaming?.trim()
    setRenaming(null)
    if (name && name !== lineage.name)
      patch.mutate({ id: lineage.id, patch: { name } }, fail)
  }

  return (
    <li className="rounded-lg border border-line bg-surface px-4 py-3">
      <div className="flex flex-wrap items-center gap-x-2 gap-y-1.5">
        <Toggle
          on={lineage.enabled}
          onChange={(enabled) =>
            setEnabled.mutate({ id: lineage.id, enabled }, fail)
          }
          label={`${lineage.name}: ${lineage.enabled ? 'on' : 'off'}`}
        />
        {renaming !== null ? (
          <input
            aria-label="Lorebook name"
            autoFocus
            value={renaming}
            onChange={(e) => setRenaming(e.target.value)}
            onBlur={saveName}
            onKeyDown={(e) => {
              if (e.key === 'Enter') saveName()
              if (e.key === 'Escape') setRenaming(null)
            }}
            className="h-[29px] min-w-[260px] rounded-lg border border-sage bg-raised px-2.5 text-[14px] font-semibold outline-none"
          />
        ) : (
          <button
            type="button"
            title="Rename"
            onClick={() => setRenaming(lineage.name)}
            className="text-left text-[14.5px] font-semibold hover:underline"
          >
            {lineage.name}
          </button>
        )}
        {forkOf && (
          <span className="rounded-full border border-line px-2 py-px text-[11px] text-faint">
            fork of {forkOf.name}
          </span>
        )}
        {!lineage.enabled && (
          <span className="text-[11.5px] font-medium text-warn">
            {onCards
              ? `left out of downloads on ${plural(onCards, 'card')}`
              : 'switched off (on no card yet)'}
          </span>
        )}
        <span className="text-[12px] text-faint">
          {plural(members.length, 'version')}
          {latest
            ? ` · current: ${plural(latest.entry_count, 'entry', 'entries')}`
            : ''}
        </span>
        <div className="flex-1" />
        <SelectField
          className="max-w-[230px]"
          value={lineage.fork_of ?? ''}
          onChange={(value) =>
            patch.mutate(
              { id: lineage.id, patch: { fork_of: value || null } },
              fail,
            )
          }
          options={[
            { value: '', label: 'Not a fork' },
            ...others
              .filter((other) => !other.fork_of)
              .map((other) => ({
                value: other.id,
                label: `Fork of ${other.name}`,
              })),
          ]}
        />
        <button
          type="button"
          className={ICON}
          aria-label={`Delete ${lineage.name}`}
          onClick={onDelete}
        >
          <Trash2 className="size-4" />
        </button>
      </div>

      {members.length === 0 && (
        <p className="mt-2 text-[12.5px] text-faint">Empty.</p>
      )}
      <ol className="mt-2 divide-y divide-line-soft">
        {members.map((member, i) => (
          <MemberRow
            key={member.member}
            member={member}
            current={i === members.length - 1}
            first={i === 0}
            others={others}
            onUp={() => reorder(i, i - 1)}
            onDown={() => reorder(i, i + 1)}
            onMove={(target) =>
              move.mutate({ lineage: target, member: member.member }, fail)
            }
            onRemove={() =>
              onConfirm({
                title:
                  member.kind === 'card'
                    ? `Let go of ${member.title}?`
                    : `Delete this version of “${lineage.name}”?`,
                body:
                  member.kind === 'card'
                    ? 'It leaves this Lorebook. The cards carrying it are not touched.'
                    : 'The uploaded file goes to the bin once no other version comes from it.',
                run: () =>
                  remove.mutate(
                    { lineage: lineage.id, member: member.member },
                    fail,
                  ),
              })
            }
          />
        ))}
      </ol>
    </li>
  )
}

function MemberRow({
  member,
  current,
  first,
  others,
  onUp,
  onDown,
  onMove,
  onRemove,
}: {
  member: VaultMember
  current: boolean
  first: boolean
  others: VaultLineage[]
  onUp: () => void
  onDown: () => void
  onMove: (lineage: string) => void
  onRemove: () => void
}) {
  const label =
    member.kind === 'card'
      ? 'On cards'
      : member.origin === 'original'
        ? 'As imported'
        : 'Uploaded'
  const entries =
    member.entries_min === member.entry_count
      ? plural(member.entry_count, 'entry', 'entries')
      : `${member.entries_min}–${member.entry_count} entries`

  return (
    <li className="flex items-start gap-3 py-2">
      <div className="flex flex-col pt-0.5">
        <button
          type="button"
          className={ICON}
          aria-label="Earlier"
          disabled={first}
          onClick={onUp}
        >
          <ArrowUp className="size-3.5" />
        </button>
        <button
          type="button"
          className={ICON}
          aria-label="Later"
          disabled={current}
          onClick={onDown}
        >
          <ArrowDown className="size-3.5" />
        </button>
      </div>
      <div className="min-w-0 flex-1 space-y-0.5">
        <div className="flex flex-wrap items-baseline gap-x-2">
          <span className="rounded-full border border-line px-2 py-px text-[11px] text-faint">
            {label}
          </span>
          <span className="text-[13px]">
            {member.kind === 'card'
              ? member.title
              : member.filename || member.title}
          </span>
          {current && (
            <span className="text-[11.5px] font-medium text-sage">current</span>
          )}
          {member.kind === 'card' && !member.enabled && (
            <span className="text-[11.5px] font-medium text-warn">
              switched off
            </span>
          )}
        </div>
        <p className="text-[12px] text-faint">
          {member.kind === 'card' && member.cards === 0
            ? // Listed by key alone: no card in the archive carries it now.
              'no card in the archive carries it now'
            : entries}
          {member.kind === 'card'
            ? (member.cards ? ` · on ${plural(member.cards, 'card')}` : '') +
              (member.title !== member.member ? ` · ${member.member}` : '')
            : ` · ${describeMatches(member.same_as)}`}
          {member.added_at && ` · added ${member.added_at.slice(0, 10)}`}
        </p>
        {member.preview.length > 0 && (
          <p className="line-clamp-1 text-[12px] text-faint">
            Starts with: {member.preview.join(' · ')}
          </p>
        )}
      </div>
      <div className="flex flex-none items-center gap-1">
        {others.length > 0 && (
          <SelectField
            className="max-w-[170px]"
            value=""
            onChange={(target) => target && onMove(target)}
            options={[
              { value: '', label: 'Move to…' },
              ...others.map((other) => ({
                value: other.id,
                label: other.name,
              })),
            ]}
          />
        )}
        {member.file && (
          <a
            className={ICON}
            href={vaultFileUrl(member.file)}
            aria-label="Download the uploaded file"
            title="Download the uploaded file"
          >
            <Download className="size-4" />
          </a>
        )}
        <button
          type="button"
          className={ICON}
          aria-label={member.kind === 'card' ? 'Let go' : 'Delete version'}
          onClick={onRemove}
        >
          <Trash2 className="size-4" />
        </button>
      </div>
    </li>
  )
}
