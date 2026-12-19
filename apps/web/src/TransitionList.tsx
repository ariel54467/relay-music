import { memo, useEffect, useRef } from 'react'
import { AudioLines, ChevronRight } from 'lucide-react'
import { describeEdge, focusTarget, type Selection } from './playlist'

type Props = {
  selection: Selection
  busy: boolean
  onSelect: (next: Selection) => void
}

const TransitionList = memo(function TransitionList({ selection, busy, onSelect }: Props) {
  const { list, index } = selection
  const items = useRef<(HTMLButtonElement | null)[]>([])
  const count = list.entries.length - 1
  useEffect(() => {
    const active = items.current[index]
    const container = active?.parentElement
    if (!active || !container) return
    // Keep the selected row visible without scrolling the editor out of view.
    function reveal(row: HTMLElement, parent: HTMLElement) {
      const a = row.getBoundingClientRect()
      const c = parent.getBoundingClientRect()
      if (a.top < c.top) parent.scrollTop += a.top - c.top
      if (a.bottom > c.bottom) parent.scrollTop += a.bottom - c.bottom
      if (a.left < c.left) parent.scrollLeft += a.left - c.left
      if (a.right > c.right) parent.scrollLeft += a.right - c.right
    }
    const observer = new ResizeObserver(() => reveal(active, container))
    observer.observe(container)
    return () => observer.disconnect()
  }, [index, list])

  return (
    <>
      <div className="row transition-title">
        <h2 id="transitions">Transitions</h2>
        <span className="micro">
          {index + 1} / {count}
        </span>
      </div>
      <nav className="transition-list" aria-labelledby="transitions">
        {list.entries.slice(0, -1).map((entry, i) => {
          const edge = list.plan?.edges[i]
          const active = i === index
          const name = describeEdge(list, i)
          return (
            <button
              key={entry.id}
              ref={(el) => {
                items.current[i] = el
              }}
              aria-current={active ? 'true' : undefined}
              tabIndex={active ? 0 : -1}
              aria-label={'Transition ' + (i + 1) + ', ' + name}
              aria-disabled={busy}
              title={name}
              onClick={() => {
                if (!active && !busy) onSelect({ list, index: i })
              }}
              onKeyDown={(event) => {
                const target = focusTarget(event.key, i, count)
                if (target === undefined) return
                event.preventDefault()
                items.current[target]?.focus()
              }}
            >
              {active ? (
                <AudioLines />
              ) : (
                <span className="micro">{String(i + 1).padStart(2, '0')}</span>
              )}
              <span className="transition-description">
                <b>{name}</b>
                <small>
                  {edge
                    ? edge.method + ' · ' + edge.score.heuristic_out_of_100.toFixed(1) + '/100'
                    : active
                      ? 'Selected'
                      : 'Load preview'}
                </small>
              </span>
              <ChevronRight />
            </button>
          )
        })}
      </nav>
    </>
  )
})

export default TransitionList
