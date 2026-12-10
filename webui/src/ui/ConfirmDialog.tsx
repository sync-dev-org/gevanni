import { AlertDialog } from '@base-ui/react/alert-dialog'
import { useState, type ReactElement, type RefObject } from 'react'
import { Button } from './Button'

type Props = {
  title: string
  description: string
  cancelLabel: string
  confirmLabel: string
  onConfirm: () => void
} & (
  // The button that opens the dialog.
  | { trigger: ReactElement; open?: never; onOpenChange?: never; returnFocus?: never }
  // Opened by its owner, such as from a menu item that is gone once the menu closes: focus then returns to `returnFocus`.
  | { trigger?: never; open: boolean; onOpenChange: (open: boolean) => void; returnFocus: RefObject<HTMLElement | null> }
)

// Asks before an action that cannot be undone, in the shape of filmstrip's ConfirmDialog (its ui.css overlay classes),
// as Base UI's AlertDialog so assistive technology announces it as a question. Choosing the action closes the dialog
// before the action runs; its outcome is shown where the action's result appears.
export function ConfirmDialog({ trigger, open: owned, onOpenChange, returnFocus, title, description, cancelLabel, confirmLabel, onConfirm }: Props) {
  const [own, setOwn] = useState(false)
  const open = owned ?? own
  const change = (next: boolean) => { setOwn(next); onOpenChange?.(next) }
  return <AlertDialog.Root open={open} onOpenChange={change}>
    {trigger && <AlertDialog.Trigger render={trigger} />}
    <AlertDialog.Portal>
      <AlertDialog.Backdrop className="ui-backdrop" />
      <AlertDialog.Viewport className="ui-dialog-viewport">
        <AlertDialog.Popup className="ui-overlay ui-confirm" finalFocus={returnFocus}>
          <header className="ui-overlay-heading"><div><AlertDialog.Title>{title}</AlertDialog.Title><AlertDialog.Description>{description}</AlertDialog.Description></div></header>
          <footer className="ui-overlay-footer">
            <AlertDialog.Close render={<Button>{cancelLabel}</Button>} />
            <Button variant="danger" onClick={() => { change(false); onConfirm() }}>{confirmLabel}</Button>
          </footer>
        </AlertDialog.Popup>
      </AlertDialog.Viewport>
    </AlertDialog.Portal>
  </AlertDialog.Root>
}
