import { useEffect, useRef, useState } from 'react'
import { Link } from 'react-router'
import { ArrowLeft, ChevronLeft, ChevronRight } from 'lucide-react'
import { cn } from '@/lib/utils'
import { TAB_LABELS, type Pane } from './panes-def'

/**
 * A tab's count. `filtered`, when set, says that not all of `value` is in
 * effect -- the Lorebook tab's total when downloads leave some entries out --
 * and turns the number red, with the note as its tooltip.
 */
export interface TabCount {
  value: number
  filtered?: string
}

/**
 * How a card is read, wherever it came from.
 *
 * This is the layout the detail page spent a long time getting right — the
 * blurred hero, the sticky portrait column, the serif title over its meta row,
 * the tab bar. Discover's preview shows a card that is not in the archive yet
 * and needs exactly the same reading experience, so the shell lives here and
 * both pages call it rather than one growing a second, worse copy.
 *
 * Everything that differs between the two is a slot: the portrait's image and
 * the actions under it, the meta row, which tabs exist, and where Back goes.
 * Nothing here knows about the archive.
 */
export function CardDetailLayout({
  heroImage,
  back,
  backLabel,
  pager,
  portrait,
  title,
  meta,
  tags,
  panes,
  activeTab,
  onTabChange,
  tabCount,
  children,
}: {
  /** Painted behind the header, blurred. The portrait, normally. */
  heroImage: string
  back: { pathname: string; search?: string }
  backLabel: string
  pager?: React.ReactNode
  /** The image and the buttons under it — the whole left column. */
  portrait: React.ReactNode
  title: string
  meta: React.ReactNode
  tags?: React.ReactNode
  panes: readonly Pane[]
  activeTab: Pane
  onTabChange: (pane: Pane) => void
  /** The small number beside a tab's label, when it has one. */
  tabCount?: (pane: Pane) => TabCount | number | undefined
  /** The active pane's content. */
  children: React.ReactNode
}) {
  const { ref: tabStripRef, style: tabStripStyle } = useTabStrip(activeTab)
  return (
    <>
      <div className="sticky top-0 z-20 flex items-center gap-2.5 border-b border-line-soft bg-ground px-5 py-[11px]">
        <Link
          to={back}
          className="flex h-8 items-center gap-2 rounded-[10px] border border-line px-3 text-[13px] hover:bg-raised"
        >
          <ArrowLeft className="size-4" /> Back
        </Link>
        <span className="text-[12.5px] text-faint">{backLabel}</span>
        {pager && (
          <div className="ml-auto flex items-center gap-1.5">{pager}</div>
        )}
      </div>

      <div className="relative pt-[34px]">
        {/*
          The blur bleeds past the hero, so it has to be clipped — but the clip
          has to live on this inner wrapper, not on the container the grid sits
          in. `overflow: hidden` makes an element the nearest scrollport for
          anything `position: sticky` inside it, and the portrait column is
          sticky. Clipping the container therefore made the portrait resolve
          `top: 76px` against a box that never scrolls: it hung a full 76px down
          its own column on any tab whose pane left that much room, and sat
          flush on the short ones (Lorebook, Gallery). That is the jump between
          tabs. Clipping only the backdrop hands the portrait back to the real
          scrollport — AppShell's scroll region — where sticky behaves.
        */}
        <div className="pointer-events-none absolute inset-0 overflow-hidden">
          <div
            className="absolute -inset-10 bg-cover bg-center opacity-30 blur-[46px] saturate-125"
            style={{ backgroundImage: `url(${heroImage})` }}
          />
          <div className="absolute inset-0 bg-gradient-to-b from-ground/70 to-ground" />
        </div>
        <div className="relative z-2 mx-auto grid max-w-[1240px] grid-cols-1 gap-[34px] px-5 md:grid-cols-[min(280px,25vw)_1fr]">
          <div className="flex flex-col gap-2.5 md:sticky md:top-[76px] md:self-start">
            {portrait}
          </div>

          <div>
            <h1 className="font-serif text-[clamp(30px,4.2vw,50px)] leading-[1.05] font-normal text-balance">
              {title}
            </h1>
            <div className="mt-2.5 flex flex-wrap items-center gap-2.5 text-[13.5px] text-muted">
              {meta}
            </div>

            {tags}

            <nav
              ref={tabStripRef}
              className="mt-6 flex gap-5 overflow-x-auto overflow-y-hidden border-b border-line [scrollbar-width:none]"
              style={tabStripStyle}
            >
              {panes.map((pane) => {
                const raw = tabCount?.(pane)
                const count = typeof raw === 'number' ? { value: raw } : raw
                return (
                  <button
                    key={pane}
                    type="button"
                    data-active={activeTab === pane || undefined}
                    onClick={() => onTabChange(pane)}
                    className={cn(
                      '-mb-px shrink-0 border-b-2 border-transparent py-2.5 text-[13.5px] whitespace-nowrap text-muted hover:text-text',
                      activeTab === pane &&
                        'border-sage font-semibold text-text',
                    )}
                  >
                    {TAB_LABELS[pane]}
                    {!!count?.value && (
                      <span
                        className={cn(
                          'ml-1.5 text-[11px]',
                          count.filtered ? 'text-bad' : 'text-faint',
                        )}
                        title={count.filtered}
                      >
                        {count.value}
                      </span>
                    )}
                  </button>
                )
              })}
            </nav>

            <div className="flex max-w-[80ch] flex-col gap-6 pt-[22px] pb-[90px]">
              {children}
            </div>
          </div>
        </div>
      </div>
    </>
  )
}

