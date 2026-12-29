import type { components } from '@/lib/api-schema'

type VaultMatch = components['schemas']['VaultCardMatchOut']
type VaultPreview = components['schemas']['VaultPreviewOut']

/**
 * One entry of an import's plan, per lorebook the preview found. Mirrors
 * `VaultSlotPlanIn` in aspect/api/schemas.py -- not in the generated schema,
 * because the plan travels as a JSON string inside the multipart upload.
 */
export type VaultSlotPlan = {
  target: string
  name?: string | null
  link?: boolean
  skip?: boolean
}

export const plural = (n: number, one: string, many = `${one}s`) =>
  `${n.toLocaleString()} ${n === 1 ? one : many}`

/** "same as <book> on 3 cards", from the first card lorebook that matches. */
export function describeMatches(matches: VaultMatch[]): string {
  const first = matches[0]
  if (!first) return 'not on any card'
  const what = first.title || first.key || first.example
  const more = matches.length > 1 ? ` (+${matches.length - 1} more)` : ''
  return `same as ${what} on ${plural(first.cards, 'card')}${more}`
}

/** The plan the preview suggests, one entry per lorebook. */
export const suggestedPlan = (preview: VaultPreview): VaultSlotPlan[] =>
  preview.slots.map((slot) => ({
    target: slot.suggestion.target,
    name: slot.suggestion.name,
    link: true,
    skip: false,
  }))
