import { cn } from '@/lib/utils'

/**
 * A row of mutually exclusive pills: one pressed, the rest one click away.
 * The Lorebooks page's sort switch and the Lorebook pane's Active / All.
 */
export function PillGroup<K extends string>({
  label,
  options,
  value,
  onChange,
}: {
  /** The group's accessible name. */
  label: string
  options: readonly { key: K; label: React.ReactNode }[]
  value: K
  onChange: (key: K) => void
}) {
  return (
    <div
      role="group"
      aria-label={label}
      className="flex gap-[3px] rounded-full border border-line bg-raised p-[3px]"
    >
      {options.map((option) => (
        <button
          key={option.key}
          type="button"
          aria-pressed={value === option.key}
          onClick={() => onChange(option.key)}
          className={cn(
            'rounded-full px-3 py-1 text-[12.5px] font-medium text-muted hover:text-text',
            value === option.key && 'bg-text font-semibold text-[#121416]',
          )}
        >
          {option.label}
        </button>
      ))}
    </div>
  )
}
