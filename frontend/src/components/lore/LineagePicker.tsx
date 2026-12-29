import { SelectField } from '@/components/settings/controls'
import {
  useCreateLineage,
  useMoveMember,
  useRemoveMember,
} from '@/hooks/use-lorebook-vault'
import { toast } from '@/lib/toast'

const NEW = '__new'

/**
 * Which vault Lorebook a card lorebook belongs to, as a select on its On cards
 * row: none, a new one named after it, or any existing one. Joining a Lorebook
 * hands its download switch to that Lorebook, so every copy of the book goes
 * on and off together.
 */
export function LineagePicker({
  lorebookKey,
  title,
  lineageId,
  lineages,
}: {
  lorebookKey: string
  title: string
  lineageId: string | null | undefined
  lineages: { id: string; name: string }[]
}) {
  const create = useCreateLineage()
  const move = useMoveMember()
  const remove = useRemoveMember()
  const fail = { onError: (error: Error) => toast(error.message, 'bad') }
  const busy = create.isPending || move.isPending || remove.isPending

  const onChange = (value: string) => {
    if (value === (lineageId ?? '')) return
    if (value === NEW)
      create.mutate(
        { name: title || lorebookKey, members: [lorebookKey] },
        fail,
      )
    else if (!value && lineageId)
      remove.mutate({ lineage: lineageId, member: lorebookKey }, fail)
    else move.mutate({ lineage: value, member: lorebookKey }, fail)
  }

  return (
    <SelectField
      className="max-w-[200px]"
      value={lineageId ?? ''}
      onChange={onChange}
      options={[
        { value: '', label: busy ? 'Saving…' : 'No Lorebook' },
        { value: NEW, label: 'New Lorebook' },
        ...lineages.map((lineage) => ({
          value: lineage.id,
          label: lineage.name,
        })),
      ]}
    />
  )
}