/**
 * The tab bar scrolls sideways when it does not fit (a phone), and a phone
 * shows no scrollbar, so the edges fade wherever there is more to scroll to
 * and the active tab is scrolled fully into view. Nothing fades when the
 * tabs fit.
 *
 * The scroll is set on the strip directly rather than by `scrollIntoView`,
 * which would also scroll the page to the tab bar on first load.
 */
function useTabStrip(activeTab: Pane) {
  const ref = useRef<HTMLElement>(null)
  const [edges, setEdges] = useState({ left: false, right: false })

  const measure = () => {
    const nav = ref.current
    if (!nav) return
    const left = nav.scrollLeft > 1
    const right = nav.scrollLeft + nav.clientWidth < nav.scrollWidth - 1
    setEdges((prev) =>
      prev.left === left && prev.right === right ? prev : { left, right },
    )
  }

  useEffect(() => {
    const nav = ref.current
    if (!nav) return
    nav.addEventListener('scroll', measure, { passive: true })
    const observer = new ResizeObserver(measure)
    observer.observe(nav)
    return () => {
      nav.removeEventListener('scroll', measure)
      observer.disconnect()
    }
  }, [])

  // Every render, not just on resize: a tab count arriving widens the strip's
  // content without resizing the strip itself.
  useEffect(measure)

  useEffect(() => {
    const nav = ref.current
    const tab = nav?.querySelector<HTMLElement>('[data-active]')
    if (!nav || !tab) return
    const pad = 24
    const start = Math.max(0, tab.offsetLeft - pad)
    if (start < nav.scrollLeft) {
      nav.scrollTo({ left: start, behavior: 'smooth' })
    } else if (
      tab.offsetLeft + tab.offsetWidth + pad >
      nav.scrollLeft + nav.clientWidth
    ) {
      nav.scrollTo({
        left: tab.offsetLeft + tab.offsetWidth + pad - nav.clientWidth,
        behavior: 'smooth',
      })
    }
  }, [activeTab])

  const fade = 32
  const mask =
    edges.left || edges.right
      ? `linear-gradient(to right, ${
          edges.left ? `transparent, black ${fade}px` : 'black'
        }, ${edges.right ? `black calc(100% - ${fade}px), transparent` : 'black'})`
      : undefined
  return {
    ref,
    style: mask ? { maskImage: mask, WebkitMaskImage: mask } : undefined,
  }
}

/** The `‹ ›` pair in the header bar. */
export function NavArrow({
  onClick,
  disabled,
  children,
}: {
  onClick: () => void
  disabled?: boolean
  children: React.ReactNode
}) {
  return (
    <button
      type="button"
      onClick={onClick}
      disabled={disabled}
      className="grid size-8 place-items-center rounded-lg border border-line text-muted hover:bg-raised disabled:opacity-35 disabled:hover:bg-transparent"
    >
      {children}
    </button>
  )
}

/** Prev / next, with the position readout the detail page shows beside them. */
export function DetailPager({
  position,
  total,
  onPrev,
  onNext,
  prevDisabled,
  nextDisabled,
}: {
  /** 1-based, or null when this card is not in the set being paged. */
  position: number | null
  total: number
  onPrev: () => void
  onNext: () => void
  prevDisabled: boolean
  nextDisabled: boolean
}) {
  return (
    <>
      {position !== null && (
        <span className="font-mono text-[12.5px] text-faint">
          {position} of {total}
        </span>
      )}
      <NavArrow onClick={onPrev} disabled={prevDisabled}>
        <ChevronLeft className="size-4" />
      </NavArrow>
      <NavArrow onClick={onNext} disabled={nextDisabled}>
        <ChevronRight className="size-4" />
      </NavArrow>
    </>
  )
}

/** The `·` between meta items. */
export function Sep() {
  return <span className="text-faint">·</span>
}
