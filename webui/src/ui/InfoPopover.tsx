import { Popover } from '@base-ui/react/popover'
import { useRef, useState, type CSSProperties, type ReactNode } from 'react'
import { Icon } from './Icon'

// The scrolling box that holds an element, which the popover stays within, or null when the page itself scrolls.
function scrollingBox(element: Element) {
  for (let box = element.parentElement; box; box = box.parentElement) {
    if (/(auto|scroll)/.test(getComputedStyle(box).overflowY)) return box
  }
  return null
}

// An (i) that opens a short text in a popover when it is pressed (Base UI's Popover, as SP-GEVANNI-94 has it). The (i)
// sits in a row, such as a field's name and the controls beside it: the popover is as wide as that row and opens above
// it with its point on the (i), so what lies under the row stays in sight. With no room above within the scrolling box,
// it opens under the row. Pressing outside, Escape or the (i) again closes it, and Escape returns focus to the (i).
// `label` names the (i) and the popover for assistive technology.
export function InfoPopover({ label, children }: { label: string; children: ReactNode }) {
  const trigger = useRef<HTMLButtonElement>(null)
  const [place, setPlace] = useState<{ box: Element | null; pointer: number }>({ box: null, pointer: 0 })
  const row = () => trigger.current?.parentElement ?? null
  const measure = (open: boolean) => {
    const button = trigger.current
    const anchor = row()
    if (!open || !button || !anchor) return
    const { left, width } = button.getBoundingClientRect()
    setPlace({ box: scrollingBox(anchor), pointer: left + width / 2 - anchor.getBoundingClientRect().left })
  }
  return <Popover.Root onOpenChange={measure}>
    <Popover.Trigger ref={trigger} className="ui-info" aria-label={label}><Icon name="info" /></Popover.Trigger>
    <Popover.Portal>
      <Popover.Positioner className="ui-positioner" anchor={row} side="top" align="start" sideOffset={8} collisionBoundary={place.box ?? 'clipping-ancestors'} collisionPadding={8}>
        <Popover.Popup className="ui-info-popup" aria-label={label} style={{ '--info-pointer': `${place.pointer}px` } as CSSProperties}>
          <Popover.Description className="ui-info-text">{children}</Popover.Description>
        </Popover.Popup>
      </Popover.Positioner>
    </Popover.Portal>
  </Popover.Root>
}
