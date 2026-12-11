import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import { apiClient, unwrap } from '@/lib/api-client'
import type { components } from '@/lib/api-schema'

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
 * Switch one lorebook on or off for every downloaded card. Optimistic: the row
 * flips at once and flips back if the write fails, since the list can be a few
 * hundred rows long and a refetch per click would make each one visibly lag.
 */
export function useSetLorebookEnabled() {
  const client = useQueryClient()
  return useMutation<
    void,
    Error,
    { lorebook: Lorebook; enabled: boolean },
    { previous?: LorebookList }
  >({
    mutationFn: async ({ lorebook, enabled }) => {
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
    onMutate: async ({ lorebook, enabled }) => {
      await client.cancelQueries({ queryKey: KEY })
      const previous = client.getQueryData<LorebookList>(KEY)
      if (previous) {
        const lorebooks = previous.lorebooks.map((row) =>
          row.key === lorebook.key ? { ...row, enabled } : row,
        )
        client.setQueryData<LorebookList>(KEY, {
          lorebooks,
          disabled: previous.disabled + (enabled ? -1 : 1),
        })
      }
      return { previous }
    },
    onError: (_error, _vars, context) => {
      if (context?.previous) client.setQueryData(KEY, context.previous)
    },
    onSettled: () => void client.invalidateQueries({ queryKey: KEY }),
  })
}
