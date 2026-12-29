import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import { apiClient, unwrap } from '@/lib/api-client'
import type { components } from '@/lib/api-schema'
import { setLineageEnabled } from '@/hooks/use-lorebook-vault'

export type Lorebook = components['schemas']['LorebookOut']
type LorebookList = components['schemas']['LorebooksOut']

const KEY = ['lorebooks'] as const

/** Every lorebook the archive's cards carry, one row per id, most used first.
 *  Aggregated server-side from the index (`aspect/api/v1/lorebooks.py`). */
export function useLorebooks() {
  return useQuery({
    queryKey: KEY,
    queryFn: () =>
      unwrap(apiClient.GET('/api/v1/lorebooks'), 'could not list lorebooks'),
  })
}

/**
 * Optimistic edits to the cached list: applied at once, rolled back if the
 * write fails, and refetched either way. The list can be a few hundred rows
 * long and a refetch per click would make each switch visibly lag.
 */
function useOptimisticList<Vars>(
  write: (vars: Vars) => Promise<void>,
  apply: (list: LorebookList, vars: Vars) => LorebookList,
) {
  const client = useQueryClient()
  return useMutation<void, Error, Vars, { previous?: LorebookList }>({
    mutationFn: write,
    onMutate: async (vars) => {
      await client.cancelQueries({ queryKey: KEY })
      const previous = client.getQueryData<LorebookList>(KEY)
      if (previous)
        client.setQueryData<LorebookList>(KEY, apply(previous, vars))
      return { previous }
    },
    onError: (_error, _vars, context) => {
      if (context?.previous) client.setQueryData(KEY, context.previous)
    },
    onSettled: () => {
      void client.invalidateQueries({ queryKey: KEY })
      void client.invalidateQueries({ queryKey: ['lorebook-vault'] })
      // Every card detail says which of its entries a download leaves out
      // (`lore_export`), and a switch changes that for any card carrying the
      // book. Marked stale, not refetched: only a detail on screen reloads.
      void client.invalidateQueries({
        queryKey: ['character'],
        refetchType: 'active',
      })
    },
  })
}

/**
 * Switch one lorebook on or off for every downloaded card. A lorebook a vault
 * lineage holds is switched by its lineage instead, so every copy of the book
 * goes on or off together (`aspect/api/v1/lorebook_vault.py`).
 */
export function useSetLorebookEnabled() {
  return useOptimisticList<{ lorebook: Lorebook; enabled: boolean }>(
    async ({ lorebook, enabled }) => {
      if (lorebook.lineage_id) {
        await setLineageEnabled(lorebook.lineage_id, enabled)
        return
      }
      await unwrap(
        apiClient.PUT('/api/v1/lorebooks/{source}/{lorebook_id}', {
          params: {
            path: { source: lorebook.source, lorebook_id: lorebook.id },
          },
          body: { enabled },
        }),
        'could not save the lorebook switch',
      )
    },
    (list, { lorebook, enabled }) => ({
      ...list,
      lorebooks: list.lorebooks.map((row) =>
        row.key === lorebook.key ||
        (lorebook.lineage_id && row.lineage_id === lorebook.lineage_id)
          ? { ...row, enabled }
          : row,
      ),
      disabled: list.disabled + (enabled ? -1 : 1),
    }),
  )
}

/**
 * Switch the NSFW filter -- every entry whose trigger words are sex content
 * left out of every downloaded card -- on or off.
 */
export function useSetNsfwFilter() {
  return useOptimisticList<boolean>(
    async (enabled) => {
      await unwrap(
        apiClient.PUT('/api/v1/lorebooks/nsfw-filter', { body: { enabled } }),
        'could not save the NSFW filter',
      )
    },
    (list, enabled) => ({ ...list, nsfw_filter: enabled }),
  )
}
