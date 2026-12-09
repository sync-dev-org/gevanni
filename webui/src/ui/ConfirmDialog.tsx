import { AlertDialog } from '@base-ui/react/alert-dialog'
import { useState, type ReactElement } from 'react'
import { Button } from './Button'

type Props = {
  trigger: ReactElement
  title: string
  description: string
  cancelLabel: string
  confirmLabel: string
  onConfirm: () => void
}

// Asks before an action that cannot be undone, in the shape of filmstrip's ConfirmDialog (its ui.css overlay classes),
// as Base UI's AlertDialog so assistive technology announces it as a question. Choosing the action closes the dialog
// before the action runs; its outcome is shown where the action's result appears.
export function ConfirmDialog({ trigger, title, description, cancelLabel, confirmLabel, onConfirm }: Props) {
  const [open, setOpen] = useState(false)
  return <AlertDialog.Root open={open} onOpenChange={setOpen}>
    <AlertDialog.Trigger render={trigger} />
    <AlertDialog.Portal>
      <AlertDialog.Backdrop className="ui-backdrop" />
      <AlertDialog.Viewport className="ui-dialog-viewport">
        <AlertDialog.Popup className="ui-overlay ui-confirm">
          <header className="ui-overlay-heading"><div><AlertDialog.Title>{title}</AlertDialog.Title><AlertDialog.Description>{description}</AlertDialog.Description></div></header>
          <footer className="ui-overlay-footer">
            <AlertDialog.Close render={<Button>{cancelLabel}</Button>} />
            <Button variant="danger" onClick={() => { setOpen(false); onConfirm() }}>{confirmLabel}</Button>
          </footer>
        </AlertDialog.Popup>
      </AlertDialog.Viewport>
    </AlertDialog.Portal>
  </AlertDialog.Root>
}
