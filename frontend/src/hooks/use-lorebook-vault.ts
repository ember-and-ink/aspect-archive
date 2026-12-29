import {
  type QueryClient,
  useMutation,
  useQuery,
  useQueryClient,
} from '@tanstack/react-query'
import { apiClient, unwrap } from '@/lib/api-client'
import type { components } from '@/lib/api-schema'
import type { VaultSlotPlan } from '@/lib/lore-vault'

export type VaultLineage = components['schemas']['VaultLineageOut']
export type VaultMember = components['schemas']['VaultMemberOut']
export type VaultMatch = components['schemas']['VaultCardMatchOut']
export type VaultPreview = components['schemas']['VaultPreviewOut']
export type VaultSlot = components['schemas']['VaultSlotOut']
export type VaultImport = components['schemas']['VaultImportOut']
type LineagePatch = components['schemas']['VaultLineagePatchIn']

const KEY = ['lorebook-vault'] as const
const BASE = '/api/v1/lorebook-vault'

/** Every lorebook in the vault, with its members oldest first
 *  (`aspect/api/v1/lorebook_vault.py`). */
export function useLorebookVault() {
  return useQuery({
    queryKey: KEY,
    queryFn: () =>
      unwrap(apiClient.GET(BASE), 'could not read the lorebook vault'),
  })
}

/** A multipart POST: openapi-fetch's typed body does not cover file uploads,
 *  so these go through `fetch` the way card imports do. */
async function postFile<T>(
  path: string,
  file: File,
  fields: Record<string, string>,
  what: string,
): Promise<T> {
  const body = new FormData()
  body.set('file', file, file.name)
  for (const [key, value] of Object.entries(fields)) body.set(key, value)
  const response = await fetch(`${BASE}${path}`, { method: 'POST', body })
  if (!response.ok) {
    const detail = await response.json().catch(() => null)
    throw new Error(`${what}: ${detail?.detail ?? response.status}`)
  }
  return (await response.json()) as T
}

/** Read a file and say what it holds. Writes nothing. */
export function previewLorebookFile(file: File): Promise<VaultPreview> {
  return postFile(
    '/preview',
    file,
    {},
    `could not read ${file.name || 'the file'}`,
  )
}

/** Store a file, one plan entry per lorebook its preview found. */
export function useImportLorebookFile() {
  const client = useQueryClient()
  return useMutation<VaultImport, Error, { file: File; plan: VaultSlotPlan[] }>(
    {
      mutationFn: ({ file, plan }) =>
        postFile(
          '/import',
          file,
          {
            plan: JSON.stringify(plan),
            file_modified: String(file.lastModified),
          },
          `could not import ${file.name || 'the file'}`,
        ),
      onSuccess: () => invalidateLore(client),
    },
  )
}

/**
 * Everything a vault edit can change. The vault itself; the On cards list,
 * whose rows say which lineage holds them and are switched with it; and every
 * card detail, whose `lore_export` follows the switches (marked stale, only a
 * detail on screen reloads).
 */
export function invalidateLore(client: QueryClient) {
  void client.invalidateQueries({ queryKey: KEY })
  void client.invalidateQueries({ queryKey: ['lorebooks'] })
  void client.invalidateQueries({
    queryKey: ['character'],
    refetchType: 'active',
  })
}

/** The edits a lineage takes. Each refetches once it lands: the list is
 *  small, and a member move changes two lineages at once. */
function useVaultEdit<Vars>(write: (vars: Vars) => Promise<unknown>) {
  const client = useQueryClient()
  return useMutation<unknown, Error, Vars>({
    mutationFn: write,
    onSettled: () => invalidateLore(client),
  })
}

export function usePatchLineage() {
  return useVaultEdit<{ id: string; patch: LineagePatch }>(({ id, patch }) =>
    unwrap(
      apiClient.PATCH(`${BASE}/lineages/{lineage_id}`, {
        params: { path: { lineage_id: id } },
        body: patch,
      }),
      'could not save the lorebook',
    ),
  )
}

/** Start a lineage, with members moved into it straight away. */
export function useCreateLineage() {
  return useVaultEdit<{ name: string; members?: string[] }>(
    ({ name, members = [] }) =>
      unwrap(
        apiClient.POST(`${BASE}/lineages`, { body: { name, members } }),
        'could not create the lorebook',
      ),
  )
}

/** Move a member into a lineage, as its newest. */
export function useMoveMember() {
  return useVaultEdit<{ lineage: string; member: string }>(
    ({ lineage, member }) =>
      unwrap(
        apiClient.PUT(`${BASE}/lineages/{lineage_id}/members/{member}`, {
          params: { path: { lineage_id: lineage, member } },
        }),
        'could not move it',
      ),
  )
}

export function useRemoveMember() {
  return useVaultEdit<{ lineage: string; member: string }>(
    ({ lineage, member }) =>
      unwrap(
        apiClient.DELETE(`${BASE}/lineages/{lineage_id}/members/{member}`, {
          params: { path: { lineage_id: lineage, member } },
        }),
        'could not remove it',
      ),
  )
}

/** Switch a lineage, and every card lorebook it holds, on or off for
 *  downloads. On also turns each of those card lorebooks' own switch on. */
export function setLineageEnabled(id: string, enabled: boolean) {
  return unwrap(
    apiClient.PUT(`${BASE}/lineages/{lineage_id}/enabled`, {
      params: { path: { lineage_id: id } },
      body: { enabled },
    }),
    'could not save the lorebook switch',
  )
}

export function useSetLineageEnabled() {
  return useVaultEdit<{ id: string; enabled: boolean }>(({ id, enabled }) =>
    setLineageEnabled(id, enabled),
  )
}

export function useDeleteLineage() {
  return useVaultEdit<string>(async (id) => {
    const { response } = await apiClient.DELETE(
      `${BASE}/lineages/{lineage_id}`,
      { params: { path: { lineage_id: id } } },
    )
    if (!response.ok) throw new Error(`could not delete: ${response.status}`)
  })
}

/** Where an uploaded file downloads from, as it came. */
export const vaultFileUrl = (file: string) =>
  `${BASE}/files/${encodeURIComponent(file)}`
